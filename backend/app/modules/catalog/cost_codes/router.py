"""Routes for catalog.cost_codes (full paths, no prefix)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response

from app.core.db import DbSession
from app.core.permissions import Perm, require_any_permission, require_permission
from app.core.tenancy import TenantContext
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate, CostCodeOut, CostCodeUpdate

router = APIRouter(tags=["catalog"])

Reader = Annotated[TenantContext, require_any_permission(Perm.FINANCIALS_VIEW, Perm.CATALOG_MANAGE)]
Manager = Annotated[TenantContext, require_permission(Perm.CATALOG_MANAGE)]


@router.get("/catalog/cost-codes")
async def cost_codes_list(
    ctx: Reader, db: DbSession, include_archived: bool = False
) -> list[CostCodeOut]:
    """The whole cost code tree in pre-order; archived codes only with `include_archived`."""
    return await service.list_cost_codes(db, ctx, include_archived=include_archived)


@router.post("/catalog/cost-codes", status_code=201)
async def cost_codes_create(body: CostCodeCreate, ctx: Manager, db: DbSession) -> CostCodeOut:
    return await service.create_cost_code(db, ctx, body)


@router.get("/catalog/cost-codes/{cost_code_id}")
async def cost_codes_get(cost_code_id: UUID, ctx: Reader, db: DbSession) -> CostCodeOut:
    return await service.get_cost_code(db, ctx, cost_code_id)


@router.patch("/catalog/cost-codes/{cost_code_id}")
async def cost_codes_update(
    cost_code_id: UUID, body: CostCodeUpdate, ctx: Manager, db: DbSession
) -> CostCodeOut:
    return await service.update_cost_code(db, ctx, cost_code_id, body)


@router.delete("/catalog/cost-codes/{cost_code_id}", status_code=204, response_class=Response)
async def cost_codes_archive(cost_code_id: UUID, ctx: Manager, db: DbSession) -> None:
    """Archive (soft delete); refused while the code has active sub-codes."""
    await service.archive_cost_code(db, ctx, cost_code_id)


@router.post("/catalog/cost-codes/{cost_code_id}/restore")
async def cost_codes_restore(cost_code_id: UUID, ctx: Manager, db: DbSession) -> CostCodeOut:
    return await service.restore_cost_code(db, ctx, cost_code_id)
