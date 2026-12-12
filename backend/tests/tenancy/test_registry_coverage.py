"""AC2: every table and every route is registered in `tests/tenancy/registry.py`, either as
tenant-scoped (with isolation ops) or as explicitly global (with a reason). A new table or route
that isn't registered fails here."""

from typing import Annotated

from fastapi import FastAPI

import app.models_registry  # noqa: F401  (every model on Base.metadata)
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


def test_every_route_registered(isolation_app: FastAPI) -> None:
    problems = check_route_registry(
        isolation_app, TENANT_RESOURCES, GLOBAL_ROUTES, TENANT_DEPENDENCIES
    )
    assert problems == [], "\n".join(problems)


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
