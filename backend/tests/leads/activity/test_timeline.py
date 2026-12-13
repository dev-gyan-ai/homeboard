"""S1-005 AC2 and AC12 (server side): the timeline mixes system and manual entries by time."""

from datetime import UTC, datetime

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.schemas import ActivityCreate
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadStatusChangeIn
from tests.leads.activity.kit import set_changed_at, timeline_url
from tests.leads.leadkit import client_for, contact, lead, new_org


def _at(day: int, hour: int) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=UTC)


async def test_mixes_system_and_manual_in_order(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    target = await lead(db_session, org.ctx, title="Deck")
    await leads.change_status(
        db_session, org.ctx, target.id, LeadStatusChangeIn(status=LeadStatus.CONTACTED)
    )
    await leads.change_status(
        db_session,
        org.ctx,
        target.id,
        LeadStatusChangeIn(status=LeadStatus.LOST, lost_reason="Budget"),
    )
    history = await leads.list_status_history(db_session, org.ctx, target.id)
    for row, when in zip(history, (_at(1, 9), _at(3, 9), _at(5, 9)), strict=True):
        await set_changed_at(db_session, row.id, when)

    async def note(body: str, when: datetime) -> str:
        out = await activity.add_activity(
            db_session, org.ctx, target.id, ActivityCreate(kind="note", body=body, occurred_at=when)
        )
        return str(out.id)

    n2 = await note("Day two", _at(2, 9))
    n4 = await note("Day four", _at(4, 9))
    n6 = await note("Day six", _at(6, 9))

    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.get(timeline_url(target.id))
    assert response.status_code == 200
    entries = response.json()
    assert [e["type"] for e in entries] == [
        "note",
        "status_change",
        "note",
        "status_change",
        "note",
        "created",
    ]
    assert [e["id"] for e in entries[::2]] == [n6, n4, n2]
    lost, contacted, created = entries[1], entries[3], entries[5]
    assert (lost["from_status"], lost["to_status"], lost["lost_reason"]) == (
        "contacted",
        "lost",
        "Budget",
    )
    assert (contacted["from_status"], contacted["to_status"]) == ("new", "contacted")
    assert created["from_status"] is None
    assert created["to_status"] == "new"
    for system in (lost, contacted, created):
        assert system["can_edit"] is False
        assert system["origin"] == "user"
        assert system["author"]["display_name"] == "Olive Owner"
    assert all(e["can_edit"] for e in entries[::2])


async def test_public_form_creation_has_no_author(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    cid = await contact(db_session, org.ctx, "Web Visitor")
    lead_id = await leads.system_create_inbound_lead(
        db_session,
        organization_id=org.id,
        contact_id=cid,
        title="From the website",
        address=None,
        project_type=None,
        notes=None,
    )
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        entries = (await c.get(timeline_url(lead_id))).json()
    assert len(entries) == 1
    (created,) = entries
    assert created["type"] == "created"
    assert created["author"] is None
    assert created["origin"] == "public_form"
    assert created["can_edit"] is False


async def test_new_lead_has_only_system_entries(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC12 (server side): no manual entries yet, the creation entry is still there."""
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        entries = (await c.get(timeline_url(target.id))).json()
    assert [e["type"] for e in entries] == ["created"]
