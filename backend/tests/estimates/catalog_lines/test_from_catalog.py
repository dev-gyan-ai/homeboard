"""S2-007 AC1, AC2, AC4, AC5, AC7, AC9: add lines from the catalog, snapshots, errors."""

from decimal import Decimal
from typing import Any

from sqlalchemy import select, update

from app.modules.audit.models import AuditLog
from app.modules.catalog.items import service as items
from app.modules.catalog.items.models import CatalogItem
from app.modules.catalog.items.schemas import CatalogItemUpdate
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from tests.estimates.catalog_lines.kit import make_item, url
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, make_cost_code, make_estimate, new_group


async def _sheet(c: Any, estimate_id: Any) -> dict[str, Any]:
    r = await c.get(f"{ESTIMATES}/{estimate_id}/sheet")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def _count_lines(crew: Crew, estimate_id: Any) -> int:
    rows = await crew.db.execute(
        select(EstimateLine.id).where(EstimateLine.estimate_id == estimate_id)
    )
    return len(list(rows.scalars()))


async def test_adds_lines_copying_item_values(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    a = await make_item(
        crew.db, ctx, code, name="Stud", unit="ea", unit_cost="3.50", default_markup_pct="12.50"
    )
    b = await make_item(crew.db, ctx, code, name="Paint", unit="gal", unit_cost="40")
    estimate_id = await make_estimate(crew.db, ctx, global_markup="20")
    async with await crew.client("project_manager") as c:
        r = await c.post(
            url(estimate_id),
            json={
                "items": [
                    {"catalog_item_id": str(a), "quantity": "2.5"},
                    {"catalog_item_id": str(b)},
                ]
            },
        )
        assert r.status_code == 200, r.text
        out = r.json()
    first, second = out["lines"]
    assert (first["description"], first["unit"], first["unit_cost"]) == ("Stud", "ea", "3.50")
    assert first["quantity"] == "2.500"
    assert first["markup_pct"] == "12.50"
    assert first["is_custom_markup"] is True
    assert first["cost_code"]["id"] == str(code)
    assert first["catalog_item_id"] == str(a)
    # NULL default markup stays NULL and inherits the estimate's global markup
    assert second["quantity"] == "1.000"
    assert second["markup_pct"] is None
    assert second["markup_pct_applied"] == "20.00"
    assert [g["name"] for g in out["groups"]] == ["General"]
    assert out["estimate"]["lock_version"] > 1
    assert out["estimate"]["grand_total"] != "0.00"


async def test_new_group_and_existing_group(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(
            url(estimate_id),
            json={"new_group_name": "Kitchen", "items": [{"catalog_item_id": str(item)}]},
        )
        assert r.status_code == 200, r.text
        group = r.json()["groups"][0]
        assert group["name"] == "Kitchen"
        r = await c.post(
            url(estimate_id),
            json={"group_id": group["id"], "items": [{"catalog_item_id": str(item)}] * 2},
        )
        out = r.json()
        assert [line["group_id"] for line in out["lines"]] == [group["id"]] * 3
        assert [line["position"] for line in out["lines"]] == [0, 1, 2]
        assert len(out["groups"]) == 1
        # both a group and a new group name is a 422
        r = await c.post(
            url(estimate_id),
            json={
                "group_id": group["id"],
                "new_group_name": "X",
                "items": [{"catalog_item_id": str(item)}],
            },
        )
        assert r.status_code == 422


async def test_snapshot_survives_item_edit_and_archive(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx, name="Original", unit_cost="10", default_markup_pct="5")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        before = r.json()["lines"][0]
        await items.update_item(
            crew.db,
            ctx,
            item,
            CatalogItemUpdate.model_validate(
                {"name": "Renamed", "unit_cost": "99.00", "unit": "box", "default_markup_pct": "50"}
            ),
        )
        await items.archive_item(crew.db, ctx, item)
        after = (await _sheet(c, estimate_id))["lines"][0]
        assert after == before
        sources = (await c.get(f"{ESTIMATES}/{estimate_id}/catalog-sources")).json()
        assert sources[0]["item_name"] == "Renamed"
        assert sources[0]["item_archived"] is True
        # an archived item can't be added again
        r = await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        assert r.status_code == 404


async def test_cost_type_copied_and_taxable_default(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    kinds = ["material", "labor", "subcontractor", "equipment", "other"]
    ids = [await make_item(crew.db, ctx, cost_type=k, name=f"I-{k}") for k in kinds]
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(
            url(estimate_id), json={"items": [{"catalog_item_id": str(i)} for i in ids]}
        )
        lines = r.json()["lines"]
    assert [x["cost_type"] for x in lines] == kinds
    assert [x["is_taxable"] for x in lines] == [True, False, False, True, True]
    assert all(x["line_type"] == "standard" for x in lines)


async def test_twenty_items_in_order_one_save(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    ids = [await make_item(crew.db, ctx, code, name=f"Item {n:02d}") for n in range(20)]
    ordered = list(reversed(ids))
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(
            url(estimate_id), json={"items": [{"catalog_item_id": str(i)} for i in ordered]}
        )
        assert r.status_code == 200, r.text
        out = r.json()
    assert [x["catalog_item_id"] for x in out["lines"]] == [str(i) for i in ordered]
    assert out["estimate"]["line_count"] == 20
    # one save: lock_version bumped once, exactly one catalog audit row
    assert out["estimate"]["lock_version"] == 2  # created at 1, one save bumps it once
    rows = (
        await crew.db.execute(
            select(AuditLog).where(
                AuditLog.entity_id == estimate_id, AuditLog.action == "estimate.sheet_changed"
            )
        )
    ).scalars()
    audit = [r for r in rows if r.metadata_["op"] == "line.add_from_catalog"]
    assert len(audit) == 1
    meta = audit[0].metadata_
    assert meta["count"] == 20
    assert meta["items"] == [str(i) for i in ordered]
    assert meta["grand_total"][0] == "0.00"


async def test_over_fifty_items_and_empty_422(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        entry = {"catalog_item_id": str(item)}
        assert (await c.post(url(estimate_id), json={"items": [entry] * 51})).status_code == 422
        assert (await c.post(url(estimate_id), json={"items": []})).status_code == 422
        assert (await c.post(url(estimate_id), json={"items": [entry] * 50})).status_code == 200


async def test_one_invalid_none_added(crew: Crew, other_crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    good = await make_item(crew.db, ctx)
    foreign = await make_item(other_crew.db, await other_crew.ctx("owner"))
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        before = await _sheet(c, estimate_id)
        # foreign item in the middle: 404 naming the item, nothing saved (not even the group)
        r = await c.post(
            url(estimate_id),
            json={
                "new_group_name": "Fresh",
                "items": [
                    {"catalog_item_id": str(good)},
                    {"catalog_item_id": str(foreign)},
                ],
            },
        )
        assert r.status_code == 404
        assert r.json()["error"]["details"][0]["field"] == "body.items[1].catalog_item_id"
        # bad quantity is a 422 from the schema
        for qty in ("-1", "1.0005", "abc", "", "1e3", "\u0661"):
            r = await c.post(
                url(estimate_id),
                json={"items": [{"catalog_item_id": str(good), "quantity": qty}]},
            )
            assert r.status_code == 422, qty
        r = await c.post(
            url(estimate_id), json={"items": [{"catalog_item_id": str(good), "quantity": 1}]}
        )
        assert r.status_code == 422
        r = await c.post(
            url(estimate_id),
            json={"new_group_name": "a\x00b", "items": [{"catalog_item_id": str(good)}]},
        )
        assert r.status_code == 422
        assert await _sheet(c, estimate_id) == before
    assert await _count_lines(crew, estimate_id) == 0


async def test_archived_cost_code_422_nothing_added(crew: Crew) -> None:
    from app.modules.catalog.cost_codes import service as cost_codes

    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    item = await make_item(crew.db, ctx, code)
    estimate_id = await make_estimate(crew.db, ctx)
    await cost_codes.archive_cost_code(crew.db, ctx, code)
    async with await crew.client("owner") as c:
        before = await _sheet(c, estimate_id)
        r = await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "cost_code_archived"
        assert await _sheet(c, estimate_id) == before
    groups = (
        await crew.db.execute(
            select(EstimateGroup.id).where(EstimateGroup.estimate_id == estimate_id)
        )
    ).all()
    assert groups == []


async def test_stale_base_version_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        version = (await _sheet(c, estimate_id))["estimate"]["lock_version"]
        payload = {"items": [{"catalog_item_id": str(item)}], "base_version": version + 5}
        r = await c.post(url(estimate_id), json=payload)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_stale"
        payload["base_version"] = version
        assert (await c.post(url(estimate_id), json=payload)).status_code == 200


async def test_add_to_sent_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    await crew.db.execute(update(Estimate).where(Estimate.id == estimate_id).values(status="sent"))
    await crew.db.commit()
    async with await crew.client("owner") as c:
        r = await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_locked"
    assert await _count_lines(crew, estimate_id) == 0


async def test_foreign_item_or_estimate_404_nothing_saved(crew: Crew, other_crew: Crew) -> None:
    """A's user using B's ids gets 404 and B's rows are unchanged."""
    a_ctx, b_ctx = await crew.ctx("owner"), await other_crew.ctx("owner")
    a_item = await make_item(crew.db, a_ctx)
    b_item = await make_item(other_crew.db, b_ctx)
    a_estimate = await make_estimate(crew.db, a_ctx)
    b_estimate = await make_estimate(other_crew.db, b_ctx)
    b_group = await new_group(other_crew.db, b_ctx, b_estimate)
    async with await crew.client("owner") as c:
        # B's item into A's estimate
        r = await c.post(url(a_estimate), json={"items": [{"catalog_item_id": str(b_item)}]})
        assert r.status_code == 404
        # A's item into B's estimate
        r = await c.post(url(b_estimate), json={"items": [{"catalog_item_id": str(a_item)}]})
        assert r.status_code == 404
        # B's real group id in A's estimate
        r = await c.post(
            url(a_estimate),
            json={"group_id": str(b_group), "items": [{"catalog_item_id": str(a_item)}]},
        )
        assert r.status_code == 404
    for estimate_id, expected in ((a_estimate, 1), (b_estimate, 2)):  # B has its group (+1)
        assert await _count_lines(crew, estimate_id) == 0
        row = (
            await crew.db.execute(select(Estimate.lock_version).where(Estimate.id == estimate_id))
        ).scalar_one()
        assert row == expected
    items_left = (await crew.db.execute(select(CatalogItem.unit_cost))).scalars().all()
    assert all(isinstance(v, Decimal) for v in items_left)
