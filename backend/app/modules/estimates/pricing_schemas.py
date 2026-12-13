"""Output shapes for estimate totals (S2-003). Money and percents serialize as 2-decimal strings."""

from pydantic import BaseModel

from app.core.money import Money
from app.core.numbers import Percent
from app.modules.estimates.pricing import EstimateTotals, GroupTotals


class GroupTotalsOut(BaseModel):
    cost: Money
    markup: Money
    price: Money


class EstimateTotalsOut(BaseModel):
    cost_total: Money
    markup_total: Money
    markup_pct: Percent
    margin_pct: Percent
    price_subtotal: Money
    allowance_subtotal: Money
    optional_total: Money
    alternates_total: Money
    taxable_subtotal: Money
    tax: Money
    grand_total: Money


def totals_out(t: EstimateTotals) -> EstimateTotalsOut:
    return EstimateTotalsOut(
        cost_total=t.cost_total,
        markup_total=t.markup_total,
        markup_pct=t.markup_pct,
        margin_pct=t.margin_pct,
        price_subtotal=t.price_subtotal,
        allowance_subtotal=t.allowance_subtotal,
        optional_total=t.optional_total,
        alternates_total=t.alternates_total,
        taxable_subtotal=t.taxable_subtotal,
        tax=t.tax,
        grand_total=t.grand_total,
    )


def group_totals_out(g: GroupTotals) -> GroupTotalsOut:
    return GroupTotalsOut(cost=g.cost, markup=g.markup, price=g.price)
