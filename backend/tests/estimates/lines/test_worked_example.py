"""S2-006 AC5: the worked example from the ticket, through the real routes, and the stored header
totals equal the sheet totals."""

from sqlalchemy import select

from app.modules.estimates.header.models import Estimate
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, body, make_cost_code, make_estimate


async def test_worked_example(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        sheet = (
            await c.post(f"{ESTIMATES}/{estimate_id}/groups", json={"name": "Demolition"})
        ).json()
        group_id = sheet["groups"][0]["id"]
        r = await c.post(
            f"{ESTIMATES}/{estimate_id}/lines",
            json=body(
                code, group_id=group_id, quantity="2.500", unit_cost="19.99", markup_pct="15.00"
            ),
        )
        assert r.status_code == 200, r.text
        line = r.json()["lines"][0]
        assert (line["cost"], line["markup"], line["price"]) == ("49.98", "7.50", "57.48")

        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"global_markup_pct": "10.00"})
        assert r.status_code == 200, r.text
        r = await c.post(
            f"{ESTIMATES}/{estimate_id}/lines",
            json=body(code, group_id=group_id, quantity="1", unit_cost="100.00"),
        )
        assert r.status_code == 200, r.text
        totals = r.json()["totals"]
        assert totals["cost_total"] == "149.98"
        assert totals["markup_total"] == "17.50"
        assert totals["price_subtotal"] == "167.48"
        assert totals["markup_pct"] == "11.67"
        assert totals["margin_pct"] == "10.45"
        assert totals["grand_total"] == "167.48"
        assert r.json()["groups"][0]["totals"] == {
            "cost": "149.98",
            "markup": "17.50",
            "price": "167.48",
        }

    row = (await crew.db.execute(select(Estimate).where(Estimate.id == estimate_id))).scalar_one()
    await crew.db.refresh(row)
    assert (str(row.cost_total), str(row.markup_total), str(row.grand_total)) == (
        "149.98",
        "17.50",
        "167.48",
    )
    assert row.line_count == 2
