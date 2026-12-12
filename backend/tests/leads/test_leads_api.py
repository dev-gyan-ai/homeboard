"""S1-003 AC1-AC3, AC5-AC7, AC9: creating, editing, moving and archiving leads through the API."""

import asyncio
from collections.abc import AsyncIterator
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.contacts import service as contacts
from app.modules.contacts.models import Contact
from app.modules.leads import service as leads
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadStatusChangeIn
from app.modules.orgs.models import Membership, Organization, RolePermission
from tests.factories import make_org, make_user, tenant_context
from tests.leads.leadkit import (
    LEADS,
    archive_contact,
    client_for,
    contact,
    fields_of,
    lead,
    member,
    new_org,
)


async def _count(db: AsyncSession, model: Any, org_id: UUID) -> int:
    return int(
        await db.scalar(
            select(func.count()).select_from(model).where(model.organization_id == org_id)
        )
        or 0
    )


# --- AC1: create --------------------------------------------------------------------------------


async def test_create_with_existing_contact(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    cid = await contact(db_session, org.ctx, "Casey Client", email="casey@example.com")
    body = {
        "title": "Kitchen for Casey",
        "contacts": [{"contact_id": str(cid), "is_primary": True}],
        "address": "12 Main St, Springfield",
        "source": "referral",
        "project_type": "kitchen",
        "estimated_value": "25000.50",
        "confidence": 60,
        "projected_sale_date": "2027-03-01",
        "salesperson_user_id": str(org.owner.id),
        "notes": "Wants an island.\nCall after 5pm.",
    }
    async with await client_for(app, db_session, pm.id, org.id) as c:
        created = await c.post(LEADS, json=body)
        assert created.status_code == 201, created.text
        out = created.json()
        listed = await c.get(LEADS)
    assert out["status"] == "new"
    assert out["title"] == "Kitchen for Casey"
    assert out["source"] == "referral"
    assert out["project_type"] == "kitchen"
    assert out["address"] == "12 Main St, Springfield"
    assert out["estimated_value"] == "25000.50"
    assert out["confidence"] == 60
    assert out["projected_sale_date"] == "2027-03-01"
    assert out["notes"] == "Wants an island.\nCall after 5pm."
    assert out["salesperson"] == {"id": str(org.owner.id), "display_name": "Olive Owner"}
    assert out["created_by"] == {"id": str(pm.id), "display_name": "Paula PM"}
    assert out["updated_by"] == {"id": str(pm.id), "display_name": "Paula PM"}
    assert out["origin"] == "user"
    assert out["is_unseen"] is False
    assert out["lost_reason"] is None
    assert out["contacts"] == [
        {
            "contact_id": str(cid),
            "display_name": "Casey Client",
            "type": "client",
            "email": "casey@example.com",
            "phone": None,
            "is_primary": True,
            "archived": False,
        }
    ]
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [out["id"]]
    history = await leads.list_status_history(db_session, org.ctx, UUID(out["id"]))
    assert [(h.from_status, h.to_status) for h in history] == [(None, LeadStatus.NEW)]


async def test_create_with_inline_contact(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """The new contact and the lead are saved together; the title defaults to its name."""
    org = await new_org(db_session, settings)
    body = {
        "contacts": [
            {
                "new_contact": {
                    "name": "  Ivy Inline ",
                    "email": "IVY@Example.com",
                    "phone": "555-0100",
                },
                "is_primary": True,
            }
        ]
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 201, response.text
    out = response.json()
    assert out["title"] == "Ivy Inline"
    (linked,) = out["contacts"]
    assert linked["display_name"] == "Ivy Inline"
    assert linked["email"] == "ivy@example.com"
    assert linked["phone"] == "555-0100"
    assert linked["type"] == "client"
    summaries = await contacts.get_contact_summaries(
        db_session, org.ctx, [UUID(linked["contact_id"])]
    )
    assert summaries[UUID(linked["contact_id"])].name == "Ivy Inline"


async def test_inline_contact_rolls_back_with_a_failed_lead(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """One transaction: a failing lead (B's contact alongside an inline one) leaves no contact."""
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    foreign = await contact(db_session, other.ctx, "Foreign")
    before = await _count(db_session, Contact, org.id)
    body = {
        "contacts": [
            {"new_contact": {"name": "Should Vanish"}, "is_primary": True},
            {"contact_id": str(foreign), "is_primary": False},
        ]
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 404
    assert await _count(db_session, Contact, org.id) == before
    assert await _count(db_session, Lead, org.id) == 0


async def test_title_defaults_to_primary_contact(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    first = await contact(db_session, org.ctx, "First Person")
    second = await contact(db_session, org.ctx, "Second Person")
    contacts_body = [
        {"contact_id": str(first), "is_primary": False},
        {"contact_id": str(second), "is_primary": True},
    ]
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        omitted = await c.post(LEADS, json={"contacts": contacts_body})
        blank = await c.post(LEADS, json={"title": "   ", "contacts": contacts_body})
    assert omitted.status_code == 201
    assert omitted.json()["title"] == "Second Person"
    assert blank.json()["title"] == "Second Person"
    assert [c["contact_id"] for c in omitted.json()["contacts"]] == [str(first), str(second)]


@pytest.mark.parametrize(
    "contacts_body",
    [
        pytest.param([], id="none"),
        pytest.param([{"new_contact": {"name": "A"}, "is_primary": False}], id="zero-primary"),
        pytest.param(
            [
                {"new_contact": {"name": "A"}, "is_primary": True},
                {"new_contact": {"name": "B"}, "is_primary": True},
            ],
            id="two-primaries",
        ),
        pytest.param(
            [{"new_contact": {"name": f"N{i}"}, "is_primary": i == 0} for i in range(11)],
            id="eleven",
        ),
    ],
)
async def test_exactly_one_primary(
    app: FastAPI, db_session: AsyncSession, settings: Settings, contacts_body: list[Any]
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json={"contacts": contacts_body})
    assert response.status_code == 422
    assert fields_of(response.json()) == ["body.contacts"]
    assert await _count(db_session, Lead, org.id) == 0


@pytest.mark.parametrize(
    "item",
    [
        pytest.param({"is_primary": True}, id="neither"),
        pytest.param(
            {"contact_id": str(uuid4()), "new_contact": {"name": "X"}, "is_primary": True},
            id="both",
        ),
        pytest.param({"new_contact": {"name": "   "}, "is_primary": True}, id="blank-name"),
        pytest.param({"new_contact": {"name": "x" * 121}, "is_primary": True}, id="long-name"),
        pytest.param(
            {"new_contact": {"name": "X", "email": "not-an-email"}, "is_primary": True},
            id="bad-email",
        ),
        pytest.param(
            {"new_contact": {"name": "X", "phone": "call me"}, "is_primary": True}, id="bad-phone"
        ),
    ],
)
async def test_contact_item_validation(
    app: FastAPI, db_session: AsyncSession, settings: Settings, item: dict[str, Any]
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json={"contacts": [item]})
    assert response.status_code == 422, response.text
    assert all((f or "").startswith("body.contacts.0") for f in fields_of(response.json()))


async def test_duplicate_contact_rejected(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    cid = await contact(db_session, org.ctx)
    body = {
        "contacts": [
            {"contact_id": str(cid), "is_primary": True},
            {"contact_id": str(cid), "is_primary": False},
        ]
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 422
    assert fields_of(response.json()) == ["body.contacts"]


async def test_archived_contact_cannot_be_linked(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    cid = await contact(db_session, org.ctx)
    await archive_contact(db_session, cid)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(
            LEADS, json={"contacts": [{"contact_id": str(cid), "is_primary": True}]}
        )
    assert response.status_code == 422
    assert await _count(db_session, Lead, org.id) == 0


# --- AC2: fixed lists ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source", "billboard"),
        ("source", "Referral"),
        ("source", 3),
        ("project_type", "garage"),
        ("project_type", ""),
    ],
)
async def test_invalid_enums(
    app: FastAPI, db_session: AsyncSession, settings: Settings, field: str, value: Any
) -> None:
    org = await new_org(db_session, settings)
    body = {"contacts": [{"new_contact": {"name": "A"}, "is_primary": True}], field: value}
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 422
    assert fields_of(response.json())[0] == f"body.{field}"


async def test_every_listed_option_is_accepted(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    sources = [
        "website_form",
        "referral",
        "repeat_client",
        "home_show",
        "online_ad",
        "yard_sign",
        "other",
    ]
    types = ["new_build", "remodel", "addition", "kitchen", "bath", "roofing", "other"]
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        for i, source in enumerate(sources):
            body = {
                "contacts": [{"new_contact": {"name": f"S{i}"}, "is_primary": True}],
                "source": source,
                "project_type": types[i % len(types)],
            }
            response = await c.post(LEADS, json=body)
            assert response.status_code == 201, (source, response.text)
            assert response.json()["source"] == source


# --- AC3: money and numbers ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sent", "returned"),
    [
        ("25000.50", "25000.50"),
        ("1000", "1000.00"),
        ("0", "0.00"),
        ("0.1", "0.10"),
        ("999999999999.99", "999999999999.99"),
        (None, None),
    ],
)
async def test_estimated_value_accepted(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    sent: str | None,
    returned: str | None,
) -> None:
    org = await new_org(db_session, settings)
    body = {
        "contacts": [{"new_contact": {"name": "A"}, "is_primary": True}],
        "estimated_value": sent,
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
        assert response.status_code == 201, response.text
        assert response.json()["estimated_value"] == returned
        again = await c.get(f"{LEADS}/{response.json()['id']}")
    assert again.json()["estimated_value"] == returned


@pytest.mark.parametrize(
    "sent",
    [
        "1.005",
        "-1",
        1.5,
        1000,
        "1234567890123",
        "1e5",
        "",
        " 10",
        "\u0661\u0660",  # Arabic-Indic digits
        "NaN",
        "Infinity",
        True,
        "9" * 400,
    ],
)
async def test_estimated_value_rules(
    app: FastAPI, db_session: AsyncSession, settings: Settings, sent: Any
) -> None:
    org = await new_org(db_session, settings)
    body = {
        "contacts": [{"new_contact": {"name": "A"}, "is_primary": True}],
        "estimated_value": sent,
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 422, response.text
    assert fields_of(response.json()) == ["body.estimated_value"]
    assert await _count(db_session, Lead, org.id) == 0


@pytest.mark.parametrize(
    ("sent", "ok"),
    [
        (0, True),
        (100, True),
        (55, True),
        (None, True),
        (-1, False),
        (101, False),
        (50.5, False),
        (50.0, False),
        ("50", False),
        (True, False),
        (10**30, False),
    ],
)
async def test_confidence(
    app: FastAPI, db_session: AsyncSession, settings: Settings, sent: Any, ok: bool
) -> None:
    org = await new_org(db_session, settings)
    body = {"contacts": [{"new_contact": {"name": "A"}, "is_primary": True}], "confidence": sent}
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    if ok:
        assert response.status_code == 201, response.text
        assert response.json()["confidence"] == sent
    else:
        assert response.status_code == 422, response.text
        assert fields_of(response.json()) == ["body.confidence"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "x" * 201),
        ("title", "bad\x00title"),
        ("title", 123),
        ("address", "a" * 301),
        ("address", "line\nbreak"),
        ("notes", "n" * 5001),
        ("notes", "nul\x00"),
        ("projected_sale_date", "2027-02-30"),
        ("projected_sale_date", "tomorrow"),
        ("projected_sale_date", "2026-12-12T00:00:00"),
        ("projected_sale_date", "2026-12-12T00:00:00Z"),
        ("projected_sale_date", "1999-12-31"),
        ("projected_sale_date", "2101-01-01"),
        ("projected_sale_date", "0001-01-01"),
        ("projected_sale_date", "+10000-01-01"),
        ("projected_sale_date", 20270101),
        ("salesperson_user_id", "not-a-uuid"),
    ],
)
async def test_text_and_type_edge_cases_are_422(
    app: FastAPI, db_session: AsyncSession, settings: Settings, field: str, value: Any
) -> None:
    org = await new_org(db_session, settings)
    body = {"contacts": [{"new_contact": {"name": "A"}, "is_primary": True}], field: value}
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 422, response.text
    assert fields_of(response.json())[0] == f"body.{field}"


async def test_malformed_ids_and_bodies_are_4xx(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.get(f"{LEADS}/not-a-uuid")).status_code == 422
        assert (await c.get(f"{LEADS}/{uuid4()}")).status_code == 404
        assert (await c.patch(f"{LEADS}/{uuid4()}", json={"notes": "x"})).status_code == 404
        bad_json = await c.post(
            LEADS, content=b"{not json", headers={"content-type": "application/json"}
        )
        assert bad_json.status_code == 422
        assert (await c.post(LEADS, json=[1, 2])).status_code == 422


# --- AC5: status ----------------------------------------------------------------------------------


async def test_status_any_transition_and_lost_reason(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    created = await lead(db_session, org.ctx, title="Deck")
    url = f"{LEADS}/{created.id}/status"
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        won = await c.post(url, json={"status": "won", "lost_reason": "ignored unless lost"})
        assert won.status_code == 200
        assert won.json()["status"] == "won"
        assert won.json()["lost_reason"] is None
        lost = await c.post(
            url, json={"status": "lost", "lost_reason": "  Went with a cheaper bid  "}
        )
        assert lost.json()["status"] == "lost"
        assert lost.json()["lost_reason"] == "Went with a cheaper bid"
        same = await c.post(url, json={"status": "lost", "lost_reason": "other"})
        assert same.status_code == 200
        assert same.json()["lost_reason"] == "Went with a cheaper bid"
        back = await c.post(url, json={"status": "contacted"})
        assert back.json()["status"] == "contacted"
        assert back.json()["lost_reason"] is None
        for status in ("new", "estimating", "proposal_sent", "lost"):
            assert (await c.post(url, json={"status": status})).status_code == 200
        too_long = await c.post(url, json={"status": "lost", "lost_reason": "r" * 501})
        assert too_long.status_code == 422
        assert fields_of(too_long.json()) == ["body.lost_reason"]
        bad = await c.post(url, json={"status": "archived"})
        assert bad.status_code == 422
        assert fields_of(bad.json()) == ["body.status"]

    history = await leads.list_status_history(db_session, org.ctx, created.id)
    assert [(h.from_status, h.to_status) for h in history] == [
        (None, "new"),
        ("new", "won"),
        ("won", "lost"),
        ("lost", "contacted"),
        ("contacted", "new"),
        ("new", "estimating"),
        ("estimating", "proposal_sent"),
        ("proposal_sent", "lost"),
    ]
    assert history[2].lost_reason == "Went with a cheaper bid"  # kept after leaving Lost
    assert history[1].lost_reason is None
    assert all(h.changed_by is not None and h.changed_by.id == org.owner.id for h in history)


async def test_concurrent_status_changes_serialize(
    test_engine: AsyncEngine, committed_lead: tuple[UUID, UUID, UUID]
) -> None:
    """The row lock serializes two moves: the history is a chain from New with no lost update."""
    org_id, user_id, lead_id = committed_lead

    async def move(status: LeadStatus) -> None:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            await db.commit()
            await leads.change_status(db, ctx, lead_id, LeadStatusChangeIn(status=status))

    await asyncio.gather(move(LeadStatus.CONTACTED), move(LeadStatus.ESTIMATING))
    async with AsyncSession(test_engine) as db:
        rows = (
            await db.execute(
                select(LeadStatusChange.from_status, LeadStatusChange.to_status).where(
                    LeadStatusChange.lead_id == lead_id, LeadStatusChange.from_status.is_not(None)
                )
            )
        ).all()
        stored = await db.scalar(select(Lead.status).where(Lead.id == lead_id))
    assert len(rows) == 2
    starts = [r for r in rows if r.from_status == "new"]
    assert len(starts) == 1, rows  # two would mean both writers read "new" (lost update)
    (second,) = [r for r in rows if r is not starts[0]]
    assert second.from_status == starts[0].to_status
    assert second.to_status == stored


@pytest.fixture
async def committed_lead(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, UUID, UUID]]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        org = await make_org(db, owner)
        ctx = await tenant_context(db, owner.id, org.id)
        created = await lead(db, ctx, title="Committed")
    try:
        yield org.id, owner.id, created.id
    finally:
        async with AsyncSession(test_engine) as db:
            for model in (LeadStatusChange, LeadContact, Lead, Contact, AuditLog, RolePermission):
                await db.execute(delete(model).where(model.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()


# --- AC6: edit and archive ----------------------------------------------------------------------


async def test_update_and_replace_contacts(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    first = await contact(db_session, org.ctx, "First Person")
    second = await contact(db_session, org.ctx, "Second Person")
    created = await lead(
        db_session,
        org.ctx,
        contact_id=first,
        title="Original",
        address="1 Old Rd",
        estimated_value="100.00",
        confidence=10,
        source="referral",
    )
    url = f"{LEADS}/{created.id}"
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        patched = await c.patch(
            url,
            json={
                "title": "Renamed",
                "estimated_value": "2500",
                "confidence": 90,
                "address": None,
                "projected_sale_date": "2027-06-30",
                "contacts": [
                    {"contact_id": str(first), "is_primary": False},
                    {"contact_id": str(second), "is_primary": True},
                    {"new_contact": {"name": "Third Person"}, "is_primary": False},
                ],
            },
        )
        assert patched.status_code == 200, patched.text
        out = patched.json()
        assert out["title"] == "Renamed"
        assert out["estimated_value"] == "2500.00"
        assert out["confidence"] == 90
        assert out["address"] is None
        assert out["source"] == "referral"  # not sent: unchanged
        assert out["projected_sale_date"] == "2027-06-30"
        assert [(x["display_name"], x["is_primary"]) for x in out["contacts"]] == [
            ("First Person", False),
            ("Second Person", True),
            ("Third Person", False),
        ]
        # Same contact again, alone (the kept link is re-created without a unique clash).
        again = await c.patch(
            url, json={"contacts": [{"contact_id": str(second), "is_primary": True}]}
        )
        assert again.status_code == 200
        assert [x["contact_id"] for x in again.json()["contacts"]] == [str(second)]
        # A null title resets it to the primary contact's name.
        reset = await c.patch(url, json={"title": None})
        assert reset.json()["title"] == "Second Person"
        # contacts: null is rejected (leaving it out keeps them).
        null_contacts = await c.patch(url, json={"contacts": None})
        assert null_contacts.status_code == 422
        assert fields_of(null_contacts.json()) == ["body.contacts"]
        empty = await c.patch(url, json={})
        assert empty.status_code == 200
        assert [x["contact_id"] for x in empty.json()["contacts"]] == [str(second)]
        persisted = await c.get(url)
    assert persisted.json()["title"] == "Second Person"
    assert persisted.json()["estimated_value"] == "2500.00"


async def test_archived_contact_already_linked_stays_allowed(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    kept = await contact(db_session, org.ctx, "Kept Contact")
    other = await contact(db_session, org.ctx, "Other Contact")
    created = await lead(db_session, org.ctx, contact_id=kept)
    await archive_contact(db_session, kept)
    await archive_contact(db_session, other)
    url = f"{LEADS}/{created.id}"
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        shown = await c.get(url)
        assert shown.json()["contacts"][0]["archived"] is True
        ok = await c.patch(
            url,
            json={
                "notes": "still fine",
                "contacts": [
                    {"contact_id": str(kept), "is_primary": True},
                    {"new_contact": {"name": "Fresh"}, "is_primary": False},
                ],
            },
        )
        assert ok.status_code == 200, ok.text
        refused = await c.patch(
            url,
            json={
                "contacts": [
                    {"contact_id": str(kept), "is_primary": True},
                    {"contact_id": str(other), "is_primary": False},
                ]
            },
        )
    assert refused.status_code == 422
    out = await leads.get_lead(db_session, org.ctx, created.id)
    assert [x.display_name for x in out.contacts] == ["Kept Contact", "Fresh"]


async def test_archive_hides_keeps_row(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    kept = await lead(db_session, org.ctx, title="Kept")
    gone = await lead(db_session, org.ctx, title="Archived one", estimated_value="10.00")
    url = f"{LEADS}/{gone.id}"
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.delete(url)).status_code == 204
        assert (await c.get(url)).status_code == 404
        assert (await c.patch(url, json={"notes": "x"})).status_code == 404
        assert (await c.post(f"{url}/status", json={"status": "won"})).status_code == 404
        assert (await c.post(f"{url}/acknowledge")).status_code == 404
        assert (await c.delete(url)).status_code == 404
        listed = (await c.get(LEADS)).json()
    assert [i["id"] for i in listed["items"]] == [str(kept.id)]
    assert listed["total_count"] == 1
    assert listed["estimated_value_total"] == "0.00"
    row = (await db_session.execute(select(Lead).where(Lead.id == gone.id))).scalar_one()
    assert row.deleted_at is not None
    assert row.updated_by_user_id == org.owner.id
    assert await _count(db_session, LeadContact, org.id) == 2  # links kept too


# --- AC7: who and when ----------------------------------------------------------------------------


async def test_updated_by_and_history(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    pm, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    created = await lead(db_session, org.ctx, title="History")
    assert created.updated_by is not None
    assert created.updated_by.display_name == "Olive Owner"
    async with await client_for(app, db_session, pm.id, org.id) as c:
        edited = await c.patch(f"{LEADS}/{created.id}", json={"notes": "edited by PM"})
        assert edited.json()["updated_by"] == {"id": str(pm.id), "display_name": "Paula PM"}
        assert edited.json()["created_by"]["display_name"] == "Olive Owner"
        moved = await c.post(f"{LEADS}/{created.id}/status", json={"status": "contacted"})
    assert moved.json()["updated_by"]["id"] == str(pm.id)
    history = await leads.list_status_history(db_session, pm_ctx, created.id)
    assert [(h.from_status, h.to_status) for h in history] == [(None, "new"), ("new", "contacted")]
    assert history[0].changed_by is not None
    assert history[0].changed_by.display_name == "Olive Owner"
    assert history[1].changed_by is not None
    assert history[1].changed_by.display_name == "Paula PM"
    assert all(h.origin == "user" for h in history)
    assert history[0].changed_at <= history[1].changed_at


# --- AC9: other organizations' contacts and salespeople -------------------------------------------


async def test_foreign_contact_rejected(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Scoped-route proof for `POST /api/v1/leads`: A can't create (or edit) a lead with B's
    contact (404) or B's salesperson (422); nothing is saved and B is unchanged."""
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    b_contact = await contact(db_session, b.ctx, "B Contact", email="b@example.com")
    b_lead = await lead(db_session, b.ctx, contact_id=b_contact, title="B lead")
    a_lead = await lead(db_session, a.ctx, title="A lead")
    b_before = (await leads.get_lead(db_session, b.ctx, b_lead.id)).model_dump()
    a_leads_before = await _count(db_session, Lead, a.id)

    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        with_contact = await c.post(
            LEADS, json={"contacts": [{"contact_id": str(b_contact), "is_primary": True}]}
        )
        assert with_contact.status_code == 404
        assert str(b_contact) not in with_contact.text
        with_salesperson = await c.post(
            LEADS,
            json={
                "contacts": [{"new_contact": {"name": "A person"}, "is_primary": True}],
                "salesperson_user_id": str(b.owner.id),
            },
        )
        assert with_salesperson.status_code == 422
        assert fields_of(with_salesperson.json()) == ["body.salesperson_user_id"]
        assert with_salesperson.json()["error"]["details"][0]["code"] == "invalid_salesperson"
        edit_contact = await c.patch(
            f"{LEADS}/{a_lead.id}",
            json={"contacts": [{"contact_id": str(b_contact), "is_primary": True}]},
        )
        assert edit_contact.status_code == 404
        edit_salesperson = await c.patch(
            f"{LEADS}/{a_lead.id}", json={"salesperson_user_id": str(b.owner.id)}
        )
        assert edit_salesperson.status_code == 422

    assert await _count(db_session, Lead, a.id) == a_leads_before
    assert await _count(db_session, LeadContact, a.id) == 1
    assert (await leads.get_lead(db_session, b.ctx, b_lead.id)).model_dump() == b_before
    a_after = await leads.get_lead(db_session, a.ctx, a_lead.id)
    assert a_after.salesperson is None
    assert [x.display_name for x in a_after.contacts] == ["Pat Client"]
    b_contacts = await contacts.get_contact_summaries(db_session, b.ctx, [b_contact])
    assert b_contacts[b_contact].email == "b@example.com"


async def test_projected_sale_date_roundtrip(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    created = await lead(db_session, org.ctx, projected_sale_date=date(2027, 1, 31))
    assert created.projected_sale_date == date(2027, 1, 31)


async def test_projected_sale_date_range_edges_and_errors(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Review A5: dates only (no datetime strings), from 2000-01-01 to 2100-12-31 inclusive;
    anything else is 422 with a field error on `projected_sale_date`, on create and edit."""
    org = await new_org(db_session, settings)
    lead_id = (await lead(db_session, org.ctx)).id
    body = {"contacts": [{"new_contact": {"name": "A"}, "is_primary": True}]}
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        for edge in ("2000-01-01", "2100-12-31"):
            created = await c.post(LEADS, json={**body, "projected_sale_date": edge})
            assert created.status_code == 201, created.text
            assert created.json()["projected_sale_date"] == edge
        midnight = await c.post(LEADS, json={**body, "projected_sale_date": "2026-12-12T00:00:00"})
        early = await c.patch(f"{LEADS}/{lead_id}", json={"projected_sale_date": "1999-12-31"})
        stamp = await c.patch(
            f"{LEADS}/{lead_id}", json={"projected_sale_date": "2027-01-01T09:00"}
        )
        unchanged = (await c.get(f"{LEADS}/{lead_id}")).json()
    assert midnight.status_code == 422
    assert midnight.json()["error"]["details"][0]["field"] == "body.projected_sale_date"
    assert midnight.json()["error"]["details"][0]["code"] == "date_only"
    assert early.status_code == 422
    assert early.json()["error"]["details"][0]["field"] == "body.projected_sale_date"
    assert early.json()["error"]["details"][0]["code"] == "date_out_of_range"
    assert stamp.status_code == 422
    assert unchanged["projected_sale_date"] is None


async def _org_row_counts(db: AsyncSession, org_id: UUID) -> dict[str, int]:
    tables = (
        await db.execute(
            text(
                "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
                "AND column_name = 'organization_id' ORDER BY table_name"
            )
        )
    ).scalars()
    counts = {}
    for table in list(tables):
        counts[table] = int(
            await db.scalar(
                text(f'SELECT count(*) FROM "{table}" WHERE organization_id = :o'),  # noqa: S608
                {"o": org_id},
            )
            or 0
        )
    return counts


async def test_won_creates_nothing(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC5: moving to Won adds only a history row (no project or anything else this sprint)."""
    org = await new_org(db_session, settings)
    created = await lead(db_session, org.ctx, title="Will win")
    before = await _org_row_counts(db_session, org.id)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.post(f"{LEADS}/{created.id}/status", json={"status": "won"})).is_success
    after = await _org_row_counts(db_session, org.id)
    diff = {t: after[t] - before.get(t, 0) for t in after if after[t] != before.get(t, 0)}
    assert diff == {"lead_status_changes": 1}


async def test_contacts_interface_errors_point_at_the_lead_request(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The contacts service reports its own field paths (`email`); leads re-maps them to
    `body.contacts.<i>.new_contact.<field>` and saves nothing."""
    from app.core.errors import BusinessRuleError, ErrorDetail

    async def refuse(*args: Any, **kwargs: Any) -> Any:
        raise BusinessRuleError(
            "The contact details are not valid.",
            details=[ErrorDetail(field="email", message="Bad email.", code="value_error")],
        )

    org = await new_org(db_session, settings)
    cid = await contact(db_session, org.ctx)
    monkeypatch.setattr(contacts, "create_linked_contact", refuse)
    body = {
        "contacts": [
            {"contact_id": str(cid), "is_primary": True},
            {"new_contact": {"name": "X", "email": "x@example.com"}, "is_primary": False},
        ]
    }
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(LEADS, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"] == [
        {
            "field": "body.contacts.1.new_contact.email",
            "message": "Bad email.",
            "code": "value_error",
        }
    ]
    assert await _count(db_session, Lead, org.id) == 0
