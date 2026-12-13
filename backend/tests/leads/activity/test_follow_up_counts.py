"""S1-005 AC10: `count_follow_ups_due`, the interface S1-014's dashboard reads."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.schemas import FollowUpSet
from app.modules.leads.models import Lead
from tests.leads.activity.kit import set_timezone
from tests.leads.leadkit import lead, member, new_org

NOW = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)  # 11 December in Los Angeles
EARLIER = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TODAY = date(2026, 12, 11)


async def test_counts_match_list_scope_and_archived(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    await set_timezone(db_session, org.id, "America/Los_Angeles")
    pm, pm_ctx = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    plan = [
        (TODAY - timedelta(days=3), None),
        (TODAY - timedelta(days=1), pm.id),
        (TODAY, None),
        (TODAY, None),
        (TODAY, pm.id),
        (TODAY + timedelta(days=1), None),  # upcoming: not counted
    ]
    lead_ids = []
    for due, assignee in plan:
        target = await lead(db_session, org.ctx)
        lead_ids.append(target.id)
        await activity.set_follow_up(
            db_session,
            org.ctx,
            target.id,
            FollowUpSet(due_on=due, assignee_user_id=assignee),
            now=EARLIER,
        )

    everyone = await activity.count_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert (everyone.overdue, everyone.due_today) == (2, 3)
    listed = await activity.list_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert everyone.overdue == sum(1 for f in listed if f.bucket == "overdue")
    assert everyone.due_today == sum(1 for f in listed if f.bucket == "today")

    owner_mine = await activity.count_follow_ups_due(db_session, org.ctx, now=NOW)  # default mine
    assert (owner_mine.overdue, owner_mine.due_today) == (1, 2)
    pm_mine = await activity.count_follow_ups_due(db_session, pm_ctx, scope="mine", now=NOW)
    assert (pm_mine.overdue, pm_mine.due_today) == (1, 1)

    await leads.archive_lead(db_session, org.ctx, lead_ids[0])
    after = await activity.count_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert (after.overdue, after.due_today) == (1, 3)

    # The org's day: at 08:00 UTC it is midnight in Los Angeles, so "today" rows become overdue.
    next_day = await activity.count_follow_ups_due(
        db_session, org.ctx, scope="all", now=datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    )
    assert (next_day.overdue, next_day.due_today) == (4, 1)


async def test_counts_require_leads_manage(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    _, office = await member(db_session, settings, org, Role.OFFICE)
    with pytest.raises(PermissionDeniedError):
        await activity.count_follow_ups_due(db_session, office)


async def test_counts_ignore_other_orgs(db_session: AsyncSession, settings: Settings) -> None:
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    b_lead = await lead(db_session, b.ctx)
    await activity.set_follow_up(
        db_session, b.ctx, b_lead.id, FollowUpSet(due_on=TODAY), now=EARLIER
    )
    counts = await activity.count_follow_ups_due(db_session, a.ctx, scope="all", now=NOW)
    assert (counts.overdue, counts.due_today) == (0, 0)


async def test_possible_spam_leads_are_not_in_list_or_counts(
    db_session: AsyncSession, settings: Settings
) -> None:
    """S1-007 review A3 (decided 2026-12-12): a follow-up on a possible-spam lead is not listed
    or counted; it comes back when the lead is marked "Not spam"."""
    org = await new_org(db_session, settings)
    await set_timezone(db_session, org.id, "America/Los_Angeles")
    real = await lead(db_session, org.ctx)
    flagged = await lead(db_session, org.ctx)
    for target in (real, flagged):
        await activity.set_follow_up(
            db_session, org.ctx, target.id, FollowUpSet(due_on=TODAY), now=EARLIER
        )
    await db_session.execute(update(Lead).where(Lead.id == flagged.id).values(possible_spam=True))
    await db_session.commit()
    listed = await activity.list_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert [f.lead_id for f in listed] == [real.id]
    counts = await activity.count_follow_ups_due(db_session, org.ctx, scope="all", now=NOW)
    assert (counts.overdue, counts.due_today) == (0, 1)
