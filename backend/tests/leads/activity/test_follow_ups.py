"""S1-005 AC4, AC5, AC7, AC9: follow-ups, the "Follow-ups due" list and the org's local day."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.models import LeadActivity, LeadFollowUp
from app.modules.leads.activity.schemas import FollowUpSet
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadStatusChangeIn
from app.modules.orgs import service as orgs
from app.modules.orgs.models import Membership
from tests.factories import tenant_context
from tests.leads.activity.kit import (
    FOLLOW_UPS,
    committed_org,
    follow_up_url,
    set_timezone,
    timeline_url,
)
from tests.leads.leadkit import client_for, fields_of, lead, member, new_org

# 06:00 UTC on 12 December: still 11 December in Los Angeles, already 12 December in Auckland.
NOW = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
EARLIER = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _code(response_json: dict[str, object]) -> list[str]:
    error = response_json["error"]
    assert isinstance(error, dict)
    return [d["code"] for d in error["details"] or []]


async def _open_rows(db: AsyncSession, lead_id: UUID) -> list[LeadFollowUp]:
    return list(
        (
            await db.execute(
                select(LeadFollowUp)
                .where(LeadFollowUp.lead_id == lead_id)
                .order_by(LeadFollowUp.created_at, LeadFollowUp.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )


# --- AC4: set, replace, done, clear -----------------------------------------------------------


async def test_set_uses_org_today_not_utc(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    await set_timezone(db_session, org.id, "America/Los_Angeles")
    target = await lead(db_session, org.ctx)
    assert await orgs.org_today(db_session, org.ctx, now=NOW) == date(2026, 12, 11)
    ok = await activity.set_follow_up(
        db_session, org.ctx, target.id, FollowUpSet(due_on=date(2026, 12, 11)), now=NOW
    )
    assert ok.bucket == "today"
    with pytest.raises(BusinessRuleError) as caught:
        await activity.set_follow_up(
            db_session, org.ctx, target.id, FollowUpSet(due_on=date(2026, 12, 10)), now=NOW
        )
    assert [d.code for d in caught.value.details or []] == ["due_in_past"]
    state = await activity.get_lead_follow_up(db_session, org.ctx, target.id, now=NOW)
    assert state.org_today == date(2026, 12, 11)
    assert state.follow_up is not None
    assert state.follow_up.id == ok.id  # the rejected one changed nothing


async def test_set_follow_up_through_api(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    target = await lead(db_session, org.ctx, title="Porch", salesperson_user_id=str(pm.id))
    url = follow_up_url(target.id)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        empty = await c.get(url)
        assert empty.status_code == 200
        today = date.fromisoformat(empty.json()["org_today"])
        assert today == await orgs.org_today(db_session, org.ctx)
        assert empty.json()["follow_up"] is None

        past = await c.put(url, json={"due_on": (today - timedelta(days=1)).isoformat()})
        assert past.status_code == 422
        assert fields_of(past.json()) == ["body.due_on"]
        assert _code(past.json()) == ["due_in_past"]

        created = await c.put(url, json={"due_on": today.isoformat(), "note": " Call re: deck "})
        assert created.status_code == 200, created.text
        out = created.json()
        assert out["due_on"] == today.isoformat()
        assert out["note"] == "Call re: deck"
        assert out["assignee"] == {"id": str(pm.id), "display_name": "Paula PM"}  # salesperson
        assert out["lead_title"] == "Porch"
        assert out["lead_status"] == "new"
        assert out["bucket"] == "today"
        assert out["status"] == "open"

        state = (await c.get(url)).json()
        assert state["follow_up"]["id"] == out["id"]

        for bad in (
            {"due_on": "99999-01-01"},
            {"due_on": "not a date"},
            {"due_on": today.isoformat(), "note": "n" * 201},
            {"due_on": today.isoformat(), "note": "nul\x00"},
            {"due_on": today.isoformat(), "note": "two\nlines"},
            {"due_on": today.isoformat(), "assignee_user_id": "nope"},
            {},
        ):
            response = await c.put(url, json=bad)
            assert response.status_code == 422, (bad, response.text)


async def test_replace_marks_old_replaced(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    today = await orgs.org_today(db_session, org.ctx)
    first = await activity.set_follow_up(db_session, org.ctx, target.id, FollowUpSet(due_on=today))
    second = await activity.set_follow_up(
        db_session, org.ctx, target.id, FollowUpSet(due_on=today + timedelta(days=3))
    )
    rows = await _open_rows(db_session, target.id)
    assert [(r.id, r.status) for r in rows] == [(first.id, "replaced"), (second.id, "open")]
    assert rows[0].closed_at is not None
    state = await activity.get_lead_follow_up(db_session, org.ctx, target.id)
    assert state.follow_up is not None
    assert state.follow_up.id == second.id
    assert state.follow_up.bucket == "upcoming"


async def test_default_assignee_is_salesperson_else_caller(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    sales, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Sal")
    pm, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Pam")
    today = await orgs.org_today(db_session, org.ctx)
    with_sp = await lead(db_session, org.ctx, salesperson_user_id=str(sales.id))
    without = await lead(db_session, org.ctx)
    a = await activity.set_follow_up(db_session, pm_ctx, with_sp.id, FollowUpSet(due_on=today))
    b = await activity.set_follow_up(db_session, pm_ctx, without.id, FollowUpSet(due_on=today))
    assert a.assignee.id == sales.id
    assert b.assignee.id == pm.id
    explicit = await activity.set_follow_up(
        db_session, pm_ctx, with_sp.id, FollowUpSet(due_on=today, assignee_user_id=org.owner.id)
    )
    assert explicit.assignee.id == org.owner.id

    # The salesperson leaves the team: the default falls back to the caller.
    await db_session.execute(
        delete(Membership).where(
            Membership.organization_id == org.id, Membership.user_id == sales.id
        )
    )
    await db_session.commit()
    again = await activity.set_follow_up(db_session, pm_ctx, with_sp.id, FollowUpSet(due_on=today))
    assert again.assignee.id == pm.id


async def test_mark_done_adds_timeline_entry(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings, name="Olive Owner")
    target = await lead(db_session, org.ctx)
    today = await orgs.org_today(db_session, org.ctx)
    fu = await activity.set_follow_up(
        db_session, org.ctx, target.id, FollowUpSet(due_on=today, note="Send revised quote")
    )
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        done = await c.post(f"{FOLLOW_UPS}/{fu.id}/complete")
        assert done.status_code == 204
        again = await c.post(f"{FOLLOW_UPS}/{fu.id}/complete")
        assert again.status_code == 422
        assert _code(again.json()) == ["follow_up_closed"]
        cleared_after = await c.delete(f"{FOLLOW_UPS}/{fu.id}")
        assert cleared_after.status_code == 422
        got = (await c.get(f"{FOLLOW_UPS}/{fu.id}")).json()
        assert got["status"] == "done"
        state = (await c.get(follow_up_url(target.id))).json()
        assert state["follow_up"] is None
        timeline = (await c.get(timeline_url(target.id))).json()
    entry = timeline[0]
    assert entry["type"] == "follow_up_completed"
    assert entry["body"] == f"Follow-up done (due {today.isoformat()}): Send revised quote"
    assert entry["author"]["display_name"] == "Olive Owner"
    assert entry["can_edit"] is False


async def test_clear(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    today = await orgs.org_today(db_session, org.ctx)
    fu = await activity.set_follow_up(db_session, org.ctx, target.id, FollowUpSet(due_on=today))
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.delete(f"{FOLLOW_UPS}/{fu.id}")).status_code == 204
        assert (await c.delete(f"{FOLLOW_UPS}/{fu.id}")).status_code == 422
        assert (await c.get(follow_up_url(target.id))).json()["follow_up"] is None
        timeline = (await c.get(timeline_url(target.id))).json()
    assert [e["type"] for e in timeline] == ["created"]  # clearing adds no entry
    (row,) = await _open_rows(db_session, target.id)
    assert row.status == "cleared"
    assert row.closed_by_user_id == org.owner.id


async def test_concurrent_set_leaves_one_open(
    test_engine: AsyncEngine, test_settings: Settings
) -> None:
    async with committed_org(test_engine, test_settings) as world:

        async def put(days: int) -> None:
            async with AsyncSession(test_engine, expire_on_commit=False) as db:
                ctx = await tenant_context(db, world.owner_id, world.org_id)
                await db.commit()
                today = await orgs.org_today(db, ctx)
                await activity.set_follow_up(
                    db, ctx, world.lead_id, FollowUpSet(due_on=today + timedelta(days=days))
                )

        await asyncio.gather(*(put(d) for d in range(4)))
        async with AsyncSession(test_engine) as db:
            statuses = list(
                (
                    await db.execute(
                        select(LeadFollowUp.status).where(LeadFollowUp.lead_id == world.lead_id)
                    )
                ).scalars()
            )
        assert sorted(statuses) == ["open", "replaced", "replaced", "replaced"]


async def test_concurrent_complete_adds_one_entry(
    test_engine: AsyncEngine, test_settings: Settings
) -> None:
    async with committed_org(test_engine, test_settings) as world:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, world.owner_id, world.org_id)
            today = await orgs.org_today(db, ctx)
            fu = await activity.set_follow_up(db, ctx, world.lead_id, FollowUpSet(due_on=today))

        async def complete() -> bool:
            async with AsyncSession(test_engine, expire_on_commit=False) as db:
                ctx = await tenant_context(db, world.owner_id, world.org_id)
                await db.commit()
                try:
                    await activity.complete_follow_up(db, ctx, fu.id)
                except BusinessRuleError:
                    return False
                return True

        results = await asyncio.gather(complete(), complete())
        assert sorted(results) == [False, True]
        async with AsyncSession(test_engine) as db:
            count = await db.scalar(
                select(func.count())
                .select_from(LeadActivity)
                .where(LeadActivity.lead_id == world.lead_id)
            )
        assert count == 1


# --- AC7: closed leads --------------------------------------------------------------------------


@pytest.mark.parametrize("status", [LeadStatus.WON, LeadStatus.LOST])
async def test_closed_lead_no_follow_up_but_notes_ok(
    app: FastAPI, db_session: AsyncSession, settings: Settings, status: LeadStatus
) -> None:
    org = await new_org(db_session, settings)
    target = await lead(db_session, org.ctx)
    today = await orgs.org_today(db_session, org.ctx)
    old = await activity.set_follow_up(db_session, org.ctx, target.id, FollowUpSet(due_on=today))
    await leads.change_status(db_session, org.ctx, target.id, LeadStatusChangeIn(status=status))
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        rejected = await c.put(follow_up_url(target.id), json={"due_on": today.isoformat()})
        assert rejected.status_code == 422
        assert _code(rejected.json()) == ["lead_closed"]
        note = await c.post(
            f"/api/v1/leads/{target.id}/activities", json={"kind": "note", "body": "Still here"}
        )
        assert note.status_code == 201
        # An old reminder on a closed lead can still be closed.
        assert (await c.post(f"{FOLLOW_UPS}/{old.id}/complete")).status_code == 204


# --- AC9: tenancy -------------------------------------------------------------------------------


async def test_follow_up_on_foreign_lead_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Scoped route proof: A can't read or set a follow-up on B's lead; B's rows are unchanged."""
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    b_lead = await lead(db_session, b.ctx)
    today = await orgs.org_today(db_session, b.ctx)
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        put = await c.put(follow_up_url(b_lead.id), json={"due_on": today.isoformat()})
        got = await c.get(follow_up_url(b_lead.id))
        unknown = await c.put(follow_up_url(uuid4()), json={"due_on": today.isoformat()})
    for response in (put, got, unknown):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert str(b_lead.id) not in put.text
    assert await _open_rows(db_session, b_lead.id) == []


async def test_assignee_from_other_org_rejected(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    client_user, _ = await member(db_session, settings, a, Role.CLIENT)
    target = await lead(db_session, a.ctx)
    today = await orgs.org_today(db_session, a.ctx)
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        for assignee in (b.owner.id, client_user.id, uuid4()):
            response = await c.put(
                follow_up_url(target.id),
                json={"due_on": today.isoformat(), "assignee_user_id": str(assignee)},
            )
            assert response.status_code == 422, response.text
            assert fields_of(response.json()) == ["body.assignee_user_id"]
            assert _code(response.json()) == ["invalid_assignee"]
    assert await _open_rows(db_session, target.id) == []


async def test_service_follow_up_ids_are_org_scoped(
    db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    b_lead = await lead(db_session, b.ctx)
    today = await orgs.org_today(db_session, b.ctx)
    fu = await activity.set_follow_up(db_session, b.ctx, b_lead.id, FollowUpSet(due_on=today))
    for call in (activity.get_follow_up, activity.complete_follow_up, activity.clear_follow_up):
        with pytest.raises(NotFoundError):
            await call(db_session, a.ctx, fu.id)
    assert [r.status for r in await _open_rows(db_session, b_lead.id)] == ["open"]


# --- AC5: the "Follow-ups due" list --------------------------------------------------------------


async def _follow_up(
    db: AsyncSession, ctx: TenantContext, due: date, *, assignee: UUID | None = None
) -> UUID:
    target = await lead(db, ctx, title=f"Due {due.isoformat()}")
    out = await activity.set_follow_up(
        db, ctx, target.id, FollowUpSet(due_on=due, assignee_user_id=assignee), now=EARLIER
    )
    return out.id


async def test_due_list_buckets_and_scope(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    await set_timezone(db_session, org.id, "America/Los_Angeles")
    pm, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    today = date(2026, 12, 11)  # in Los Angeles at NOW
    later = await _follow_up(db_session, org.ctx, today + timedelta(days=8))
    upcoming_far = await _follow_up(db_session, org.ctx, today + timedelta(days=7))
    upcoming = await _follow_up(db_session, org.ctx, today + timedelta(days=1))
    due_today = await _follow_up(db_session, org.ctx, today)
    overdue_old = await _follow_up(db_session, org.ctx, today - timedelta(days=5))
    overdue = await _follow_up(db_session, org.ctx, today - timedelta(days=1))
    pms = await _follow_up(db_session, org.ctx, today, assignee=pm.id)
    done = await _follow_up(db_session, org.ctx, today)
    await activity.complete_follow_up(db_session, org.ctx, done)
    archived_id = await _follow_up(db_session, org.ctx, today)
    archived = await activity.get_follow_up(db_session, org.ctx, archived_id)
    await leads.archive_lead(db_session, org.ctx, archived.lead_id)

    everyone = await activity.list_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert [(f.id, f.bucket) for f in everyone] == [
        (overdue_old, "overdue"),
        (overdue, "overdue"),
        (due_today, "today"),
        (pms, "today"),
        (upcoming, "upcoming"),
        (upcoming_far, "upcoming"),
    ]
    assert later not in {f.id for f in everyone}

    mine = await activity.list_follow_ups_due(db_session, org.ctx, scope="mine", now=NOW)
    assert pms not in {f.id for f in mine}
    assert len(mine) == 5
    pm_mine = await activity.list_follow_ups_due(db_session, pm_ctx, scope="mine", now=NOW)
    assert [f.id for f in pm_mine] == [pms]
    pm_all = await activity.list_follow_ups_due(db_session, pm_ctx, scope="all", now=NOW)
    assert [f.id for f in pm_all] == [f.id for f in everyone]


async def test_due_list_api(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    today = await orgs.org_today(db_session, org.ctx)
    target = await lead(db_session, org.ctx, title="Garage")
    await activity.set_follow_up(
        db_session, org.ctx, target.id, FollowUpSet(due_on=today, assignee_user_id=pm.id)
    )
    async with await client_for(app, db_session, pm.id, org.id) as c:
        mine = await c.get(FOLLOW_UPS)
        everyone = await c.get(FOLLOW_UPS, params={"scope": "all"})
        bad = await c.get(FOLLOW_UPS, params={"scope": "others"})
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        owner_mine = await c.get(FOLLOW_UPS)
    assert mine.status_code == 200
    (row,) = mine.json()
    assert row["lead_id"] == str(target.id)
    assert row["lead_title"] == "Garage"
    assert row["bucket"] == "today"
    assert everyone.json() == mine.json()
    assert bad.status_code == 422
    assert owner_mine.json() == []


async def test_buckets_use_org_local_day(db_session: AsyncSession, settings: Settings) -> None:
    """The same rows and the same instant give different buckets in Auckland and Los Angeles;
    an organization without a stored zone uses DEFAULT_ORG_TIMEZONE (America/New_York)."""
    results: dict[str, list[tuple[date, str]]] = {}
    for zone in ("Pacific/Auckland", "America/Los_Angeles", None):
        org = await new_org(db_session, settings)
        await set_timezone(db_session, org.id, zone)
        for due in (date(2026, 12, 11), date(2026, 12, 12)):
            await _follow_up(db_session, org.ctx, due)
        rows = await activity.list_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
        results[str(zone)] = [(f.due_on, f.bucket) for f in rows]
        counts = await activity.count_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
        results[f"{zone}-counts"] = [(date.min, f"{counts.overdue}/{counts.due_today}")]
    # Auckland: 19:00 on 12 Dec, so the 11th is overdue and the 12th is today.
    assert results["Pacific/Auckland"] == [
        (date(2026, 12, 11), "overdue"),
        (date(2026, 12, 12), "today"),
    ]
    # Los Angeles: 22:00 on 11 Dec, so the 11th is still today and the 12th is upcoming.
    assert results["America/Los_Angeles"] == [
        (date(2026, 12, 11), "today"),
        (date(2026, 12, 12), "upcoming"),
    ]
    # New York (default): 01:00 on 12 Dec.
    assert results["None"] == [(date(2026, 12, 11), "overdue"), (date(2026, 12, 12), "today")]
    assert results["Pacific/Auckland-counts"] == [(date.min, "1/1")]
    assert results["America/Los_Angeles-counts"] == [(date.min, "0/1")]

    # One minute before local midnight in Los Angeles the 11th is still today; at midnight it is
    # overdue.
    org = await new_org(db_session, settings)
    await set_timezone(db_session, org.id, "America/Los_Angeles")
    await _follow_up(db_session, org.ctx, date(2026, 12, 11))
    before_midnight = datetime(2026, 12, 12, 7, 59, tzinfo=UTC)
    at_midnight = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    (row,) = await activity.list_follow_ups_due(
        db_session, org.ctx, scope="all", now=before_midnight
    )
    assert row.bucket == "today"
    (row,) = await activity.list_follow_ups_due(db_session, org.ctx, scope="all", now=at_midnight)
    assert row.bucket == "overdue"
