"""Seeding (starter packs) routes (S2-012; full paths, no prefix). Owner only (`org.manage`)."""

from typing import Annotated

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.seeding import service
from app.modules.seeding.packs import PackId
from app.modules.seeding.schemas import AppliedPackOut, PackApplyResult, StarterPackOut

router = APIRouter(tags=["seeding"])

OrgManager = Annotated[TenantContext, require_permission(Perm.ORG_MANAGE)]


@router.get("/starter-packs")
async def seeding_list_packs(ctx: OrgManager) -> list[StarterPackOut]:
    """The starter sets with what each one contains (static; no organization data)."""
    ctx.require(Perm.ORG_MANAGE)
    return service.list_starter_packs()


@router.get("/starter-packs/applied")
async def seeding_list_applied(ctx: OrgManager, db: DbSession) -> list[AppliedPackOut]:
    """Every application of a starter set in this organization, newest first."""
    return await service.list_applied_packs(db, ctx)


@router.post("/starter-packs/{pack_id}/apply")
async def seeding_apply_pack(pack_id: PackId, ctx: OrgManager, db: DbSession) -> PackApplyResult:
    """Add the pack's missing cost codes, items and templates in one all-or-nothing step.
    Safe to repeat: anything the organization already has is skipped and reported."""
    return await service.apply_starter_pack(db, ctx, pack_id)
