"""Estimate template routes (S2-010; full paths, no prefix). Templates carry costs and markup, so
every route needs `financials.view`; writes need `estimates.manage` as well (the service checks
both). Content edits return the whole template sheet so the browser never computes money."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.db import DbSession
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.header.schemas import MAX_VERSION_TOKEN, EstimateOut
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    GroupCreate,
    GroupUpdate,
    LineCreate,
    LineUpdate,
    MoveLineIn,
    ReorderGroupsIn,
)
from app.modules.estimates.templates import service
from app.modules.estimates.templates.schemas import (
    StartFromTemplateIn,
    TemplateFromEstimateIn,
    TemplateOut,
    TemplatePage,
    TemplateSheetOut,
    TemplateUpdate,
)

router = APIRouter(tags=["estimates"])

TemplateReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]
TemplateEditor = Annotated[TenantContext, require_permission(Perm.ESTIMATES_MANAGE)]
BaseVersionQuery = Annotated[int | None, Query(ge=1, le=MAX_VERSION_TOKEN)]
SearchQuery = Annotated[str | None, Query(max_length=service.SEARCH_MAX)]


@router.get("/estimate-templates")
async def templates_list(
    ctx: TemplateReader,
    db: DbSession,
    q: SearchQuery = None,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> TemplatePage:
    """Active templates by name; `q` searches the name."""
    return await service.list_templates(db, ctx, q=q, cursor=cursor, limit=limit)


@router.post("/estimate-templates/from-estimate", status_code=201)
async def templates_save_from_estimate(
    body: TemplateFromEstimateIn, ctx: TemplateEditor, db: DbSession
) -> TemplateOut:
    """Save a visible estimate (any status) as a template. 422 `template_name_taken` when the
    name is used by another active template."""
    return await service.save_estimate_as_template(db, ctx, body)


@router.get("/estimate-templates/{template_id}")
async def templates_get(template_id: UUID, ctx: TemplateReader, db: DbSession) -> TemplateOut:
    return await service.get_template(db, ctx, template_id)


@router.get("/estimate-templates/{template_id}/sheet")
async def templates_sheet(
    template_id: UUID, ctx: TemplateReader, db: DbSession
) -> TemplateSheetOut:
    """Header, groups, lines and totals of one template."""
    return await service.get_template_sheet(db, ctx, template_id)


@router.patch("/estimate-templates/{template_id}")
async def templates_update(
    template_id: UUID, body: TemplateUpdate, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    """Rename, describe or change the markup and tax percents. 409 `template_stale` when
    `base_version` is out of date."""
    return await service.update_template(db, ctx, template_id, body)


@router.delete("/estimate-templates/{template_id}", status_code=204, response_class=Response)
async def templates_archive(template_id: UUID, ctx: TemplateEditor, db: DbSession) -> None:
    """Archive the template (nothing is deleted; started estimates are unaffected)."""
    await service.archive_template(db, ctx, template_id)


@router.post("/estimate-templates/{template_id}/start", status_code=201)
async def templates_start(
    template_id: UUID, body: StartFromTemplateIn, ctx: TemplateEditor, db: DbSession
) -> EstimateOut:
    """A new Draft v1 estimate on a lead or project (exactly one), copied from the template."""
    return await service.start_estimate_from_template(
        db, ctx, template_id, lead_id=body.lead_id, project_id=body.project_id, name=body.name
    )


@router.post("/estimate-templates/{template_id}/groups")
async def templates_add_group(
    template_id: UUID, body: GroupCreate, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.add_group(db, ctx, template_id, body)


@router.post("/estimate-templates/{template_id}/groups/reorder")
async def templates_reorder_groups(
    template_id: UUID, body: ReorderGroupsIn, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.reorder_groups(db, ctx, template_id, body)


@router.post("/estimate-templates/{template_id}/lines")
async def templates_add_line(
    template_id: UUID, body: LineCreate, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    """Add a line. Without `group_id` it goes to the group "General" (created when missing)."""
    return await service.add_line(db, ctx, template_id, body)


@router.patch("/estimate-template-groups/{group_id}")
async def templates_update_group(
    group_id: UUID, body: GroupUpdate, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.update_group(db, ctx, group_id, body)


@router.delete("/estimate-template-groups/{group_id}")
async def templates_delete_group(
    group_id: UUID, ctx: TemplateEditor, db: DbSession, base_version: BaseVersionQuery = None
) -> TemplateSheetOut:
    return await service.delete_group(db, ctx, group_id, base_version=base_version)


@router.patch("/estimate-template-lines/{line_id}")
async def templates_update_line(
    line_id: UUID, body: LineUpdate, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.update_line(db, ctx, line_id, body)


@router.delete("/estimate-template-lines/{line_id}")
async def templates_delete_line(
    line_id: UUID, ctx: TemplateEditor, db: DbSession, base_version: BaseVersionQuery = None
) -> TemplateSheetOut:
    return await service.delete_line(db, ctx, line_id, base_version=base_version)


@router.post("/estimate-template-lines/{line_id}/duplicate")
async def templates_duplicate_line(
    line_id: UUID, body: BaseVersionIn, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.duplicate_line(db, ctx, line_id, body)


@router.post("/estimate-template-lines/{line_id}/move")
async def templates_move_line(
    line_id: UUID, body: MoveLineIn, ctx: TemplateEditor, db: DbSession
) -> TemplateSheetOut:
    return await service.move_line(db, ctx, line_id, body)
