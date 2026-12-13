"""AC1-AC5, AC7, AC11 through the real routes."""

import json
import time
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from tests.catalog.cost_codes.conftest import URL, CodesWorld, create
from tests.helpers.client import ApiClient


async def _codes(c: ApiClient, **params: Any) -> list[str]:
    r = await c.get(URL, params=params)
    assert r.status_code == 200, r.text
    return [i["code"] for i in r.json()]


async def test_create_root_and_child(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    root = await create(c, "  03  ", "Concrete")
    assert root["code"] == "03"
    assert root["depth"] == 1
    assert root["parent_id"] is None
    child = await create(c, "03-100", "Footings", root["id"])
    assert child["depth"] == 2
    assert child["parent_id"] == root["id"]
    assert child["archived"] is False
    assert child["has_active_children"] is False
    listing = (await c.get(URL)).json()
    assert [(i["code"], i["depth"]) for i in listing] == [("03", 1), ("03-100", 2)]
    assert listing[0]["has_active_children"] is True


async def test_sibling_natural_sort(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    for code in ("10", "2", "b", "A", "03-1000", "03-100"):
        await create(c, code)
    assert await _codes(c) == ["2", "03-100", "03-1000", "10", "A", "b"]


async def test_three_levels(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    a = await create(c, "03")
    b = await create(c, "03-100", parent=a["id"])
    d = await create(c, "03-100.1", parent=b["id"])
    assert d["depth"] == 3
    r = await c.get(f"{URL}/{d['id']}")
    assert r.status_code == 200
    assert r.json()["depth"] == 3


async def test_self_parent_422(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    r = await c.patch(f"{URL}/{a['id']}", json={"parent_id": a["id"]})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_parent"
    assert r.json()["error"]["details"][0]["field"] == "body.parent_id"


async def test_descendant_parent_422(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    b = await create(c, "B", parent=a["id"])
    d = await create(c, "C", parent=b["id"])
    r = await c.patch(f"{URL}/{a['id']}", json={"parent_id": d["id"]})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_parent"
    assert (await c.get(f"{URL}/{a['id']}")).json()["parent_id"] is None


async def test_depth_limit_422(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    parent = None
    ids = []
    for level in range(1, 6):
        row = await create(c, f"L{level}", parent=parent)
        ids.append(row["id"])
        parent = row["id"]
    r = await c.post(URL, json={"code": "L6", "name": "Too deep", "parent_id": parent})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "too_deep"
    # moving a 2-level subtree under a level-4 code would reach level 6
    top = await create(c, "T")
    await create(c, "T1", parent=top["id"])
    r = await c.patch(f"{URL}/{top['id']}", json={"parent_id": ids[3]})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "too_deep"


async def test_foreign_parent_404_nothing_saved(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld, other_world: CodesWorld
):
    c = await world.api(app, db_session)
    other = await other_world.api(app, db_session)
    foreign = await create(other, "X1", "Foreign")
    r = await c.post(URL, json={"code": "MINE", "name": "Mine", "parent_id": foreign["id"]})
    assert r.status_code == 404
    assert await _codes(c) == []
    mine = await create(c, "M1")
    r = await c.patch(f"{URL}/{mine['id']}", json={"parent_id": foreign["id"]})
    assert r.status_code == 404
    assert (await c.get(f"{URL}/{mine['id']}")).json()["parent_id"] is None
    assert (await c.get(f"{URL}/{foreign['id']}")).status_code == 404
    assert (await c.patch(f"{URL}/{foreign['id']}", json={"name": "x"})).status_code == 404
    assert (await c.delete(f"{URL}/{foreign['id']}")).status_code == 404
    assert (await other.get(f"{URL}/{foreign['id']}")).json()["name"] == "Foreign"


async def test_code_unique_case_insensitive_including_archived(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "ab-1")
    r = await c.post(URL, json={"code": "AB-1", "name": "Dup"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "code_taken"
    assert err["details"][0]["field"] == "body.code"
    assert (await c.delete(f"{URL}/{a['id']}")).status_code == 204
    r = await c.post(URL, json={"code": "Ab-1", "name": "Dup"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "code_taken"
    other = await create(c, "other")
    r = await c.patch(f"{URL}/{other['id']}", json={"code": "AB-1"})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.code"
    # renaming the archived entry frees the text; changing only the case of a code is fine
    assert (await c.patch(f"{URL}/{a['id']}", json={"code": "ab-2"})).status_code == 200
    assert (await c.post(URL, json={"code": "AB-1", "name": "Now ok"})).status_code == 201
    assert (await c.patch(f"{URL}/{other['id']}", json={"code": "OTHER"})).status_code == 200


async def test_archived_code_blocks_reuse(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "Z9")
    await c.delete(f"{URL}/{a['id']}")
    r = await c.post(URL, json={"code": "z9", "name": "Again"})
    assert r.status_code == 422
    assert "archived" in r.json()["error"]["message"]
    assert (await c.post(f"{URL}/{a['id']}/restore")).status_code == 200


async def test_same_code_other_org_ok(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld, other_world: CodesWorld
):
    c = await world.api(app, db_session)
    other = await other_world.api(app, db_session)
    await create(c, "03-100")
    await create(other, "03-100")


async def test_code_trim_and_length(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    assert (await create(c, "x" * 20))["code"] == "x" * 20
    for bad in ("", "   ", "x" * 21, "a\x00b", "a\nb"):
        r = await c.post(URL, json={"code": bad, "name": "N"})
        assert r.status_code == 422, bad
        assert r.json()["error"]["details"][0]["field"] == "body.code"
    r = await c.request(
        "POST",
        URL,
        content=json.dumps({"code": "\ud800", "name": "N"}),
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 422
    assert (await c.post(URL, json={"code": 5, "name": "N"})).status_code == 422
    assert (await c.post(URL, json={"name": "N"})).status_code == 422


async def test_name_required_and_120(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    assert (await c.post(URL, json={"code": "N1", "name": "  "})).status_code == 422
    assert (await c.post(URL, json={"code": "N1"})).status_code == 422
    r = await c.post(URL, json={"code": "N1", "name": "n" * 121})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.name"
    assert (await c.post(URL, json={"code": "N1", "name": "n" * 120})).status_code == 201
    one = await create(c, "N2")
    for body in ({"name": None}, {"code": None}, {"name": "x\x00"}):
        assert (await c.patch(f"{URL}/{one['id']}", json=body)).status_code == 422


async def test_bad_ids_are_4xx(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    assert (await c.get(f"{URL}/not-a-uuid")).status_code == 422
    assert (await c.get(f"{URL}/{uuid4()}")).status_code == 404
    assert (
        await c.post(URL, json={"code": "A", "name": "B", "parent_id": "nope"})
    ).status_code == 422


async def test_move_carries_children(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    b = await create(c, "B")
    kid = await create(c, "A1", parent=a["id"])
    r = await c.patch(f"{URL}/{a['id']}", json={"parent_id": b["id"]})
    assert r.status_code == 200
    assert r.json()["depth"] == 2
    moved = (await c.get(f"{URL}/{kid['id']}")).json()
    assert moved["parent_id"] == a["id"]
    assert moved["depth"] == 3
    assert await _codes(c) == ["B", "A", "A1"]
    r = await c.patch(f"{URL}/{a['id']}", json={"parent_id": None})
    assert r.json()["parent_id"] is None
    assert r.json()["depth"] == 1


async def test_rename_visible_through_refs(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    r = await c.patch(f"{URL}/{a['id']}", json={"code": "A-NEW", "name": "Renamed"})
    assert r.status_code == 200
    assert r.json()["code"] == "A-NEW"
    from uuid import UUID

    refs = await service.get_cost_code_refs(db_session, world.ctxs["owner"], [UUID(a["id"])])
    assert refs[UUID(a["id"])].code == "A-NEW"
    assert refs[UUID(a["id"])].name == "Renamed"


async def test_archive_with_active_children_409(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    kid = await create(c, "A1", parent=a["id"])
    r = await c.delete(f"{URL}/{a['id']}")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "has_active_children"
    assert r.json()["error"]["message"] == "Archive or move its sub-codes first."
    assert (await c.delete(f"{URL}/{kid['id']}")).status_code == 204
    assert (await c.delete(f"{URL}/{a['id']}")).status_code == 204
    assert (await c.delete(f"{URL}/{a['id']}")).status_code == 204  # repeating is harmless


async def test_archive_hides_from_default_list_and_restore(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    await create(c, "B")
    await c.delete(f"{URL}/{a['id']}")
    assert await _codes(c) == ["B"]
    r = await c.get(URL, params={"include_archived": "true"})
    assert [(i["code"], i["archived"]) for i in r.json()] == [("A", True), ("B", False)]
    assert (await c.get(f"{URL}/{a['id']}")).json()["archived"] is True
    r = await c.post(f"{URL}/{a['id']}/restore")
    assert r.status_code == 200
    assert r.json()["archived"] is False
    assert await _codes(c) == ["A", "B"]


async def test_restore_under_archived_parent_409(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    kid = await create(c, "A1", parent=a["id"])
    await c.delete(f"{URL}/{kid['id']}")
    await c.delete(f"{URL}/{a['id']}")
    r = await c.post(f"{URL}/{kid['id']}/restore")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "parent_archived"
    r = await c.post(URL, json={"code": "A2", "name": "n", "parent_id": a["id"]})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "parent_archived"


async def test_list_500_codes(app: FastAPI, db_session: AsyncSession, world: CodesWorld):
    ctx = world.ctxs["owner"]
    parent = None
    for i in range(10):
        row = await service.create_cost_code(
            db_session, ctx, CostCodeCreate(code=f"{i:02d}", name=f"Div {i}")
        )
        parent = row.id
        for j in range(49):
            await service.create_cost_code(
                db_session,
                ctx,
                CostCodeCreate(code=f"{i:02d}-{j:03d}", name=f"Code {i}.{j}", parent_id=row.id),
            )
    assert parent is not None
    c = await world.api(app, db_session)
    started = time.perf_counter()
    r = await c.get(URL)
    elapsed = time.perf_counter() - started
    items = r.json()
    assert r.status_code == 200
    assert len(items) == 500
    assert elapsed < 1.0
    assert items[0]["code"] == "00"
    assert items[1]["code"] == "00-000"
    seen: set[str] = set()
    for item in items:
        assert item["parent_id"] is None or item["parent_id"] in seen
        seen.add(item["id"])


async def test_no_cost_codes_is_an_empty_list(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    r = await c.get(URL)
    assert r.status_code == 200
    assert r.json() == []


async def test_rows_in_database_are_scoped(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
):
    c = await world.api(app, db_session)
    a = await create(c, "A")
    org = await db_session.scalar(
        text("SELECT organization_id FROM cost_codes WHERE id = :i"), {"i": a["id"]}
    )
    assert org == world.org_id
