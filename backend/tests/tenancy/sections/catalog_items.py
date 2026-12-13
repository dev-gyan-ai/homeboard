"""S2-004: the `catalog_items` table, its endpoints and its service interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from app.modules.catalog.enums import CostType
from app.modules.catalog.items import service
from app.modules.catalog.items.schemas import CatalogItemCreate, CatalogItemUpdate, ItemFilters
from tests.tenancy.spec import ApiAction, ApiOps, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _create_item(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    marker = uuid4().hex[:10].upper()
    code = await cost_codes.create_cost_code(
        session, org.ctx, CostCodeCreate(code=f"IT-{marker}", name=f"Item code {marker}")
    )
    out = await service.create_item(
        session,
        org.ctx,
        CatalogItemCreate.model_validate(
            {
                "name": f"Isolation {marker}",
                "cost_code_id": code.id,
                "cost_type": CostType.MATERIAL,
                "unit": "ea",
                "unit_cost": "1.00",
            }
        ),
    )
    return out.id


async def _list(ctx: TenantContext, session: AsyncSession) -> Any:
    return await service.search_items(session, ctx, ItemFilters(include_archived=True))


async def _get(ctx: TenantContext, session: AsyncSession, item_id: UUID) -> Any:
    return await service.get_item(session, ctx, item_id)


async def _update(ctx: TenantContext, session: AsyncSession, item_id: UUID) -> Any:
    return await service.update_item(
        session, ctx, item_id, CatalogItemUpdate.model_validate({"name": "Changed"})
    )


async def _archive(ctx: TenantContext, session: AsyncSession, item_id: UUID) -> Any:
    await service.archive_item(session, ctx, item_id)


async def _restore(ctx: TenantContext, session: AsyncSession, item_id: UUID) -> Any:
    return await service.restore_item(session, ctx, item_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="catalog_item",
        table="catalog_items",
        create=_create_item,
        service=ServiceOps(
            list=_list, get=_get, update=_update, delete=_archive, actions=(_restore,)
        ),
        api=ApiOps(
            list="GET /api/v1/catalog/items",
            get="GET /api/v1/catalog/items/{item_id}",
            update=("PATCH /api/v1/catalog/items/{item_id}", lambda: {"name": "Changed"}),
            delete="DELETE /api/v1/catalog/items/{item_id}",
            actions=(ApiAction("POST /api/v1/catalog/items/{item_id}/restore"),),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/catalog/items",
        proof="tests/catalog/items/test_items_api.py::test_foreign_cost_code_404_nothing_saved",
    ),
]
