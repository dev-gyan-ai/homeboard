"""S1-008 creates this section for `project_team_members`; S1-009 owns it afterwards (team routes
register their ops here)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.projects.models import ProjectTeamMember
from tests.tenancy.sections.projects_core import create_project_row
from tests.tenancy.spec import ScopedRoute, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_team_member_row(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    """Creating a project adds its creator to the team: that row is the sample."""
    project_id = await create_project_row(world, org, session)
    row_id = await session.scalar(
        select(ProjectTeamMember.id).where(
            ProjectTeamMember.organization_id == org.organization_id,
            ProjectTeamMember.project_id == project_id,
        )
    )
    assert row_id is not None
    return row_id


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project_team_member",
        table="project_team_members",
        create=create_team_member_row,
        no_access_path_reason=(
            "reachable only through its project until S1-009 adds routes; every read is scoped "
            "by ctx.organization_id (tests/projects/test_projects_isolation.py)"
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = []
