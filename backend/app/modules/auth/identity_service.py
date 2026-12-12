"""Social sign-in identities and sign-in methods (S0-008). Part of the auth service layer; kept
in its own file so the auth module's other work (S0-009) merges cleanly.

Global, user-scoped services (not tenant-scoped, like the rest of auth): every query on
`auth_identities` filters on the caller's own `user_id`, and a foreign identity ID is a 404.

Resolution rules (`complete_oidc_sign_in`):
- Known `(provider, sub)`: sign that user in; refresh what the provider last said about the email;
  never touch `users.email`.
- `intent=link`: attach to the signed-in user whose session started the flow (`identity_in_use`
  if the identity belongs to someone else). No new session.
- New identity with a provider-verified email matching a user: link it to that user. If that
  user's own address was never verified, the account is reclaimed first (pre-hijack defense):
  every existing identity and the password are removed and every session is revoked.
- New identity, email not verified (or missing) but matching a user: `oidc_account_exists`.
- New identity, no matching user: create the user.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BusinessRuleError,
    NotFoundError,
    RateLimitedError,
    UnauthenticatedError,
)
from app.core.ratelimit import RateLimiter
from app.core.security import hash_password, verify_password
from app.core.tenancy import Principal
from app.modules.audit import service as audit
from app.modules.auth import service as auth
from app.modules.auth.cookies import IssuedSession
from app.modules.auth.models import (
    AuthIdentity,
    AuthMethod,
    AuthSession,
    PasswordCredential,
    RevokedReason,
    User,
)
from app.modules.auth.oidc import IdTokenClaims, Intent
from app.modules.auth.schemas import IdentityOut, ProviderName, SignInMethodsResponse

PASSWORD_CHANGE_WINDOW_S = 900
PASSWORD_CHANGE_MAX_FAILURES = 5

# Error codes the callback puts in `?error=` (the sign-in page maps them to messages).
OIDC_FAILED = "oidc_failed"
OIDC_CANCELLED = "oidc_cancelled"
OIDC_ACCOUNT_EXISTS = "oidc_account_exists"
IDENTITY_IN_USE = "identity_in_use"


class LastSignInMethodError(BusinessRuleError):
    code = "last_sign_in_method"
    default_message = "You can't remove your only way to sign in. Add another method first."


class CurrentPasswordIncorrectError(BusinessRuleError):
    code = "current_password_incorrect"
    default_message = "Your current password is incorrect."


IDENTITY_NOT_FOUND = "Sign-in method not found."


@dataclass(frozen=True, slots=True)
class OidcOutcome:
    """Exactly one of: a new session (`issued`), a completed link (`linked`), or an `error`."""

    issued: IssuedSession | None = None
    linked: bool = False
    error: str | None = None
    reason: str | None = None  # finer-grained, for the audit row only
    user_id: UUID | None = None


# --- Social sign-in ----------------------------------------------------------------------


def _touch(identity: AuthIdentity, claims: IdTokenClaims, now: datetime) -> None:
    identity.email = claims.email
    identity.email_verified = claims.email_verified
    identity.last_used_at = now


def _new_identity(
    user_id: UUID, provider: str, claims: IdTokenClaims, now: datetime
) -> AuthIdentity:
    return AuthIdentity(
        user_id=user_id,
        provider=provider,
        subject=claims.subject,
        email=claims.email,
        email_verified=claims.email_verified,
        last_used_at=now,
    )


async def _sign_in(
    db: AsyncSession,
    settings: Settings,
    *,
    user_id: UUID,
    provider: str,
    ip: str | None,
    user_agent: str | None,
) -> OidcOutcome:
    method = AuthMethod(provider)
    issued = await auth.create_session(
        db, settings, user_id=user_id, method=method, ip=ip, user_agent=user_agent
    )
    await audit.record(
        db,
        action="auth.sign_in.succeeded",
        actor_user_id=user_id,
        ip=ip,
        user_agent=user_agent,
        metadata={"method": method.value},
    )
    return OidcOutcome(issued=issued, user_id=user_id)


async def _link_for_signed_in_user(
    db: AsyncSession,
    *,
    provider: str,
    claims: IdTokenClaims,
    identity: AuthIdentity | None,
    link_user_id: UUID | None,
    link_session_id: UUID | None,
    now: datetime,
    ip: str | None,
    user_agent: str | None,
) -> OidcOutcome:
    if link_user_id is None or link_session_id is None:
        return OidcOutcome(error=OIDC_FAILED, reason="link_without_session")
    # The session that started the flow must still be live: signing out in between (e.g. on a
    # shared computer) must not let the next person's provider account join this one. Checked
    # under the user's row lock, so a concurrent takeover (which revokes every session) either
    # finishes first and this fails, or waits and then removes what this links.
    if await _lock_user_row(db, link_user_id) is None:
        return OidcOutcome(error=OIDC_FAILED, reason="link_session_ended")
    if not await is_live_session(db, user_id=link_user_id, session_id=link_session_id):
        return OidcOutcome(error=OIDC_FAILED, reason="link_session_ended", user_id=link_user_id)
    if identity is not None and identity.user_id != link_user_id:
        return OidcOutcome(error=IDENTITY_IN_USE, reason="identity_in_use", user_id=link_user_id)
    if identity is None:
        identity = _new_identity(link_user_id, provider, claims, now)
        db.add(identity)
        await db.flush()
        await audit.record(
            db,
            action="auth.identity_linked",
            actor_user_id=link_user_id,
            entity_type="auth_identity",
            entity_id=identity.id,
            ip=ip,
            user_agent=user_agent,
            metadata={"provider": provider, "via": "account_settings"},
        )
    else:
        _touch(identity, claims, now)
    return OidcOutcome(linked=True, user_id=link_user_id)


async def reclaim_unverified_account(
    db: AsyncSession,
    *,
    user_id: UUID,
    provider: str,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """Pre-hijack defense: the provider has just proven this address, and the account's own
    registrant never did. Everything that registrant set up is untrusted, so the real owner
    takes the account over clean: every linked identity and the password are removed (each
    audited) and every session is revoked, whatever was there.

    The caller holds the user's row lock and commits; every other change to sign-in methods
    and every sign-in through an identity takes the same lock first, then re-checks.
    """
    identities = (
        (await db.execute(select(AuthIdentity).where(AuthIdentity.user_id == user_id)))
        .scalars()
        .all()
    )
    for identity in identities:
        await db.delete(identity)
        await audit.record(
            db,
            action="auth.identity_removed_on_link",
            actor_user_id=user_id,
            entity_type="auth_identity",
            entity_id=identity.id,
            ip=ip,
            user_agent=user_agent,
            metadata={"provider": identity.provider, "via": provider},
        )
    credential = await db.get(PasswordCredential, user_id)
    if credential is not None:
        await db.delete(credential)
        await audit.record(
            db,
            action="auth.password_removed_on_link",
            actor_user_id=user_id,
            entity_type="user",
            entity_id=user_id,
            ip=ip,
            user_agent=user_agent,
            metadata={"provider": provider},
        )
    revoked = await auth.revoke_all_sessions(
        db, user_id=user_id, reason=RevokedReason.ACCOUNT_RECLAIMED
    )
    await audit.record(
        db,
        action="auth.account_reclaimed",
        actor_user_id=user_id,
        entity_type="user",
        entity_id=user_id,
        ip=ip,
        user_agent=user_agent,
        metadata={
            "provider": provider,
            "identities_removed": len(identities),
            "password_removed": credential is not None,
            "sessions_revoked": revoked,
        },
    )
    await db.flush()


async def _lock_user_row(db: AsyncSession, user_id: UUID) -> User | None:
    return (
        await db.execute(select(User).where(User.id == user_id).with_for_update())
    ).scalar_one_or_none()


async def _resolve(
    db: AsyncSession,
    settings: Settings,
    *,
    provider: str,
    claims: IdTokenClaims,
    intent: Intent,
    link_user_id: UUID | None,
    link_session_id: UUID | None,
    ip: str | None,
    user_agent: str | None,
) -> OidcOutcome:
    now = datetime.now(UTC)
    identity = (
        await db.execute(
            select(AuthIdentity).where(
                AuthIdentity.provider == provider, AuthIdentity.subject == claims.subject
            )
        )
    ).scalar_one_or_none()

    if intent == "link":
        return await _link_for_signed_in_user(
            db,
            provider=provider,
            claims=claims,
            identity=identity,
            link_user_id=link_user_id,
            link_session_id=link_session_id,
            now=now,
            ip=ip,
            user_agent=user_agent,
        )

    if identity is not None:  # returning identity: keyed by sub, whatever the email says now
        user = await _lock_user_row(db, identity.user_id)
        if user is None:  # pragma: no cover  (ON DELETE CASCADE removes the identity too)
            return OidcOutcome(error=OIDC_FAILED, reason="user_missing")
        # Re-check under the lock: a takeover of an unverified account may have removed this
        # identity while we waited, and must not be undone by a session created after it.
        if not await _identity_still_linked(db, identity.id, user.id):
            return OidcOutcome(error=OIDC_FAILED, reason="identity_removed", user_id=user.id)
        _touch(identity, claims, now)
        if not user.name and claims.name:
            user.name = claims.name
        return await _sign_in(
            db, settings, user_id=user.id, provider=provider, ip=ip, user_agent=user_agent
        )

    if claims.email is None:
        return OidcOutcome(error=OIDC_FAILED, reason="no_email")

    existing = (
        await db.execute(select(User).where(User.email == claims.email).with_for_update())
    ).scalar_one_or_none()
    if existing is not None:
        if not claims.email_verified:
            return OidcOutcome(
                error=OIDC_ACCOUNT_EXISTS, reason="email_not_verified", user_id=existing.id
            )
        if existing.email_verified_at is None:
            # `existing` is row-locked (FOR UPDATE above) until this transaction commits.
            await reclaim_unverified_account(
                db, user_id=existing.id, provider=provider, ip=ip, user_agent=user_agent
            )
            existing.email_verified_at = now
        if not existing.name and claims.name:
            existing.name = claims.name
        identity = _new_identity(existing.id, provider, claims, now)
        db.add(identity)
        await db.flush()
        await audit.record(
            db,
            action="auth.identity_linked",
            actor_user_id=existing.id,
            entity_type="auth_identity",
            entity_id=identity.id,
            ip=ip,
            user_agent=user_agent,
            metadata={"provider": provider, "via": "verified_email"},
        )
        return await _sign_in(
            db, settings, user_id=existing.id, provider=provider, ip=ip, user_agent=user_agent
        )

    created = await auth.create_user(
        db,
        settings,
        email=claims.email,
        name=claims.name,
        password=None,
        verified=claims.email_verified,
    )
    identity = _new_identity(created.id, provider, claims, now)
    db.add(identity)
    await db.flush()
    await audit.record(
        db,
        action="auth.sign_up",
        actor_user_id=created.id,
        entity_type="user",
        entity_id=created.id,
        ip=ip,
        user_agent=user_agent,
        metadata={"method": provider},
    )
    return await _sign_in(
        db, settings, user_id=created.id, provider=provider, ip=ip, user_agent=user_agent
    )


async def complete_oidc_sign_in(
    db: AsyncSession,
    settings: Settings,
    *,
    provider: str,
    claims: IdTokenClaims,
    intent: Intent,
    link_user_id: UUID | None,
    link_session_id: UUID | None,
    ip: str | None,
    user_agent: str | None,
) -> OidcOutcome:
    """Resolve a validated ID token to a session, a link, or an error code; commits.

    A concurrent sign-in for the same `(provider, sub)` or email loses on a unique constraint;
    the resolution is then retried once and finds the winner's rows.
    """
    outcome = OidcOutcome(error=OIDC_FAILED, reason="conflict")
    for _ in range(2):
        try:
            async with db.begin_nested():
                outcome = await _resolve(
                    db,
                    settings,
                    provider=provider,
                    claims=claims,
                    intent=intent,
                    link_user_id=link_user_id,
                    link_session_id=link_session_id,
                    ip=ip,
                    user_agent=user_agent,
                )
                if outcome.error is not None:
                    raise _Abort(outcome)
            break
        except _Abort as abort:  # roll back any partial work of a refused attempt
            outcome = abort.outcome
            break
        except IntegrityError:
            outcome = OidcOutcome(error=OIDC_FAILED, reason="conflict")
            continue
    if outcome.error is not None:
        await record_oidc_failure(
            db,
            provider=provider,
            reason=outcome.reason or outcome.error,
            user_id=outcome.user_id,
            ip=ip,
            user_agent=user_agent,
        )
        return outcome
    await db.commit()
    return outcome


class _Abort(Exception):  # noqa: N818  (control flow, not an error)
    def __init__(self, outcome: OidcOutcome) -> None:
        self.outcome = outcome
        super().__init__(outcome.error)


async def record_oidc_failure(
    db: AsyncSession,
    *,
    provider: str,
    reason: str,
    user_id: UUID | None = None,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """Audit a failed social sign-in (no session is created). Commits."""
    await audit.record(
        db,
        action="auth.sign_in.failed",
        actor_user_id=user_id,
        ip=ip,
        user_agent=user_agent,
        metadata={"method": provider, "reason": reason},
    )
    await db.commit()


async def _identity_still_linked(db: AsyncSession, identity_id: UUID, user_id: UUID) -> bool:
    found = (
        await db.execute(
            select(AuthIdentity.id).where(
                AuthIdentity.id == identity_id, AuthIdentity.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    return found is not None


async def is_live_session(db: AsyncSession, *, user_id: UUID, session_id: UUID) -> bool:
    found = (
        await db.execute(
            select(AuthSession.id).where(
                AuthSession.id == session_id,
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return found is not None


# --- Sign-in methods (account settings) --------------------------------------------------


async def _lock_user(db: AsyncSession, principal: Principal) -> User:
    """Row lock on the user: serializes every change to the set of sign-in methods, so two
    parallel removals cannot both pass the "last method" check.

    The caller's session is re-checked under the lock: a request authenticated just before a
    takeover of an unverified account (which revokes every session) must not then add a
    password or touch the methods once it gets the lock."""
    user = await _lock_user_row(db, principal.user_id)
    if user is None or not await is_live_session(
        db, user_id=principal.user_id, session_id=principal.session_id
    ):
        raise UnauthenticatedError
    return user


async def _identity_count(db: AsyncSession, user_id: UUID) -> int:
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(AuthIdentity)
                .where(AuthIdentity.user_id == user_id)
            )
        ).scalar_one()
    )


async def list_sign_in_methods(db: AsyncSession, principal: Principal) -> SignInMethodsResponse:
    identities = (
        (
            await db.execute(
                select(AuthIdentity)
                .where(AuthIdentity.user_id == principal.user_id)
                .order_by(AuthIdentity.created_at, AuthIdentity.id)
            )
        )
        .scalars()
        .all()
    )
    has_password = await db.get(PasswordCredential, principal.user_id) is not None
    return SignInMethodsResponse(
        has_password=has_password,
        identities=[
            IdentityOut(
                id=identity.id,
                provider=cast(ProviderName, identity.provider),  # CHECK-constrained
                email=identity.email,
                created_at=identity.created_at,
            )
            for identity in identities
        ],
    )


async def unlink_identity(
    db: AsyncSession,
    principal: Principal,
    *,
    identity_id: UUID,
    ip: str | None,
    user_agent: str | None,
) -> None:
    await _lock_user(db, principal)
    identity = (
        await db.execute(
            select(AuthIdentity).where(
                AuthIdentity.id == identity_id, AuthIdentity.user_id == principal.user_id
            )
        )
    ).scalar_one_or_none()
    if identity is None:
        raise NotFoundError(IDENTITY_NOT_FOUND)
    has_password = await db.get(PasswordCredential, principal.user_id) is not None
    if not has_password and await _identity_count(db, principal.user_id) <= 1:
        raise LastSignInMethodError
    provider = identity.provider
    await db.delete(identity)
    await audit.record(
        db,
        action="auth.identity_unlinked",
        actor_user_id=principal.user_id,
        entity_type="auth_identity",
        entity_id=identity_id,
        ip=ip,
        user_agent=user_agent,
        metadata={"provider": provider},
    )
    await db.commit()


async def set_password(
    db: AsyncSession,
    rl: RateLimiter,
    settings: Settings,
    principal: Principal,
    *,
    current_password: str | None,
    new_password: str,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """Set a first password, or change it (the current one must match). A change signs out the
    user's other sessions. Wrong current passwords: 5 per user per 15 minutes."""
    await _lock_user(db, principal)
    credential = await db.get(PasswordCredential, principal.user_id)
    if credential is not None:
        key = str(principal.user_id)
        # reserve first (atomic INCR) so parallel guesses can't race past the limit
        attempts = await rl.hit("password_change", key, PASSWORD_CHANGE_WINDOW_S)
        if attempts > PASSWORD_CHANGE_MAX_FAILURES:
            await rl.decr("password_change", key)
            raise RateLimitedError(
                retry_after=await rl.ttl("password_change", key, PASSWORD_CHANGE_WINDOW_S)
            )
        if not current_password or not await verify_password(
            settings, credential.password_hash, current_password
        ):
            await audit.record(
                db,
                action="auth.password_change.failed",
                actor_user_id=principal.user_id,
                entity_type="user",
                entity_id=principal.user_id,
                ip=ip,
                user_agent=user_agent,
            )
            await db.commit()
            raise CurrentPasswordIncorrectError
        if attempts > 0:
            await rl.decr("password_change", key)  # only failures count
        credential.password_hash = await hash_password(settings, new_password)
        await auth.revoke_all_sessions(
            db,
            user_id=principal.user_id,
            reason=RevokedReason.PASSWORD_CHANGED,
            except_session_id=principal.session_id,
        )
        action = "auth.password_changed"
    else:
        db.add(
            PasswordCredential(
                user_id=principal.user_id,
                password_hash=await hash_password(settings, new_password),
            )
        )
        action = "auth.password_set"
    await audit.record(
        db,
        action=action,
        actor_user_id=principal.user_id,
        entity_type="user",
        entity_id=principal.user_id,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()


async def remove_password(
    db: AsyncSession,
    principal: Principal,
    *,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """Remove the password (a linked identity must remain). Signs out the other sessions."""
    await _lock_user(db, principal)
    credential = await db.get(PasswordCredential, principal.user_id)
    if credential is None:
        raise NotFoundError("This account has no password.")
    if await _identity_count(db, principal.user_id) == 0:
        raise LastSignInMethodError
    await db.delete(credential)
    await auth.revoke_all_sessions(
        db,
        user_id=principal.user_id,
        reason=RevokedReason.PASSWORD_REMOVED,
        except_session_id=principal.session_id,
    )
    await audit.record(
        db,
        action="auth.password_removed",
        actor_user_id=principal.user_id,
        entity_type="user",
        entity_id=principal.user_id,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()
