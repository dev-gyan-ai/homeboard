"""AC3: filters, search, sorts, cursor pages, archived toggle, input edge cases."""

import base64
import json
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import encode_cursor
from tests.catalog.items.conftest import URL, World, body, make_code, make_item


async def names(c: Any, query: str = "") -> list[str]:
    r = await c.get(f"{URL}?limit=100{query}")
    assert r.status_code == 200, r.text
    return [i["name"] for i in r.json()["items"]]


@pytest.fixture
async def seeded(
    app: FastAPI, db_session: AsyncSession, world: World
) -> tuple[Any, dict[str, str]]:
    c = await world.api(app, db_session)
    div = await make_code(c, "03")
    sub = await make_code(c, "03-100", div["id"])
    other = await make_code(c, "09")
    ids = {"div": div["id"], "sub": sub["id"], "other": other["id"]}
    await make_item(c, div["id"], "Rebar", cost_type="material")
    await make_item(c, sub["id"], "Concrete pour", cost_type="labor", unit="cy")
    await make_item(c, sub["id"], "100% Pump_hire", cost_type="equipment")
    await make_item(c, other["id"], "Drywall", cost_type="material")
    return c, ids


async def test_filter_cost_type(seeded: Any) -> None:
    c, _ = seeded
    assert await names(c, "&cost_type=labor") == ["Concrete pour"]
    assert await names(c, "&cost_type=material") == ["Drywall", "Rebar"]
    assert (await c.get(f"{URL}?cost_type=bogus")).status_code == 422


async def test_division_filter_includes_descendants(seeded: Any) -> None:
    c, ids = seeded
    assert await names(c, f"&cost_code_id={ids['div']}") == [
        "100% Pump_hire",
        "Concrete pour",
        "Rebar",
    ]
    assert await names(c, f"&cost_code_id={ids['div']}&include_descendants=false") == ["Rebar"]
    assert await names(c, f"&cost_code_id={ids['sub']}") == ["100% Pump_hire", "Concrete pour"]
    r = await c.get(f"{URL}?cost_code_id=00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


async def test_search_by_name_and_code_text(seeded: Any) -> None:
    c, _ = seeded
    assert await names(c, "&q=CONCRETE") == ["Concrete pour"]
    assert await names(c, "&q=03-1") == ["100% Pump_hire", "Concrete pour"]
    assert await names(c, "&q=09") == ["Drywall"]
    assert await names(c, "&q=%25") == ["100% Pump_hire"]  # LIKE wildcards are literal
    assert await names(c, "&q=_") == ["100% Pump_hire"]
    assert await names(c, "&q=zzz") == []
    assert len(await names(c, "&q=%20%20")) == 4  # blank search means no search


async def test_sorts(seeded: Any) -> None:
    c, _ = seeded
    assert await names(c, "&sort=name") == ["100% Pump_hire", "Concrete pour", "Drywall", "Rebar"]
    assert (await names(c, "&sort=name&order=desc"))[0] == "Rebar"
    # natural cost code order: 03, 03-100 (name order inside), 09
    assert await names(c, "&sort=cost_code") == [
        "Rebar",
        "100% Pump_hire",
        "Concrete pour",
        "Drywall",
    ]
    assert (await names(c, "&sort=cost_code&order=desc"))[0] == "Drywall"
    assert (await c.get(f"{URL}?sort=cost")).status_code == 422
    assert (await c.get(f"{URL}?order=up")).status_code == 422


async def test_natural_code_order(app: FastAPI, db_session: AsyncSession, world: World) -> None:
    c = await world.api(app, db_session)
    c10 = await make_code(c, "10")
    c2 = await make_code(c, "2")
    await make_item(c, c10["id"], "ten")
    await make_item(c, c2["id"], "two")
    assert await names(c, "&sort=cost_code") == ["two", "ten"]


@pytest.mark.parametrize(
    ("sort", "order"),
    [("name", "asc"), ("name", "desc"), ("cost_code", "asc"), ("cost_code", "desc")],
)
async def test_cursor_pages_complete(
    app: FastAPI, db_session: AsyncSession, world: World, sort: str, order: str
) -> None:
    c = await world.api(app, db_session)
    a = (await make_code(c, "A"))["id"]
    b = (await make_code(c, "B"))["id"]
    for i in range(7):
        await make_item(c, a if i % 2 else b, f"Item {i % 3}-{i}")
    full = await names(c, f"&sort={sort}&order={order}")
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        q = f"{URL}?limit=3&sort={sort}&order={order}" + (f"&cursor={cursor}" if cursor else "")
        r = await c.get(q)
        data = r.json()
        assert data["total_count"] == 7
        seen += [i["name"] for i in data["items"]]
        pages += 1
        cursor = data["next_cursor"]
        if not cursor:
            break
    assert pages == 3
    assert seen == full
    assert len(set(seen)) == 7


async def test_archived_toggle(seeded: Any) -> None:
    c, _ = seeded
    item = (await c.get(f"{URL}?q=drywall")).json()["items"][0]
    await c.delete(f"{URL}/{item['id']}")
    assert "Drywall" not in await names(c)
    assert "Drywall" in await names(c, "&include_archived=true")
    r = await c.get(f"{URL}?include_archived=true&q=drywall")
    assert r.json()["items"][0]["archived"] is True


def _cursor(values: list[Any]) -> str:
    return encode_cursor(values)


@pytest.mark.parametrize(
    "cursor",
    [
        "not-base64!!",
        base64.urlsafe_b64encode(b"{}").decode(),
        base64.urlsafe_b64encode(json.dumps(["a"]).encode()).decode(),
        base64.urlsafe_b64encode(json.dumps(["a", "not-a-uuid"]).encode()).decode(),
        base64.urlsafe_b64encode(
            json.dumps([1, "00000000-0000-0000-0000-000000000000"]).encode()
        ).decode(),
        base64.urlsafe_b64encode(
            json.dumps(["a\u0000b", "00000000-0000-0000-0000-000000000000"]).encode()
        ).decode(),
        base64.urlsafe_b64encode(json.dumps([None, None]).encode()).decode(),
        "A" * 501,
    ],
)
async def test_crafted_cursor_422(seeded: Any, cursor: str) -> None:
    c, _ = seeded
    r = await c.get(f"{URL}?cursor={cursor}")
    assert r.status_code == 422, r.text
    r = await c.get(f"{URL}?sort=cost_code&cursor={cursor}")
    assert r.status_code == 422, r.text


async def test_cursor_wrong_arity_for_sort_422(seeded: Any) -> None:
    c, _ = seeded
    cur = _cursor(["a", "00000000-0000-0000-0000-000000000000"])
    assert (await c.get(f"{URL}?sort=cost_code&cursor={cur}")).status_code == 422
    assert (await c.get(f"{URL}?cursor={cur}")).status_code == 200


@pytest.mark.parametrize(
    "query", ["q=a%00b", "q=" + "x" * 101, "limit=0", "limit=101", "limit=abc"]
)
async def test_bad_query_422(seeded: Any, query: str) -> None:
    c, _ = seeded
    assert (await c.get(f"{URL}?{query}")).status_code == 422


async def test_body_helper_used() -> None:
    assert body("x")["unit_cost"] == "3.50"
