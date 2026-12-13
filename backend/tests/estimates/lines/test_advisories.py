"""Review round 1 advisories A1-A4: field-located 422s, validated helper inputs, duplicate of an
archived code, bounded reorder lists."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from app.core.errors import BusinessRuleError
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.estimates.lines import service
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, LINES, body, make_cost_code, make_estimate

BASE: dict[str, Any] = {
    "description": "x",
    "quantity": Decimal("1"),
    "unit": "ea",
    "unit_cost": Decimal("1"),
}


async def test_a1_422_points_at_the_field(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        line_id = (await c.post(f"{ESTIMATES}/{estimate_id}/lines", json=body(code))).json()[
            "lines"
        ][0]["id"]
        for field in ("description", "cost_code_id", "quantity", "unit", "unit_cost", "line_type"):
            r = await c.patch(f"{LINES}/{line_id}", json={field: None})
            assert r.status_code == 422, field
            assert [d["field"] for d in r.json()["error"]["details"]] == [f"body.{field}"]
        r = await c.post(f"{ESTIMATES}/{estimate_id}/groups", json={})
        assert r.status_code == 422
        assert [d["field"] for d in r.json()["error"]["details"]] == ["body.name"]


async def test_a2_helpers_validate_inputs(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await make_estimate(crew.db, ctx)
    edit = await service.begin_sheet_edit(crew.db, ctx, estimate_id, base_version=None)
    group_id = await service.ensure_group(crew.db, ctx, edit, group_id=None, new_group_name="G")
    bad_rows: list[dict[str, Any]] = [
        {**BASE, "description": "d" * 301},
        {**BASE, "description": ""},
        {**BASE, "description": "a\x00b"},
        {**BASE, "unit": "u" * 21},
        {**BASE, "line_type": "bogus"},
        {**BASE, "cost_type": "bogus"},
        {**BASE, "quantity": Decimal("1.2345")},
        {**BASE, "quantity": 1.5},
        {**BASE, "unit_cost": Decimal("1.005")},
        {**BASE, "unit_cost": Decimal("-1")},
        {**BASE, "markup_pct": Decimal("1000")},
        {**BASE, "alternate_to": "a" * 201, "line_type": "alternate"},
    ]
    for row in bad_rows:
        with pytest.raises(BusinessRuleError) as err:
            await service.insert_lines(crew.db, ctx, edit, group_id, [row])
        assert err.value.status_code == 422
        assert err.value.details
    for name in ("", "   ", "n" * 121, "a\x00b"):
        with pytest.raises(BusinessRuleError) as err:
            await service.ensure_group(crew.db, ctx, edit, group_id=None, new_group_name=name)
        assert err.value.details
        assert err.value.details[0].field == "new_group_name"
    await crew.db.rollback()


async def test_a3_duplicate_of_archived_code_is_refused(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        line_id = (await c.post(f"{ESTIMATES}/{estimate_id}/lines", json=body(code))).json()[
            "lines"
        ][0]["id"]
        await cost_codes.archive_cost_code(crew.db, ctx, code)
        r = await c.post(f"{LINES}/{line_id}/duplicate", json={})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "cost_code_archived"
        sheet = (await c.get(f"{ESTIMATES}/{estimate_id}/sheet")).json()
        assert len(sheet["lines"]) == 1


async def test_a4_reorder_list_is_bounded(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(
            f"{ESTIMATES}/{estimate_id}/groups/reorder",
            json={"group_ids": [str(uuid4()) for _ in range(101)]},
        )
        assert r.status_code == 422
        assert "group_ids" in r.json()["error"]["details"][0]["field"]
