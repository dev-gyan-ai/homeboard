"""S2-010 AC5: a template's groups and lines edit with the same rules and totals as an estimate
sheet; the template has no status or version of the estimate kind."""

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.ids import uuid7
from app.modules.estimates.lines.models import EstimateLine
from app.modules.estimates.templates.models import EstimateTemplateGroup, EstimateTemplateLine
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import body, make_cost_code, make_estimate
from tests.estimates.templates.kit import (
    T_GROUPS,
    T_LINES,
    TEMPLATES,
    archive_code,
    save_template,
    seeded_template,
)


@pytest.fixture
async def empty(crew: Crew) -> dict[str, Any]:
    """An empty template with 10% markup and 5% tax, plus a cost code (key `code`)."""
    ctx = await crew.ctx("owner")
    estimate_id = await make_estimate(crew.db, ctx, global_markup="10.00", tax_rate="5.00")
    template = await save_template(crew, estimate_id, "Blank")
    template["code"] = await make_cost_code(crew.db, ctx)
    return template


async def test_add_update_delete_duplicate_move_reorder_with_totals(
    crew: Crew, empty: dict[str, Any]
) -> None:
    tid, code = empty["id"], empty["code"]
    async with await crew.client("project_manager") as c:
        r = await c.post(f"{TEMPLATES}/{tid}/groups", json={"name": "Demo"})
        assert r.status_code == 200, r.text
        demo = r.json()["groups"][0]["id"]
        r = await c.post(f"{TEMPLATES}/{tid}/groups", json={"name": "Framing"})
        framing = r.json()["groups"][1]["id"]

        # 2 x 100.00 = 200.00 cost; 10% markup = 220.00; 5% tax = 231.00
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code, quantity="2", group_id=demo))
        assert r.status_code == 200, r.text
        sheet = r.json()
        line = sheet["lines"][0]
        assert line["price"] == "220.00"
        assert sheet["groups"][0]["totals"]["price"] == "220.00"
        assert sheet["totals"]["grand_total"] == "231.00"
        assert sheet["template"]["grand_total"] == "231.00"
        assert sheet["template"]["line_count"] == 1
        assert sheet["template"]["lock_version"] == 4  # saved (1), two groups, one line

        # no group: goes to "General", created once
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code, description="Loose"))
        names = [g["name"] for g in r.json()["groups"]]
        assert names == ["Demo", "Framing", "General"]
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code, description="Loose 2"))
        assert [g["name"] for g in r.json()["groups"]].count("General") == 1

        # update: quantity and markup override
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"quantity": "3", "markup_pct": "0"})
        assert r.status_code == 200, r.text
        updated = next(x for x in r.json()["lines"] if x["id"] == line["id"])
        assert updated["quantity"] == "3.000"
        assert updated["price"] == "300.00"
        assert updated["is_custom_markup"] is True
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"markup_pct": None})
        again = next(x for x in r.json()["lines"] if x["id"] == line["id"])
        assert again["is_custom_markup"] is False
        assert again["price"] == "330.00"

        # duplicate lands right after the source
        r = await c.post(f"{T_LINES}/{line['id']}/duplicate", json={})
        in_demo = [x for x in r.json()["lines"] if x["group_id"] == demo]
        assert [x["position"] for x in in_demo] == [0, 1]
        assert in_demo[0]["id"] == line["id"]
        copy_id = in_demo[1]["id"]
        assert r.json()["template"]["line_count"] == 4

        # move the copy to Framing slot 0
        r = await c.post(f"{T_LINES}/{copy_id}/move", json={"group_id": framing, "position": 0})
        assert r.status_code == 200, r.text
        moved = next(x for x in r.json()["lines"] if x["id"] == copy_id)
        assert moved["group_id"] == framing
        assert moved["position"] == 0

        # reorder groups
        order = [g["id"] for g in r.json()["groups"]]
        r = await c.post(
            f"{TEMPLATES}/{tid}/groups/reorder", json={"group_ids": list(reversed(order))}
        )
        assert [g["id"] for g in r.json()["groups"]] == list(reversed(order))
        assert r.json()["groups"][0]["position"] == 0

        # rename a group, delete a line, delete a group (and its lines)
        r = await c.patch(f"{T_GROUPS}/{demo}", json={"name": "Demolition"})
        assert next(g for g in r.json()["groups"] if g["id"] == demo)["name"] == "Demolition"
        r = await c.delete(f"{T_LINES}/{copy_id}")
        assert r.status_code == 200
        assert r.json()["template"]["line_count"] == 3
        before = r.json()["template"]["lock_version"]
        r = await c.delete(f"{T_GROUPS}/{demo}")
        assert r.status_code == 200
        assert demo not in [g["id"] for g in r.json()["groups"]]
        assert r.json()["template"]["lock_version"] == before + 1
        assert r.json()["template"]["line_count"] == 2
        total = r.json()["totals"]["grand_total"]
        assert r.json()["template"]["grand_total"] == total
        # a re-read agrees with the stored total
        assert (await c.get(f"{TEMPLATES}/{tid}")).json()["grand_total"] == total


async def test_money_rounding_half_up(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    async with await crew.client("owner") as c:
        await c.patch(f"{TEMPLATES}/{tid}", json={"global_markup_pct": "0", "tax_rate_pct": "0"})
        r = await c.post(
            f"{TEMPLATES}/{tid}/lines",
            json=body(code, quantity="1.005", unit_cost="1.00", markup_pct="0"),
        )
        assert r.json()["lines"][0]["cost"] == "1.01"  # 1.005 rounds half up
        assert r.json()["totals"]["grand_total"] == "1.01"


async def test_no_op_edits_do_not_bump_version_or_audit(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code))
        line = r.json()["lines"][0]
        version = r.json()["template"]["lock_version"]
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"description": line["description"]})
        assert r.json()["template"]["lock_version"] == version
        r = await c.post(
            f"{T_LINES}/{line['id']}/move", json={"group_id": line["group_id"], "position": 0}
        )
        assert r.json()["template"]["lock_version"] == version
        r = await c.patch(f"{TEMPLATES}/{tid}", json={})
        assert r.json()["template"]["lock_version"] == version


async def test_template_edit_does_not_change_started_estimates(crew: Crew) -> None:
    template, code = await seeded_template(crew, "Isolated")
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        started = (
            await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        ).json()
        before = (await c.get(f"/api/v1/estimates/{started['id']}/sheet")).json()
        sheet = (await c.get(f"{TEMPLATES}/{template['id']}/sheet")).json()
        # edit every kind of thing in the template
        await c.patch(f"{T_LINES}/{sheet['lines'][0]['id']}", json={"quantity": "99"})
        await c.delete(f"{T_LINES}/{sheet['lines'][1]['id']}")
        await c.delete(f"{T_GROUPS}/{sheet['groups'][1]['id']}")
        await c.patch(f"{TEMPLATES}/{template['id']}", json={"global_markup_pct": "50"})
        await c.delete(f"{TEMPLATES}/{template['id']}")
        after = (await c.get(f"/api/v1/estimates/{started['id']}/sheet")).json()
    assert after == before
    assert (
        await crew.db.scalar(
            select(func.count())
            .select_from(EstimateLine)
            .where(EstimateLine.estimate_id == started["id"])
        )
        == 4
    )
    assert code


async def test_stale_409(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    async with await crew.client("owner") as c:
        version = (await c.get(f"{TEMPLATES}/{tid}")).json()["lock_version"]
        ok = await c.post(f"{TEMPLATES}/{tid}/groups", json={"name": "A", "base_version": version})
        assert ok.status_code == 200
        for method, url, payload in (
            ("POST", f"{TEMPLATES}/{tid}/groups", {"name": "B", "base_version": version}),
            ("POST", f"{TEMPLATES}/{tid}/lines", {**body(code), "base_version": version}),
            ("PATCH", f"{TEMPLATES}/{tid}", {"name": "Z", "base_version": version}),
            (
                "POST",
                f"{TEMPLATES}/{tid}/groups/reorder",
                {"group_ids": [], "base_version": version},
            ),
        ):
            r = await c.request(method, url, json=payload)
            assert r.status_code == 409, (url, r.text)
            assert r.json()["error"]["code"] == "template_stale"
        line = (await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code))).json()["lines"][0]
        r = await c.delete(f"{T_LINES}/{line['id']}", params={"base_version": version})
        assert r.status_code == 409
        r = await c.delete(f"{T_LINES}/{line['id']}", params={"base_version": 0})
        assert r.status_code == 422
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"quantity": "2", "base_version": 1})
        assert r.status_code == 409


async def test_foreign_ids_404(crew: Crew, other_crew: Crew, empty: dict[str, Any]) -> None:
    mine = empty
    theirs, their_code = await seeded_template(other_crew, "Theirs")
    their_sheet_group = (
        await other_crew.db.scalars(
            select(EstimateTemplateGroup.id).where(
                EstimateTemplateGroup.template_id == theirs["id"]
            )
        )
    ).first()
    their_line = (
        await other_crew.db.scalars(
            select(EstimateTemplateLine.id).where(EstimateTemplateLine.template_id == theirs["id"])
        )
    ).first()
    my_group_id = uuid7()
    async with await crew.client("owner") as c:
        g = await c.post(f"{TEMPLATES}/{mine['id']}/groups", json={"name": "Mine"})
        my_group_id = g.json()["groups"][0]["id"]
        my_line = (await c.post(f"{TEMPLATES}/{mine['id']}/lines", json=body(mine["code"]))).json()[
            "lines"
        ][0]["id"]

        tid = theirs["id"]
        for method, url, payload in (
            ("GET", f"{TEMPLATES}/{tid}", None),
            ("GET", f"{TEMPLATES}/{tid}/sheet", None),
            ("PATCH", f"{TEMPLATES}/{tid}", {"name": "Hacked"}),
            ("DELETE", f"{TEMPLATES}/{tid}", None),
            ("POST", f"{TEMPLATES}/{tid}/groups", {"name": "X"}),
            ("POST", f"{TEMPLATES}/{tid}/groups/reorder", {"group_ids": []}),
            ("POST", f"{TEMPLATES}/{tid}/lines", body(mine["code"])),
            ("PATCH", f"{T_GROUPS}/{their_sheet_group}", {"name": "X"}),
            ("DELETE", f"{T_GROUPS}/{their_sheet_group}", None),
            ("PATCH", f"{T_LINES}/{their_line}", {"quantity": "2"}),
            ("DELETE", f"{T_LINES}/{their_line}", None),
            ("POST", f"{T_LINES}/{their_line}/duplicate", {}),
            ("POST", f"{T_LINES}/{their_line}/move", {"group_id": my_group_id, "position": 0}),
            # my line into their group, and my line addressed through their template
            (
                "POST",
                f"{T_LINES}/{my_line}/move",
                {"group_id": str(their_sheet_group), "position": 0},
            ),
            (
                "POST",
                f"{TEMPLATES}/{mine['id']}/lines",
                {**body(mine["code"]), "group_id": str(their_sheet_group)},
            ),
            # a foreign cost code on my template
            ("POST", f"{TEMPLATES}/{mine['id']}/lines", body(their_code)),
            ("POST", f"{TEMPLATES}/{mine['id']}/groups", {"cost_code_id": str(their_code)}),
            ("PATCH", f"{T_LINES}/{my_line}", {"cost_code_id": str(their_code)}),
        ):
            r = await c.request(method, url, json=payload)
            assert r.status_code == 404, (method, url, r.status_code, r.text)
    # nothing of theirs changed
    for model, rid in (
        (EstimateTemplateGroup, their_sheet_group),
        (EstimateTemplateLine, their_line),
    ):
        assert await other_crew.db.get(model, rid) is not None
    their = await other_crew.db.scalar(
        select(func.count())
        .select_from(EstimateTemplateLine)
        .where(EstimateTemplateLine.template_id == theirs["id"])
    )
    assert their == 4


async def test_content_validation_is_422_never_500(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    async with await crew.client("owner") as c:
        bad_lines: list[dict[str, Any]] = [
            body(code, quantity="1e3"),
            body(code, quantity="-1"),
            body(code, quantity="1000000000"),
            body(code, quantity="٣"),
            body(code, quantity=3),
            body(code, unit_cost="1e2"),
            body(code, unit_cost="12345678901234.00"),
            body(code, unit_cost=100),
            body(code, markup_pct="1000"),
            body(code, description=""),
            body(code, description="x" * 301),
            body(code, description="nul\x00"),
            body(code, unit="u" * 21),
            body(code, line_type="bogus"),
            body(code, is_included="yes"),
            body(code, alternate_to="a" * 201),
            body(code, base_version=True),
            body(code, base_version=1.5),
            {k: v for k, v in body(code).items() if k != "cost_code_id"},
            body("not-a-uuid"),
        ]
        for payload in bad_lines:
            r = await c.post(f"{TEMPLATES}/{tid}/lines", json=payload)
            assert r.status_code == 422, (payload, r.status_code)
        for payload in ({}, {"name": ""}, {"name": "x" * 121}, {"name": "a\x00"}, {"name": 5}):
            r = await c.post(f"{TEMPLATES}/{tid}/groups", json=payload)
            assert r.status_code == 422, payload
        r = await c.post(f"{TEMPLATES}/{tid}/groups/reorder", json={"group_ids": [str(uuid4())]})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_group_order"
        # nothing was written by any of the failures
        count = await crew.db.scalar(
            select(func.count())
            .select_from(EstimateTemplateLine)
            .where(EstimateTemplateLine.template_id == tid)
        )
        assert count == 0


async def test_archived_cost_code_rules(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    ctx = await crew.ctx("owner")
    async with await crew.client("owner") as c:
        line = (await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code))).json()["lines"][0]
    await archive_code(crew.db, ctx, code)
    other = await make_cost_code(crew.db, ctx)
    async with await crew.client("owner") as c:
        # a new line with an archived code is refused; the existing line keeps it
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code))
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "cost_code_archived"
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"quantity": "4"})
        assert r.status_code == 200
        assert r.json()["lines"][0]["cost_code"]["archived"] is True
        r = await c.post(f"{T_LINES}/{line['id']}/duplicate", json={})
        assert r.status_code == 422
        r = await c.patch(f"{T_LINES}/{line['id']}", json={"cost_code_id": str(other)})
        assert r.status_code == 200
        r = await c.post(f"{TEMPLATES}/{tid}/groups", json={"cost_code_id": str(code)})
        assert r.status_code == 422
        r = await c.post(f"{TEMPLATES}/{tid}/groups", json={"cost_code_id": str(other)})
        assert r.status_code == 200
        assert r.json()["groups"][-1]["name"].endswith("Test code")
        assert r.json()["groups"][-1]["cost_code_id"] == str(other)


async def test_group_and_line_limits(crew: Crew, empty: dict[str, Any]) -> None:
    tid, code = empty["id"], empty["code"]
    org = crew.org_id
    await crew.db.execute(
        EstimateTemplateGroup.__table__.insert(),
        [
            {
                "id": uuid7(),
                "organization_id": org,
                "template_id": tid,
                "name": f"G{i}",
                "position": i,
            }
            for i in range(100)
        ],
    )
    await crew.db.commit()
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{tid}/groups", json={"name": "One too many"})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "too_many_groups"
        r = await c.post(f"{TEMPLATES}/{tid}/lines", json=body(code))
        assert r.status_code == 422  # "General" would be the 101st group
