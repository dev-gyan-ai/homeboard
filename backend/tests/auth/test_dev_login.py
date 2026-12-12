"""S0-009 AC7 to AC9: the local-only "Log in as..." shortcut."""

from collections.abc import AsyncIterator, Callable
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.core.email import get_email_sender
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.auth.models import AuthMethod, AuthSession
from app.seed import SEED_USERS, run_seed
from tests.auth.helpers import cookies_of
from tests.factories import make_user
from tests.helpers.client import ApiClient
from tests.helpers.memory_email import MemoryEmailSender

USERS = "/api/v1/auth/dev-login/users"
LOGIN = "/api/v1/auth/dev-login"

AppFactory = Callable[..., FastAPI]


@pytest.fixture
def make_app(settings: Settings, db_session: AsyncSession, outbox: MemoryEmailSender) -> AppFactory:
    """Build an app for another environment, sharing the per-test DB session. `model_copy`
    skips validation, so it can also build combinations the settings would refuse."""

    def _make(app_env: str, dev_login: bool) -> FastAPI:
        custom = settings.model_copy(update={"app_env": app_env, "dev_login": dev_login})
        application = create_app(custom)

        async def _session() -> AsyncIterator[AsyncSession]:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise

        application.dependency_overrides[get_db_session] = _session
        application.dependency_overrides[get_settings] = lambda: custom
        application.dependency_overrides[get_email_sender] = lambda: outbox
        return application

    return _make


async def _client(application: FastAPI) -> ApiClient:
    client = await ApiClient(application).__aenter__()
    assert (await client.get("/api/v1/auth/csrf")).status_code == 204
    return client


async def test_list_and_login_when_enabled(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    await run_seed(db_session, settings)
    async with await _client(make_app("local", True)) as client:
        config = await client.get("/api/v1/auth/config")
        assert config.json()["dev_login"] is True

        listed = await client.get(USERS)
        assert listed.status_code == 200
        by_email = {u["email"]: u for u in listed.json()}
        for spec in SEED_USERS:
            assert by_email[spec.email]["organizations"] == [spec.organization]
        emails = [u["email"] for u in listed.json()]
        assert emails == sorted(emails)
        assert set(by_email["owner.acme@example.com"]) == {
            "user_id",
            "email",
            "name",
            "organizations",
        }  # no password hashes or anything else

        target = by_email["pm.acme@example.com"]
        response = await client.post(LOGIN, json={"user_id": target["user_id"]})
        assert response.status_code == 200, response.text
        assert {"access_token", "refresh_token", "csrf_token"} <= set(cookies_of(response))
        assert response.json()["user"]["email"] == "pm.acme@example.com"
        assert [m["organization_name"] for m in response.json()["memberships"]] == ["Acme Builders"]
        me = await client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["id"] == target["user_id"]

    session = (
        await db_session.execute(
            select(AuthSession).where(AuthSession.user_id == target["user_id"])
        )
    ).scalar_one()
    assert session.auth_method == AuthMethod.DEV_LOGIN.value


async def test_list_is_capped_at_fifty(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    for n in range(55):
        await make_user(db_session, settings, email=f"bulk{n:02d}@example.com", password=None)
    async with await _client(make_app("local", True)) as client:
        assert len((await client.get(USERS)).json()) == 50


async def test_dev_login_audited(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await _client(make_app("local", True)) as client:
        assert (await client.post(LOGIN, json={"user_id": str(user.id)})).status_code == 200
    row = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.actor_user_id == user.id, AuditLog.action == "auth.dev_login"
            )
        )
    ).scalar_one()
    assert row.metadata_["dev_login"] is True
    assert row.entity_id == user.id


async def test_disabled_returns_404(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await _client(make_app("local", False)) as client:
        assert (await client.get(USERS)).status_code == 404
        response = await client.post(LOGIN, json={"user_id": str(user.id)})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert response.headers.get_list("set-cookie") == []
        assert (await client.get("/api/v1/auth/config")).json()["dev_login"] is False
    sessions = await db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
    assert sessions.first() is None


async def test_unknown_user_404(make_app: AppFactory) -> None:
    async with await _client(make_app("local", True)) as client:
        response = await client.post(LOGIN, json={"user_id": str(uuid4())})
        assert response.status_code == 404
        assert response.headers.get_list("set-cookie") == []


@pytest.mark.parametrize("user_id", ["not-a-uuid", "", 123, "١٢٣"])
async def test_bad_user_id_is_422(make_app: AppFactory, user_id: object) -> None:
    async with await _client(make_app("local", True)) as client:
        assert (await client.post(LOGIN, json={"user_id": user_id})).status_code == 422


async def test_dev_login_requires_csrf(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with ApiClient(make_app("local", True), auto_csrf=False) as client:
        await client.get("/api/v1/auth/csrf")
        assert (await client.post(LOGIN, json={"user_id": str(user.id)})).status_code == 403


def _dev_login_paths(application: FastAPI) -> set[str]:
    return {
        route.path
        for route in application.routes
        if isinstance(route, APIRoute) and "dev-login" in route.path
    }


@pytest.mark.parametrize("env", ["test", "preview", "staging", "production"])
async def test_routes_absent_outside_local(make_app: AppFactory, env: str) -> None:
    """Even with the flag forced on (bypassing the startup refusal), no route exists."""
    application = make_app(env, True)
    assert _dev_login_paths(application) == set()


async def test_routes_absent_from_test_app(app: FastAPI, client: ApiClient) -> None:
    assert _dev_login_paths(app) == set()
    assert (await client.get(USERS)).status_code == 404


async def test_local_openapi_includes_dev_login_whether_on_or_off(make_app: AppFactory) -> None:
    for enabled in (True, False):
        paths = make_app("local", enabled).openapi()["paths"]
        assert set(paths[USERS]) == {"get"}
        assert set(paths[LOGIN]) == {"post"}
        assert paths[LOGIN]["post"]["tags"] == ["auth"]
