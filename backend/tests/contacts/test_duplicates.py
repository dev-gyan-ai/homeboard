"""AC5: possible-duplicate warning."""

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from tests.contacts.conftest import URL, ContactsWorld


async def test_duplicate_flow(app: FastAPI, db_session: AsyncSession, world: ContactsWorld) -> None:
    c = await world.api(app, db_session)
    first = (
        await c.post(URL, json={"type": "client", "name": "First", "email": "dup@example.com"})
    ).json()
    r = await c.post(URL, json={"type": "client", "name": "Second", "email": " DUP@Example.com "})
    assert r.status_code == 409
    body = r.json()
    assert body["error"]["code"] == "possible_duplicate"
    assert body["error"]["message"] == "A contact with this email already exists."
    assert body["error"]["request_id"]
    assert body["duplicates"][0]["id"] == first["id"]
    assert body["duplicates"][0]["display_name"] == "First"
    assert "notes" not in body["duplicates"][0]
    assert len((await c.get(URL)).json()["items"]) == 1  # nothing saved by the 409
    ok = await c.post(
        URL,
        json={
            "type": "client",
            "name": "Second",
            "email": "dup@example.com",
            "confirm_duplicate": True,
        },
    )
    assert ok.status_code == 201
    assert len((await c.get(URL)).json()["items"]) == 2


async def test_archived_contact_is_not_a_duplicate(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    first = (
        await c.post(URL, json={"type": "client", "name": "Old", "email": "old@example.com"})
    ).json()
    await c.delete(f"{URL}/{first['id']}")
    r = await c.post(URL, json={"type": "client", "name": "New", "email": "old@example.com"})
    assert r.status_code == 201


async def test_same_email_two_orgs_no_duplicate_warning(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    a = await world.api(app, db_session)
    b = await other_world.api(app, db_session)
    payload = {"type": "client", "name": "Same", "email": "shared@example.com"}
    assert (await a.post(URL, json=payload)).status_code == 201
    assert (await b.post(URL, json=payload)).status_code == 201


async def test_no_email_never_duplicates(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    for _ in range(2):
        assert (await c.post(URL, json={"type": "client", "name": "NoMail"})).status_code == 201
