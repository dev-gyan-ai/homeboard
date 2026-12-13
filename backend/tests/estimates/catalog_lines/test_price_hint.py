"""S2-007 AC3: the "catalog price is now X" hint and the explicit update (never automatic)."""

from typing import Any

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.catalog.items import service as items
from app.modules.catalog.items.schemas import CatalogItemUpdate
from tests.estimates.catalog_lines.kit import apply_url, make_item, sources_url, url
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import body, make_cost_code, make_estimate


async def _price(crew: Crew, item: Any, value: str) -> None:
    await items.update_item(
        crew.db,
        await crew.ctx("owner"),
        item,
        CatalogItemUpdate.model_validate({"unit_cost": value}),
    )


async def test_price_hint_and_apply(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    item = await make_item(
        crew.db, ctx, code, name="Stud", unit_cost="10.00", default_markup_pct="10"
    )
    other = await make_item(crew.db, ctx, code, name="Nail", unit_cost="1.00")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("project_manager") as c:
        sheet = (
            await c.post(
                url(estimate_id),
                json={
                    "items": [
                        {"catalog_item_id": str(item), "quantity": "3"},
                        {"catalog_item_id": str(other)},
                    ]
                },
            )
        ).json()
        stud, nail = sheet["lines"]
        hand = (await c.post(f"/api/v1/estimates/{estimate_id}/lines", json=body(code))).json()
        sources = (await c.get(sources_url(estimate_id))).json()
        assert [s["price_differs"] for s in sources] == [False, False]  # hand line absent
        assert len(sources) == 2
        await _price(crew, item, "12.50")
        sources = (await c.get(sources_url(estimate_id))).json()
        by_line = {s["line_id"]: s for s in sources}
        assert by_line[stud["id"]]["price_differs"] is True
        assert by_line[stud["id"]]["catalog_unit_cost"] == "12.50"
        assert by_line[nail["id"]]["price_differs"] is False
        # no automatic update
        unchanged = (await c.get(f"/api/v1/estimates/{estimate_id}/sheet")).json()
        assert unchanged["lines"][0]["unit_cost"] == "10.00"
        assert unchanged["totals"] == hand["totals"]
        version = unchanged["estimate"]["lock_version"]
        r = await c.post(apply_url(stud["id"]), json={"base_version": version})
        assert r.status_code == 200, r.text
        out = r.json()
    new_stud = next(x for x in out["lines"] if x["id"] == stud["id"])
    assert new_stud["unit_cost"] == "12.50"
    assert new_stud["description"] == "Stud"
    assert new_stud["markup_pct"] == "10.00"
    assert new_stud["quantity"] == "3.000"
    assert new_stud["price"] == "41.25"  # 3 x 12.50 = 37.50 + 10%
    assert next(x for x in out["lines"] if x["id"] == nail["id"]) == nail
    assert out["estimate"]["lock_version"] == version + 1
    assert out["estimate"]["grand_total"] != unchanged["estimate"]["grand_total"]
    rows = (
        await crew.db.execute(
            select(AuditLog).where(
                AuditLog.entity_id == estimate_id, AuditLog.action == "estimate.sheet_changed"
            )
        )
    ).scalars()
    audit = [r for r in rows if r.metadata_["op"] == "line.apply_catalog_price"]
    assert len(audit) == 1
    assert audit[0].metadata_["unit_cost"] == ["10.00", "12.50"]
    assert audit[0].metadata_["line_id"] == stud["id"]
    assert audit[0].metadata_["grand_total"][0] != audit[0].metadata_["grand_total"][1]
    async with await crew.client("owner") as c:
        again = (await c.get(sources_url(estimate_id))).json()
        assert [s["price_differs"] for s in again] == [False, False]
        # applying again changes nothing (no version bump)
        r = await c.post(apply_url(stud["id"]), json={})
        assert r.status_code == 200
        assert r.json()["estimate"]["lock_version"] == version + 1


async def test_apply_on_archived_item_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx, unit_cost="10.00")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        line = (
            await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        ).json()["lines"][0]
        await _price(crew, item, "11.00")
        await items.archive_item(crew.db, ctx, item)
        r = await c.post(apply_url(line["id"]), json={})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "item_archived"
        assert (await c.get(f"/api/v1/estimates/{estimate_id}/sheet")).json()["lines"][0][
            "unit_cost"
        ] == "10.00"


async def test_apply_on_hand_typed_line_422(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        sheet = (await c.post(f"/api/v1/estimates/{estimate_id}/lines", json=body(code))).json()
        r = await c.post(apply_url(sheet["lines"][0]["id"]), json={})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "no_catalog_item"
        assert (await c.get(sources_url(estimate_id))).json() == []


async def test_apply_stale_base_version_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx, unit_cost="10.00")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        out = (
            await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        ).json()
        await _price(crew, item, "11.00")
        r = await c.post(
            apply_url(out["lines"][0]["id"]),
            json={"base_version": out["estimate"]["lock_version"] + 3},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_stale"
