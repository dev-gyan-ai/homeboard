"""S2-010 estimate templates: `estimate_templates`, `estimate_template_groups`,
`estimate_template_lines`, their routes and the start-from-template route."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    GroupUpdate,
    LineUpdate,
    MoveLineIn,
)
from app.modules.estimates.templates import service as templates
from app.modules.estimates.templates.models import EstimateTemplateGroup, EstimateTemplateLine
from app.modules.estimates.templates.schemas import (
    TemplateData,
    TemplateGroupData,
    TemplateLineData,
    TemplateUpdate,
)
from tests.estimates.lines.kit import make_cost_code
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


async def _make_template(org: OrgHandle, session: AsyncSession) -> tuple[UUID, UUID, UUID]:
    """A template with one group and one line. Returns (template, group, line) ids."""
    code_id = await make_cost_code(session, org.ctx)
    out = await templates.create_template_from_data(
        session,
        org.ctx,
        TemplateData(
            name=f"Isolation {uuid4().hex[:8]}",
            groups=[
                TemplateGroupData(
                    name="Group",
                    lines=[
                        TemplateLineData(
                            description="Line",
                            cost_code_id=code_id,
                            quantity=Decimal("1"),
                            unit="ea",
                            unit_cost=Decimal("10.00"),
                        )
                    ],
                )
            ],
        ),
    )
    sheet = await templates.get_template_sheet(session, org.ctx, out.id)
    return out.id, sheet.groups[0].id, sheet.lines[0].id


async def create_template(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    template_id, _, _ = await _make_template(org, session)
    return RecordRef(template_id)


async def create_group(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    template_id, group_id, _ = await _make_template(org, session)
    return RecordRef(group_id, {"template_id": template_id})


async def create_line(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    template_id, _, line_id = await _make_template(org, session)
    return RecordRef(line_id, {"template_id": template_id})


async def _list(ctx: TenantContext, db: AsyncSession) -> Any:
    return await templates.list_templates(db, ctx)


async def _get(ctx: TenantContext, db: AsyncSession, template_id: UUID) -> Any:
    return await templates.get_template(db, ctx, template_id)


async def _sheet(ctx: TenantContext, db: AsyncSession, template_id: UUID) -> Any:
    return await templates.get_template_sheet(db, ctx, template_id)


async def _update(ctx: TenantContext, db: AsyncSession, template_id: UUID) -> Any:
    return await templates.update_template(db, ctx, template_id, TemplateUpdate(name="Renamed"))


async def _archive(ctx: TenantContext, db: AsyncSession, template_id: UUID) -> Any:
    await templates.archive_template(db, ctx, template_id)


async def _group_get(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    """Read a group through the sheet of its template (looked up without a tenant filter on
    purpose: the sheet read is what must refuse another organization's template)."""
    template_id = await db.scalar(
        select(EstimateTemplateGroup.template_id).where(EstimateTemplateGroup.id == group_id)
    )
    if template_id is None:
        raise NotFoundError("Group not found.")
    found = (await templates.get_template_sheet(db, ctx, template_id)).groups
    return next(g for g in found if g.id == group_id)


async def _line_get(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    template_id = await db.scalar(
        select(EstimateTemplateLine.template_id).where(EstimateTemplateLine.id == line_id)
    )
    if template_id is None:
        raise NotFoundError("Line not found.")
    found = (await templates.get_template_sheet(db, ctx, template_id)).lines
    return next(line for line in found if line.id == line_id)


async def _group_update(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    return await templates.update_group(db, ctx, group_id, GroupUpdate(name="Renamed"))


async def _group_delete(ctx: TenantContext, db: AsyncSession, group_id: UUID) -> Any:
    return await templates.delete_group(db, ctx, group_id, base_version=None)


async def _line_update(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await templates.update_line(
        db, ctx, line_id, LineUpdate.model_validate({"description": "Changed"})
    )


async def _line_delete(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await templates.delete_line(db, ctx, line_id, base_version=None)


async def _line_duplicate(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await templates.duplicate_line(db, ctx, line_id, BaseVersionIn())


async def _line_move(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    group_id = await db.scalar(
        select(EstimateTemplateLine.group_id).where(EstimateTemplateLine.id == line_id)
    )
    if group_id is None:
        raise NotFoundError("Line not found.")
    return await templates.move_line(db, ctx, line_id, MoveLineIn(group_id=group_id, position=0))


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate_template",
        table="estimate_templates",
        create=create_template,
        service=ServiceOps(
            list=_list, get=_get, update=_update, delete=_archive, actions=(_sheet,)
        ),
        api=ApiOps(
            list="GET /api/v1/estimate-templates",
            get="GET /api/v1/estimate-templates/{template_id}",
            update=("PATCH /api/v1/estimate-templates/{template_id}", lambda: {"name": "X"}),
            delete="DELETE /api/v1/estimate-templates/{template_id}",
            actions=(ApiAction("GET /api/v1/estimate-templates/{template_id}/sheet"),),
        ),
    ),
    TenantResource(
        name="estimate_template_group",
        table="estimate_template_groups",
        create=create_group,
        service=ServiceOps(get=_group_get, update=_group_update, delete=_group_delete),
        api=ApiOps(
            update=("PATCH /api/v1/estimate-template-groups/{group_id}", lambda: {"name": "X"}),
            delete="DELETE /api/v1/estimate-template-groups/{group_id}",
        ),
    ),
    TenantResource(
        name="estimate_template_line",
        table="estimate_template_lines",
        create=create_line,
        service=ServiceOps(
            get=_line_get,
            update=_line_update,
            delete=_line_delete,
            actions=(_line_duplicate, _line_move),
        ),
        api=ApiOps(
            update=("PATCH /api/v1/estimate-template-lines/{line_id}", lambda: {"quantity": "2"}),
            delete="DELETE /api/v1/estimate-template-lines/{line_id}",
            actions=(
                ApiAction("POST /api/v1/estimate-template-lines/{line_id}/duplicate", lambda: {}),
            ),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

_CONTENT_PROOF = "tests/estimates/templates/test_template_sheet.py::test_foreign_ids_404"
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/estimate-templates/from-estimate",
        "tests/estimates/templates/test_templates_api.py::test_save_foreign_estimate_404",
    ),
    ScopedRoute(
        "POST /api/v1/estimate-templates/{template_id}/start",
        "tests/estimates/templates/test_start.py::test_start_foreign_template_or_owner_404",
    ),
    ScopedRoute("POST /api/v1/estimate-templates/{template_id}/groups", _CONTENT_PROOF),
    ScopedRoute("POST /api/v1/estimate-templates/{template_id}/groups/reorder", _CONTENT_PROOF),
    ScopedRoute("POST /api/v1/estimate-templates/{template_id}/lines", _CONTENT_PROOF),
    ScopedRoute("POST /api/v1/estimate-template-lines/{line_id}/move", _CONTENT_PROOF),
]
