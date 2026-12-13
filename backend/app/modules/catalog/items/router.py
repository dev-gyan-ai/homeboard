"""Routes for catalog.items (full paths, no prefix)."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.db import DbSession
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_any_permission, require_permission
from app.core.tenancy import TenantContext
from app.modules.catalog.enums import CostType
from app.modules.catalog.items import service
from app.modules.catalog.items.schemas import (
    SEARCH_MAX,
    CatalogItemCreate,
    CatalogItemOut,
    CatalogItemPage,
    CatalogItemUpdate,
    ItemFilters,
)

router = APIRouter(tags=["catalog"])

Reader = Annotated[TenantContext, require_any_permission(Perm.FINANCIALS_VIEW, Perm.CATALOG_MANAGE)]
Manager = Annotated[TenantContext, require_permission(Perm.CATALOG_MANAGE)]


@router.get("/catalog/items")
async def items_list(
    ctx: Reader,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=SEARCH_MAX)] = None,
    cost_type: CostType | None = None,
    cost_code_id: UUID | None = None,
    include_descendants: bool = True,
    include_archived: bool = False,
    sort: Literal["name", "cost_code"] = "name",
    order: Literal["asc", "desc"] = "asc",
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> CatalogItemPage:
    """Items, paginated. `q` searches the name and the cost code text; `cost_code_id` includes
    sub-codes unless `include_descendants=false`; archived items only with `include_archived`."""
    filters = ItemFilters(
        q=q,
        cost_type=cost_type,
        cost_code_id=cost_code_id,
        include_descendants=include_descendants,
        include_archived=include_archived,
        sort=sort,
        order=order,
    )
    return await service.search_items(db, ctx, filters, cursor=cursor, limit=limit)


@router.post("/catalog/items", status_code=201)
async def items_create(body: CatalogItemCreate, ctx: Manager, db: DbSession) -> CatalogItemOut:
    return await service.create_item(db, ctx, body)


@router.get("/catalog/items/{item_id}")
async def items_get(item_id: UUID, ctx: Reader, db: DbSession) -> CatalogItemOut:
    return await service.get_item(db, ctx, item_id)


@router.patch("/catalog/items/{item_id}")
async def items_update(
    item_id: UUID, body: CatalogItemUpdate, ctx: Manager, db: DbSession
) -> CatalogItemOut:
    return await service.update_item(db, ctx, item_id, body)


@router.delete("/catalog/items/{item_id}", status_code=204, response_class=Response)
async def items_archive(item_id: UUID, ctx: Manager, db: DbSession) -> None:
    """Archive (soft delete)."""
    await service.archive_item(db, ctx, item_id)


@router.post("/catalog/items/{item_id}/restore")
async def items_restore(item_id: UUID, ctx: Manager, db: DbSession) -> CatalogItemOut:
    return await service.restore_item(db, ctx, item_id)
