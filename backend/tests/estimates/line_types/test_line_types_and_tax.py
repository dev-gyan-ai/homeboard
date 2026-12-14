"""S2-008 acceptance tests (AC1-AC5, AC7-AC9, AC11): line types, include and taxable flags and the
tax rate, through the real routes. The counting and tax rules themselves are S2-003's."""

import re
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.audit.models import AuditLog
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.models import EstimateLine
from tests.estimates.header.kit import Crew
from tests.estimates.line_types.kit import seed_lines
from tests.estimates.lines.kit import ESTIMATES, LINES

TWO_DECIMALS = re.compile(r"^-?\d+\.\d{2}$")


def _line(**over: Any) -> dict[str, Any]:
    return {"unit_cost": Decimal("100.00"), **over}


async def _sheet(c: Any, estimate_id: Any) -> dict[str, Any]:
    r = await c.get(f"{ESTIMATES}/{estimate_id}/sheet")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def test_change_type_recomputes(crew: Crew) -> None:
    """AC1"""
    _, [line_id] = await seed_lines(crew, [_line()])
    async with await crew.client("project_manager") as c:
        expected = {
            "allowance": ("100.00", "100.00", "100.00", "0.00", "0.00"),
            "optional": ("0.00", "0.00", "0.00", "100.00", "0.00"),
            "alternate": ("0.00", "0.00", "0.00", "0.00", "100.00"),
            "standard": ("100.00", "100.00", "0.00", "0.00", "0.00"),
        }
        for line_type, (subtotal, grand, allowance, optional, alternates) in expected.items():
            r = await c.patch(f"{LINES}/{line_id}", json={"line_type": line_type})
            assert r.status_code == 200, r.text
            t = r.json()["totals"]
            assert (
                t["price_subtotal"],
                t["grand_total"],
                t["allowance_subtotal"],
                t["optional_total"],
                t["alternates_total"],
            ) == (subtotal, grand, allowance, optional, alternates), line_type
            assert r.json()["lines"][0]["line_type"] == line_type
        r = await c.patch(f"{LINES}/{line_id}", json={"line_type": "bogus"})
        assert r.status_code == 422


async def test_allowance_counted_and_reported(crew: Crew) -> None:
    """AC2"""
    estimate_id, _ = await seed_lines(
        crew,
        [
            _line(),
            _line(line_type="allowance", unit_cost=Decimal("250.00")),
            _line(line_type="allowance", unit_cost=Decimal("50.00")),
        ],
    )
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
    t = sheet["totals"]
    assert t["price_subtotal"] == "400.00"
    assert t["grand_total"] == "400.00"
    assert t["allowance_subtotal"] == "300.00"
    assert [x["counted"] for x in sheet["lines"]] == [True, True, True]


async def test_optional_default_excluded_and_include_switch(crew: Crew) -> None:
    """AC3"""
    estimate_id, [_, line_id] = await seed_lines(
        crew, [_line(), _line(line_type="optional", unit_cost=Decimal("40.00"))]
    )
    _, [std] = await seed_lines(crew, [_line()])
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
        optional = sheet["lines"][1]
        assert optional["is_included"] is False
        assert sheet["totals"]["optional_total"] == "40.00"
        assert sheet["totals"]["grand_total"] == "100.00"
        r = await c.patch(f"{LINES}/{optional['id']}", json={"is_included": True})
        assert r.status_code == 200, r.text
        t = r.json()["totals"]
        assert (t["grand_total"], t["optional_total"]) == ("140.00", "0.00")
        r = await c.patch(f"{LINES}/{optional['id']}", json={"is_included": False})
        t = r.json()["totals"]
        assert (t["grand_total"], t["optional_total"]) == ("100.00", "40.00")
        # include means nothing on a standard line: it stays false and nothing changes
        r = await c.patch(f"{LINES}/{std}", json={"is_included": True})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][0]["is_included"] is False
        assert r.json()["totals"]["grand_total"] == "100.00"
        # a non-boolean is a 422
        r = await c.patch(f"{LINES}/{line_id}", json={"is_included": "yes"})
        assert r.status_code == 422


async def test_alternate_never_counted_with_note(crew: Crew) -> None:
    """AC4"""
    estimate_id, [std, alt] = await seed_lines(
        crew,
        [
            _line(),
            _line(line_type="alternate", unit_cost=Decimal("70.00"), alternate_to="Vanity"),
        ],
    )
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
        assert sheet["totals"]["grand_total"] == "100.00"
        assert sheet["totals"]["alternates_total"] == "70.00"
        assert sheet["lines"][1]["alternate_to"] == "Vanity"
        assert sheet["lines"][1]["counted"] is False
        r = await c.patch(f"{LINES}/{alt}", json={"alternate_to": "x" * 200})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][1]["alternate_to"] == "x" * 200
        for bad in ("x" * 201, "a\x00b", ""):
            r = await c.patch(f"{LINES}/{alt}", json={"alternate_to": bad})
            assert r.status_code == 422, bad
        # on a non-alternate line the note is dropped; changing type away clears it
        r = await c.patch(f"{LINES}/{std}", json={"alternate_to": "Nope"})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][0]["alternate_to"] is None
        r = await c.patch(f"{LINES}/{alt}", json={"line_type": "standard"})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][1]["alternate_to"] is None
        assert r.json()["totals"]["grand_total"] == "170.00"


async def test_tax_defaults_by_cost_type(crew: Crew) -> None:
    """AC5: hand-typed (no cost type), material, equipment, other are taxable; labor and
    subcontractor are not; a hand-typed line made through the route is taxable; an explicit flag
    wins."""
    estimate_id, _ = await seed_lines(
        crew,
        [
            _line(cost_type=None),
            _line(cost_type="material"),
            _line(cost_type="equipment"),
            _line(cost_type="other"),
            _line(cost_type="labor"),
            _line(cost_type="subcontractor"),
            _line(cost_type="labor", is_taxable=True),
        ],
    )
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
        assert [x["is_taxable"] for x in sheet["lines"]] == [
            True,
            True,
            True,
            True,
            False,
            False,
            True,
        ]
        r = await c.post(
            f"{ESTIMATES}/{estimate_id}/lines",
            json={
                "description": "By hand",
                "cost_code_id": sheet["lines"][0]["cost_code"]["id"],
                "quantity": "1",
                "unit": "ea",
                "unit_cost": "10.00",
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["lines"][-1]["is_taxable"] is True
        # the user can change it per line
        r = await c.patch(f"{LINES}/{sheet['lines'][0]['id']}", json={"is_taxable": False})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][0]["is_taxable"] is False
        r = await c.patch(f"{LINES}/{sheet['lines'][0]['id']}", json={"is_taxable": None})
        assert r.status_code == 422


async def test_tax_rate_via_header_patch(crew: Crew) -> None:
    """AC5 and AC11: changing the tax rate recomputes the totals; out-of-range is a 422."""
    estimate_id, _ = await seed_lines(crew, [_line(cost_type="material")])
    async with await crew.client("project_manager") as c:
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "999.99"})
        assert r.status_code == 200, r.text
        assert r.json()["tax_rate_pct"] == "999.99"
        t = (await _sheet(c, estimate_id))["totals"]
        assert (t["tax"], t["grand_total"]) == ("999.99", "1099.99")
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "8.25"})
        t = (await _sheet(c, estimate_id))["totals"]
        assert (t["tax"], t["grand_total"]) == ("8.25", "108.25")
        for bad in ("1000.00", "-0.01", "1.005", "abc", "1e2"):
            r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": bad})
            assert r.status_code == 422, bad


async def test_tax_once_at_total(crew: Crew) -> None:
    """AC5: tax is rounded once on the taxable subtotal, not per line."""
    # three taxable lines of 0.05 at 10% would be 0.005 each: 0.01 each if rounded per line
    # (0.03 total) but 0.015 -> 0.02 when rounded once on the 0.15 subtotal.
    estimate_id, _ = await seed_lines(
        crew,
        [_line(unit_cost=Decimal("0.05"), cost_type="material")] * 3,
        tax_rate="10.00",
    )
    async with await crew.client("owner") as c:
        t = (await _sheet(c, estimate_id))["totals"]
    assert t["taxable_subtotal"] == "0.15"
    assert t["tax"] == "0.02"
    assert t["grand_total"] == "0.17"
    assert Decimal(t["grand_total"]) == Decimal(t["price_subtotal"]) + Decimal(t["tax"])


async def test_margin_counted_only(crew: Crew) -> None:
    """AC7: cost, markup and margin cover counted lines only."""
    estimate_id, _ = await seed_lines(
        crew,
        [
            _line(markup_pct=Decimal("25.00")),
            _line(line_type="optional", unit_cost=Decimal("900.00"), markup_pct=Decimal("0.00")),
            _line(line_type="alternate", unit_cost=Decimal("900.00"), markup_pct=Decimal("0.00")),
        ],
    )
    async with await crew.client("owner") as c:
        t = (await _sheet(c, estimate_id))["totals"]
    assert t["cost_total"] == "100.00"
    assert t["markup_total"] == "25.00"
    assert t["price_subtotal"] == "125.00"
    assert t["markup_pct"] == "25.00"
    assert t["margin_pct"] == "20.00"


async def test_only_optional_or_alternate_grand_zero(crew: Crew) -> None:
    """AC11"""
    estimate_id, _ = await seed_lines(
        crew,
        [_line(line_type="optional"), _line(line_type="alternate")],
        tax_rate="8.25",
    )
    async with await crew.client("owner") as c:
        t = (await _sheet(c, estimate_id))["totals"]
    assert (t["grand_total"], t["tax"], t["price_subtotal"]) == ("0.00", "0.00", "0.00")
    assert (t["optional_total"], t["alternates_total"]) == ("100.00", "100.00")


async def test_zero_tax_rate_no_tax(crew: Crew) -> None:
    """AC11"""
    estimate_id, _ = await seed_lines(crew, [_line(cost_type="material")])
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
    assert sheet["estimate"]["tax_rate_pct"] == "0.00"
    assert (sheet["totals"]["tax"], sheet["totals"]["grand_total"]) == ("0.00", "100.00")


async def test_zero_priced_taxable_line_adds_no_tax(crew: Crew) -> None:
    """AC11"""
    estimate_id, _ = await seed_lines(
        crew,
        [_line(unit_cost=Decimal("0.00"), cost_type="material"), _line(cost_type="labor")],
        tax_rate="8.25",
    )
    async with await crew.client("owner") as c:
        t = (await _sheet(c, estimate_id))["totals"]
    assert (t["taxable_subtotal"], t["tax"], t["grand_total"]) == ("0.00", "0.00", "100.00")


async def test_all_money_two_decimals(crew: Crew) -> None:
    """AC11"""
    estimate_id, _ = await seed_lines(
        crew,
        [
            _line(unit_cost=Decimal("19.99"), quantity=Decimal("2.500"), cost_type="material"),
            _line(line_type="allowance", markup_pct=Decimal("12.50")),
            _line(line_type="optional"),
            _line(line_type="alternate"),
        ],
        tax_rate="7.12",
    )
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
    for key, value in sheet["totals"].items():
        assert TWO_DECIMALS.match(value), (key, value)
    for line in sheet["lines"]:
        for key in ("unit_cost", "cost", "markup", "price"):
            assert TWO_DECIMALS.match(line[key]), (key, line[key])


# --- AC8: draft-only, permissions, audit ---------------------------------------------------------


@pytest.mark.parametrize("status", ["sent", "accepted", "superseded"])
async def test_flags_and_tax_409_on_non_draft(crew: Crew, status: str) -> None:
    estimate_id, [line_id] = await seed_lines(crew, [_line(line_type="optional")])
    await crew.db.execute(update(Estimate).where(Estimate.id == estimate_id).values(status=status))
    await crew.db.commit()
    async with await crew.client("owner") as c:
        before = await _sheet(c, estimate_id)
        for patch in ({"line_type": "standard"}, {"is_included": True}, {"is_taxable": False}):
            r = await c.patch(f"{LINES}/{line_id}", json=patch)
            assert r.status_code == 409, (patch, r.text)
            assert r.json()["error"]["code"] == "estimate_locked"
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "5.00"})
        assert r.status_code == 409, r.text
        assert r.json()["error"]["code"] == "estimate_locked"
        assert await _sheet(c, estimate_id) == before


@pytest.mark.parametrize("role", ["office", "field", "client", "sub"])
async def test_office_403_on_flags(crew: Crew, role: str) -> None:
    estimate_id, [line_id] = await seed_lines(crew, [_line(line_type="optional")])
    async with await crew.client(role) as c:
        for patch in ({"line_type": "standard"}, {"is_included": True}, {"is_taxable": False}):
            r = await c.patch(f"{LINES}/{line_id}", json=patch)
            assert r.status_code == 403, (role, patch)
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "5.00"})
        assert r.status_code == 403
        r = await c.get(f"{ESTIMATES}/{estimate_id}/sheet")
        assert r.status_code == (200 if role == "office" else 403)
    row = (
        await crew.db.execute(select(EstimateLine).where(EstimateLine.id == line_id))
    ).scalar_one()
    await crew.db.refresh(row)
    assert (row.line_type, row.is_included, row.is_taxable) == ("optional", False, True)


async def test_flag_change_audited_with_grand_totals(crew: Crew) -> None:
    estimate_id, [line_id] = await seed_lines(
        crew, [_line(line_type="optional", cost_type="material")], tax_rate="10.00"
    )
    async with await crew.client("project_manager") as c:
        r = await c.patch(f"{LINES}/{line_id}", json={"is_included": True})
        assert r.status_code == 200, r.text
        r = await c.patch(f"{LINES}/{line_id}", json={"is_taxable": False})
        assert r.status_code == 200, r.text
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "5.00"})
        assert r.status_code == 200, r.text
    rows = list(
        (
            await crew.db.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == estimate_id)
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        ).scalars()
    )
    updates = [x for x in rows if x.metadata_.get("op") == "line.update"]
    assert len(updates) == 2
    assert updates[0].metadata_["changes"] == {"is_included": [False, True]}
    assert updates[0].metadata_["grand_total"] == ["0.00", "110.00"]
    assert updates[1].metadata_["changes"] == {"is_taxable": [True, False]}
    assert updates[1].metadata_["grand_total"] == ["110.00", "100.00"]
    header = [x for x in rows if x.action == "estimate.updated"][-1]
    assert header.metadata_["changes"] == {"tax_rate_pct": ["10.00", "5.00"]}
    assert header.metadata_["grand_total"] == ["100.00", "100.00"]
    assert header.actor_user_id == crew.users["project_manager"].id


async def test_flag_patch_on_foreign_line_404_unchanged(crew: Crew, other_crew: Crew) -> None:
    """AC9"""
    estimate_id, [line_id] = await seed_lines(crew, [_line(line_type="optional")])
    async with await other_crew.client("owner") as c:
        for patch in ({"line_type": "standard"}, {"is_included": True}, {"is_taxable": False}):
            r = await c.patch(f"{LINES}/{line_id}", json=patch)
            assert r.status_code == 404, (patch, r.text)
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "5.00"})
        assert r.status_code == 404
    async with await crew.client("owner") as c:
        sheet = await _sheet(c, estimate_id)
    assert sheet["lines"][0]["line_type"] == "optional"
    assert sheet["lines"][0]["is_included"] is False
    assert sheet["estimate"]["tax_rate_pct"] == "0.00"


async def test_tax_rounds_half_up_not_half_even(crew: Crew) -> None:
    """AC5: 0.25 taxable at 10% is 0.025, which half-up makes 0.03 (half-even would give 0.02)."""
    estimate_id, _ = await seed_lines(
        crew, [_line(unit_cost=Decimal("0.25"), cost_type="material")], tax_rate="10.00"
    )
    async with await crew.client("owner") as c:
        t = (await _sheet(c, estimate_id))["totals"]
    assert (t["tax"], t["grand_total"]) == ("0.03", "0.28")


async def test_tax_rate_change_audited_with_moving_grand_total(crew: Crew) -> None:
    """AC8: the tax-rate audit row records the grand total before and after a real change."""
    estimate_id, _ = await seed_lines(crew, [_line(cost_type="material")], tax_rate="10.00")
    async with await crew.client("project_manager") as c:
        r = await c.patch(f"{ESTIMATES}/{estimate_id}", json={"tax_rate_pct": "15.00"})
        assert r.status_code == 200, r.text
    rows = list(
        (
            await crew.db.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == estimate_id, AuditLog.action == "estimate.updated")
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        ).scalars()
    )
    # the first row is the setup (0 -> 10); the last is the change under test
    assert rows[-1].metadata_["changes"] == {"tax_rate_pct": ["10.00", "15.00"]}
    assert rows[-1].metadata_["grand_total"] == ["110.00", "115.00"]
