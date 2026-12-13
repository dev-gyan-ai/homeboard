"""Sheet routes (S2-006; full paths, no prefix). The sheet carries costs, markup and margin, so
every route needs `financials.view`; edits need `estimates.manage` as well (the service checks
both). Every edit returns the whole sheet so the browser never computes money."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.header.schemas import MAX_VERSION_TOKEN
from app.modules.estimates.lines import service
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    EstimateSheetOut,
    GroupCreate,
    GroupUpdate,
    LineCreate,
    LineUpdate,
    MoveLineIn,
    ReorderGroupsIn,
)

router = APIRouter(tags=["estimates"])

SheetReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]
SheetEditor = Annotated[TenantContext, require_permission(Perm.ESTIMATES_MANAGE)]
BaseVersionQuery = Annotated[int | None, Query(ge=1, le=MAX_VERSION_TOKEN)]


@router.get("/estimates/{estimate_id}/sheet")
async def sheet_get(estimate_id: UUID, ctx: SheetReader, db: DbSession) -> EstimateSheetOut:
    """Header, groups, lines and totals of one estimate (404 when not visible)."""
    return await service.get_estimate_sheet(db, ctx, estimate_id)


@router.post("/estimates/{estimate_id}/groups")
async def sheet_add_group(
    estimate_id: UUID, body: GroupCreate, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Add a group at the end, by name or by cost code. 409 when not Draft or stale."""
    return await service.add_group(db, ctx, estimate_id, body)


@router.post("/estimates/{estimate_id}/groups/reorder")
async def sheet_reorder_groups(
    estimate_id: UUID, body: ReorderGroupsIn, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Set the group order; the list must hold every group of the estimate exactly once."""
    return await service.reorder_groups(db, ctx, estimate_id, body)


@router.patch("/estimate-groups/{group_id}")
async def sheet_update_group(
    group_id: UUID, body: GroupUpdate, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Rename a group."""
    return await service.update_group(db, ctx, group_id, body)


@router.delete("/estimate-groups/{group_id}")
async def sheet_delete_group(
    group_id: UUID, ctx: SheetEditor, db: DbSession, base_version: BaseVersionQuery = None
) -> EstimateSheetOut:
    """Delete a group and all its lines (a Draft's rows are really deleted)."""
    return await service.delete_group(db, ctx, group_id, base_version=base_version)


@router.post("/estimates/{estimate_id}/lines")
async def sheet_add_line(
    estimate_id: UUID, body: LineCreate, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Add a line. Without `group_id` it goes to the group "General" (created when missing)."""
    return await service.add_line(db, ctx, estimate_id, body)


@router.patch("/estimate-lines/{line_id}")
async def sheet_update_line(
    line_id: UUID, body: LineUpdate, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Change the fields that are sent; `markup_pct: null` makes the line inherit the global
    markup again."""
    return await service.update_line(db, ctx, line_id, body)


@router.delete("/estimate-lines/{line_id}")
async def sheet_delete_line(
    line_id: UUID, ctx: SheetEditor, db: DbSession, base_version: BaseVersionQuery = None
) -> EstimateSheetOut:
    return await service.delete_line(db, ctx, line_id, base_version=base_version)


@router.post("/estimate-lines/{line_id}/duplicate")
async def sheet_duplicate_line(
    line_id: UUID, body: BaseVersionIn, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """A copy placed right after the line."""
    return await service.duplicate_line(db, ctx, line_id, body)


@router.post("/estimate-lines/{line_id}/move")
async def sheet_move_line(
    line_id: UUID, body: MoveLineIn, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Move to a slot in the same or another group of the same estimate."""
    return await service.move_line(db, ctx, line_id, body)
