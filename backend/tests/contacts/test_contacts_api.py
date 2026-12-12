"""AC1, AC2, AC4, AC7: create, validate, update, archive and tenancy through the real routes."""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.contacts.conftest import URL, ContactsWorld
from tests.helpers.client import ApiClient


async def _send_json(c: ApiClient, method: str, url: str, body: dict[str, Any]) -> Any:
    """Send `body` as ASCII-escaped JSON, so a lone surrogate travels as `\\ud800` (httpx's
    `json=` would fail to UTF-8 encode it before the request is sent)."""
    return await c.request(
        method, url, content=json.dumps(body), headers={"content-type": "application/json"}
    )


@pytest.mark.parametrize("kind", ["client", "sub", "vendor"])
async def test_create_and_list(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, kind: str
) -> None:
    c = await world.api(app, db_session)
    body = {
        "type": kind,
        "name": "  Ada Lovelace ",
        "company": "Analytical Co",
        "email": "Ada@Example.COM",
        "phone": "(555) 123-4567",
        "trade": "Plumbing",
        "address": "1 Main St",
        "notes": "Prefers calls",
    }
    r = await c.post(URL, json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["type"] == kind
    assert out["name"] == "Ada Lovelace"
    assert out["display_name"] == "Ada Lovelace"
    assert out["email"] == "ada@example.com"
    assert out["archived"] is False
    assert out["trade"] == (None if kind == "client" else "Plumbing")  # trade dropped for client
    assert out["address"] == "1 Main St"
    assert out["notes"] == "Prefers calls"
    listing = await c.get(URL)
    assert [i["id"] for i in listing.json()["items"]] == [out["id"]]
    assert listing.json()["next_cursor"] is None


async def test_company_only_display_name(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    r = await c.post(URL, json={"type": "vendor", "company": "Lumber Yard", "name": "  "})
    assert r.status_code == 201
    assert r.json()["name"] is None
    assert r.json()["display_name"] == "Lumber Yard"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"type": "client"}, "body.name"),
        ({"type": "client", "name": "  ", "company": ""}, "body.name"),
        ({"type": "client", "name": "A", "email": "not-an-email"}, "body.email"),
        ({"type": "x", "name": "A"}, "body.type"),
        ({"type": "client", "name": "n" * 121}, "body.name"),
        ({"type": "client", "company": "c" * 121}, "body.company"),
        ({"type": "client", "name": "A", "notes": "n" * 2001}, "body.notes"),
        ({"type": "client", "name": "A", "phone": "abc"}, "body.phone"),
        ({"type": "client", "name": "A", "phone": "5" * 41}, "body.phone"),
        ({"type": "client", "name": "A", "phone": "٣٣٣"}, "body.phone"),  # non-ASCII digits
        ({"type": "client", "name": "A", "email": "a" * 400 + "@example.com"}, "body.email"),
        ({"type": "client", "name": 123}, "body.name"),
        ({"type": "client", "name": "A", "trade": "t" * 81}, "body.trade"),
        ({"type": "client", "name": "A", "address": "a" * 301}, "body.address"),
        # B1: NUL, other control characters and lone surrogates are 422s, never 500s.
        ({"type": "client", "name": "A\u0000B"}, "body.name"),
        ({"type": "client", "name": "A", "company": "C\u0000"}, "body.company"),
        ({"type": "client", "name": "A", "email": "a\u0000b@example.com"}, "body.email"),
        ({"type": "client", "name": "A", "phone": "555\u00001234"}, "body.phone"),
        ({"type": "sub", "name": "A", "trade": "Plumb\u0000ing"}, "body.trade"),
        ({"type": "client", "name": "A", "address": "1 Main\u0000St"}, "body.address"),
        ({"type": "client", "name": "A", "notes": "n\u0000"}, "body.notes"),
        ({"type": "client", "name": "A\u0007"}, "body.name"),  # BEL
        ({"type": "client", "name": "A\nB"}, "body.name"),  # single-line field
        ({"type": "client", "name": "A\ud800"}, "body.name"),  # lone surrogate
        ({"type": "client", "name": "A", "notes": "x\u001bY"}, "body.notes"),  # ESC
    ],
)
async def test_validation(
    app: FastAPI,
    db_session: AsyncSession,
    world: ContactsWorld,
    body: dict[str, Any],
    field: str,
) -> None:
    c = await world.api(app, db_session)
    r = await _send_json(c, "POST", URL, body)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert field in [d["field"] for d in err["details"]]


async def test_name_or_company_message(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    r = await c.post(URL, json={"type": "client"})
    detail = next(d for d in r.json()["error"]["details"] if d["field"] == "body.name")
    assert detail["message"] == "Enter a name or a company."


async def test_invalid_characters_error_shape_and_nothing_saved(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    r = await c.post(URL, json={"type": "client", "name": "A\u0000B"})
    assert r.status_code == 422, r.text
    detail = next(d for d in r.json()["error"]["details"] if d["field"] == "body.name")
    assert detail["code"] == "invalid_characters"
    assert detail["message"] == "Remove unsupported characters."
    assert (await c.get(URL)).json()["items"] == []


async def test_multiline_fields_keep_line_breaks_and_tabs(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    body = {
        "type": "client",
        "name": "Multi",
        "address": "1 Main St\nSuite 2",
        "notes": "Line one\r\nLine\ttwo",
    }
    r = await c.post(URL, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["address"] == "1 Main St\nSuite 2"
    assert r.json()["notes"] == "Line one\r\nLine\ttwo"


async def test_company_too_long_with_blank_name_reports_company_only(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    """A4: the length error is on body.company; no misleading name-or-company error."""
    c = await world.api(app, db_session)
    for name in (None, "", "  "):
        body: dict[str, Any] = {"type": "client", "company": "c" * 121}
        if name is not None:
            body["name"] = name
        r = await c.post(URL, json=body)
        assert r.status_code == 422, r.text
        fields = [d["field"] for d in r.json()["error"]["details"]]
        assert fields == ["body.company"], fields
    # A NUL in company with a blank name: likewise only the company error.
    r = await c.post(URL, json={"type": "client", "company": "C\u0000", "name": ""})
    assert [d["field"] for d in r.json()["error"]["details"]] == ["body.company"]
    # Both truly blank still gives the name-or-company error.
    r = await c.post(URL, json={"type": "client", "company": "  "})
    assert [d["field"] for d in r.json()["error"]["details"]] == ["body.name"]


@pytest.mark.parametrize(
    "patch",
    [
        {"notes": "n\u0000"},
        {"name": "B\u0000"},
        {"company": "\u0000"},
        {"email": "x\u0000@example.com"},
        {"phone": "\u0000"},
        {"trade": "t\u0000"},
        {"address": "a\u0000"},
        {"name": "B\ud800"},
    ],
)
async def test_update_rejects_invalid_characters(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, patch: dict[str, str]
) -> None:
    c = await world.api(app, db_session)
    created = (await c.post(URL, json={"type": "sub", "name": "Bob", "notes": "keep"})).json()
    r = await _send_json(c, "PATCH", f"{URL}/{created['id']}", patch)
    assert r.status_code == 422, r.text
    field = f"body.{next(iter(patch))}"
    detail = next(d for d in r.json()["error"]["details"] if d["field"] == field)
    assert detail["code"] == "invalid_characters"
    after = (await c.get(f"{URL}/{created['id']}")).json()
    assert (after["name"], after["notes"]) == ("Bob", "keep")


async def test_check_constraint_name_or_company(
    db_session: AsyncSession, world: ContactsWorld
) -> None:
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError, match="ck_contacts_name_or_company"):
        await db_session.execute(
            text(
                "INSERT INTO contacts (id, organization_id, type, name, company) "
                "VALUES (gen_random_uuid(), :o, 'client', '  ', NULL)"
            ),
            {"o": world.org_id},
        )
    await db_session.rollback()


async def test_update(app: FastAPI, db_session: AsyncSession, world: ContactsWorld) -> None:
    c = await world.api(app, db_session, "project_manager")
    created = (
        await c.post(
            URL, json={"type": "sub", "name": "Bob", "company": "Bob Co", "trade": "Electric"}
        )
    ).json()
    r = await c.patch(
        f"{URL}/{created['id']}",
        json={"email": "BOB@x.com", "notes": "n", "company": None, "trade": "HVAC"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["email"] == "bob@x.com"
    assert out["notes"] == "n"
    assert out["company"] is None
    assert out["name"] == "Bob"
    assert out["trade"] == "HVAC"
    # Switching to client clears the trade.
    r = await c.patch(f"{URL}/{created['id']}", json={"type": "client"})
    assert r.json()["type"] == "client"
    assert r.json()["trade"] is None
    # Clearing both name and company is refused on the merged result.
    r = await c.patch(f"{URL}/{created['id']}", json={"name": None})
    assert r.status_code == 422
    assert "body.name" in [d["field"] for d in r.json()["error"]["details"]]
    # type cannot be null; bad email rejected
    assert (await c.patch(f"{URL}/{created['id']}", json={"type": None})).status_code == 422
    assert (await c.patch(f"{URL}/{created['id']}", json={"email": "nope"})).status_code == 422
    assert (await c.get(f"{URL}/{created['id']}")).json()["name"] == "Bob"


async def test_archive_hides_from_list_keeps_row(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    from app.modules.contacts import service

    c = await world.api(app, db_session)
    created = (await c.post(URL, json={"type": "client", "name": "Gone", "phone": "555"})).json()
    cid = created["id"]
    assert (await c.delete(f"{URL}/{cid}")).status_code == 204
    assert (await c.get(URL)).json()["items"] == []
    got = await c.get(f"{URL}/{cid}")
    assert got.status_code == 200
    assert got.json()["archived"] is True
    row = (
        await db_session.execute(text("SELECT deleted_at FROM contacts WHERE id = :i"), {"i": cid})
    ).scalar_one()
    assert row is not None
    from uuid import UUID

    summaries = await service.get_contact_summaries(db_session, world.ctxs["field"], [UUID(cid)])
    assert summaries[UUID(cid)].archived is True
    assert summaries[UUID(cid)].display_name == "Gone"
    assert (await c.patch(f"{URL}/{cid}", json={"notes": "x"})).status_code == 404
    assert (await c.delete(f"{URL}/{cid}")).status_code == 404


async def test_unknown_and_malformed_ids(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld
) -> None:
    c = await world.api(app, db_session)
    assert (await c.get(f"{URL}/00000000-0000-0000-0000-000000000000")).status_code == 404
    assert (await c.get(f"{URL}/not-a-uuid")).status_code == 422


async def test_other_org_gets_404(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    mine = await world.api(app, db_session)
    theirs = await other_world.api(app, db_session)
    cid = (await theirs.post(URL, json={"type": "client", "name": "Secret"})).json()["id"]
    assert (await mine.get(URL)).json()["items"] == []
    assert (await mine.get(f"{URL}/{cid}")).status_code == 404
    assert (await mine.patch(f"{URL}/{cid}", json={"notes": "x"})).status_code == 404
    assert (await mine.delete(f"{URL}/{cid}")).status_code == 404
    assert (await theirs.get(f"{URL}/{cid}")).json()["archived"] is False


async def test_create_never_sees_other_org_duplicates(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    """Org B's contact with the same email produces no 409 for org A and isn't returned."""
    theirs = await other_world.api(app, db_session)
    other = (
        await theirs.post(URL, json={"type": "client", "name": "B Person", "email": "same@x.com"})
    ).json()
    mine = await world.api(app, db_session)
    r = await mine.post(URL, json={"type": "client", "name": "A Person", "email": "same@x.com"})
    assert r.status_code == 201, r.text
    assert r.json()["id"] != other["id"]
    # And a real duplicate in A lists only A's contacts.
    r2 = await mine.post(URL, json={"type": "client", "name": "A2", "email": "same@x.com"})
    assert r2.status_code == 409
    assert [d["id"] for d in r2.json()["duplicates"]] == [r.json()["id"]]
    assert "B Person" not in r2.text


async def test_openapi_has_duplicate_conflict(client: Any) -> None:
    spec = (await client.get("/openapi.json")).json()
    assert "ContactDuplicateConflict" in spec["components"]["schemas"]
    ops = {
        op["operationId"]
        for path, item in spec["paths"].items()
        if path.startswith("/api/v1/contacts")
        for op in item.values()
    }
    assert ops == {
        "contacts_list_contacts",
        "contacts_create_contact",
        "contacts_get_contact",
        "contacts_update_contact",
        "contacts_archive_contact",
    }
