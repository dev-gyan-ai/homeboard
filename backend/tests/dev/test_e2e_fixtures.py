"""S2-014: the dev-only e2e fixture endpoint (fresh org with four roles, a second org)."""

from collections.abc import AsyncIterator, Callable

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, SettingsError, get_settings, load_settings
from app.core.db import get_db_session
from app.main import create_app
from app.modules.orgs import service as orgs
from tests.helpers.client import ApiClient
from tests.tenancy.harness import app_routes

URL = "/api/v1/dev/e2e/organization"
ROUTE = f"POST {URL}"
HDR = {"X-E2E-Fixture": "1"}
AppFactory = Callable[..., FastAPI]


@pytest.fixture
def make_app(settings: Settings, db_session: AsyncSession) -> AppFactory:
    def _make(app_env: str, dev_login: bool) -> FastAPI:
        custom = settings.model_copy(update={"app_env": app_env, "dev_login": dev_login})
        application = create_app(custom)

        async def _session() -> AsyncIterator[AsyncSession]:
            yield db_session

        application.dependency_overrides[get_db_session] = _session
        application.dependency_overrides[get_settings] = lambda: custom
        return application

    return _make


async def test_404_when_dev_login_is_off(make_app: AppFactory) -> None:
    async with ApiClient(make_app("local", False)) as client:
        assert (await client.post(URL, headers=HDR)).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"X-E2E-Fixture": "0"}, {"X-E2E-Fixture": ""}])
async def test_404_without_the_fixture_header(
    make_app: AppFactory, headers: dict[str, str]
) -> None:
    async with ApiClient(make_app("local", True)) as client:
        assert (await client.post(URL, headers=headers)).status_code == 404


@pytest.mark.parametrize("env", ["test", "preview", "staging", "production"])
async def test_route_absent_outside_local(make_app: AppFactory, env: str) -> None:
    application = make_app(env, True)  # model_copy skips validation: even a forced flag is inert
    assert ROUTE not in app_routes(application)
    assert URL not in application.openapi()["paths"]
    async with ApiClient(application) as client:
        assert (await client.post(URL, headers=HDR)).status_code == 404


def test_route_hidden_from_openapi_locally(make_app: AppFactory) -> None:
    application = make_app("local", True)
    assert ROUTE in app_routes(application)
    assert URL not in application.openapi()["paths"]


@pytest.mark.parametrize("env", ["test", "preview", "staging", "production"])
def test_startup_refused_when_fixture_flag_on_outside_local(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    for name in ("JOBS_BACKEND", "MOCK_OIDC_INTERNAL_URL"):
        monkeypatch.delenv(name, raising=False)  # the compose env has local-only values
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://s3.example.test")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "https://s3.example.test")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("DEV_LOGIN", "true")
    with pytest.raises(SettingsError, match="DEV_LOGIN=true is only allowed"):
        load_settings()


async def test_creates_org_with_four_roles_and_second_org(
    make_app: AppFactory, db_session: AsyncSession
) -> None:
    async with ApiClient(make_app("local", True)) as client:
        response = await client.post(URL, headers=HDR)
        assert response.status_code == 200, response.text
        body = response.json()
    org_id = body["organization_id"]
    expected = {
        "owner": "owner",
        "project_manager": "project_manager",
        "office": "office",
        "field": "field",
    }
    assert set(body["users"]) == set(expected)
    for key, role in expected.items():
        user = body["users"][key]
        assert user["email"].startswith("zz-e2e+")
        assert user["email"].endswith("@example.test")
        memberships = await orgs.list_memberships(db_session, user_id=user["user_id"])
        assert [(str(m.organization_id), m.role) for m in memberships] == [(org_id, role)]
    other = await orgs.list_memberships(db_session, user_id=body["other_org_owner"]["user_id"])
    assert len(other) == 1
    assert str(other[0].organization_id) != org_id
    assert other[0].role == "owner"


async def test_emails_unique_across_calls(make_app: AppFactory) -> None:
    emails: list[str] = []
    async with ApiClient(make_app("local", True)) as client:
        for _ in range(2):
            body = (await client.post(URL, headers=HDR)).json()
            emails += [u["email"] for u in body["users"].values()]
            emails.append(body["other_org_owner"]["email"])
    assert len(emails) == len(set(emails)) == 10


async def test_seeded_users_stay_in_the_dev_login_list(
    make_app: AppFactory, db_session: AsyncSession, settings: Settings
) -> None:
    from app.seed import SEED_USERS, run_seed

    await run_seed(db_session, settings)
    async with ApiClient(make_app("local", True)) as client:
        assert (await client.get("/api/v1/auth/csrf")).status_code == 204
        for _ in range(6):  # 30 fixture users
            assert (await client.post(URL, headers=HDR)).status_code == 200
        listed = (await client.get("/api/v1/auth/dev-login/users")).json()
    assert {s.email for s in SEED_USERS} <= {u["email"] for u in listed}
