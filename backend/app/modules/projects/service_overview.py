"""Project overview service (S1-010): the job dashboard read.

Built only from the projects and people services plus the organization's date. Read-only; the
contract value is omitted by `projects.service.get_project` for callers without
`financials.view`. Unknown, foreign, archived or not-assigned projects are 404.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects
from app.modules.projects import service_people
from app.modules.projects.models import ProjectStatus
from app.modules.projects.schemas_overview import (
    ProjectOverviewOut,
    ProjectTimelineOut,
    TimelineState,
)
from app.modules.projects.schemas_people import TeamMemberOnProject

_MANAGER_ROLES = (Role.PROJECT_MANAGER, Role.OWNER)


def compute_timeline(
    today: date, start: date | None, end: date | None, status: ProjectStatus
) -> ProjectTimelineOut:
    """Day counts from plain `date` arithmetic (exact across month and year ends). Closed
    projects get no counts. Overdue (end passed) overrides not-started."""
    if status == ProjectStatus.CLOSED:
        return ProjectTimelineOut(
            org_today=today,
            state=TimelineState.CLOSED,
            days_until_start=None,
            days_remaining=None,
            overdue_days=None,
        )
    if start is None and end is None:
        return ProjectTimelineOut(
            org_today=today,
            state=TimelineState.NO_DATES,
            days_until_start=None,
            days_remaining=None,
            overdue_days=None,
        )
    days_until_start = (start - today).days if start is not None and start > today else None
    days_remaining: int | None = None
    overdue_days: int | None = None
    state = TimelineState.NOT_STARTED if days_until_start is not None else TimelineState.IN_PROGRESS
    if end is not None:
        if end >= today:
            days_remaining = (end - today).days
        else:
            overdue_days = (today - end).days
            state = TimelineState.OVERDUE
    return ProjectTimelineOut(
        org_today=today,
        state=state,
        days_until_start=days_until_start,
        days_remaining=days_remaining,
        overdue_days=overdue_days,
    )


async def _manager(
    db: AsyncSession, ctx: TenantContext, team: list[TeamMemberOnProject]
) -> TeamMemberOnProject | None:
    """The first current Project Manager (else Owner) on the team; with none (the last one was
    demoted or removed), an organization Owner, so the dashboard always shows a manager."""
    for role in _MANAGER_ROLES:
        for member in team:
            if not member.is_former_member and member.role == role:
                return member
    owners = [m for m in await orgs.list_team_members(db, ctx) if m.role == Role.OWNER]
    if not owners:
        return None
    owner = owners[0]  # sorted by name, so the choice is stable
    return TeamMemberOnProject(
        user_id=owner.user_id, name=owner.name, role=owner.role, is_former_member=False
    )


async def get_overview(
    db: AsyncSession, ctx: TenantContext, project_id: UUID, *, now: datetime | None = None
) -> ProjectOverviewOut:
    """The dashboard data for a project the caller may see; otherwise `NotFoundError`.
    Pass `now` (timezone-aware) in tests to fix the organization's "today"."""
    ctx.require_any(*projects.VIEW_PERMS)
    project = await projects.get_project(db, ctx, project_id)
    people = await service_people.get_people(db, ctx, project_id)
    today = await orgs.org_today(db, ctx, now=now)
    return ProjectOverviewOut(
        project=project,
        people=people,
        manager=await _manager(db, ctx, people.team),
        timeline=compute_timeline(
            today, project.start_date, project.projected_completion_date, project.status
        ),
    )
