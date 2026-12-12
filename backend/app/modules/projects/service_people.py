"""Project people summaries (S1-008 stub; S1-009 owns this file afterwards).

`summaries_for` is called once per page by `get_project`, `list_projects` and `list_active_jobs`.
The stub returns each project's team names (team rows + `orgs.service.get_display_names`) and no
client names (project clients arrive with S1-009).
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.orgs import service as orgs
from app.modules.projects.models import ProjectTeamMember
from app.modules.projects.schemas import PersonRef, ProjectPeopleSummary

FORMER_TEAMMATE = "Former teammate"


async def summaries_for(
    db: AsyncSession, ctx: TenantContext, project_ids: Sequence[UUID]
) -> dict[UUID, ProjectPeopleSummary]:
    """One summary per id in `project_ids` (empty team for ids with no rows). Scoped to
    `ctx.organization_id`; callers pass only ids they already checked are visible."""
    ids = list(dict.fromkeys(project_ids))
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(ProjectTeamMember.project_id, ProjectTeamMember.user_id)
            .where(
                ProjectTeamMember.organization_id == ctx.organization_id,
                ProjectTeamMember.project_id.in_(ids),
            )
            .order_by(ProjectTeamMember.created_at, ProjectTeamMember.id)
        )
    ).all()
    names = await orgs.get_display_names(db, ctx, {user_id for _, user_id in rows})
    teams: dict[UUID, list[PersonRef]] = {project_id: [] for project_id in ids}
    for project_id, user_id in rows:
        teams[project_id].append(PersonRef(id=user_id, name=names.get(user_id, FORMER_TEAMMATE)))
    return {
        project_id: ProjectPeopleSummary(
            team=sorted(team, key=lambda p: (p.name.casefold(), str(p.id))), client_names=[]
        )
        for project_id, team in teams.items()
    }
