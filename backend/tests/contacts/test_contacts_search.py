"""AC3: search, type filter, ordering and cursor pagination."""

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from tests.contacts.conftest import URL, ContactsWorld


async def _seed(c, rows):  # type: ignore[no-untyped-def]
    ids = {}
    for key, body in rows.items():
        r = await c.post(URL, json={**body, "confirm_duplicate": True})
        assert r.status_code == 201, r.text
        ids[key] = r.json()["id"]
    return ids


async def _q(c, **params):  # type: ignore[no-untyped-def]
    r = await c.get(URL, params=params)
    assert r.status_code == 200, r.text
    return [i["id"] for i in r.json()["items"]]


async def test_search_fields_and_filters(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    ids = await _seed(
        c,
        {
            "ann": {"type": "client", "name": "Ann Smith", "email": "ann@home.com"},
            "bob": {
                "type": "sub",
                "name": "Bob",
                "company": "Zeta Electric",
                "phone": "(555) 010-2030",
            },
            "cat": {"type": "vendor", "company": "Cat Lumber", "phone": "+1 555 999 8888"},
            "pct": {"type": "client", "name": "100% Done"},
            "und": {"type": "client", "name": "a_b"},
            "axb": {"type": "client", "name": "axb"},
        },
    )
    assert await _q(c, q="ANN") == [ids["ann"]]
    assert await _q(c, q="smi") == [ids["ann"]]
    assert await _q(c, q="zeta elec") == [ids["bob"]]
    assert await _q(c, q="HOME.com") == [ids["ann"]]
    assert await _q(c, q="cat lum") == [ids["cat"]]
    assert await _q(c, q="(555) 010") == [ids["bob"]]
    assert await _q(c, q="5550102030") == [ids["bob"]]
    assert await _q(c, q="555-010-2030") == [ids["bob"]]
    assert await _q(c, q="9998888") == [ids["cat"]]
    # wildcards are literal
    assert await _q(c, q="%") == [ids["pct"]]
    assert await _q(c, q="a_b") == [ids["und"]]
    assert await _q(c, q="\\") == []
    assert await _q(c, q="nomatch") == []
    # type filter
    assert await _q(c, type="sub") == [ids["bob"]]
    assert set(await _q(c, type="client")) == {ids["ann"], ids["pct"], ids["und"], ids["axb"]}
    assert await _q(c, q="b", type="vendor") == [ids["cat"]]
    assert (await c.get(URL, params={"type": "x"})).status_code == 422
    # blank q is no filter; too long is 422
    assert len(await _q(c, q="   ")) == 6
    assert (await c.get(URL, params={"q": "x" * 101})).status_code == 422
    # archived excluded from search
    await c.delete(f"{URL}/{ids['ann']}")
    assert await _q(c, q="ann") == []


async def test_sorted_by_name_and_paginated(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    names = [f"Person {i:02d}" for i in range(7)] + ["person 03", "Alpha"]
    created = []
    for n in names:
        created.append((await c.post(URL, json={"type": "client", "name": n})).json())
    expected = [
        x["name"].lower() for x in sorted(created, key=lambda x: (x["name"].lower(), x["id"]))
    ]
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        params = {"limit": 4, **({"cursor": cursor} if cursor else {})}
        body = (await c.get(URL, params=params)).json()
        seen += [i["id"] for i in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert len(seen) == len(set(seen)) == 9
    by_id = {x["id"]: x for x in created}
    assert [by_id[i]["name"].lower() for i in seen] == expected
    assert by_id[seen[0]]["name"] == "Alpha"


async def test_bad_cursor_is_422(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    from app.core.pagination import encode_cursor

    c = await world.api(app, db_session)
    for bad in [
        "???",
        "e30",
        encode_cursor(["a", "not-a-uuid"]),
        encode_cursor([1, "x"]),
        encode_cursor(["a"]),
        # B1: a NUL or lone surrogate in the cursor's sort name never reaches Postgres.
        encode_cursor(["a\u0000", "00000000-0000-0000-0000-000000000000"]),
        encode_cursor(["a\ud800", "00000000-0000-0000-0000-000000000000"]),
    ]:
        r = await c.get(URL, params={"cursor": bad})
        assert r.status_code == 422, bad
        assert r.json()["error"]["code"] == "invalid_cursor"


async def test_query_with_control_characters_is_422(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    """B1: NUL (or another control character) in `q` is a 422 on field `q`, never a 500."""
    c = await world.api(app, db_session)
    for q in ["a\u0000", "\u0000", "a\u0007b", "a\nb"]:
        r = await c.get(URL, params={"q": q})
        assert r.status_code == 422, (q, r.text)
        err = r.json()["error"]
        assert err["code"] == "validation_error"
        assert [(d["field"], d["code"]) for d in err["details"]] == [("q", "invalid_characters")]
    # Leading/trailing whitespace (including newlines) is still trimmed, not rejected.
    assert (await c.get(URL, params={"q": "\n ann \t"})).status_code == 200


async def test_limit_bounds(app: FastAPI, db_session: AsyncSession, world: ContactsWorld) -> None:
    c = await world.api(app, db_session)
    assert (await c.get(URL, params={"limit": 0})).status_code == 422
    assert (await c.get(URL, params={"limit": 101})).status_code == 422
