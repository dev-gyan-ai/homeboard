"""Shared builders for the version and status tests (S2-009)."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.audit.models import AuditLog
from app.modules.estimates.header import service as header
from app.modules.estimates.header.schemas import EstimateCreate, EstimateHeaderUpdate, EstimateOut
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.lines.schemas import LineUpdate
from app.modules.estimates.versions import service as versions
from app.modules.estimates.versions.models import EstimateStatusChange
from tests.estimates.header.kit import make_lead
from tests.estimates.lines.kit import make_cost_code, new_group, new_line

BASE = "/api/v1/estimates"


async def draft_with_lines(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    unit_costs: tuple[str, ...] = ("100.00", "250.00"),
    global_markup: str = "10",
    tax_rate: str = "8.25",
    lead_id: UUID | None = None,
    project_id: UUID | None = None,
    name: str | None = None,
) -> UUID:
    """A Draft estimate with one group and one line per `unit_costs` entry."""
    data: dict[str, object] = {"project_id": project_id}
    if project_id is None:
        data = {"lead_id": lead_id or await make_lead(db, ctx, "Versions lead")}
    if name:
        data["name"] = name
    out = await header.create_estimate(db, ctx, EstimateCreate.model_validate(data))
    await header.update_estimate_header(
        db,
        ctx,
        out.id,
        EstimateHeaderUpdate.model_validate(
            {"global_markup_pct": global_markup, "tax_rate_pct": tax_rate}
        ),
    )
    if unit_costs:
        code_id = await make_cost_code(db, ctx)
        group_id = await new_group(db, ctx, out.id)
        for i, cost in enumerate(unit_costs):
            await new_line(
                db, ctx, out.id, code_id, group_id, description=f"Line {i}", unit_cost=Decimal(cost)
            )
    return out.id


async def sent_estimate(db: AsyncSession, ctx: TenantContext, **kw: object) -> UUID:
    estimate_id = await draft_with_lines(db, ctx, **kw)  # type: ignore[arg-type]
    await versions.mark_sent(db, ctx, estimate_id)
    return estimate_id


async def accepted_estimate(db: AsyncSession, ctx: TenantContext, **kw: object) -> UUID:
    estimate_id = await sent_estimate(db, ctx, **kw)
    await versions.mark_accepted(db, ctx, estimate_id)
    return estimate_id


async def superseded_estimate(db: AsyncSession, ctx: TenantContext) -> UUID:
    """The id of v1 after v2 was created (v1 is Superseded)."""
    estimate_id = await sent_estimate(db, ctx)
    await versions.create_new_version(db, ctx, estimate_id)
    return estimate_id


async def in_status(db: AsyncSession, ctx: TenantContext, status: str) -> UUID:
    if status == "draft":
        return await draft_with_lines(db, ctx)
    if status == "sent":
        return await sent_estimate(db, ctx)
    if status == "accepted":
        return await accepted_estimate(db, ctx)
    return await superseded_estimate(db, ctx)


async def get(db: AsyncSession, ctx: TenantContext, estimate_id: UUID) -> EstimateOut:
    return await header.get_estimate(db, ctx, estimate_id)


async def set_unit_cost(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, unit_cost: str, index: int = 0
) -> None:
    lines = (await sheet.get_estimate_sheet(db, ctx, estimate_id)).lines
    await sheet.update_line(
        db, ctx, lines[index].id, LineUpdate.model_validate({"unit_cost": unit_cost})
    )


async def status_rows(db: AsyncSession, estimate_id: UUID) -> list[EstimateStatusChange]:
    stmt = (
        select(EstimateStatusChange)
        .where(EstimateStatusChange.estimate_id == estimate_id)
        .order_by(EstimateStatusChange.changed_at, EstimateStatusChange.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def audit_rows(db: AsyncSession, estimate_id: UUID, action: str) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.entity_id == estimate_id, AuditLog.action == action)
    return list((await db.execute(stmt.execution_options(populate_existing=True))).scalars())
