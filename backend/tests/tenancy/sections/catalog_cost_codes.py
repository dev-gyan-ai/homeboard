"""S2-002: the `cost_codes` table, its endpoints and its service interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate, CostCodeUpdate
from tests.tenancy.spec import ApiAction, ApiOps, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _create_cost_code(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    marker = uuid4().hex[:10].upper()
    out = await service.create_cost_code(
        session, org.ctx, CostCodeCreate(code=f"ISO-{marker}", name=f"Isolation {marker}")
    )
    return out.id


async def _list(ctx: TenantContext, session: AsyncSession) -> Any:
    return await service.list_cost_codes(session, ctx, include_archived=True)


async def _get(ctx: TenantContext, session: AsyncSession, cost_code_id: UUID) -> Any:
    return await service.get_cost_code(session, ctx, cost_code_id)


async def _update(ctx: TenantContext, session: AsyncSession, cost_code_id: UUID) -> Any:
    return await service.update_cost_code(
        session, ctx, cost_code_id, CostCodeUpdate(name="Changed")
    )


async def _archive(ctx: TenantContext, session: AsyncSession, cost_code_id: UUID) -> Any:
    await service.archive_cost_code(session, ctx, cost_code_id)


async def _restore(ctx: TenantContext, session: AsyncSession, cost_code_id: UUID) -> Any:
    return await service.restore_cost_code(session, ctx, cost_code_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="cost_code",
        table="cost_codes",
        create=_create_cost_code,
        service=ServiceOps(
            list=_list, get=_get, update=_update, delete=_archive, actions=(_restore,)
        ),
        api=ApiOps(
            list="GET /api/v1/catalog/cost-codes",
            get="GET /api/v1/catalog/cost-codes/{cost_code_id}",
            update=("PATCH /api/v1/catalog/cost-codes/{cost_code_id}", lambda: {"name": "Changed"}),
            delete="DELETE /api/v1/catalog/cost-codes/{cost_code_id}",
            actions=(ApiAction("POST /api/v1/catalog/cost-codes/{cost_code_id}/restore"),),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/catalog/cost-codes",
        proof="tests/catalog/cost_codes/test_cost_codes_api.py::test_foreign_parent_404_nothing_saved",
    ),
]
