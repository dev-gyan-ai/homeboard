"""Dashboard services: `ctx: TenantContext` first, `ctx.require(...)` before anything else.

Read-only. Every figure comes from another module's service function (which scopes by the
caller's organization and applies its own permission and visibility rules); this module has no
queries of its own."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.dashboard.schemas import (
    ActiveJobOut,
    ActiveJobsOut,
    FollowUpsDueOut,
    GettingStartedOut,
    LeadsSummaryOut,
)
from app.modules.leads import service as leads
from app.modules.leads.activity import service as follow_ups
from app.modules.leads.options import OPEN_STATUSES, LeadStatus
from app.modules.leads.schemas import LeadFilters
from app.modules.projects import service as projects

FOLLOW_UP_ITEMS = 5
ACTIVE_JOBS = 10
VIEW_PROJECT_PERMS = (Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)


async def leads_summary(db: AsyncSession, ctx: TenantContext) -> LeadsSummaryOut:
    """New leads, open leads (not Won or Lost) and the open leads' estimated value."""
    ctx.require(Perm.LEADS_MANAGE)
    new = await leads.list_leads(db, ctx, LeadFilters(statuses=[LeadStatus.NEW]), limit=1)
    open_ = await leads.list_leads(
        db, ctx, LeadFilters(statuses=sorted(OPEN_STATUSES, key=lambda s: s.value)), limit=1
    )
    return LeadsSummaryOut(
        new_count=new.total_count,
        open_count=open_.total_count,
        open_value=open_.open_estimated_value_total,
    )


async def follow_ups_due(db: AsyncSession, ctx: TenantContext) -> FollowUpsDueOut:
    """The caller's overdue and due-today follow-ups: counts, and the first five."""
    ctx.require(Perm.LEADS_MANAGE)  # count_follow_ups_due raises without it; check first
    now = datetime.now(UTC)  # one instant for both reads, so the buckets agree
    counts = await follow_ups.count_follow_ups_due(db, ctx, scope="mine", now=now)
    listed = await follow_ups.list_follow_ups_due(db, ctx, scope="mine", now=now)
    due = [f for f in listed if f.bucket in ("overdue", "today")]
    return FollowUpsDueOut(
        overdue_count=counts.overdue,
        due_today_count=counts.due_today,
        items=due[:FOLLOW_UP_ITEMS],
    )


async def active_jobs(db: AsyncSession, ctx: TenantContext) -> ActiveJobsOut:
    """In-progress projects the caller may see (latest start first, at most ten). The contract
    value is present only when the projects service included it (`financials.view`)."""
    ctx.require_any(*VIEW_PROJECT_PERMS)
    rows = await projects.list_active_jobs(db, ctx, limit=ACTIVE_JOBS)
    items: list[ActiveJobOut] = []
    for row in rows:
        data: dict[str, object] = {
            "id": row.id,
            "name": row.name,
            "number": row.number,
            "client_names": row.people.client_names,
            "projected_completion_date": row.projected_completion_date,
        }
        if ctx.has(Perm.FINANCIALS_VIEW) and "contract_value" in row.model_fields_set:
            data["contract_value"] = row.contract_value
        items.append(ActiveJobOut.model_validate(data))
    return ActiveJobsOut(items=items)


async def getting_started(db: AsyncSession, ctx: TenantContext) -> GettingStartedOut:
    """True for an organization with no projects and (for callers who may see leads) no leads.
    Only a boolean leaves: no lead data reaches users without `leads.manage`."""
    ctx.require(Perm.APP_ACCESS)
    if await projects.org_has_projects(db, ctx):
        return GettingStartedOut(show=False)
    if ctx.has(Perm.LEADS_MANAGE):
        everything = await leads.list_leads(db, ctx, LeadFilters(), limit=1)
        if everything.total_count > 0:
            return GettingStartedOut(show=False)
    return GettingStartedOut(show=True)
