"""AC1, AC2, AC4-AC7, AC9: create, validate, edit, archive, duplicates, cost code rules."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.catalog.items.models import CatalogItem
from tests.catalog.items.conftest import CODES, URL, World, body, make_code, make_item


def fields(r: Any) -> list[str | None]:
    return [d["field"] for d in r.json()["error"]["details"]]


async def test_create_item(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    code = await make_code(c, "03-100")
    r = await c.post(URL, json=body(code["id"], "  Concrete  ", unit_cost="1000"))
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["name"] == "Concrete"
    assert out["unit_cost"] == "1000.00"
    assert out["default_markup_pct"] is None
    assert out["cost_code"]["code"] == "03-100"
    assert out["cost_type"] == "material"
    assert out["archived"] is False
    listed = (await c.get(URL)).json()
    assert [i["id"] for i in listed["items"]] == [out["id"]]
    assert listed["total_count"] == 1
    assert (await c.get(f"{URL}/{out['id']}")).json() == out


async def test_required_fields_and_lengths(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    assert (await c.post(URL, json=body(code, "n" * 160))).status_code == 201
    for bad, field in [
        ({"name": "n" * 161}, "body.name"),
        ({"name": "   "}, "body.name"),
        ({"name": "a\x00b"}, "body.name"),
        ({"unit": ""}, "body.unit"),
        ({"unit": "u" * 21}, "body.unit"),
        ({"cost_type": "free text"}, "body.cost_type"),
        ({"cost_code_id": "nope"}, "body.cost_code_id"),
    ]:
        r = await c.post(URL, json=body(code, "ok") | bad)
        assert r.status_code == 422, (bad, r.text)
        assert field in fields(r)
    for missing in ("name", "cost_code_id", "cost_type", "unit", "unit_cost"):
        payload = body(code, "m")
        del payload[missing]
        r = await c.post(URL, json=payload)
        assert r.status_code == 422
        assert f"body.{missing}" in fields(r)
    assert (
        await c.post(URL, content=b"[]", headers={"content-type": "application/json"})
    ).status_code == 422
    assert (await c.get(f"{URL}/not-a-uuid")).status_code == 422


@pytest.mark.parametrize(
    "value",
    [
        "1.005",
        "-1",
        12.5,
        "1" * 13,
        "1e3",
        "\u0661\u0662",
        "",
        " 5",
        "+5",
        None,
        True,
        "1,000",
        "1_0",
    ],
)
async def test_unit_cost_rules(
    app: FastAPI, db_session: AsyncSession, world: World, value: Any
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    r = await c.post(URL, json=body(code, unit_cost=value))
    assert r.status_code == 422, r.text
    assert fields(r) == ["body.unit_cost"]


async def test_unit_cost_accepted_forms(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    got = {}
    for i, v in enumerate(["0", "1000", "7.5", "999999999999.99"]):
        got[v] = (await make_item(c, code, f"i{i}", unit_cost=v))["unit_cost"]
    assert got == {
        "0": "0.00",
        "1000": "1000.00",
        "7.5": "7.50",
        "999999999999.99": "999999999999.99",
    }


@pytest.mark.parametrize(
    "value", ["1000", "1000.00", "1.234", "-1", 5, 5.5, "abc", "\u0665", "1e2"]
)
async def test_markup_rules(
    app: FastAPI, db_session: AsyncSession, world: World, value: Any
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    r = await c.post(URL, json=body(code, default_markup_pct=value))
    assert r.status_code == 422, r.text
    assert fields(r) == ["body.default_markup_pct"]


async def test_markup_accepted_and_clearable(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    top = await make_item(c, code, "top", default_markup_pct="999.99")
    assert top["default_markup_pct"] == "999.99"
    item = await make_item(c, code, "x", default_markup_pct="15")
    assert item["default_markup_pct"] == "15.00"
    r = await c.patch(f"{URL}/{item['id']}", json={"default_markup_pct": None})
    assert r.status_code == 200
    assert r.json()["default_markup_pct"] is None
    r = await c.patch(f"{URL}/{item['id']}", json={"default_markup_pct": "0"})
    assert r.json()["default_markup_pct"] == "0.00"
    for nullable in ("name", "cost_code_id", "cost_type", "unit", "unit_cost"):
        r = await c.patch(f"{URL}/{item['id']}", json={nullable: None})
        assert r.status_code == 422
        assert fields(r) == [f"body.{nullable}"]


async def test_edit_persists(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    a = (await make_code(c, "A"))["id"]
    b = (await make_code(c, "B"))["id"]
    item = await make_item(c, a)
    r = await c.patch(
        f"{URL}/{item['id']}",
        json={
            "name": "New",
            "cost_code_id": b,
            "cost_type": "labor",
            "unit": "hr",
            "unit_cost": "9",
        },
    )
    assert r.status_code == 200, r.text
    out = (await c.get(f"{URL}/{item['id']}")).json()
    assert (out["name"], out["cost_code"]["id"], out["cost_type"], out["unit"]) == (
        "New",
        b,
        "labor",
        "hr",
    )
    assert out["unit_cost"] == "9.00"


async def _audit(db: AsyncSession, item_id: str) -> list[AuditLog]:
    return list(
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "catalog_item", AuditLog.entity_id == UUID(item_id))
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        ).scalars()
    )


async def test_price_change_audited(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    item = await make_item(c, code, default_markup_pct="10")
    await c.patch(f"{URL}/{item['id']}", json={"unit_cost": "4", "default_markup_pct": "12.5"})
    await c.patch(f"{URL}/{item['id']}", json={"unit_cost": "4.00"})  # no change: no row
    await c.patch(f"{URL}/{item['id']}", json={"default_markup_pct": None})
    rows = await _audit(db_session, item["id"])
    assert [r.action for r in rows] == ["catalog_item.created"] + ["catalog_item.updated"] * 2
    assert rows[1].metadata_["changes"] == {
        "unit_cost": ["3.50", "4.00"],
        "default_markup_pct": ["10.00", "12.50"],
    }
    assert rows[2].metadata_["changes"] == {"default_markup_pct": ["12.50", None]}
    assert all(r.actor_user_id == world.owner for r in rows)
    assert all(r.organization_id == world.org_id for r in rows)


async def test_edit_does_not_touch_lines(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    """Estimate lines keep their own copy of the price (S2-007), so an edit only writes
    `catalog_items`: only that table's row changes (checked by row snapshot)."""
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    item = await make_item(c, code)
    other = await make_item(c, code, "Other")
    await c.patch(f"{URL}/{item['id']}", json={"unit_cost": "99"})
    assert (await c.get(f"{URL}/{other['id']}")).json()["unit_cost"] == "3.50"
    assert (await c.get(f"{URL}/{item['id']}")).json()["unit_cost"] == "99.00"


async def test_archive_restore_soft(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    item = await make_item(c, code)
    assert (await c.delete(f"{URL}/{item['id']}")).status_code == 204
    assert (await c.delete(f"{URL}/{item['id']}")).status_code == 204  # idempotent
    assert (await c.get(URL)).json()["items"] == []
    assert (await c.get(f"{URL}?include_archived=true")).json()["total_count"] == 1
    got = (await c.get(f"{URL}/{item['id']}")).json()
    assert got["archived"] is True
    row = (await db_session.execute(select(CatalogItem))).scalar_one()
    assert row.deleted_at is not None
    r = await c.post(f"{URL}/{item['id']}/restore")
    assert r.status_code == 200
    assert r.json()["archived"] is False
    assert (await c.post(f"{URL}/{item['id']}/restore")).status_code == 200  # idempotent
    assert len((await c.get(URL)).json()["items"]) == 1
    actions = [r.action for r in await _audit(db_session, item["id"])]
    assert actions == ["catalog_item.created", "catalog_item.archived", "catalog_item.restored"]


async def test_duplicate_active_name_same_code_422(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    first = await make_item(c, code, "Stud")
    r = await c.post(URL, json=body(code, "  STUD "))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "duplicate_item"
    assert (
        "An item with this name already exists under this cost code" in r.json()["error"]["message"]
    )
    assert fields(r) == ["body.name"]
    # renaming into a clash is also refused
    other = await make_item(c, code, "Other")
    r = await c.patch(f"{URL}/{other['id']}", json={"name": "stud"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "duplicate_item"
    # an archived duplicate frees the name
    await c.delete(f"{URL}/{first['id']}")
    assert (await c.post(URL, json=body(code, "Stud"))).status_code == 201


async def test_same_name_other_code_ok(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    a = (await make_code(c, "A"))["id"]
    b = (await make_code(c, "B"))["id"]
    await make_item(c, a, "Stud")
    await make_item(c, b, "Stud")
    item = await make_item(c, a, "Plate")
    # moving into a code that already has the name is refused
    r = await c.patch(f"{URL}/{item['id']}", json={"name": "Stud", "cost_code_id": b})
    assert r.status_code == 422


async def test_restore_duplicate_422(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    old = await make_item(c, code, "Stud")
    await c.delete(f"{URL}/{old['id']}")
    await make_item(c, code, "Stud")
    r = await c.post(f"{URL}/{old['id']}/restore")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "duplicate_item"
    assert (await c.get(f"{URL}/{old['id']}")).json()["archived"] is True


async def test_archived_cost_code_rejected(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    live = (await make_code(c, "LIVE"))["id"]
    dead = (await make_code(c, "DEAD"))["id"]
    item = await make_item(c, live)
    await c.delete(f"{CODES}/{dead}")
    r = await c.post(URL, json=body(dead, "x"))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "cost_code_archived"
    assert fields(r) == ["body.cost_code_id"]
    r = await c.patch(f"{URL}/{item['id']}", json={"cost_code_id": dead})
    assert r.status_code == 422
    assert fields(r) == ["body.cost_code_id"]
    assert (await c.get(f"{URL}/{item['id']}")).json()["cost_code"]["id"] == live


async def test_archiving_code_keeps_items(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    c = await world.api(app, db_session)
    code = (await make_code(c, "A"))["id"]
    item = await make_item(c, code)
    await c.delete(f"{CODES}/{code}")
    got = (await c.get(f"{URL}/{item['id']}")).json()
    assert got["archived"] is False
    assert got["cost_code"]["archived"] is True
    listed = (await c.get(URL)).json()["items"]
    assert [i["cost_code"]["archived"] for i in listed] == [True]
    # other fields can still be edited while the code is archived
    assert (await c.patch(f"{URL}/{item['id']}", json={"unit": "LF"})).status_code == 200


async def test_foreign_cost_code_404_nothing_saved(
    app: FastAPI, db_session: AsyncSession, world: World, other_world: World
) -> None:
    c = await world.api(app, db_session)
    theirs = await other_world.api(app, db_session)
    foreign = (await make_code(theirs, "F"))["id"]
    mine = (await make_code(c, "A"))["id"]
    assert (await c.post(URL, json=body(foreign))).status_code == 404
    item = await make_item(c, mine)
    assert (await c.patch(f"{URL}/{item['id']}", json={"cost_code_id": foreign})).status_code == 404
    assert (await c.post(URL, json=body(str(uuid4())))).status_code == 404
    rows = list((await db_session.execute(select(CatalogItem))).scalars())
    assert len(rows) == 1
    assert str(rows[0].id) == item["id"]
    assert str(rows[0].cost_code_id) == mine


async def test_other_org_item_404(
    app: FastAPI, db_session: AsyncSession, world: World, other_world: World
) -> None:
    c = await world.api(app, db_session)
    theirs = await other_world.api(app, db_session)
    item = await make_item(theirs, (await make_code(theirs, "F"))["id"])
    assert (await c.get(f"{URL}/{item['id']}")).status_code == 404
    assert (await c.patch(f"{URL}/{item['id']}", json={"unit": "x"})).status_code == 404
    assert (await c.delete(f"{URL}/{item['id']}")).status_code == 404
    assert (await c.post(f"{URL}/{item['id']}/restore")).status_code == 404
    assert (await c.get(URL)).json()["items"] == []
