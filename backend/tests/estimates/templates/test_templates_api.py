"""S2-010 AC1, AC2, AC11 through the real routes: save as template, list, rename, archive."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import CheckConstraint, func, select, update

from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.fields import GROUP_VALUE_FIELDS, LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_estimate
from tests.estimates.templates.kit import (
    TEMPLATES,
    build_rich_estimate,
    line_values,
    save_template,
    seeded_template,
)


async def test_save_as_template_copies_everything(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id, _ = await build_rich_estimate(crew.db, ctx)
    out = await save_template(crew, estimate_id, "Kitchen", description="  Mid-range kitchen  ")
    assert out["name"] == "Kitchen"
    assert out["description"] == "Mid-range kitchen"
    assert out["global_markup_pct"] == "10.00"
    assert out["tax_rate_pct"] == "7.50"
    assert out["line_count"] == 4
    estimate = await crew.db.get(Estimate, estimate_id)
    assert estimate is not None
    assert out["grand_total"] == f"{estimate.grand_total:.2f}"  # same engine, same total

    groups = (
        (
            await crew.db.execute(
                select(EstimateGroup)
                .where(EstimateGroup.estimate_id == estimate_id)
                .order_by(EstimateGroup.position)
            )
        )
        .scalars()
        .all()
    )
    t_groups = (
        (
            await crew.db.execute(
                select(EstimateTemplateGroup)
                .where(EstimateTemplateGroup.template_id == out["id"])
                .order_by(EstimateTemplateGroup.position)
            )
        )
        .scalars()
        .all()
    )
    assert [g.name for g in t_groups] == ["Demolition", "Framing"]
    for source, copy in zip(groups, t_groups, strict=True):
        assert copy.position == source.position
        for field in GROUP_VALUE_FIELDS:
            assert getattr(copy, field) == getattr(source, field), field

    by_group = {g.id: t.id for g, t in zip(groups, t_groups, strict=True)}
    lines = (
        (
            await crew.db.execute(
                select(EstimateLine)
                .where(EstimateLine.estimate_id == estimate_id)
                .order_by(EstimateLine.group_id, EstimateLine.position)
            )
        )
        .scalars()
        .all()
    )
    t_lines = (
        (
            await crew.db.execute(
                select(EstimateTemplateLine)
                .where(EstimateTemplateLine.template_id == out["id"])
                .order_by(EstimateTemplateLine.group_id, EstimateTemplateLine.position)
            )
        )
        .scalars()
        .all()
    )
    assert len(t_lines) == len(lines) == 4
    source_by_key = {(by_group[r.group_id], r.position): r for r in lines}
    for copy in t_lines:
        source = source_by_key[(copy.group_id, copy.position)]
        for field in LINE_VALUE_FIELDS:
            assert getattr(copy, field) == getattr(source, field), field
    # Every copied field held a non-default value somewhere, so a field left out would show.
    defaults = {
        "cost_code_id": None,
        "markup_pct": None,
        "line_type": "standard",
        "is_included": False,
        "is_taxable": True,
        "alternate_to": None,
        "cost_type": None,
        "catalog_item_id": None,
    }
    for field, default in defaults.items():
        assert any(getattr(r, field) != default for r in t_lines), field
    assert line_values(t_lines[0]).keys() == set(LINE_VALUE_FIELDS)


async def test_from_accepted_estimate(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id, _ = await build_rich_estimate(crew.db, ctx)
    await crew.db.execute(
        update(Estimate).where(Estimate.id == estimate_id).values(status="accepted")
    )
    await crew.db.commit()
    out = await save_template(crew, estimate_id, "From accepted")
    assert out["line_count"] == 4
    assert out["editable"] is True


def test_no_owner_status_version_columns() -> None:
    forbidden = {
        "lead_id",
        "project_id",
        "origin_lead_id",
        "status",
        "version",
        "chain_id",
        "is_latest",
        "client_id",
        "contact_id",
        "sent_at",
        "accepted_at",
        "owner_id",
        "owner_type",
    }
    for model in (EstimateTemplate, EstimateTemplateGroup, EstimateTemplateLine):
        assert not forbidden & set(model.__table__.c.keys()), model.__tablename__


def test_template_line_columns_mirror_estimate_lines() -> None:
    for field in LINE_VALUE_FIELDS:
        a = EstimateLine.__table__.c[field]
        b = EstimateTemplateLine.__table__.c[field]
        assert repr(a.type) == repr(b.type), field
        assert a.nullable == b.nullable, field

    def checks(table: Any) -> set[str]:
        return {str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)}

    assert checks(EstimateLine.__table__) == checks(EstimateTemplateLine.__table__)


async def test_name_unique_case_insensitive_active_only(crew: Crew) -> None:
    estimate_id = await make_estimate(crew.db, await crew.ctx("owner"))
    first = await save_template(crew, estimate_id, "Kitchen")
    async with await crew.client("owner") as c:
        r = await c.post(
            f"{TEMPLATES}/from-estimate", json={"estimate_id": str(estimate_id), "name": "KITCHEN "}
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "template_name_taken"
        assert r.json()["error"]["details"][0]["field"] == "body.name"
        assert (await c.delete(f"{TEMPLATES}/{first['id']}")).status_code == 204
        r = await c.post(
            f"{TEMPLATES}/from-estimate", json={"estimate_id": str(estimate_id), "name": "kitchen"}
        )
        assert r.status_code == 201  # the archived one no longer holds the name
    count = await crew.db.scalar(
        select(func.count())
        .select_from(EstimateTemplate)
        .where(EstimateTemplate.organization_id == crew.org_id)
    )
    assert count == 2


async def test_duplicate_name_422_field(crew: Crew) -> None:
    estimate_id = await make_estimate(crew.db, await crew.ctx("owner"))
    await save_template(crew, estimate_id, "Bath")
    async with await crew.client("project_manager") as c:
        r = await c.post(
            f"{TEMPLATES}/from-estimate", json={"estimate_id": str(estimate_id), "name": "bath"}
        )
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["details"][0]["field"] == "body.name"


async def test_save_empty_estimate_total_zero(crew: Crew) -> None:
    estimate_id = await make_estimate(crew.db, await crew.ctx("owner"))
    out = await save_template(crew, estimate_id, "Empty")
    assert out["grand_total"] == "0.00"
    assert out["line_count"] == 0
    async with await crew.client("owner") as c:
        sheet = (await c.get(f"{TEMPLATES}/{out['id']}/sheet")).json()
    assert sheet["groups"] == []
    assert sheet["lines"] == []
    assert sheet["totals"]["grand_total"] == "0.00"


async def test_save_foreign_estimate_404(crew: Crew, other_crew: Crew) -> None:
    foreign = await make_estimate(other_crew.db, await other_crew.ctx("owner"))
    async with await crew.client("owner") as c:
        r = await c.post(
            f"{TEMPLATES}/from-estimate", json={"estimate_id": str(foreign), "name": "Stolen"}
        )
        assert r.status_code == 404
        assert (await c.get(f"{TEMPLATES}")).json()["items"] == []
        r = await c.post(
            f"{TEMPLATES}/from-estimate", json={"estimate_id": str(uuid4()), "name": "Nothing"}
        )
        assert r.status_code == 404
    assert (
        await crew.db.scalar(
            select(func.count())
            .select_from(EstimateTemplate)
            .where(EstimateTemplate.organization_id.in_([crew.org_id, other_crew.org_id]))
        )
        == 0
    )


async def test_save_input_edge_cases_are_422(crew: Crew) -> None:
    estimate_id = str(await make_estimate(crew.db, await crew.ctx("owner")))
    bad: list[dict[str, Any]] = [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 121},
        {"name": "Nul\x00name"},
        {"name": "Line\nbreak"},
        {"name": 5},
        {"name": "ok", "description": "d" * 501},
        {"name": "ok", "description": "bad\x00"},
        {"name": "ok", "description": 7},
        {"estimate_id": "not-a-uuid", "name": "ok"},
    ]
    async with await crew.client("owner") as c:
        for extra in bad:
            payload = {"estimate_id": estimate_id, **extra}
            r = await c.post(f"{TEMPLATES}/from-estimate", json=payload)
            assert r.status_code == 422, (extra, r.status_code)
        r = await c.post(f"{TEMPLATES}/from-estimate", json={"name": "No estimate"})
        assert r.status_code == 422
        ok = await c.post(
            f"{TEMPLATES}/from-estimate",
            json={"estimate_id": estimate_id, "name": "é" * 120, "description": "d" * 500},
        )
        assert ok.status_code == 201


async def test_list_sorted_search_total(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id, _ = await build_rich_estimate(crew.db, ctx)
    empty_id = await make_estimate(crew.db, ctx)
    await save_template(crew, estimate_id, "bath remodel")
    await save_template(crew, empty_id, "Addition")
    await save_template(crew, estimate_id, "Kitchen 100% (new)")
    async with await crew.client("office") as c:
        r = await c.get(TEMPLATES)
        assert r.status_code == 200
        items = r.json()["items"]
        assert [i["name"] for i in items] == ["Addition", "bath remodel", "Kitchen 100% (new)"]
        assert items[0]["line_count"] == 0
        assert items[0]["grand_total"] == "0.00"
        assert items[1]["line_count"] == 4
        estimate = await crew.db.get(Estimate, estimate_id)
        assert estimate is not None
        assert items[1]["grand_total"] == f"{estimate.grand_total:.2f}"
        assert items[1]["editable"] is False  # office is read-only

        assert [
            i["name"] for i in (await c.get(TEMPLATES, params={"q": "REMODEL"})).json()["items"]
        ] == ["bath remodel"]
        # wildcards in the search text are literal
        assert [
            i["name"] for i in (await c.get(TEMPLATES, params={"q": "100%"})).json()["items"]
        ] == ["Kitchen 100% (new)"]
        assert (await c.get(TEMPLATES, params={"q": "%"})).json()["items"][0]["name"] == (
            "Kitchen 100% (new)"
        )
        assert (await c.get(TEMPLATES, params={"q": "_"})).json()["items"] == []
        assert (await c.get(TEMPLATES, params={"q": "zzz"})).json()["items"] == []

        first = (await c.get(TEMPLATES, params={"limit": 2})).json()
        assert [i["name"] for i in first["items"]] == ["Addition", "bath remodel"]
        assert first["next_cursor"]
        rest = (await c.get(TEMPLATES, params={"limit": 2, "cursor": first["next_cursor"]})).json()
        assert [i["name"] for i in rest["items"]] == ["Kitchen 100% (new)"]
        assert rest["next_cursor"] is None


async def test_list_input_edge_cases_are_422(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        for params in (
            {"cursor": "!!!"},
            {"cursor": "e30"},  # {} is not a list
            {"cursor": "WyJhIl0"},  # one value, wrong length
            {"q": "nul\x00"},
            {"q": "x" * 101},
            {"limit": 0},
            {"limit": 101},
            {"limit": "abc"},
        ):
            r = await c.get(TEMPLATES, params=params)
            assert r.status_code == 422, (params, r.status_code)
        # a well-formed cursor with a bad uuid half and one with NUL inside
        import base64
        import json

        def cursor(values: list[Any]) -> str:
            return base64.urlsafe_b64encode(json.dumps(values).encode()).decode().rstrip("=")

        for values in (["a", "not-a-uuid"], [5, str(uuid4())], ["a\x00", str(uuid4())]):
            r = await c.get(TEMPLATES, params={"cursor": cursor(values)})
            assert r.status_code == 422, values


async def test_rename_describe_archive(crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Original")
    other, _ = await seeded_template(crew, "Taken")
    tid = template["id"]
    async with await crew.client("project_manager") as c:
        r = await c.patch(
            f"{TEMPLATES}/{tid}",
            json={"name": " Renamed ", "description": "New text", "base_version": 1},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["template"]["name"] == "Renamed"
        assert body["template"]["description"] == "New text"
        assert body["template"]["lock_version"] == 2
        assert len(body["lines"]) == 4  # PATCH returns the sheet

        r = await c.patch(f"{TEMPLATES}/{tid}", json={"description": None})
        assert r.json()["template"]["description"] is None
        r = await c.patch(f"{TEMPLATES}/{tid}", json={"description": ""})
        assert r.json()["template"]["description"] is None

        # percent change recomputes the total
        before = (await c.get(f"{TEMPLATES}/{tid}")).json()["grand_total"]
        r = await c.patch(
            f"{TEMPLATES}/{tid}", json={"global_markup_pct": "0", "tax_rate_pct": "0"}
        )
        assert r.status_code == 200
        after = r.json()["template"]["grand_total"]
        assert Decimal(after) < Decimal(before)
        assert r.json()["totals"]["grand_total"] == after

        r = await c.patch(f"{TEMPLATES}/{tid}", json={"name": "taken"})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "template_name_taken"
        assert r.json()["error"]["details"][0]["field"] == "body.name"
        for bad in (
            {"name": None},
            {"name": ""},
            {"name": "x" * 121},
            {"name": "a\x00"},
            {"description": "d" * 501},
            {"global_markup_pct": "1e5"},
            {"global_markup_pct": "1000"},
            {"tax_rate_pct": "-1"},
            {"tax_rate_pct": "١٢"},
            {"tax_rate_pct": 5},
            {"base_version": 0},
            {"base_version": 2**40},
        ):
            r = await c.patch(f"{TEMPLATES}/{tid}", json=bad)
            assert r.status_code == 422, (bad, r.status_code)
        # renaming to its own name (any case) is not a conflict
        assert (await c.patch(f"{TEMPLATES}/{tid}", json={"name": "RENAMED"})).status_code == 200

        assert (await c.delete(f"{TEMPLATES}/{tid}")).status_code == 204
        assert (await c.get(f"{TEMPLATES}/{tid}")).status_code == 404
        assert (await c.get(f"{TEMPLATES}/{tid}/sheet")).status_code == 404
        assert (await c.patch(f"{TEMPLATES}/{tid}", json={"name": "Again"})).status_code == 404
        assert (await c.delete(f"{TEMPLATES}/{tid}")).status_code == 404
        assert [i["id"] for i in (await c.get(TEMPLATES)).json()["items"]] == [other["id"]]
    row = await crew.db.get(EstimateTemplate, tid, populate_existing=True)
    assert row is not None
    assert row.deleted_at is not None
    assert (
        await crew.db.scalar(
            select(func.count())
            .select_from(EstimateTemplateLine)
            .where(EstimateTemplateLine.template_id == row.id)
        )
        == 4
    )
