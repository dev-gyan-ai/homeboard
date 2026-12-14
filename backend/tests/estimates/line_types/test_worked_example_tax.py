"""S2-008 AC6: the worked example from the ticket, exactly, through the real routes."""

from decimal import Decimal

from tests.estimates.header.kit import Crew
from tests.estimates.line_types.kit import seed_lines
from tests.estimates.lines.kit import ESTIMATES, LINES


async def test_worked_example_tax(crew: Crew) -> None:
    estimate_id, ids = await seed_lines(
        crew,
        [
            {
                "description": "Lumber",
                "cost_type": "material",
                "unit_cost": Decimal("1000.00"),
                "markup_pct": Decimal("10.00"),
            },
            {
                "description": "Crew",
                "cost_type": "labor",
                "unit_cost": Decimal("500.00"),
                "markup_pct": Decimal("20.00"),
            },
            {
                "description": "Upgrade",
                "cost_type": "material",
                "line_type": "optional",
                "unit_cost": Decimal("300.00"),
                "markup_pct": Decimal("0.00"),
            },
        ],
        tax_rate="8.25",
    )
    async with await crew.client("owner") as c:
        sheet = (await c.get(f"{ESTIMATES}/{estimate_id}/sheet")).json()
        material, labor, optional = sheet["lines"]
        assert (material["price"], material["is_taxable"]) == ("1100.00", True)
        assert (labor["price"], labor["is_taxable"]) == ("600.00", False)
        t = sheet["totals"]
        assert t["price_subtotal"] == "1700.00"
        assert t["taxable_subtotal"] == "1100.00"
        assert t["tax"] == "90.75"
        assert t["grand_total"] == "1790.75"
        assert t["optional_total"] == "300.00"
        assert optional["counted"] is False
        assert optional["is_included"] is False

        r = await c.patch(f"{LINES}/{ids[2]}", json={"is_included": True})
        assert r.status_code == 200, r.text
        t = r.json()["totals"]
        assert t["price_subtotal"] == "2000.00"
        assert t["taxable_subtotal"] == "1400.00"
        assert t["tax"] == "115.50"
        assert t["grand_total"] == "2115.50"
        assert t["optional_total"] == "0.00"
