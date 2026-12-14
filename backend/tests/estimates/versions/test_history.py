"""S2-009 AC5 (past versions keep their totals), AC6 (signed delta), AC12 (v1, 50 versions)."""

from decimal import Decimal
from uuid import UUID

from app.modules.catalog.items import service as items
from app.modules.catalog.items.schemas import CatalogItemUpdate
from app.modules.estimates.header import service as header
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.versions import service as versions
from tests.estimates.catalog_lines.kit import apply_url, make_item
from tests.estimates.catalog_lines.kit import url as catalog_url
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code, make_estimate, new_line
from tests.estimates.versions.kit import BASE, draft_with_lines, sent_estimate, set_unit_cost


async def test_past_version_totals_unchanged_after_editing_the_new_draft(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        before = (await c.get(f"{BASE}/{v1}")).json()
        sheet_before = (await c.get(f"{BASE}/{v1}/sheet")).json()
        v2 = (await c.post(f"{BASE}/{v1}/new-version", json={})).json()
        await set_unit_cost(crew.db, ctx, UUID(v2["id"]), "999.00")
        edited = (await c.get(f"{BASE}/{v2['id']}")).json()
        assert edited["grand_total"] != before["grand_total"]
        after = (await c.get(f"{BASE}/{v1}")).json()
        sheet_after = (await c.get(f"{BASE}/{v1}/sheet")).json()
        versions_out = (await c.get(f"{BASE}/{v1}/versions")).json()
    for key in ("cost_total", "markup_total", "price_subtotal", "tax_total", "grand_total"):
        assert after[key] == before[key], key
    assert sheet_after["lines"] == sheet_before["lines"]
    assert versions_out[0]["grand_total"] == before["grand_total"]
    assert versions_out[1]["grand_total"] == edited["grand_total"]


async def test_versions_delta_signed(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx, unit_costs=("1000.00",), global_markup="0", tax_rate="0")
    v2 = (await versions.create_new_version(crew.db, ctx, v1)).id
    code = await make_cost_code(crew.db, ctx)
    group = (await sheet.get_estimate_sheet(crew.db, ctx, v2)).groups[0].id
    await new_line(crew.db, ctx, v2, code, group, description="Big", unit_cost=Decimal("4250.00"))
    await versions.mark_sent(crew.db, ctx, v2)
    v3 = (await versions.create_new_version(crew.db, ctx, v2)).id
    lines = (await sheet.get_estimate_sheet(crew.db, ctx, v3)).lines
    big = next(line for line in lines if line.description == "Big")
    await set_unit_cost(crew.db, ctx, v3, "4130.00", index=lines.index(big))
    async with await crew.client("owner") as c:
        r = await c.get(f"{BASE}/{v3}/versions")
    body = r.json()
    assert [v["version"] for v in body] == [1, 2, 3]
    assert [v["grand_total"] for v in body] == ["1000.00", "5250.00", "5130.00"]
    assert [v["delta_from_previous"] for v in body] == [None, "4250.00", "-120.00"]
    assert [v["status"] for v in body] == ["superseded", "superseded", "draft"]
    assert [v["is_latest"] for v in body] == [False, False, True]
    assert all(v["created_by"]["display_name"] == "Olive Owner" for v in body[1:])


async def test_single_version_label_v1(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    async with await crew.client("owner") as c:
        body = (await c.get(f"{BASE}/{estimate_id}/versions")).json()
        history = (await c.get(f"{BASE}/{estimate_id}/status-history")).json()
    assert len(body) == 1
    assert body[0]["version"] == 1
    assert body[0]["delta_from_previous"] is None
    assert body[0]["status"] == "draft"
    assert body[0]["id"] == str(estimate_id)
    assert history == []


async def test_status_history_newest_first_across_the_chain(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    v2 = (await versions.create_new_version(crew.db, ctx, v1)).id
    async with await crew.client("owner") as c:
        from_v1 = (await c.get(f"{BASE}/{v1}/status-history")).json()
        from_v2 = (await c.get(f"{BASE}/{v2}/status-history")).json()
    assert from_v1 == from_v2
    assert [(h["version"], h["from_status"], h["to_status"]) for h in from_v1] == [
        (2, None, "draft"),
        (1, "sent", "superseded"),
        (1, "draft", "sent"),
    ]
    assert all(h["actor_kind"] == "user" for h in from_v1)
    assert from_v1[0]["changed_by"]["display_name"] == "Olive Owner"


async def test_50_versions_listed(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    current = await sent_estimate(crew.db, ctx, unit_costs=())
    first = current
    for _ in range(49):
        nxt = (await versions.create_new_version(crew.db, ctx, current)).id
        await versions.mark_sent(crew.db, ctx, nxt)
        current = nxt
    async with await crew.client("owner") as c:
        r = await c.get(f"{BASE}/{current}/versions")
        history = await c.get(f"{BASE}/{first}/status-history")
    assert r.status_code == 200
    assert history.status_code == 200
    body = r.json()
    assert [v["version"] for v in body] == list(range(1, 51))
    assert body[-1]["status"] == "sent"
    assert body[-1]["is_latest"] is True
    assert len(history.json()) == 1 + 49 * 3
    summary = await header.get_estimate(crew.db, ctx, first)
    assert summary.version == 1


async def test_past_version_totals_unchanged_after_catalog_price_change(crew: Crew) -> None:
    """AC5 with S2-007: lines are snapshots, so a catalog price change reaches no version until
    "apply catalog price" is used, and that only changes the Draft it is used on."""
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    item = await make_item(crew.db, ctx, code, name="Stud", unit_cost="10.00")
    estimate_id = await make_estimate(crew.db, ctx, global_markup="10", tax_rate="5")
    async with await crew.client("owner") as c:
        added = await c.post(
            catalog_url(estimate_id),
            json={"items": [{"catalog_item_id": str(item), "quantity": "4"}]},
        )
        assert added.status_code == 200, added.text
        assert (await c.post(f"{BASE}/{estimate_id}/mark-sent", json={})).status_code == 200
        v2 = (await c.post(f"{BASE}/{estimate_id}/new-version", json={})).json()["id"]
        before = {i: (await c.get(f"{BASE}/{i}/sheet")).json() for i in (str(estimate_id), v2)}
        assert before[v2]["lines"][0]["price"] == before[str(estimate_id)]["lines"][0]["price"]

        await items.update_item(
            crew.db, ctx, item, CatalogItemUpdate.model_validate({"unit_cost": "25.00"})
        )
        for i, snapshot in before.items():
            assert (await c.get(f"{BASE}/{i}/sheet")).json() == snapshot

        line_id = before[v2]["lines"][0]["id"]
        applied = await c.post(apply_url(line_id), json={})
        assert applied.status_code == 200, applied.text
        new_v2 = applied.json()
        assert new_v2["lines"][0]["unit_cost"] == "25.00"
        assert new_v2["totals"]["grand_total"] != before[v2]["totals"]["grand_total"]
        assert (await c.get(f"{BASE}/{estimate_id}/sheet")).json() == before[str(estimate_id)]
        locked = await c.post(apply_url(before[str(estimate_id)]["lines"][0]["id"]), json={})
        assert locked.status_code == 409
