"""S1-005 AC1, AC3, AC7 (notes on closed leads), AC9 (foreign lead): manual activities."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.models import LeadActivity
from app.modules.leads.activity.schemas import ActivityCreate
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadStatusChangeIn
from tests.leads.activity.kit import ACTIVITIES, activities_url, timeline_url
from tests.leads.leadkit import client_for, fields_of, lead, member, new_org

# --- AC1: add ---------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["note", "call", "email"])
async def test_add_each_kind(
    app: FastAPI, db_session: AsyncSession, settings: Settings, kind: str
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    target = await lead(db_session, org.ctx)
    async with await client_for(app, db_session, pm.id, org.id) as c:
        before = datetime.now(UTC)
        first = await c.post(activities_url(target.id), json={"kind": kind, "body": "  x  "})
        assert first.status_code == 201, first.text
        longest = await c.post(activities_url(target.id), json={"kind": kind, "body": "y" * 2000})
        assert longest.status_code == 201, longest.text
        empty = await c.post(activities_url(target.id), json={"kind": kind, "body": "   "})
        too_long = await c.post(activities_url(target.id), json={"kind": kind, "body": "z" * 2001})
        timeline = (await c.get(timeline_url(target.id))).json()
    out = first.json()
    assert out["kind"] == kind
    assert out["body"] == "x"  # trimmed
    assert out["author"] == {"id": str(pm.id), "display_name": "Paula PM"}
    assert out["can_edit"] is True
    assert out["edited_at"] is None
    occurred = datetime.fromisoformat(out["occurred_at"])
    assert before - timedelta(seconds=5) <= occurred <= datetime.now(UTC) + timedelta(seconds=5)
    assert empty.status_code == 422
    assert fields_of(empty.json()) == ["body.body"]
    assert too_long.status_code == 422
    assert fields_of(too_long.json()) == ["body.body"]
    # Newest first: the 2000-character entry, then the first one, then the creation entry.
    assert [e["id"] for e in timeline[:2]] == [longest.json()["id"], out["id"]]
    assert timeline[0]["author"]["display_name"] == "Paula PM"
    assert timeline[-1]["type"] == "created"


async def test_add_with_explicit_time_and_bad_input(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    url = activities_url(target.id)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        ok = await c.post(
            url,
            json={
                "kind": "call",
                "body": "Left a voicemail",
                "occurred_at": "2026-12-01T09:30:00-08:00",
            },
        )
        assert ok.status_code == 201, ok.text
        assert datetime.fromisoformat(ok.json()["occurred_at"]) == datetime(
            2026, 12, 1, 17, 30, tzinfo=UTC
        )
        bad_bodies = [
            {"kind": "note", "body": "nul\x00here"},
            {"kind": "note", "body": "bell\x07"},
            {"kind": "note", "body": "bidi ‮ spoof"},
            {"kind": "note", "body": "\ud800 lone surrogate"},
            {"kind": "note", "body": 12},
            {"kind": "note"},
            {"kind": "meeting", "body": "x"},
            {"kind": "follow_up_completed", "body": "x"},  # system kind is not user-creatable
            {"kind": "note", "body": "x", "occurred_at": "2026-12-01T09:30:00"},  # naive
            {"kind": "note", "body": "x", "occurred_at": "9999-12-31T23:59:59-14:00"},  # overflow
            {"kind": "note", "body": "x", "occurred_at": "0001-01-01T00:00:00+14:00"},
            {"kind": "note", "body": "x", "occurred_at": "1850-01-01T00:00:00Z"},
            {"kind": "note", "body": "x", "occurred_at": "not a date"},
        ]
        for body in bad_bodies:
            response = await c.post(
                url, content=json.dumps(body), headers={"content-type": "application/json"}
            )
            assert response.status_code == 422, (body, response.status_code, response.text)
        multi = await c.post(url, json={"kind": "email", "body": "Line one\nLine two\ttabbed"})
        assert multi.status_code == 201
        assert multi.json()["body"] == "Line one\nLine two\ttabbed"


async def test_activity_on_foreign_lead_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC9 (scoped route proof): A can't add to B's lead; B's lead gets nothing."""
    a = await new_org(db_session, settings, name="Org A Owner")
    b = await new_org(db_session, settings, name="Org B Owner")
    b_lead = await lead(db_session, b.ctx)
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        response = await c.post(activities_url(b_lead.id), json={"kind": "note", "body": "x"})
        missing = await c.post(activities_url(uuid4()), json={"kind": "note", "body": "x"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert str(b_lead.id) not in response.text
    assert missing.status_code == 404
    count = await db_session.scalar(
        select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == b_lead.id)
    )
    assert count == 0


async def test_archived_lead_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    note = await activity.add_activity(
        db_session, org.ctx, target.id, ActivityCreate(kind="note", body="Before archive")
    )
    await leads.archive_lead(db_session, org.ctx, target.id)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.get(timeline_url(target.id))).status_code == 404
        assert (
            await c.post(activities_url(target.id), json={"kind": "note", "body": "x"})
        ).status_code == 404
        assert (await c.get(f"{ACTIVITIES}/{note.id}")).status_code == 404
        assert (await c.patch(f"{ACTIVITIES}/{note.id}", json={"body": "y"})).status_code == 404
        assert (await c.delete(f"{ACTIVITIES}/{note.id}")).status_code == 404


# --- AC7: notes on closed leads -----------------------------------------------------------------


@pytest.mark.parametrize("status", [LeadStatus.WON, LeadStatus.LOST])
async def test_notes_allowed_on_closed_leads(
    app: FastAPI, db_session: AsyncSession, settings: Settings, status: LeadStatus
) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    await leads.change_status(db_session, org.ctx, target.id, LeadStatusChangeIn(status=status))
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(activities_url(target.id), json={"kind": "note", "body": "Late"})
    assert response.status_code == 201


# --- AC3: edit and remove ---------------------------------------------------------------------


async def test_author_can_edit_and_remove(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    pm, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    target = await lead(db_session, org.ctx)
    note = await activity.add_activity(
        db_session, pm_ctx, target.id, ActivityCreate(kind="note", body="Original")
    )
    async with await client_for(app, db_session, pm.id, org.id) as c:
        got = await c.get(f"{ACTIVITIES}/{note.id}")
        assert got.status_code == 200
        assert got.json()["body"] == "Original"
        edited = await c.patch(
            f"{ACTIVITIES}/{note.id}",
            json={"body": "Edited", "kind": "call", "occurred_at": "2026-12-02T10:00:00Z"},
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["body"] == "Edited"
        assert edited.json()["kind"] == "call"
        assert edited.json()["edited_at"] is not None
        assert edited.json()["occurred_at"].startswith("2026-12-02T10:00:00")
        bad = await c.patch(f"{ACTIVITIES}/{note.id}", json={"body": ""})
        assert bad.status_code == 422
        null = await c.patch(f"{ACTIVITIES}/{note.id}", json={"body": None})
        assert null.status_code == 422
        removed = await c.delete(f"{ACTIVITIES}/{note.id}")
        assert removed.status_code == 204
        again = await c.delete(f"{ACTIVITIES}/{note.id}")
        assert again.status_code == 404
        assert (await c.get(f"{ACTIVITIES}/{note.id}")).status_code == 404


async def test_owner_can_edit_others(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    _, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    target = await lead(db_session, org.ctx)
    note = await activity.add_activity(
        db_session, pm_ctx, target.id, ActivityCreate(kind="note", body="PM wrote this")
    )
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        timeline = (await c.get(timeline_url(target.id))).json()
        assert next(e for e in timeline if e["id"] == str(note.id))["can_edit"] is True
        edited = await c.patch(f"{ACTIVITIES}/{note.id}", json={"body": "Owner fixed it"})
        assert edited.status_code == 200
        assert edited.json()["author"]["id"] == str(pm_ctx.user_id)  # still the PM's entry
        assert (await c.delete(f"{ACTIVITIES}/{note.id}")).status_code == 204


async def test_other_pm_403(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    owner_note_lead = await lead(db_session, org.ctx)
    _, author_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Author")
    other, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Other")
    note = await activity.add_activity(
        db_session, author_ctx, owner_note_lead.id, ActivityCreate(kind="note", body="Mine")
    )
    owners = await activity.add_activity(
        db_session, org.ctx, owner_note_lead.id, ActivityCreate(kind="email", body="Owner's")
    )
    async with await client_for(app, db_session, other.id, org.id) as c:
        timeline = (await c.get(timeline_url(owner_note_lead.id))).json()
        assert all(not e["can_edit"] for e in timeline)
        for target in (note.id, owners.id):
            patched = await c.patch(f"{ACTIVITIES}/{target}", json={"body": "Hijack"})
            assert patched.status_code == 403
            assert patched.json()["error"]["code"] == "permission_denied"
            deleted = await c.delete(f"{ACTIVITIES}/{target}")
            assert deleted.status_code == 403
        # 404 comes before 403: an unknown id is never a 403.
        assert (await c.patch(f"{ACTIVITIES}/{uuid4()}", json={"body": "x"})).status_code == 404
    row = await db_session.get(LeadActivity, note.id, populate_existing=True)
    assert row is not None
    assert row.body == "Mine"
    assert row.deleted_at is None


async def test_removed_is_soft_and_tombstoned(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    target = await lead(db_session, org.ctx)
    note = await activity.add_activity(
        db_session, org.ctx, target.id, ActivityCreate(kind="call", body="Secret-ish call notes")
    )
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.delete(f"{ACTIVITIES}/{note.id}")).status_code == 204
        timeline = (await c.get(timeline_url(target.id))).json()
    row = await db_session.get(LeadActivity, note.id, populate_existing=True)
    assert row is not None  # never hard-deleted
    assert row.deleted_at is not None
    assert row.deleted_by_user_id == org.owner.id
    tomb = next(e for e in timeline if e["id"] == str(note.id))
    assert tomb["type"] == "removed"
    assert tomb["removed_kind"] == "call"
    assert tomb["body"] is None
    assert tomb["author"]["display_name"] == "Olive Owner"
    assert tomb["can_edit"] is False
    assert "Secret-ish" not in str(timeline)


async def test_system_entry_not_editable(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """A `follow_up_completed` entry can't be changed, even by an Owner or its author."""
    from app.modules.leads.activity.schemas import FollowUpSet
    from app.modules.orgs import service as orgs

    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    today = await orgs.org_today(db_session, org.ctx)
    fu = await activity.set_follow_up(db_session, org.ctx, target.id, FollowUpSet(due_on=today))
    await activity.complete_follow_up(db_session, org.ctx, fu.id)
    system_id = await db_session.scalar(
        select(LeadActivity.id).where(
            LeadActivity.lead_id == target.id, LeadActivity.kind == "follow_up_completed"
        )
    )
    assert system_id is not None
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        timeline = (await c.get(timeline_url(target.id))).json()
        entry = next(e for e in timeline if e["id"] == str(system_id))
        assert entry["can_edit"] is False
        patched = await c.patch(f"{ACTIVITIES}/{system_id}", json={"body": "x"})
        assert patched.status_code == 403
        assert (await c.delete(f"{ACTIVITIES}/{system_id}")).status_code == 403
        got = await c.get(f"{ACTIVITIES}/{system_id}")
        assert got.status_code == 200
        assert got.json()["kind"] == "follow_up_completed"
        assert got.json()["can_edit"] is False


async def test_service_get_foreign_activity_raises(
    db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    b_lead = await lead(db_session, b.ctx)
    note = await activity.add_activity(
        db_session, b.ctx, b_lead.id, ActivityCreate(kind="note", body="B only")
    )
    with pytest.raises(NotFoundError):
        await activity.get_activity(db_session, a.ctx, note.id)
