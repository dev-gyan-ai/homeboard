"""AC2: every table and every route is registered in `tests/tenancy/registry.py`, either as
tenant-scoped (with isolation ops) or as explicitly global (with a reason). A new table or route
that isn't registered fails here."""

from typing import Annotated, get_args

import pytest
from fastapi import FastAPI

import app.models_registry  # noqa: F401  (every model on Base.metadata)
from app import main
from app.core.config import Settings
from app.core.db import Base
from app.core.permissions import Perm, require_permission
from app.core.tenancy import BuilderTenant, CurrentPrincipal, TenantContext
from tests.tenancy.harness import (
    app_routes,
    check_route_registry,
    check_table_registry,
    route_uses_tenant_context,
)
from tests.tenancy.registry import (
    GLOBAL_ROUTES,
    GLOBAL_TABLES,
    SCOPED_ROUTES,
    SECTION_PROBLEMS,
    TENANT_DEPENDENCIES,
    TENANT_RESOURCES,
)


def test_every_table_registered(
    live_tables: set[str], live_tables_with_org_column: set[str]
) -> None:
    problems = check_table_registry(
        Base.metadata,
        live_tables,
        TENANT_RESOURCES,
        GLOBAL_TABLES,
        db_tables_with_org_column=live_tables_with_org_column,
    )
    assert problems == [], "\n".join(problems)


def _app_envs() -> list[str]:
    """Every `APP_ENV` value the settings accept (a new value is picked up automatically)."""
    return list(get_args(Settings.model_fields["app_env"].annotation))


@pytest.fixture
def apps_per_env(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> dict[str, FastAPI]:
    """The shipped app as built for each `APP_ENV`. `model_copy` skips the deployed-env
    validators, which only concern secrets and URLs, not which routers are mounted. Logging and
    Sentry setup are global side effects, so they are skipped here."""
    monkeypatch.setattr(main, "configure_logging", lambda _settings: None)
    monkeypatch.setattr(main, "init_sentry", lambda _settings: False)
    return {
        env: main.create_app(settings.model_copy(update={"app_env": env})) for env in _app_envs()
    }


def test_every_route_registered(apps_per_env: dict[str, FastAPI]) -> None:
    """The union of the routes served in every `APP_ENV`, so env-only routers (today the local
    dev smoke routes) are classified too. An entry is stale only if no env serves it."""
    problems = check_route_registry(
        list(apps_per_env.values()),
        TENANT_RESOURCES,
        GLOBAL_ROUTES,
        TENANT_DEPENDENCIES,
        SCOPED_ROUTES,
    )
    assert problems == [], "\n".join(problems)


def test_route_scan_covers_every_env(apps_per_env: dict[str, FastAPI]) -> None:
    assert set(apps_per_env) == {"local", "test", "preview", "staging", "production"}
    local, production = app_routes(apps_per_env["local"]), app_routes(apps_per_env["production"])
    assert {"POST /api/jobs/_smoke", "GET /api/cron/_smoke"} <= set(local)
    assert "POST /api/jobs/_smoke" not in production
    assert "GET /api/v1/organizations/current" in production


def test_scan_is_not_vacuous(isolation_app: FastAPI, live_tables: set[str]) -> None:
    assert {"organizations", "memberships", "role_permissions", "audit_log"} <= live_tables
    routes = app_routes(isolation_app)
    current, sign_in = (
        routes["GET /api/v1/organizations/current"],
        routes["POST /api/v1/auth/sign-in"],
    )
    assert route_uses_tenant_context(current, TENANT_DEPENDENCIES)
    assert not route_uses_tenant_context(sign_in, TENANT_DEPENDENCIES)


def test_builder_and_permission_dependencies_count_as_tenant_routes() -> None:
    """`BuilderTenant` and `require_permission(...)` sit on top of `get_tenant_context`, so a
    route using only them is still detected as tenant-scoped."""
    probe = FastAPI()

    @probe.get("/builder")
    async def builder(ctx: BuilderTenant) -> None:
        return None

    @probe.get("/perm")
    async def perm(
        ctx: Annotated[TenantContext, require_permission(Perm.MEMBERS_MANAGE)],
    ) -> None:
        return None

    @probe.get("/principal")
    async def principal_only(principal: CurrentPrincipal) -> None:
        return None

    routes = app_routes(probe)
    assert route_uses_tenant_context(routes["GET /builder"], TENANT_DEPENDENCIES)
    assert route_uses_tenant_context(routes["GET /perm"], TENANT_DEPENDENCIES)
    assert not route_uses_tenant_context(routes["GET /principal"], TENANT_DEPENDENCIES)


def test_sections_merge_without_duplicates() -> None:
    """S1-001 AC5: every section exports the four names and no key is registered twice."""
    assert SECTION_PROBLEMS == [], "\n".join(SECTION_PROBLEMS)
    assert {r.name for r in TENANT_RESOURCES} >= {"organization", "membership"}
