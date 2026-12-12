"""S0-008 AC7 and AC10: linking, sign-in methods, the last-method rule, user scoping, audit."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError, UnauthenticatedError
from app.core.tenancy import Principal
from app.modules.audit.models import AuditLog
from app.modules.auth import identity_service
from app.modules.auth import service as auth_service
from app.modules.auth.identity_service import LastSignInMethodError, OidcOutcome
from app.modules.auth.models import AuthIdentity, AuthMethod, AuthSession, PasswordCredential, User
from app.modules.auth.oidc import IdTokenClaims
from tests.auth.helpers import cookies_of
from tests.auth.oidc.fake_provider import FakeProvider, location_of, sign_in_flow, start
from tests.factories import DEFAULT_PASSWORD, make_user, principal_of
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def _actions(db: AsyncSession, user_id: UUID) -> list[str]:
    stmt = (
        select(AuditLog.action)
        .where(AuditLog.actor_user_id == user_id)
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list((await db.execute(stmt)).scalars())


async def _live_session(db: AsyncSession, settings: Settings, user_id: UUID) -> UUID:
    issued = await auth_service.create_session(
        db, settings, user_id=user_id, method=AuthMethod.PASSWORD, ip=None, user_agent=None
    )
    await db.commit()
    return issued.session_id


async def _add_identity(db: AsyncSession, user_id: UUID, subject: str | None = None) -> UUID:
    identity = AuthIdentity(
        user_id=user_id,
        provider="google",
        subject=subject or f"sub-{uuid.uuid4().hex}",
        email="someone@example.com",
        email_verified=True,
    )
    db.add(identity)
    await db.commit()
    return identity.id


# --- Linking through the flow --------------------------------------------------------------


async def test_link_intent_adds_identity_to_the_signed_in_user(
    app: FastAPI,
    provider: FakeProvider,
    db_session: AsyncSession,
    settings: Settings,
) -> None:
    user = await make_user(db_session, settings, email="linker@example.com")
    async with await signed_in_client(app, db_session, user.id) as browser:
        started = await start(browser, intent="link", redirect="/settings/account")
        assert started.status_code == 302
        sessions_before = (
            await db_session.execute(select(AuthSession.id).where(AuthSession.user_id == user.id))
        ).all()
        params = provider.authorize(
            started.headers["location"], sub="link-sub", email="different@gmail.example.com"
        )
        response = await browser.get("/api/v1/auth/oidc/google/callback", params=params)
        assert response.status_code == 303
        assert location_of(response) == ("/settings/account", {"linked": "google"})
        assert "access_token" not in cookies_of(response)  # the current session stays
        sessions_after = (
            await db_session.execute(select(AuthSession.id).where(AuthSession.user_id == user.id))
        ).all()
        assert len(sessions_after) == len(sessions_before)

        methods = (await browser.get("/api/v1/auth/sign-in-methods")).json()
        assert methods["has_password"] is True
        [identity] = methods["identities"]
        assert identity["provider"] == "google"
        assert identity["email"] == "different@gmail.example.com"
        assert set(identity) == {"id", "provider", "email", "created_at"}

    assert "auth.identity_linked" in await _actions(db_session, user.id)

    # The linked identity now signs this user in.
    async with ApiClient(app) as fresh:
        await fresh.get("/api/v1/auth/csrf")
        signed_in = await sign_in_flow(fresh, provider, sub="link-sub", email="x@example.com")
        assert location_of(signed_in) == ("/dashboard", {})
        me = (await fresh.get("/api/v1/auth/me")).json()
        assert me["user"]["id"] == str(user.id)


async def test_link_refused_when_identity_belongs_to_another_user(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    await _add_identity(db_session, owner.id, subject="taken-sub")
    other = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, other.id) as browser:
        started = await start(browser, intent="link", redirect="/settings/account")
        params = provider.authorize(started.headers["location"], sub="taken-sub")
        response = await browser.get("/api/v1/auth/oidc/google/callback", params=params)
    assert location_of(response) == (
        "/settings/account",
        {"error": "identity_in_use", "provider": "google"},
    )
    owners = (
        (
            await db_session.execute(
                select(AuthIdentity.user_id).where(AuthIdentity.subject == "taken-sub")
            )
        )
        .scalars()
        .all()
    )
    assert owners == [owner.id]


async def test_link_refused_after_sign_out(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    """A link flow started before signing out must not attach the next person's account."""
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as browser:
        started = await start(browser, intent="link", redirect="/settings/account")
        assert (await browser.post("/api/v1/auth/sign-out")).status_code == 204
        params = provider.authorize(started.headers["location"], sub="stranger")
        response = await browser.get("/api/v1/auth/oidc/google/callback", params=params)
    assert location_of(response)[1]["error"] == "oidc_failed"
    count = (
        await db_session.execute(select(AuthIdentity).where(AuthIdentity.subject == "stranger"))
    ).all()
    assert count == []


# --- Password for a social-only user, and the last-method rule -----------------------------------


async def test_social_user_sets_then_removes_a_password(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, password=None)
    identity_id = await _add_identity(db_session, user.id)
    async with await signed_in_client(app, db_session, user.id) as browser:
        assert (await browser.get("/api/v1/auth/sign-in-methods")).json()["has_password"] is False
        response = await browser.put(
            "/api/v1/auth/password", json={"new_password": "brand-new-password-1"}
        )
        assert response.status_code == 204
        assert (await browser.get("/api/v1/auth/sign-in-methods")).json()["has_password"] is True

        # now the identity can go (the password remains) ...
        unlink = await browser.delete(f"/api/v1/auth/identities/{identity_id}")
        assert unlink.status_code == 204
        # ... but the password is now the last method
        last = await browser.delete("/api/v1/auth/password")
        assert last.status_code == 422
        assert last.json()["error"]["code"] == "last_sign_in_method"

    async with ApiClient(app) as fresh:
        await fresh.get("/api/v1/auth/csrf")
        ok = await fresh.post(
            "/api/v1/auth/sign-in",
            json={"email": user.email, "password": "brand-new-password-1"},
        )
        assert ok.status_code == 200
    actions = await _actions(db_session, user.id)
    assert "auth.password_set" in actions
    assert "auth.identity_unlinked" in actions


async def test_unlinking_the_last_method_is_refused(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, password=None)
    identity_id = await _add_identity(db_session, user.id)
    async with await signed_in_client(app, db_session, user.id) as browser:
        response = await browser.delete(f"/api/v1/auth/identities/{identity_id}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "last_sign_in_method"
    assert await db_session.get(AuthIdentity, identity_id) is not None


async def test_removing_the_password_without_identity_is_refused(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as browser:
        response = await browser.delete("/api/v1/auth/password")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "last_sign_in_method"
    assert await db_session.get(PasswordCredential, user.id) is not None


async def test_removing_the_password_with_an_identity_signs_out_other_sessions(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    await _add_identity(db_session, user.id)
    other = await auth_service.create_session(
        db_session, settings, user_id=user.id, method=AuthMethod.PASSWORD, ip=None, user_agent=None
    )
    await db_session.commit()
    async with await signed_in_client(app, db_session, user.id) as browser:
        assert (await browser.delete("/api/v1/auth/password")).status_code == 204
        assert (await browser.get("/api/v1/auth/me")).status_code == 200  # this one stays
        assert (await browser.delete("/api/v1/auth/password")).status_code == 404
    revoked = await db_session.get(AuthSession, other.session_id)
    assert revoked is not None
    await db_session.refresh(revoked)
    assert revoked.revoked_reason == "password_removed"
    assert "auth.password_removed" in await _actions(db_session, user.id)


async def test_changing_the_password_revokes_other_sessions(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    other = await auth_service.create_session(
        db_session, settings, user_id=user.id, method=AuthMethod.PASSWORD, ip=None, user_agent=None
    )
    await db_session.commit()
    async with await signed_in_client(app, db_session, user.id) as browser:
        response = await browser.put(
            "/api/v1/auth/password",
            json={"current_password": DEFAULT_PASSWORD, "new_password": "changed-password-1"},
        )
        assert response.status_code == 204
        assert (await browser.get("/api/v1/auth/me")).status_code == 200
    revoked = await db_session.get(AuthSession, other.session_id)
    assert revoked is not None
    await db_session.refresh(revoked)
    assert revoked.revoked_reason == "password_changed"
    assert "auth.password_changed" in await _actions(db_session, user.id)


@pytest.mark.parametrize("current", [None, "wrong-password-1"])
async def test_change_needs_the_current_password(
    app: FastAPI, db_session: AsyncSession, settings: Settings, current: str | None
) -> None:
    user = await make_user(db_session, settings)
    body: dict[str, object] = {"new_password": "changed-password-1"}
    if current is not None:
        body["current_password"] = current
    async with await signed_in_client(app, db_session, user.id) as browser:
        response = await browser.put("/api/v1/auth/password", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "current_password_incorrect"
    assert current is None or current not in response.text


async def test_wrong_current_password_is_rate_limited(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    body = {"current_password": "wrong-password-1", "new_password": "changed-password-1"}
    async with await signed_in_client(app, db_session, user.id) as browser:
        codes = [
            (await browser.put("/api/v1/auth/password", json=body)).status_code for _ in range(6)
        ]
    assert codes == [422] * 5 + [429]


@pytest.mark.parametrize(
    "body",
    [
        {"new_password": "short"},
        {"new_password": "x" * 129},
        {"new_password": 12345678901},
        {"new_password": "valid-password-1", "current_password": ""},
        {"new_password": "valid-password-1", "current_password": "x" * 1025},
        {},
    ],
)
async def test_bad_password_bodies_are_422(
    app: FastAPI, db_session: AsyncSession, settings: Settings, body: dict[str, object]
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as browser:
        response = await browser.put("/api/v1/auth/password", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# --- AuthN, CSRF and user scoping (AC10) ----------------------------------------------------


async def test_cannot_see_or_unlink_other_users_identity(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    victim = await make_user(db_session, settings)
    victim_identity = await _add_identity(db_session, victim.id)
    await _add_identity(db_session, victim.id)
    attacker = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, attacker.id) as browser:
        listing = (await browser.get("/api/v1/auth/sign-in-methods")).json()
        assert listing["identities"] == []
        response = await browser.delete(f"/api/v1/auth/identities/{victim_identity}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        missing = await browser.delete(f"/api/v1/auth/identities/{uuid.uuid4()}")
        assert missing.status_code == 404
        malformed = await browser.delete("/api/v1/auth/identities/not-a-uuid")
        assert malformed.status_code == 422
    assert await db_session.get(AuthIdentity, victim_identity) is not None


async def test_service_also_scopes_to_the_caller(
    db_session: AsyncSession, settings: Settings
) -> None:
    victim = await make_user(db_session, settings)
    identity = await _add_identity(db_session, victim.id)
    await _add_identity(db_session, victim.id)
    attacker = await make_user(db_session, settings)
    session = await _live_session(db_session, settings, attacker.id)
    with pytest.raises(NotFoundError):
        await identity_service.unlink_identity(
            db_session,
            principal_of(attacker, session),
            identity_id=identity,
            ip=None,
            user_agent=None,
        )


async def test_service_refuses_a_revoked_session(
    db_session: AsyncSession, settings: Settings
) -> None:
    """Sign-in-method changes re-check the caller's session under the user's row lock."""
    user = await make_user(db_session, settings)
    await _add_identity(db_session, user.id)
    with pytest.raises(UnauthenticatedError):
        await identity_service.remove_password(
            db_session, principal_of(user, uuid.uuid4()), ip=None, user_agent=None
        )
    assert await db_session.get(PasswordCredential, user.id) is not None


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/auth/sign-in-methods"),
        ("DELETE", f"/api/v1/auth/identities/{uuid.uuid4()}"),
        ("PUT", "/api/v1/auth/password"),
        ("DELETE", "/api/v1/auth/password"),
    ],
)
async def test_account_endpoints_need_a_session(client: ApiClient, method: str, path: str) -> None:
    kwargs = {"json": {"new_password": "valid-password-1"}} if method == "PUT" else {}
    response = await client.request(method, path, **kwargs)  # type: ignore[arg-type]
    assert response.status_code == 401


async def test_account_writes_need_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as browser:
        browser.auto_csrf = False
        response = await browser.delete("/api/v1/auth/password")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


# --- Concurrency: two parallel removals cannot both pass the last-method check ------------


@pytest.fixture
async def committed_two_method_user(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, UUID, UUID]]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        user = await make_user(db, test_settings)
        identity_id = await _add_identity(db, user.id)
        session_id = await _live_session(db, test_settings, user.id)
    try:
        yield user.id, identity_id, session_id
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.actor_user_id == user.id))
            await db.execute(delete(User).where(User.id == user.id))
            await db.commit()


async def test_parallel_removals_keep_one_method(
    test_engine: AsyncEngine, committed_two_method_user: tuple[UUID, UUID, UUID]
) -> None:
    user_id, identity_id, session_id = committed_two_method_user
    principal = Principal(
        user_id=user_id, session_id=session_id, email="any@example.com", email_verified=True
    )

    async def remove_password() -> str:
        async with AsyncSession(test_engine) as db:
            try:
                await identity_service.remove_password(db, principal, ip=None, user_agent=None)
            except LastSignInMethodError:
                return "blocked"
            return "ok"

    async def unlink() -> str:
        async with AsyncSession(test_engine) as db:
            try:
                await identity_service.unlink_identity(
                    db, principal, identity_id=identity_id, ip=None, user_agent=None
                )
            except LastSignInMethodError:
                return "blocked"
            return "ok"

    results = await asyncio.gather(remove_password(), unlink())
    assert sorted(results) == ["blocked", "ok"]
    async with AsyncSession(test_engine) as db:
        has_password = await db.get(PasswordCredential, user_id) is not None
        identities = (
            await db.execute(select(AuthIdentity.id).where(AuthIdentity.user_id == user_id))
        ).all()
        assert int(has_password) + len(identities) == 1


# --- Concurrency: two first sign-ins for the same new identity -------------------------------


@pytest.fixture
async def race_email(test_engine: AsyncEngine) -> AsyncIterator[str]:
    email = f"race-{uuid.uuid4().hex[:10]}@example.com"
    yield email
    async with AsyncSession(test_engine) as db:
        ids = list((await db.execute(select(User.id).where(User.email == email))).scalars())
        await db.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(ids)))
        await db.execute(delete(User).where(User.id.in_(ids)))
        await db.commit()


async def test_parallel_first_sign_ins_create_one_user(
    test_engine: AsyncEngine, test_settings: Settings, race_email: str
) -> None:
    claims = IdTokenClaims(
        subject=f"race-{race_email}", email=race_email, email_verified=True, name="Racer"
    )

    async def sign_in() -> OidcOutcome:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            return await identity_service.complete_oidc_sign_in(
                db,
                test_settings,
                provider="google",
                claims=claims,
                intent="sign_in",
                link_user_id=None,
                link_session_id=None,
                ip=None,
                user_agent=None,
            )

    first, second = await asyncio.gather(sign_in(), sign_in())
    assert first.error is None
    assert second.error is None
    assert first.issued is not None
    assert second.issued is not None
    assert first.user_id == second.user_id
    async with AsyncSession(test_engine) as db:
        users = (await db.execute(select(User.id).where(User.email == race_email))).all()
        identities = (
            await db.execute(select(AuthIdentity.id).where(AuthIdentity.subject == claims.subject))
        ).all()
    assert len(users) == 1
    assert len(identities) == 1
