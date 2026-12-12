"""Authentication: users, sessions, refresh-token rotation, single-use tokens.

Auth services are global (not tenant-scoped): the documented exception to "first parameter is
TenantContext". They take the DB session first and the `Settings` object explicitly, so tests can
override configuration.

Rate-limit windows: failed sign-ins 5 per email and 30 per IP per 15 minutes; sign-ups 10 per IP
per hour; password-reset requests 5 per email and 20 per IP per 15 minutes; verification resends
3 per user per 15 minutes; sign-in link requests 5 per email and 20 per IP per 15 minutes.
"""

import contextlib
import hashlib
import hmac
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email import EmailMessage, EmailSender, render_email
from app.core.errors import (
    InvalidCredentialsError,
    NotFoundError,
    RateLimitedError,
    TokenExpiredError,
    TokenInvalidError,
    TokenUsedError,
    UnauthenticatedError,
)
from app.core.jobs import JobQueue
from app.core.ratelimit import RateLimiter
from app.core.security import (
    decode_access_token,
    derive_key,
    dummy_verify,
    encode_access_token,
    hash_password,
    needs_rehash,
    new_token,
    safe_redirect,
    token_hash,
    verify_password,
)
from app.core.tenancy import Principal
from app.modules.audit import service as audit
from app.modules.auth.cookies import IssuedSession
from app.modules.auth.models import (
    AuthMethod,
    AuthSession,
    AuthToken,
    PasswordCredential,
    RefreshToken,
    RevokedReason,
    TokenPurpose,
    User,
)
from app.modules.auth.schemas import DevLoginUser, MeResponse, UserOut
from app.modules.orgs import service as orgs

_log = structlog.get_logger("app.auth")
LOGIN_WINDOW_S = 900
LOGIN_MAX_PER_EMAIL = 5
LOGIN_MAX_PER_IP = 30
SIGN_UP_WINDOW_S = 3600
SIGN_UP_MAX_PER_IP = 10
SIGN_UP_NOTICE_MAX = 3
RESET_WINDOW_S = 900
RESET_MAX_PER_EMAIL = 5
RESET_MAX_PER_IP = 20
RESEND_WINDOW_S = 900
RESEND_MAX_PER_USER = 3
MAGIC_WINDOW_S = 900
MAGIC_MAX_PER_EMAIL = 5
MAGIC_MAX_PER_IP = 20
MAGIC_CONSUME_WINDOW_S = 900
MAGIC_CONSUME_MAX_PER_IP = 30
DEV_LOGIN_LIST_LIMIT = 50
RESET_TOKEN_TTL = timedelta(minutes=30)
VERIFY_TOKEN_TTL = timedelta(hours=24)
INVALID_CREDENTIALS = "Email or password is incorrect."


@dataclass(frozen=True, slots=True)
class SignUpResult:
    created: bool
    issued: IssuedSession | None


@dataclass(frozen=True, slots=True)
class AuthTokenRecord:
    id: UUID
    purpose: str
    email: str
    user_id: UUID | None
    scope: str | None
    scope_data: dict[str, Any]


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _identifier_hash(settings: Settings, value: str) -> str:
    """Pseudonymous, keyed: a dictionary of email addresses cannot reverse it."""
    key = derive_key(settings, "audit-email")
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()[:16]


async def _release_login_slots(
    rl: RateLimiter, email: str, ip_key: str, per_email: int, per_ip: int
) -> None:
    if per_email > 0:  # 0 means the limiter was unavailable and nothing was reserved
        await rl.decr("login_email", email)
    if per_ip > 0:
        await rl.decr("login_ip", ip_key)


def _user_out(user: User, has_password: bool) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        email_verified=user.email_verified_at is not None,
        has_password=has_password,
    )


# --- Users -------------------------------------------------------------------------------


async def create_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    name: str,
    password: str | None,
    verified: bool,
) -> UserOut:
    """Insert a user (and a password credential if given). Flushes; the caller commits."""
    user = User(
        email=normalize_email(email),
        name=name.strip(),
        email_verified_at=datetime.now(UTC) if verified else None,
    )
    db.add(user)
    await db.flush()
    if password is not None:
        db.add(
            PasswordCredential(
                user_id=user.id, password_hash=await hash_password(settings, password)
            )
        )
        await db.flush()
    return _user_out(user, password is not None)


async def _get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


async def find_user_by_email(db: AsyncSession, *, email: str) -> UserOut | None:
    """For system code (the local seed). Never expose its result to anonymous callers."""
    user = await _get_user_by_email(db, normalize_email(email))
    if user is None:
        return None
    return _user_out(user, await db.get(PasswordCredential, user.id) is not None)


async def _lock_user_row(db: AsyncSession, user_id: UUID) -> User | None:
    """`SELECT … FOR UPDATE` on the user, refreshing any copy already in the identity map.

    Every change to a user's sign-in methods (password reset, set/remove password, linking,
    the pre-hijack takeover) and every session created from a credential checked earlier takes
    this lock first, then re-reads what it depends on, so the two are serialized."""
    stmt = (
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _current_password_hash(db: AsyncSession, user_id: UUID) -> str | None:
    """The committed hash as of now (a column select, never the identity map's copy)."""
    stmt = select(PasswordCredential.password_hash).where(PasswordCredential.user_id == user_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_user_names(db: AsyncSession, user_ids: Collection[UUID]) -> dict[UUID, str]:
    """`users.name` (stripped, possibly empty) for each id that exists. Names only: never email
    or credential data. Called only by `orgs.service`, which decides whose names may be read."""
    ids = set(user_ids)
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.name).where(User.id.in_(ids)))
    return {row.id: (row.name or "").strip() for row in rows}


async def get_me(db: AsyncSession, *, user_id: UUID) -> MeResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise UnauthenticatedError
    has_password = await db.get(PasswordCredential, user_id) is not None
    mine = await orgs.memberships_for_user(db, user_id=user_id)
    return MeResponse(
        user=_user_out(user, has_password),
        memberships=mine.memberships,
        default_organization_id=mine.default_organization_id,
    )


# --- Sessions ----------------------------------------------------------------------------


async def create_session(
    db: AsyncSession,
    settings: Settings,
    *,
    user_id: UUID,
    method: AuthMethod,
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    """New session (refresh-token family) with its first refresh token and an access JWT."""
    now = datetime.now(UTC)
    session = AuthSession(
        user_id=user_id,
        auth_method=method.value,
        ip=ip,
        user_agent=user_agent[:300] if user_agent else None,
    )
    db.add(session)
    await db.flush()
    refresh_token, refresh_expires = await _insert_refresh_token(db, settings, session.id, now)
    access_token, access_expires = encode_access_token(settings, user_id, session.id, now)
    return IssuedSession(
        session_id=session.id,
        user_id=user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        csrf_token=new_token(),
        access_expires_at=access_expires,
        refresh_expires_at=refresh_expires,
    )


async def _insert_refresh_token(
    db: AsyncSession, settings: Settings, session_id: UUID, now: datetime
) -> tuple[str, datetime]:
    token = new_token()
    expires = now + timedelta(days=settings.refresh_token_ttl_days)
    db.add(
        RefreshToken(
            session_id=session_id, token_hash=token_hash(settings, token), expires_at=expires
        )
    )
    await db.flush()
    return token, expires


async def refresh_session(
    db: AsyncSession, settings: Settings, *, refresh_token: str, ip: str | None
) -> IssuedSession:
    """Rotate: the presented token is spent and a new one issued in the same session.

    Presenting an already-spent token means it leaked or was replayed, so the whole session
    (token family) is revoked.
    """
    digest = token_hash(settings, refresh_token)
    spent = await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.token_hash == digest,
            RefreshToken.used_at.is_(None),
            RefreshToken.expires_at > func.now(),
        )
        .values(used_at=func.now())
        .returning(RefreshToken.session_id)
    )
    session_id = spent.scalar_one_or_none()
    if session_id is None:
        row = (
            await db.execute(
                select(RefreshToken.session_id, RefreshToken.used_at).where(
                    RefreshToken.token_hash == digest
                )
            )
        ).first()
        if row is not None and row.used_at is not None:
            await _revoke_session(
                db, row.session_id, RevokedReason.REUSE_DETECTED, "auth.refresh.reuse_detected", ip
            )
            await db.commit()
        raise UnauthenticatedError

    session = (
        await db.execute(
            select(AuthSession).where(
                AuthSession.id == session_id, AuthSession.revoked_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if session is None:
        raise UnauthenticatedError
    now = datetime.now(UTC)
    new_refresh, refresh_expires = await _insert_refresh_token(db, settings, session.id, now)
    session.last_refreshed_at = now
    access_token, access_expires = encode_access_token(settings, session.user_id, session.id, now)
    await db.commit()
    return IssuedSession(
        session_id=session.id,
        user_id=session.user_id,
        access_token=access_token,
        refresh_token=new_refresh,
        csrf_token=new_token(),
        access_expires_at=access_expires,
        refresh_expires_at=refresh_expires,
    )


async def _revoke_session(
    db: AsyncSession,
    session_id: UUID,
    reason: RevokedReason,
    audit_action: str,
    ip: str | None,
) -> UUID | None:
    """Revoke one session if it is still live; audit only when something changed.

    Returns the session's user ID when a row was revoked.
    """
    result = await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=func.now(), revoked_reason=reason.value)
        .returning(AuthSession.user_id)
    )
    user_id = result.scalar_one_or_none()
    if user_id is not None:
        await audit.record(
            db,
            action=audit_action,
            actor_user_id=user_id,
            entity_type="auth_session",
            entity_id=session_id,
            ip=ip,
        )
    return user_id


async def revoke_all_sessions(
    db: AsyncSession,
    *,
    user_id: UUID,
    reason: RevokedReason,
    except_session_id: UUID | None = None,
) -> int:
    stmt = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if except_session_id is not None:
        stmt = stmt.where(AuthSession.id != except_session_id)
    result = await db.execute(
        stmt.values(revoked_at=func.now(), revoked_reason=reason.value).returning(AuthSession.id)
    )
    return len(result.all())


async def sign_out(
    db: AsyncSession,
    settings: Settings,
    *,
    refresh_token: str | None,
    access_token: str | None,
    ip: str | None,
) -> None:
    """Idempotent. Revokes the session found through either token."""
    session_ids: set[UUID] = set()
    if refresh_token:
        found = (
            await db.execute(
                select(RefreshToken.session_id).where(
                    RefreshToken.token_hash == token_hash(settings, refresh_token)
                )
            )
        ).scalar_one_or_none()
        if found is not None:
            session_ids.add(found)
    if access_token:
        with contextlib.suppress(UnauthenticatedError):
            session_ids.add(decode_access_token(settings, access_token).session_id)
    for session_id in session_ids:
        await _revoke_session(db, session_id, RevokedReason.SIGN_OUT, "auth.sign_out", ip)
    await db.commit()


async def authenticate_access_token(db: AsyncSession, settings: Settings, token: str) -> Principal:
    """Verify the JWT, then check the session row, so revocation applies immediately."""
    claims = decode_access_token(settings, token)
    row = (
        await db.execute(
            select(User.id, User.email, User.email_verified_at)
            .select_from(AuthSession)
            .join(User, User.id == AuthSession.user_id)
            .where(
                AuthSession.id == claims.session_id,
                AuthSession.user_id == claims.user_id,
                AuthSession.revoked_at.is_(None),
            )
        )
    ).first()
    if row is None:
        raise UnauthenticatedError
    return Principal(
        user_id=row.id,
        session_id=claims.session_id,
        email=row.email,
        email_verified=row.email_verified_at is not None,
    )


# --- Sign-up and sign-in -----------------------------------------------------------------


async def _enqueue_quietly(jobs: JobQueue, name: str, payload: BaseModel) -> None:
    """Sign-up responses must not depend on the queue (and must look the same either way).
    The user can use "resend" if a verification email never arrives."""
    try:
        await jobs.enqueue(name, payload)
    except Exception as exc:
        _log.error("job_enqueue_failed", job=name, error=type(exc).__name__)


async def sign_up(
    db: AsyncSession,
    rl: RateLimiter,
    jobs: JobQueue,
    settings: Settings,
    *,
    name: str,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> SignUpResult:
    from app.jobs.auth import SignUpNoticePayload, UserPayload

    if await rl.hit("signup_ip", ip or "unknown", SIGN_UP_WINDOW_S) > SIGN_UP_MAX_PER_IP:
        raise RateLimitedError(
            retry_after=await rl.ttl("signup_ip", ip or "unknown", SIGN_UP_WINDOW_S)
        )
    email = normalize_email(email)

    user_out: UserOut | None = None
    if await _get_user_by_email(db, email) is None:
        try:
            async with db.begin_nested():
                user_out = await create_user(
                    db, settings, email=email, name=name, password=password, verified=False
                )
        except IntegrityError:  # lost a race with a concurrent sign-up for the same email
            user_out = None

    if user_out is None:
        # Same work as a real sign-up (one Argon2 hash) so timing does not reveal the account.
        await hash_password(settings, password)
        # At most 3 notices per address per hour, silently: many IPs cannot mail-bomb the owner.
        if await rl.hit("signup_notice", email, SIGN_UP_WINDOW_S) <= SIGN_UP_NOTICE_MAX:
            await _enqueue_quietly(
                jobs, "auth.send_sign_up_notice", SignUpNoticePayload(email=email)
            )
        return SignUpResult(created=False, issued=None)

    issued = await create_session(
        db, settings, user_id=user_out.id, method=AuthMethod.PASSWORD, ip=ip, user_agent=user_agent
    )
    await audit.record(
        db,
        action="auth.sign_up",
        actor_user_id=user_out.id,
        entity_type="user",
        entity_id=user_out.id,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()
    # The account and session exist: a queue failure must not turn this into an error.
    await _enqueue_quietly(jobs, "auth.send_verification_email", UserPayload(user_id=user_out.id))
    return SignUpResult(created=True, issued=issued)


async def sign_in_with_password(
    db: AsyncSession,
    rl: RateLimiter,
    settings: Settings,
    *,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    email = normalize_email(email)
    ip_key = ip or "unknown"
    # Reserve a slot BEFORE the slow credential check (atomic INCR), so a burst of parallel
    # guesses cannot all pass a check-then-act race. Successful sign-ins give the slot back, so
    # only failures stay counted; a blocked attempt gives it back too.
    per_email = await rl.hit("login_email", email, LOGIN_WINDOW_S)
    per_ip = await rl.hit("login_ip", ip_key, LOGIN_WINDOW_S)
    if per_email > LOGIN_MAX_PER_EMAIL or per_ip > LOGIN_MAX_PER_IP:
        retry_after = await rl.ttl(
            "login_email" if per_email > LOGIN_MAX_PER_EMAIL else "login_ip",
            email if per_email > LOGIN_MAX_PER_EMAIL else ip_key,
            LOGIN_WINDOW_S,
        )
        await _release_login_slots(rl, email, ip_key, per_email, per_ip)
        raise RateLimitedError(retry_after=retry_after)

    user = await _get_user_by_email(db, email)
    credential = await db.get(PasswordCredential, user.id) if user else None
    reason = "ok"
    rehash: str | None = None
    if user is None:
        reason = "unknown_email"
        await dummy_verify(settings, password)
    elif credential is None:
        reason = "no_password"
        await dummy_verify(settings, password)
    elif not await verify_password(settings, credential.password_hash, password):
        reason = "wrong_password"
    else:
        # The Argon2 check ran without any lock. Before a session is created, take the user's
        # row lock and re-read the credential: a takeover of an unverified account (which
        # removes the password and revokes every session) or a password reset may have
        # committed in between, and a session created after it must not exist.
        verified_hash = credential.password_hash
        # Upgrading an outdated Argon2 hash is slow too, so it is computed here, before the
        # lock, and written only if the re-check below passes (review round 3 A2).
        if needs_rehash(settings, verified_hash):
            rehash = await hash_password(settings, password)
        current_hash = (
            await _current_password_hash(db, user.id)
            if await _lock_user_row(db, user.id) is not None
            else None
        )
        if current_hash is None or not hmac.compare_digest(current_hash, verified_hash):
            reason = "credential_changed"

    if reason != "ok":
        await audit.record(
            db,
            action="auth.sign_in.failed",
            actor_user_id=user.id if user else None,
            ip=ip,
            user_agent=user_agent,
            metadata={"reason": reason, "email_hash": _identifier_hash(settings, email)},
        )
        await db.commit()  # the audit row must outlive the 401
        raise InvalidCredentialsError(INVALID_CREDENTIALS)

    assert user is not None  # noqa: S101  (narrowing for mypy)
    assert credential is not None  # noqa: S101
    await _release_login_slots(rl, email, ip_key, per_email, per_ip)  # only failures count
    if rehash is not None:
        credential.password_hash = rehash
    issued = await create_session(
        db, settings, user_id=user.id, method=AuthMethod.PASSWORD, ip=ip, user_agent=user_agent
    )
    await audit.record(
        db,
        action="auth.sign_in.succeeded",
        actor_user_id=user.id,
        ip=ip,
        user_agent=user_agent,
        metadata={"method": AuthMethod.PASSWORD.value},
    )
    await db.commit()
    return issued


# --- Single-use emailed tokens -----------------------------------------------------------


async def issue_token(
    db: AsyncSession,
    settings: Settings,
    *,
    purpose: TokenPurpose,
    email: str,
    user_id: UUID | None,
    ttl: timedelta,
    scope: str | None = None,
    scope_data: dict[str, Any] | None = None,
    supersede: bool = False,
) -> str:
    """Create a token; only its keyed hash is stored. `supersede` voids earlier ones."""
    if supersede and user_id is not None:
        await db.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user_id,
                AuthToken.purpose == purpose.value,
                AuthToken.consumed_at.is_(None),
            )
            .values(consumed_at=func.now())
        )
    token = new_token()
    db.add(
        AuthToken(
            purpose=purpose.value,
            token_hash=token_hash(settings, token),
            user_id=user_id,
            email=normalize_email(email),
            scope=scope,
            scope_data=scope_data or {},
            expires_at=datetime.now(UTC) + ttl,
        )
    )
    await db.flush()
    return token


async def consume_token(
    db: AsyncSession,
    settings: Settings,
    *,
    token: str,
    purpose: TokenPurpose,
    scope: str | None = None,
) -> AuthTokenRecord:
    """Atomically spend a token. Failures are classified: used, expired, or invalid."""
    digest = token_hash(settings, token)
    result = await db.execute(
        update(AuthToken)
        .where(
            AuthToken.token_hash == digest,
            AuthToken.purpose == purpose.value,
            AuthToken.scope.is_not_distinct_from(scope),
            AuthToken.consumed_at.is_(None),
            AuthToken.expires_at > func.now(),
        )
        .values(consumed_at=func.now())
        .returning(AuthToken)
    )
    row = result.scalar_one_or_none()
    if row is not None:
        return AuthTokenRecord(
            id=row.id,
            purpose=row.purpose,
            email=row.email,
            user_id=row.user_id,
            scope=row.scope,
            scope_data=row.scope_data,
        )
    found = (
        await db.execute(
            select(
                AuthToken.purpose,
                AuthToken.scope,
                AuthToken.consumed_at,
                (AuthToken.expires_at <= func.now()).label("expired"),
            ).where(AuthToken.token_hash == digest)
        )
    ).first()
    if found is None or found.purpose != purpose.value or found.scope != scope:
        raise TokenInvalidError
    if found.consumed_at is not None:
        raise TokenUsedError
    raise TokenExpiredError


# --- Password reset ----------------------------------------------------------------------


async def request_password_reset(
    db: AsyncSession,
    rl: RateLimiter,
    jobs: JobQueue,
    *,
    email: str,
    ip: str | None,
) -> None:
    """Rate limit and enqueue only: the email lookup happens in the job, so the request path
    is identical whether or not the account exists."""
    from app.jobs.auth import EmailPayload

    email = normalize_email(email)
    ip_key = ip or "unknown"
    # The IP is checked first, so an IP over its limit cannot keep charging (and locking out)
    # other people's per-email quota.
    if await rl.hit("reset_ip", ip_key, RESET_WINDOW_S) > RESET_MAX_PER_IP:
        raise RateLimitedError(retry_after=await rl.ttl("reset_ip", ip_key, RESET_WINDOW_S))
    if await rl.hit("reset_email", email, RESET_WINDOW_S) > RESET_MAX_PER_EMAIL:
        raise RateLimitedError(retry_after=await rl.ttl("reset_email", email, RESET_WINDOW_S))
    await jobs.enqueue("auth.send_password_reset_email", EmailPayload(email=email))


async def _void_sign_in_links(db: AsyncSession, *, user_id: UUID) -> None:
    """Mark every outstanding sign-in link of the user as consumed, so a link harvested before
    a password reset can no longer open a session."""
    await db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user_id,
            AuthToken.purpose == TokenPurpose.SIGN_IN.value,
            AuthToken.consumed_at.is_(None),
        )
        .values(consumed_at=func.now())
    )


async def reset_password(
    db: AsyncSession,
    settings: Settings,
    *,
    token: str,
    new_password: str,
    ip: str | None,
    user_agent: str | None,
) -> None:
    record = await consume_token(db, settings, token=token, purpose=TokenPurpose.PASSWORD_RESET)
    new_hash = await hash_password(settings, new_password)  # slow: before taking the lock
    # Lock order on every path: auth_tokens rows first, the user row last. The magic-link
    # consume spends its token and then waits for the user lock, so the sign-in links are
    # voided here, before this transaction takes the user lock (no deadlock cycle). The
    # write still commits or rolls back with everything below.
    if record.user_id is not None:
        await _void_sign_in_links(db, user_id=record.user_id)
    # Under the user's row lock (see `_lock_user_row`): a password sign-in that verified the
    # old password either commits its session before this (and `revoke_all_sessions` below
    # ends it) or waits, re-reads the credential, and is refused.
    user = await _lock_user_row(db, record.user_id) if record.user_id else None
    if user is None:
        raise TokenInvalidError
    if user.email != record.email:
        raise TokenInvalidError  # a link sent to an address the account no longer uses
    credential = await db.get(PasswordCredential, user.id, populate_existing=True)
    if credential is None:
        db.add(PasswordCredential(user_id=user.id, password_hash=new_hash))
    else:
        credential.password_hash = new_hash
    if user.email_verified_at is None and user.email == record.email:
        user.email_verified_at = datetime.now(UTC)  # they proved control of the inbox
    await revoke_all_sessions(db, user_id=user.id, reason=RevokedReason.PASSWORD_RESET)
    await audit.record(
        db,
        action="auth.password_reset",
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()


# --- Email verification ------------------------------------------------------------------


async def verify_email(db: AsyncSession, settings: Settings, *, token: str) -> None:
    record = await consume_token(db, settings, token=token, purpose=TokenPurpose.EMAIL_VERIFY)
    user = await db.get(User, record.user_id) if record.user_id else None
    if user is None or user.email != record.email:
        raise TokenInvalidError  # the address changed since the link was sent
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
    await audit.record(
        db,
        action="auth.email_verified",
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    await db.commit()


async def request_verification_email(
    db: AsyncSession, rl: RateLimiter, jobs: JobQueue, principal: Principal
) -> None:
    from app.jobs.auth import UserPayload

    user = await db.get(User, principal.user_id)
    if user is None:
        raise UnauthenticatedError
    if user.email_verified_at is not None:
        return
    key = str(principal.user_id)
    if await rl.hit("verify_resend", key, RESEND_WINDOW_S) > RESEND_MAX_PER_USER:
        raise RateLimitedError(retry_after=await rl.ttl("verify_resend", key, RESEND_WINDOW_S))
    await jobs.enqueue("auth.send_verification_email", UserPayload(user_id=user.id))


# --- Magic sign-in links (S0-009) --------------------------------------------------------


def magic_link_ttl(settings: Settings) -> timedelta:
    return timedelta(minutes=settings.magic_link_ttl_minutes)


async def request_sign_in_link(
    db: AsyncSession,
    rl: RateLimiter,
    jobs: JobQueue,
    *,
    email: str,
    redirect: str | None,
    ip: str | None,
) -> None:
    """Rate limit and enqueue only. The account lookup happens in the job, so the response and
    the request path are identical whether or not the email belongs to a user. A rate-limited
    request enqueues nothing, so it sends no email."""
    from app.jobs.auth import SignInLinkPayload

    email = normalize_email(email)
    ip_key = ip or "unknown"
    # The IP is checked first, so an IP over its limit cannot keep charging (and locking out)
    # other people's per-email quota.
    if await rl.hit("magic_ip", ip_key, MAGIC_WINDOW_S) > MAGIC_MAX_PER_IP:
        raise RateLimitedError(retry_after=await rl.ttl("magic_ip", ip_key, MAGIC_WINDOW_S))
    if await rl.hit("magic_email", email, MAGIC_WINDOW_S) > MAGIC_MAX_PER_EMAIL:
        raise RateLimitedError(retry_after=await rl.ttl("magic_email", email, MAGIC_WINDOW_S))
    await jobs.enqueue(
        "auth.send_sign_in_link",
        SignInLinkPayload(email=email, redirect=safe_redirect(redirect)),
    )


async def send_sign_in_link(
    db: AsyncSession, sender: EmailSender, settings: Settings, *, email: str, redirect: str
) -> None:
    """Job handler body: issue the token here (never in the payload) and email the link. The
    redirect is stored with the token, so the link cannot be edited to point elsewhere."""
    user = await _get_user_by_email(db, normalize_email(email))
    if user is None:
        return
    ttl = magic_link_ttl(settings)
    token = await issue_token(
        db,
        settings,
        purpose=TokenPurpose.SIGN_IN,
        email=user.email,
        user_id=user.id,
        ttl=ttl,
        scope_data={"redirect": safe_redirect(redirect)},
    )
    await db.commit()
    link = f"{settings.app_base_url}/auth/magic#token={token}"
    await _send(
        sender,
        user.email,
        "sign_in_link",
        link=link,
        ttl_minutes=settings.magic_link_ttl_minutes,
    )


async def limit_sign_in_link_consume(rl: RateLimiter, *, ip: str | None) -> None:
    """Per-IP limit on spending sign-in links (load protection; the 256-bit token itself is
    not guessable). Checked before the token is touched, so a limited request spends nothing."""
    ip_key = ip or "unknown"
    if await rl.hit("magic_consume_ip", ip_key, MAGIC_CONSUME_WINDOW_S) > MAGIC_CONSUME_MAX_PER_IP:
        raise RateLimitedError(
            retry_after=await rl.ttl("magic_consume_ip", ip_key, MAGIC_CONSUME_WINDOW_S)
        )


async def sign_in_with_link(
    db: AsyncSession,
    settings: Settings,
    *,
    token: str,
    ip: str | None,
    user_agent: str | None,
) -> tuple[IssuedSession, str]:
    """Spend a sign-in link (atomic, single use) and open a session. Returns the session and
    the safe redirect stored when the link was issued."""
    record = await consume_token(db, settings, token=token, purpose=TokenPurpose.SIGN_IN)
    # Under the user's row lock (see `_lock_user_row`), like the password reset and the
    # pre-hijack takeover: the address check and the email_verified_at write below cannot
    # interleave with a concurrent change to the account's sign-in methods.
    user = await _lock_user_row(db, record.user_id) if record.user_id else None
    if user is None or user.email != record.email:
        raise TokenInvalidError  # the account is gone or the address changed since sending
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)  # they proved control of the inbox
    issued = await create_session(
        db, settings, user_id=user.id, method=AuthMethod.MAGIC_LINK, ip=ip, user_agent=user_agent
    )
    await audit.record(
        db,
        action="auth.sign_in.succeeded",
        actor_user_id=user.id,
        ip=ip,
        user_agent=user_agent,
        metadata={"method": AuthMethod.MAGIC_LINK.value},
    )
    await db.commit()
    stored = record.scope_data.get("redirect")
    return issued, safe_redirect(stored if isinstance(stored, str) else None)


# --- Local dev-login shortcut (S0-009; only mounted and enabled when APP_ENV=local) --------


def _require_dev_login(settings: Settings) -> None:
    """Defense in depth on top of the startup refusal and the local-only mount."""
    if not settings.dev_login_enabled:
        raise NotFoundError


async def list_dev_login_users(db: AsyncSession, settings: Settings) -> list[DevLoginUser]:
    _require_dev_login(settings)
    users = (
        (await db.execute(select(User).order_by(User.email).limit(DEV_LOGIN_LIST_LIMIT)))
        .scalars()
        .all()
    )
    result: list[DevLoginUser] = []
    for user in users:
        memberships = await orgs.list_memberships(db, user_id=user.id)
        result.append(
            DevLoginUser(
                user_id=user.id,
                email=user.email,
                name=user.name,
                organizations=[m.organization_name for m in memberships],
            )
        )
    return result


async def dev_login(
    db: AsyncSession,
    settings: Settings,
    *,
    user_id: UUID,
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    _require_dev_login(settings)
    user = await db.get(User, user_id)
    if user is None:
        raise NotFoundError
    issued = await create_session(
        db, settings, user_id=user.id, method=AuthMethod.DEV_LOGIN, ip=ip, user_agent=user_agent
    )
    await audit.record(
        db,
        action="auth.dev_login",
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        ip=ip,
        user_agent=user_agent,
        metadata={"dev_login": True, "method": AuthMethod.DEV_LOGIN.value},
    )
    await db.commit()
    return issued


# --- Job handlers' service functions -----------------------------------------------------


async def _send(sender: EmailSender, to: str, template: str, **context: Any) -> None:
    subject, text, html = render_email(template, **context)
    await sender.send(EmailMessage(to=to, subject=subject, text=text, html=html))


async def send_verification_email(
    db: AsyncSession, sender: EmailSender, settings: Settings, *, user_id: UUID
) -> None:
    user = await db.get(User, user_id)
    if user is None or user.email_verified_at is not None:
        return
    token = await issue_token(
        db,
        settings,
        purpose=TokenPurpose.EMAIL_VERIFY,
        email=user.email,
        user_id=user.id,
        ttl=VERIFY_TOKEN_TTL,
        supersede=True,
    )
    await db.commit()
    link = f"{settings.app_base_url}/verify-email#token={token}"
    await _send(sender, user.email, "verify_email", link=link)


async def send_password_reset_email(
    db: AsyncSession, sender: EmailSender, settings: Settings, *, email: str
) -> None:
    user = await _get_user_by_email(db, normalize_email(email))
    if user is None:
        return
    token = await issue_token(
        db,
        settings,
        purpose=TokenPurpose.PASSWORD_RESET,
        email=user.email,
        user_id=user.id,
        ttl=RESET_TOKEN_TTL,
        supersede=True,
    )
    await db.commit()
    link = f"{settings.app_base_url}/reset-password#token={token}"
    await _send(sender, user.email, "password_reset", link=link)


async def send_sign_up_notice(
    db: AsyncSession,
    sender: EmailSender,
    settings: Settings,
    *,
    email: str,
) -> None:
    base = settings.app_base_url
    await _send(
        sender,
        normalize_email(email),
        "sign_up_notice",
        sign_in_url=f"{base}/sign-in",
        reset_url=f"{base}/forgot-password",
    )
