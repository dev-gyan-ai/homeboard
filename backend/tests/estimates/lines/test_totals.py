"""S2-006 money: every calculation the sheet stores, with the half-up rounding cases. The
arithmetic itself is S2-003's engine (`pricing.price_estimate`); these tests prove the sheet and
the stored header totals use it and nothing else."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.modules.estimates import totals
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines import service
from app.modules.estimates.lines.models import EstimateLine
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code, make_estimate, new_group, new_line


async def _stored(crew: Crew, estimate_id: object) -> Estimate:
    row = (
        await crew.db.execute(
            select(Estimate)
            .where(Estimate.id == estimate_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return row


@pytest.mark.parametrize(
    ("quantity", "unit_cost", "markup", "cost", "markup_amount", "price"),
    [
        # cost 1.005 -> 1.01 (half up, never banker's 1.00); 50% of 1.01 = 0.505 -> 0.51
        ("1.005", "1.00", "50.00", "1.01", "0.51", "1.52"),
        ("0.333", "3.00", "0.00", "1.00", "0.00", "1.00"),
        ("2.500", "19.99", "15.00", "49.98", "7.50", "57.48"),
        ("0", "99.99", "10.00", "0.00", "0.00", "0.00"),
        ("1", "0.01", "999.99", "0.01", "0.10", "0.11"),
        ("999999.999", "1.01", "12.34", "1010000.00", "124634.00", "1134634.00"),
    ],
)
async def test_line_amounts_round_half_up_once(
    crew: Crew,
    quantity: str,
    unit_cost: str,
    markup: str,
    cost: str,
    markup_amount: str,
    price: str,
) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    out = await new_line(
        crew.db,
        ctx,
        estimate_id,
        code,
        quantity=Decimal(quantity),
        unit_cost=Decimal(unit_cost),
        markup_pct=Decimal(markup),
    )
    line = out.lines[0]
    assert (str(line.cost), str(line.markup), str(line.price)) == (cost, markup_amount, price)
    stored = await _stored(crew, estimate_id)
    assert (str(stored.cost_total), str(stored.markup_total), str(stored.grand_total)) == (
        cost,
        markup_amount,
        price,
    )


async def test_tax_is_rounded_once_on_the_taxable_subtotal(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, tax_rate="5.00")
    group = await new_group(crew.db, ctx, estimate_id)
    await new_line(crew.db, ctx, estimate_id, code, group, unit_cost=Decimal("10.10"))
    out = await new_line(
        crew.db, ctx, estimate_id, code, group, unit_cost=Decimal("50.00"), is_taxable=False
    )
    assert str(out.totals.taxable_subtotal) == "10.10"
    assert str(out.totals.tax) == "0.51"  # 0.505 -> 0.51 half up
    assert str(out.totals.grand_total) == "60.61"
    stored = await _stored(crew, estimate_id)
    assert (str(stored.tax_total), str(stored.grand_total)) == ("0.51", "60.61")


async def test_group_totals_and_ordering(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, global_markup="10.00")
    g1 = await new_group(crew.db, ctx, estimate_id, "One")
    g2 = await new_group(crew.db, ctx, estimate_id, "Two")
    await new_line(crew.db, ctx, estimate_id, code, g1, unit_cost=Decimal("10.00"))
    await new_line(crew.db, ctx, estimate_id, code, g2, unit_cost=Decimal("20.00"))
    out = await new_line(
        crew.db, ctx, estimate_id, code, g2, unit_cost=Decimal("5.00"), line_type="optional"
    )
    by = {g.id: g.totals for g in out.groups}
    assert (str(by[g1].cost), str(by[g1].markup), str(by[g1].price)) == ("10.00", "1.00", "11.00")
    assert (str(by[g2].cost), str(by[g2].price)) == ("20.00", "22.00")  # optional not counted
    empty = await new_line(crew.db, ctx, estimate_id, code, None)  # goes to "General"
    general = next(g for g in empty.groups if g.name == "General")
    assert str(general.totals.price) == "110.00"
    assert [g.name for g in empty.groups] == ["One", "Two", "General"]


async def test_refresh_totals_recomputes_from_rows(crew: Crew) -> None:
    """The stored header totals are rebuilt from the lines, whatever was stored before."""
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, global_markup="10.00", tax_rate="8.25")
    await new_line(
        crew.db, ctx, estimate_id, code, quantity=Decimal("3"), unit_cost=Decimal("9.99")
    )
    row = await _stored(crew, estimate_id)
    row.grand_total = Decimal("1.00")
    row.cost_total = Decimal("1.00")
    row.line_count = 99
    await crew.db.flush()
    await totals.refresh_totals(crew.db, organization_id=crew.org_id, estimate_id=estimate_id)
    row = await _stored(crew, estimate_id)
    assert str(row.cost_total) == "29.97"
    assert str(row.markup_total) == "3.00"
    assert str(row.price_subtotal) == "32.97"
    assert str(row.tax_total) == "2.72"  # 32.97 * 8.25% = 2.7200...
    assert str(row.grand_total) == "35.69"
    assert row.line_count == 1
    lines = (
        await crew.db.execute(select(EstimateLine).where(EstimateLine.estimate_id == estimate_id))
    ).scalars()
    assert len(list(lines)) == 1
    assert await service.get_estimate_sheet(crew.db, ctx, estimate_id) is not None
