"""Fixtures for the dashboard tests (S1-014): the projects `crew` (one user per role)."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.schemas import FollowUpSet
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadOut, LeadStatusChangeIn
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects
from app.modules.projects.models import ProjectStatus
from tests.leads.leadkit import lead
from tests.projects.conftest import Crew, crew  # noqa: F401  (fixture re-export)

LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)  # lets a follow-up be created "in the past"

LEADS_SUMMARY = "/api/v1/dashboard/leads-summary"
FOLLOW_UPS = "/api/v1/dashboard/follow-ups"
ACTIVE_JOBS = "/api/v1/dashboard/active-jobs"
GETTING_STARTED = "/api/v1/dashboard/getting-started"
ALL_URLS = (LEADS_SUMMARY, FOLLOW_UPS, ACTIVE_JOBS, GETTING_STARTED)


async def make_lead(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    status: LeadStatus = LeadStatus.NEW,
    value: str | None = None,
    title: str | None = None,
) -> LeadOut:
    fields: dict[str, object] = {}
    if value is not None:
        fields["estimated_value"] = value
    if title is not None:
        fields["title"] = title
    created = await lead(db, ctx, **fields)
    if status is not LeadStatus.NEW:
        await leads.change_status(db, ctx, created.id, LeadStatusChangeIn(status=status))
    return created


async def make_follow_up(
    db: AsyncSession,
    ctx: TenantContext,
    lead_id: UUID,
    *,
    days_from_today: int,
    assignee: UUID | None = None,
) -> date:
    due = (await orgs.org_today(db, ctx)) + timedelta(days=days_from_today)
    await activity.set_follow_up(
        db, ctx, lead_id, FollowUpSet(due_on=due, assignee_user_id=assignee), now=LONG_AGO
    )
    return due


async def make_active_job(
    crew_: Crew, name: str, *, start: str | None = None, role: str = "owner", **fields: object
) -> UUID:
    created = await crew_.create(role, name=name, start_date=start, **fields)
    await projects.change_status(
        crew_.db, await crew_.ctx(role), created.id, ProjectStatus.IN_PROGRESS
    )
    return created.id
