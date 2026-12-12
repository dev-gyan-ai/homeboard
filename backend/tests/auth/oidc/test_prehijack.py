# ruff: noqa: S106
"""S0-008 AC4, review round 1 B1: the pre-hijack defense.

Someone who registers the real owner's address without proving it (password sign-up, or a
social sign-up whose provider didn't verify the email) must lose everything they set up the
moment the real owner signs in with a provider-verified email: every identity they linked, the
password, and every session.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import InvalidCredentialsError, TokenInvalidError, UnauthenticatedError
from app.core.ratelimit import RateLimiter
from app.modules.audit.models import AuditLog
from app.modules.auth import identity_service
from app.modules.auth import service as auth_service
from app.modules.auth.cookies import IssuedSession
from app.modules.auth.identity_service import OIDC_FAILED, OidcOutcome
from app.modules.auth.models import (
    AuthIdentity,
    AuthMethod,
    AuthSession,
    PasswordCredential,
    RevokedReason,
    TokenPurpose,
    User,
)
from app.modules.auth.oidc import IdTokenClaims
from tests.auth.oidc.fake_provider import FakeProvider, location_of, sign_in_flow, start
from tests.factories import DEFAULT_PASSWORD, make_user, principal_of
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

VICTIM = "victim@example.com"


async def _subjects(db: AsyncSession, user_id: UUID) -> set[str]:
    stmt = select(AuthIdentity.subject).where(AuthIdentity.user_id == user_id)
    return set((await db.execute(stmt)).scalars())


async def _live_methods(db: AsyncSession, user_id: UUID) -> list[str]:
    stmt = select(AuthSession.auth_method).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    return list((await db.execute(stmt)).scalars())


async def _audit(db: AsyncSession, user_id: UUID, action: str) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.actor_user_id == user_id, AuditLog.action == action)
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list((await db.execute(stmt)).scalars())


async def _owner_signs_in(app: FastAPI, provider: FakeProvider) -> str:
    """The real owner: "Continue with Google" with the provider-verified address."""
    async with ApiClient(app) as owner:
        await owner.get("/api/v1/auth/csrf")
        response = await sign_in_flow(
            owner, provider, sub="victim-sub", email=VICTIM, email_verified=True
        )
        assert location_of(response) == ("/dashboard", {})
        me = (await owner.get("/api/v1/auth/me")).json()
        return str(me["user"]["id"])


# --- Route (a): password sign-up, then the squatter links their own Google account ----------


async def test_squatter_linked_identity_and_session_do_not_survive_the_owner(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    squatter = await make_user(db_session, settings, email=VICTIM, verified=False)
    attacker = await signed_in_client(app, db_session, squatter.id)
    async with attacker:
        started = await start(attacker, intent="link", redirect="/settings/account")
        params = provider.authorize(
            started.headers["location"], sub="attacker-sub", email="attacker@example.com"
        )
        linked = await attacker.get("/api/v1/auth/oidc/google/callback", params=params)
        assert location_of(linked) == ("/settings/account", {"linked": "google"})
        assert (await attacker.delete("/api/v1/auth/password")).status_code == 204
        assert (await attacker.get("/api/v1/auth/me")).status_code == 200

        assert await _owner_signs_in(app, provider) == str(squatter.id)

        # the squatter's identity is gone, only the owner's is linked; no password
        assert await _subjects(db_session, squatter.id) == {"victim-sub"}
        assert await db_session.get(PasswordCredential, squatter.id) is None
        user = await db_session.get(User, squatter.id)
        assert user is not None
        await db_session.refresh(user)
        assert user.email_verified_at is not None
        # every earlier session is revoked; only the owner's new one is live
        assert await _live_methods(db_session, squatter.id) == ["google"]
        reasons = (
            await db_session.execute(
                select(AuthSession.revoked_reason).where(
                    AuthSession.user_id == squatter.id, AuthSession.revoked_at.is_not(None)
                )
            )
        ).scalars()
        assert set(reasons) == {"account_reclaimed"}
        # the squatter's browser is signed out, and its refresh token is dead
        assert (await attacker.get("/api/v1/auth/me")).status_code == 401
        assert (await attacker.post("/api/v1/auth/refresh")).status_code == 401

    # "Continue with Google" as the squatter's own account no longer reaches the victim's
    async with ApiClient(app) as again:
        await again.get("/api/v1/auth/csrf")
        await sign_in_flow(again, provider, sub="attacker-sub", email="attacker@example.com")
        me = (await again.get("/api/v1/auth/me")).json()
        assert me["user"]["id"] != str(squatter.id)
        assert me["user"]["email"] == "attacker@example.com"  # a separate, new account

    [removed] = await _audit(db_session, squatter.id, "auth.identity_removed_on_link")
    assert removed.entity_type == "auth_identity"
    assert removed.metadata_ == {"provider": "google", "via": "google"}
    [reclaimed] = await _audit(db_session, squatter.id, "auth.account_reclaimed")
    assert reclaimed.metadata_ == {
        "provider": "google",
        "identities_removed": 1,
        "password_removed": False,  # the squatter had already removed it
        "sessions_revoked": 1,
    }
    for row in (removed, reclaimed):
        assert "attacker" not in repr(row.metadata_)  # no PII in audit metadata


# --- Route (b): social sign-up with an email the provider didn't verify ------------------------


async def test_squatter_social_sign_up_with_unverified_email_is_evicted(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    async with ApiClient(app) as attacker:
        await attacker.get("/api/v1/auth/csrf")
        response = await sign_in_flow(
            attacker, provider, sub="squatter-sub", email=VICTIM, email_verified=False
        )
        assert location_of(response) == ("/dashboard", {})
        me = (await attacker.get("/api/v1/auth/me")).json()
        squatter_id = UUID(me["user"]["id"])
        assert me["user"]["email_verified"] is False
        assert await db_session.get(PasswordCredential, squatter_id) is None  # no password

        assert await _owner_signs_in(app, provider) == str(squatter_id)

        assert await _subjects(db_session, squatter_id) == {"victim-sub"}
        assert await _live_methods(db_session, squatter_id) == ["google"]
        # revoked even though there was no password to remove
        assert (await attacker.get("/api/v1/auth/me")).status_code == 401
        assert (await attacker.post("/api/v1/auth/refresh")).status_code == 401

    # the squatter's provider account can't get back in (its email is still unverified)
    async with ApiClient(app) as again:
        await again.get("/api/v1/auth/csrf")
        retry = await sign_in_flow(
            again, provider, sub="squatter-sub", email=VICTIM, email_verified=False
        )
        assert location_of(retry) == (
            "/sign-in",
            {"error": "oidc_account_exists", "provider": "google"},
        )
        assert again.cookie("access_token") is None
    assert await _live_methods(db_session, squatter_id) == ["google"]
    [reclaimed] = await _audit(db_session, squatter_id, "auth.account_reclaimed")
    assert reclaimed.metadata_ is not None
    assert reclaimed.metadata_["identities_removed"] == 1
    assert reclaimed.metadata_["password_removed"] is False


async def test_verified_account_is_not_reclaimed(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    """Control: an owner who proved the address keeps their identities, password and sessions."""
    owner = await make_user(db_session, settings, email=VICTIM, verified=True)
    async with await signed_in_client(app, db_session, owner.id) as browser:
        started = await start(browser, intent="link", redirect="/settings/account")
        params = provider.authorize(started.headers["location"], sub="work-sub")
        await browser.get("/api/v1/auth/oidc/google/callback", params=params)
        assert await _owner_signs_in(app, provider) == str(owner.id)
        assert (await browser.get("/api/v1/auth/me")).status_code == 200
    assert await _subjects(db_session, owner.id) == {"work-sub", "victim-sub"}
    assert await db_session.get(PasswordCredential, owner.id) is not None
    assert await _audit(db_session, owner.id, "auth.account_reclaimed") == []


# --- Concurrency: requests already in flight when the owner takes over ------------------------
#
# Each test commits real rows, holds the user's row lock in one connection (where the takeover
# runs), starts the squatter's request in another, waits until Postgres shows it blocked on a
# lock, then commits the takeover. The squatter's request must fail once it gets the lock.


async def _wait_until_blocked(
    engine: AsyncEngine, task: "asyncio.Future[Any]", blocker_pid: int, timeout_s: float = 10.0
) -> None:
    """Wait until some backend is blocked by `blocker_pid` (the takeover's connection), and
    only by it: a stray lock waiter elsewhere in the database can't satisfy this.

    Postgres snapshots `pg_stat_activity` once per transaction, so each poll ends its own
    transaction; otherwise a request that reaches the lock late (a password sign-in runs
    Argon2 first) is never seen."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND CAST(:pid AS integer) = ANY(pg_blocking_pids(pid))"
    )
    async with engine.connect() as conn:
        for _ in range(int(timeout_s / 0.02)):
            if task.done():  # finished without waiting: surface its result or exception
                task.result()
                break
            blocked = (await conn.execute(query, {"pid": blocker_pid})).scalar_one()
            await conn.rollback()  # fresh activity snapshot next time
            if blocked:
                return
            await asyncio.sleep(0.02)
        activity = (
            await conn.execute(
                text(
                    "SELECT pid, state, wait_event_type, wait_event, pg_blocking_pids(pid), "
                    "left(query, 120) FROM pg_stat_activity WHERE datname = current_database()"
                )
            )
        ).all()
    raise AssertionError(
        f"the squatter's request never waited for the user's row lock (blocker {blocker_pid}, "
        f"done={task.done()}): {activity}"
    )


async def _race_with_lock_holder[T](
    engine: AsyncEngine,
    user_id: UUID,
    squatter_request: Awaitable[T],
    holder_action: Callable[[AsyncSession], Awaitable[None]],
) -> T:
    """Hold the user's row lock, start the squatter's request, wait until it is blocked by this
    connection, then run `holder_action` (which commits) in the lock-holding transaction."""
    async with AsyncSession(engine, expire_on_commit=False) as holder:
        await holder.execute(select(User).where(User.id == user_id).with_for_update())
        pid = int((await holder.execute(text("SELECT pg_backend_pid()"))).scalar_one())
        task: asyncio.Task[T] = asyncio.ensure_future(squatter_request)
        try:
            await _wait_until_blocked(engine, task, pid)
            await holder_action(holder)
        except BaseException:
            task.cancel()
            raise
        finally:
            await holder.rollback()  # no-op after a commit; releases the lock on failure
    return await asyncio.wait_for(task, timeout=10)


async def _race_with_takeover[T](
    engine: AsyncEngine, user_id: UUID, squatter_request: Awaitable[T]
) -> T:
    async def takeover(db: AsyncSession) -> None:
        await identity_service.reclaim_unverified_account(
            db, user_id=user_id, provider="google", ip=None, user_agent=None
        )
        await db.commit()

    return await _race_with_lock_holder(engine, user_id, squatter_request, takeover)


@pytest.fixture
async def committed_squatter(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[dict[str, Any]]:
    """An unverified account with a password, a linked identity and a live session (committed)."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        user = await make_user(
            db, test_settings, email=f"sq-{uuid.uuid4().hex[:10]}@example.com", verified=False
        )
        subject = f"sq-{uuid.uuid4().hex}"
        db.add(AuthIdentity(user_id=user.id, provider="google", subject=subject, email=user.email))
        issued = await auth_service.create_session(
            db, test_settings, user_id=user.id, method=AuthMethod.PASSWORD, ip=None, user_agent=None
        )
        await db.commit()
    try:
        yield {"user": user, "subject": subject, "session_id": issued.session_id}
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.actor_user_id == user.id))
            await db.execute(delete(User).where(User.id == user.id))
            await db.commit()


async def _committed_live_methods(engine: AsyncEngine, user_id: UUID) -> list[str]:
    async with AsyncSession(engine) as db:
        return await _live_methods(db, user_id)


async def test_sign_in_waiting_on_the_takeover_gets_no_session(
    test_engine: AsyncEngine, test_settings: Settings, committed_squatter: dict[str, Any]
) -> None:
    user = committed_squatter["user"]

    async def squatter_signs_in() -> OidcOutcome:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            return await identity_service.complete_oidc_sign_in(
                db,
                test_settings,
                provider="google",
                claims=IdTokenClaims(
                    subject=committed_squatter["subject"],
                    email=user.email,
                    email_verified=False,
                    name="",
                ),
                intent="sign_in",
                link_user_id=None,
                link_session_id=None,
                ip=None,
                user_agent=None,
            )

    outcome = await _race_with_takeover(test_engine, user.id, squatter_signs_in())
    assert outcome.error == OIDC_FAILED
    assert outcome.reason == "identity_removed"
    assert outcome.issued is None
    assert await _committed_live_methods(test_engine, user.id) == []


async def test_link_waiting_on_the_takeover_is_refused(
    test_engine: AsyncEngine, test_settings: Settings, committed_squatter: dict[str, Any]
) -> None:
    user = committed_squatter["user"]
    subject = f"late-{uuid.uuid4().hex}"

    async def squatter_links() -> OidcOutcome:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            return await identity_service.complete_oidc_sign_in(
                db,
                test_settings,
                provider="google",
                claims=IdTokenClaims(
                    subject=subject, email="attacker@example.com", email_verified=True, name=""
                ),
                intent="link",
                link_user_id=user.id,
                link_session_id=committed_squatter["session_id"],
                ip=None,
                user_agent=None,
            )

    outcome = await _race_with_takeover(test_engine, user.id, squatter_links())
    assert outcome.error == OIDC_FAILED
    assert outcome.reason == "link_session_ended"
    async with AsyncSession(test_engine) as db:
        assert await _subjects(db, user.id) == set()


async def test_password_change_waiting_on_the_takeover_is_refused(
    test_engine: AsyncEngine,
    test_settings: Settings,
    settings: Settings,
    committed_squatter: dict[str, Any],
) -> None:
    """A request authenticated just before the takeover must not add a password after it."""
    user = committed_squatter["user"]
    principal = principal_of(user, committed_squatter["session_id"])
    limiter = RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )
    async with AsyncSession(test_engine) as db:  # social-only squatter: no password yet
        await db.execute(delete(PasswordCredential).where(PasswordCredential.user_id == user.id))
        await db.commit()

    async def squatter_sets_password() -> str:
        async with AsyncSession(test_engine) as db:
            try:
                await identity_service.set_password(
                    db,
                    limiter,
                    test_settings,
                    principal,
                    current_password=None,
                    new_password="squatter-password-1",
                    ip=None,
                    user_agent=None,
                )
            except UnauthenticatedError:
                return "refused"
            return "password set"

    assert await _race_with_takeover(test_engine, user.id, squatter_sets_password()) == "refused"
    async with AsyncSession(test_engine) as db:
        assert await db.get(PasswordCredential, user.id) is None


# --- Password sign-in in flight (review round 2 B1) ------------------------------------------


def _limiter(settings: Settings) -> RateLimiter:
    return RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )


def _password_sign_in(
    engine: AsyncEngine, settings: Settings, limiter: RateLimiter, email: str, ip: str
) -> Awaitable[str]:
    async def attempt() -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await auth_service.sign_in_with_password(
                    db,
                    limiter,
                    settings,
                    email=email,
                    password=DEFAULT_PASSWORD,
                    ip=ip,
                    user_agent=None,
                )
            except InvalidCredentialsError:
                return "refused"
            return "signed in"

    return attempt()


async def _failed_reasons(engine: AsyncEngine, user_id: UUID) -> list[str]:
    async with AsyncSession(engine) as db:
        rows = await _audit(db, user_id, "auth.sign_in.failed")
        return [str((row.metadata_ or {}).get("reason")) for row in rows]


async def test_password_sign_in_waiting_on_the_takeover_gets_no_session(
    test_engine: AsyncEngine,
    test_settings: Settings,
    settings: Settings,
    committed_squatter: dict[str, Any],
) -> None:
    """The squatter's correct password was verified before the takeover committed; the session
    must still not be created after it (the takeover removed that password)."""
    user = committed_squatter["user"]
    attempt = _password_sign_in(
        test_engine, test_settings, _limiter(settings), user.email, "10.9.9.1"
    )

    assert await _race_with_takeover(test_engine, user.id, attempt) == "refused"
    assert await _committed_live_methods(test_engine, user.id) == []
    assert await _failed_reasons(test_engine, user.id) == ["credential_changed"]
    async with AsyncSession(test_engine) as db:
        assert await db.get(PasswordCredential, user.id) is None


async def test_old_password_sign_in_waiting_on_a_reset_gets_no_session(
    test_engine: AsyncEngine,
    test_settings: Settings,
    settings: Settings,
    committed_squatter: dict[str, Any],
) -> None:
    """The same gap in `reset_password`: a sign-in with the old password, verified before the
    reset committed, must not outlive the reset's `revoke_all_sessions`."""
    user = committed_squatter["user"]
    async with AsyncSession(test_engine) as db:
        reset_token = await auth_service.issue_token(
            db,
            test_settings,
            purpose=TokenPurpose.PASSWORD_RESET,
            email=user.email,
            user_id=user.id,
            ttl=timedelta(minutes=30),
        )
        await db.commit()

    async def reset(db: AsyncSession) -> None:  # commits
        await auth_service.reset_password(
            db,
            test_settings,
            token=reset_token,
            new_password="owner-new-password-1",
            ip=None,
            user_agent=None,
        )

    attempt = _password_sign_in(
        test_engine, test_settings, _limiter(settings), user.email, "10.9.9.2"
    )
    assert await _race_with_lock_holder(test_engine, user.id, attempt, reset) == "refused"
    assert await _committed_live_methods(test_engine, user.id) == []
    assert await _failed_reasons(test_engine, user.id) == ["credential_changed"]
    async with AsyncSession(test_engine) as db:
        reasons = (
            await db.execute(
                select(AuthSession.revoked_reason).where(AuthSession.user_id == user.id)
            )
        ).scalars()
        assert set(reasons) == {RevokedReason.PASSWORD_RESET.value}


async def test_password_sign_in_that_wins_the_lock_is_revoked_by_the_takeover(
    test_engine: AsyncEngine,
    test_settings: Settings,
    settings: Settings,
    committed_squatter: dict[str, Any],
) -> None:
    """The other order: the sign-in commits first, then the takeover revokes its session."""
    user = committed_squatter["user"]
    attempt = _password_sign_in(
        test_engine, test_settings, _limiter(settings), user.email, "10.9.9.3"
    )
    assert await attempt == "signed in"
    async with AsyncSession(test_engine) as db:
        await db.execute(select(User).where(User.id == user.id).with_for_update())
        await identity_service.reclaim_unverified_account(
            db, user_id=user.id, provider="google", ip=None, user_agent=None
        )
        await db.commit()
    assert await _committed_live_methods(test_engine, user.id) == []


async def _issue_token(
    engine: AsyncEngine, settings: Settings, user: User, purpose: TokenPurpose
) -> str:
    async with AsyncSession(engine) as db:
        token = await auth_service.issue_token(
            db,
            settings,
            purpose=purpose,
            email=user.email,
            user_id=user.id,
            ttl=timedelta(minutes=30),
        )
        await db.commit()
    return token


async def test_reset_waits_for_a_password_sign_in_holding_the_user_lock(
    test_engine: AsyncEngine,
    test_settings: Settings,
    settings: Settings,
    committed_squatter: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review round 3 A1: the opposite order, guarding `reset_password`'s own user lock. The
    sign-in has passed its re-check and holds the lock (paused just before creating its
    session); the reset, in its own task, must wait for it, so the session the sign-in then
    commits is revoked by the reset. Replacing the reset's `_lock_user_row` with `db.get` lets
    the reset finish without waiting, and this test fails."""
    user = committed_squatter["user"]
    # Verified, so the reset never writes the users row itself (an unverified user's
    # `email_verified_at` write would block on the sign-in's lock even without the reset's
    # own `_lock_user_row`, hiding its removal).
    async with AsyncSession(test_engine) as db:
        await db.execute(
            update(User).where(User.id == user.id).values(email_verified_at=func.now())
        )
        await db.commit()
    reset_token = await _issue_token(test_engine, test_settings, user, TokenPurpose.PASSWORD_RESET)

    holding, release = asyncio.Event(), asyncio.Event()
    sign_in_pid: list[int] = []
    real_create_session = auth_service.create_session

    async def paused_create_session(
        db: AsyncSession, settings_: Settings, **kwargs: Any
    ) -> IssuedSession:
        sign_in_pid.append(int((await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()))
        holding.set()
        await release.wait()
        return await real_create_session(db, settings_, **kwargs)

    monkeypatch.setattr(auth_service, "create_session", paused_create_session)

    async def reset() -> None:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            await auth_service.reset_password(
                db,
                test_settings,
                token=reset_token,
                new_password="owner-new-password-1",
                ip=None,
                user_agent=None,
            )

    sign_in = asyncio.ensure_future(
        _password_sign_in(test_engine, test_settings, _limiter(settings), user.email, "10.9.9.4")
    )
    reset_task: asyncio.Task[None] | None = None
    try:
        await asyncio.wait_for(holding.wait(), timeout=10)
        reset_task = asyncio.ensure_future(reset())
        await _wait_until_blocked(test_engine, reset_task, sign_in_pid[0])
    finally:
        release.set()
        signed_in = await asyncio.wait_for(sign_in, timeout=10)
        if reset_task is not None:
            await asyncio.wait_for(reset_task, timeout=10)

    assert signed_in == "signed in"
    assert await _committed_live_methods(test_engine, user.id) == []
    async with AsyncSession(test_engine) as db:
        reasons = (
            await db.execute(
                select(AuthSession.revoked_reason).where(
                    AuthSession.user_id == user.id, AuthSession.auth_method == "password"
                )
            )
        ).scalars()
        assert set(reasons) == {RevokedReason.PASSWORD_RESET.value}


# --- Magic-link consume under the user lock (S0-009 rebase note) -----------------------------


async def test_magic_link_consume_waits_for_the_user_lock(
    test_engine: AsyncEngine, test_settings: Settings, committed_squatter: dict[str, Any]
) -> None:
    """`sign_in_with_link` re-reads the user under its row lock: an address change committed
    while the consume waited makes the link invalid (it was sent to the old address). With a
    plain `db.get` the consume doesn't wait, and this test fails."""
    user = committed_squatter["user"]
    link_token = await _issue_token(test_engine, test_settings, user, TokenPurpose.SIGN_IN)

    async def consume() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await auth_service.sign_in_with_link(
                    db, test_settings, token=link_token, ip=None, user_agent=None
                )
            except TokenInvalidError:
                return "refused"
            return "signed in"

    async def change_address(db: AsyncSession) -> None:
        await db.execute(
            update(User)
            .where(User.id == user.id)
            .values(email=f"moved-{uuid.uuid4().hex[:10]}@example.com")
        )
        await db.commit()

    assert await _race_with_lock_holder(test_engine, user.id, consume(), change_address) == (
        "refused"
    )
    assert AuthMethod.MAGIC_LINK.value not in await _committed_live_methods(test_engine, user.id)
    async with AsyncSession(test_engine) as db:
        verified = (
            await db.execute(select(User.email_verified_at).where(User.id == user.id))
        ).scalar_one()
        assert verified is None
