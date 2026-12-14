"""Estimate totals (S2-006): the stored header totals are always the output of
`pricing.price_estimate` on the estimate's current lines, never an incremental update.

Called inside the caller's transaction (the estimate row is already locked by
`header.service.lock_estimate_for_update`); it flushes but never commits. `PricingError`
(`total_too_large`, 422) propagates so the caller rolls everything back."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.estimates.enums import LineType
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.pricing import (
    PricingLine,
    PricingResult,
    PricingSettings,
    price_estimate,
)


def pricing_line(row: EstimateLine) -> PricingLine:
    return PricingLine(
        key=str(row.id),
        group_key=str(row.group_id),
        quantity=row.quantity,
        unit_cost=row.unit_cost,
        markup_pct=row.markup_pct,
        line_type=LineType(row.line_type),
        is_included=row.is_included,
        is_taxable=row.is_taxable,
    )


def ordered_lines(groups: list[EstimateGroup], lines: list[EstimateLine]) -> list[EstimateLine]:
    """Lines in sheet order: group position, then line position (ids break ties)."""
    order = {g.id: i for i, g in enumerate(sorted(groups, key=lambda g: (g.position, g.id)))}
    return sorted(lines, key=lambda r: (order.get(r.group_id, len(order)), r.position, r.id))


async def load_groups_and_lines(
    db: AsyncSession, organization_id: UUID, estimate_id: UUID
) -> tuple[list[EstimateGroup], list[EstimateLine]]:
    groups = list(
        (
            await db.execute(
                select(EstimateGroup)
                .where(
                    EstimateGroup.organization_id == organization_id,
                    EstimateGroup.estimate_id == estimate_id,
                )
                .order_by(EstimateGroup.position, EstimateGroup.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    lines = list(
        (
            await db.execute(
                select(EstimateLine)
                .where(
                    EstimateLine.organization_id == organization_id,
                    EstimateLine.estimate_id == estimate_id,
                )
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    return groups, ordered_lines(groups, lines)


def price_rows(estimate: Estimate, lines: list[EstimateLine]) -> PricingResult:
    settings = PricingSettings(
        global_markup_pct=estimate.global_markup_pct, tax_rate_pct=estimate.tax_rate_pct
    )
    return price_estimate([pricing_line(r) for r in lines], settings)


async def refresh_totals(db: AsyncSession, *, organization_id: UUID, estimate_id: UUID) -> None:
    """Recompute and store the estimate's totals and line count from its lines."""
    estimate = (
        await db.execute(
            select(Estimate)
            .where(Estimate.organization_id == organization_id, Estimate.id == estimate_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if estimate is None:
        raise NotFoundError("Estimate not found.")
    _, lines = await load_groups_and_lines(db, organization_id, estimate_id)
    result = price_rows(estimate, lines)
    totals = result.totals
    estimate.cost_total = totals.cost_total
    estimate.markup_total = totals.markup_total
    estimate.price_subtotal = totals.price_subtotal
    estimate.tax_total = totals.tax
    estimate.grand_total = totals.grand_total
    estimate.line_count = len(lines)
    await db.flush()
