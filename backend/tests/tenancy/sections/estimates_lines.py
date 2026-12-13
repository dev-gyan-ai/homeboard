"""S2-006 estimate sheet: `estimate_groups`, `estimate_lines`, the sheet read and its routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    GroupUpdate,
    LineUpdate,
    MoveLineIn,
)
from tests.estimates.lines.kit import make_cost_code, make_estimate, new_group, new_line
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_sheet_estimate(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    return RecordRef(await make_estimate(session, org.ctx))


async def create_group(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    estimate_id = await make_estimate(session, org.ctx)
    group_id = await new_group(session, org.ctx, estimate_id)
    return RecordRef(group_id, {"estimate_id": estimate_id})


async def create_line(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    estimate_id = await make_estimate(session, org.ctx)
    group_id = await new_group(session, org.ctx, estimate_id)
    code_id = await make_cost_code(session, org.ctx)
    result = await new_line(session, org.ctx, estimate_id, code_id, group_id)
    return RecordRef(result.lines[0].id, {"estimate_id": estimate_id})


async def _sheet(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await sheet.get_estimate_sheet(db, ctx, estimate_id)


async def _group_get(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    """Read a group through the sheet of its estimate (looked up without a tenant filter on
    purpose: the sheet read is what must refuse another organization's estimate)."""
    estimate_id = await db.scalar(
        select(EstimateGroup.estimate_id).where(EstimateGroup.id == group_id)
    )
    if estimate_id is None:
        raise NotFoundError("Group not found.")
    found = [g for g in (await sheet.get_estimate_sheet(db, ctx, estimate_id)).groups]
    return next(g for g in found if g.id == group_id)


async def _line_get(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    estimate_id = await db.scalar(
        select(EstimateLine.estimate_id).where(EstimateLine.id == line_id)
    )
    if estimate_id is None:
        raise NotFoundError("Line not found.")
    found = (await sheet.get_estimate_sheet(db, ctx, estimate_id)).lines
    return next(line for line in found if line.id == line_id)


async def _group_update(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    return await sheet.update_group(db, ctx, group_id, GroupUpdate(name="Renamed"))


async def _group_delete(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    return await sheet.delete_group(db, ctx, group_id, base_version=None)


async def _line_update(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await sheet.update_line(
        db, ctx, line_id, LineUpdate.model_validate({"description": "Changed"})
    )


async def _line_delete(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await sheet.delete_line(db, ctx, line_id, base_version=None)


async def _line_duplicate(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await sheet.duplicate_line(db, ctx, line_id, BaseVersionIn())


async def _line_move(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    group_id = await db.scalar(select(EstimateLine.group_id).where(EstimateLine.id == line_id))
    if group_id is None:
        raise NotFoundError("Line not found.")
    return await sheet.move_line(db, ctx, line_id, MoveLineIn(group_id=group_id, position=0))


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate_sheet",
        table="estimates",
        create=create_sheet_estimate,
        service=ServiceOps(get=_sheet),
        api=ApiOps(get="GET /api/v1/estimates/{estimate_id}/sheet"),
    ),
    TenantResource(
        name="estimate_group",
        table="estimate_groups",
        create=create_group,
        service=ServiceOps(get=_group_get, update=_group_update, delete=_group_delete),
        api=ApiOps(
            update=("PATCH /api/v1/estimate-groups/{group_id}", lambda: {"name": "X"}),
            delete="DELETE /api/v1/estimate-groups/{group_id}",
        ),
    ),
    TenantResource(
        name="estimate_line",
        table="estimate_lines",
        create=create_line,
        service=ServiceOps(
            get=_line_get,
            update=_line_update,
            delete=_line_delete,
            actions=(_line_duplicate, _line_move),
        ),
        api=ApiOps(
            update=("PATCH /api/v1/estimate-lines/{line_id}", lambda: {"quantity": "2"}),
            delete="DELETE /api/v1/estimate-lines/{line_id}",
            actions=(ApiAction("POST /api/v1/estimate-lines/{line_id}/duplicate", lambda: {}),),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

_PROOF = "tests/estimates/lines/test_sheet_api.py::test_foreign_estimate_group_and_cost_code_404"
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute("POST /api/v1/estimates/{estimate_id}/groups", _PROOF),
    ScopedRoute("POST /api/v1/estimates/{estimate_id}/groups/reorder", _PROOF),
    ScopedRoute("POST /api/v1/estimates/{estimate_id}/lines", _PROOF),
    ScopedRoute(
        "POST /api/v1/estimate-lines/{line_id}/move",
        "tests/estimates/lines/test_sheet_api.py::test_move_to_foreign_group_404",
    ),
]
