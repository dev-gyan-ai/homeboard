"""S1-009 AC4 under concurrency: two managers each remove the other from a project at the same
time. The project-row lock serializes them, so exactly one succeeds and one manager stays."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects import service, service_people
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from app.modules.projects.service_people import LastProjectManagerError
from tests.factories import add_member, make_org, make_user, tenant_context


@pytest.fixture
async def committed_project(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, UUID, list[UUID]]]:
    """An org (Owner + Project Manager) and a project with both on its team, committed for real
    (outside the per-test rollback), so two sessions can race."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm, Role.PROJECT_MANAGER)
        ctx = await tenant_context(db, owner.id, org.id)
        project = await service.create_project(db, ctx, ProjectCreate(name="Race"))
        await service.add_team_member_rows(db, ctx, project.id, [pm.id])
    try:
        yield org.id, project.id, [owner.id, pm.id]
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(
                delete(ProjectTeamMember).where(ProjectTeamMember.organization_id == org.id)
            )
            await db.execute(delete(Project).where(Project.organization_id == org.id))
            await db.execute(
                delete(ProjectNumberSequence).where(ProjectNumberSequence.organization_id == org.id)
            )
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([owner.id, pm.id])))
            await db.commit()


async def test_concurrent_removals_keep_one_manager(
    test_engine: AsyncEngine, committed_project: tuple[UUID, UUID, list[UUID]]
) -> None:
    org_id, project_id, (owner_id, pm_id) = committed_project

    async def act(actor: UUID, target: UUID) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, actor, org_id)
            await db.commit()  # end the read transaction before the locked one starts
            try:
                await service_people.remove_team_member(db, ctx, project_id, target)
            except LastProjectManagerError:
                return "blocked"
            return "ok"

    results = await asyncio.gather(act(owner_id, pm_id), act(pm_id, owner_id))
    assert sorted(results) == ["blocked", "ok"]
    async with AsyncSession(test_engine) as db:
        remaining = list(
            (
                await db.scalars(
                    select(ProjectTeamMember.user_id).where(
                        ProjectTeamMember.project_id == project_id
                    )
                )
            ).all()
        )
    assert len(remaining) == 1
    assert remaining[0] in (owner_id, pm_id)
