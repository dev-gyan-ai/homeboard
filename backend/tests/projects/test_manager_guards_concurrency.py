"""S1-015 AC3 with two real sessions: the guard takes the project-row locks S1-009 takes (plus
the owner-row lock), so concurrent changes can't leave a project with no Owner or Project
Manager. Exactly one of each racing pair succeeds."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.orgs import service as orgs
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.orgs.service import SoleProjectManagerError
from app.modules.projects import service, service_people
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from app.modules.projects.service_people import LastProjectManagerError
from tests.factories import add_member, make_org, make_user, tenant_context

Race = tuple[UUID, UUID, UUID, UUID, UUID]  # org, project, owner, pm1, pm2


@pytest.fixture
async def race(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Race]:
    """An org with an Owner (not on the project) and two Project Managers who are the project's
    whole team, committed for real."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm1 = await make_user(db, test_settings)
        pm2 = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm1, Role.PROJECT_MANAGER)
        await add_member(db, org.id, pm2, Role.PROJECT_MANAGER)
        pm1_ctx = await tenant_context(db, pm1.id, org.id)
        project = await service.create_project(db, pm1_ctx, ProjectCreate(name="Race"))
        await service.add_team_member_rows(db, pm1_ctx, project.id, [pm2.id])
    try:
        yield org.id, project.id, owner.id, pm1.id, pm2.id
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
            await db.execute(delete(User).where(User.id.in_([owner.id, pm1.id, pm2.id])))
            await db.commit()


async def _membership_id(engine: AsyncEngine, org_id: UUID, user_id: UUID) -> UUID:
    async with AsyncSession(engine) as db:
        found = await db.scalar(
            select(Membership.id).where(
                Membership.organization_id == org_id, Membership.user_id == user_id
            )
        )
    assert found is not None
    return found


async def _managers_on_team(engine: AsyncEngine, org_id: UUID, project_id: UUID) -> int:
    async with AsyncSession(engine) as db:
        team = list(
            (
                await db.scalars(
                    select(ProjectTeamMember.user_id).where(
                        ProjectTeamMember.project_id == project_id
                    )
                )
            ).all()
        )
        roles = list(
            (
                await db.scalars(
                    select(Membership.role).where(
                        Membership.organization_id == org_id, Membership.user_id.in_(team)
                    )
                )
            ).all()
        )
    return sum(1 for role in roles if role in ("owner", "project_manager"))


async def test_two_concurrent_demotions_leave_one_manager(
    test_engine: AsyncEngine, race: Race
) -> None:
    org_id, project_id, owner_id, pm1_id, pm2_id = race
    targets = {pm1_id: await _membership_id(test_engine, org_id, pm1_id)}
    targets[pm2_id] = await _membership_id(test_engine, org_id, pm2_id)

    async def demote(target_user: UUID) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            await db.commit()  # end the read transaction before the locked one starts
            try:
                await orgs.change_member_role(
                    db, ctx, membership_id=targets[target_user], role=Role.FIELD
                )
            except SoleProjectManagerError:
                return "blocked"
            return "ok"

    results = await asyncio.gather(demote(pm1_id), demote(pm2_id))
    assert sorted(results) == ["blocked", "ok"]
    assert await _managers_on_team(test_engine, org_id, project_id) == 1


@pytest.mark.parametrize("operation", ["demote", "remove"])
async def test_demotion_racing_a_team_removal_leaves_one_manager(
    test_engine: AsyncEngine, race: Race, operation: str
) -> None:
    """The S1-009 team removal of pm2 races a role change (or org removal) of pm1."""
    org_id, project_id, owner_id, pm1_id, pm2_id = race
    pm1_membership = await _membership_id(test_engine, org_id, pm1_id)

    async def org_side() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            await db.commit()
            try:
                if operation == "demote":
                    await orgs.change_member_role(
                        db, ctx, membership_id=pm1_membership, role=Role.FIELD
                    )
                else:
                    await orgs.remove_member(db, ctx, membership_id=pm1_membership)
            except SoleProjectManagerError:
                return "blocked"
            return "ok"

    async def team_side() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            await db.commit()
            try:
                await service_people.remove_team_member(db, ctx, project_id, pm2_id)
            except LastProjectManagerError:
                return "blocked"
            return "ok"

    results = await asyncio.gather(org_side(), team_side())
    assert sorted(results) == ["blocked", "ok"]
    assert await _managers_on_team(test_engine, org_id, project_id) >= 1


async def test_add_to_team_racing_member_removal_leaves_no_team_row(
    test_engine: AsyncEngine, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two sessions: an S1-009 "add to team" of a Field user who is not yet on the project
    pauses after its insert (before commit) while the org removes that user. The removal must
    wait for the add (membership `FOR SHARE`) and then delete the committed row, so nothing is
    left and a re-invited Field user sees no project. Without the lock the removal finishes
    first and the row survives."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        field = await make_user(db, test_settings)
        org = await make_org(db, owner)
        field_membership = await add_member(db, org.id, field, Role.FIELD)
        octx = await tenant_context(db, owner.id, org.id)
        project = await service.create_project(db, octx, ProjectCreate(name="Q"))
    inserted = asyncio.Event()
    gate = asyncio.Event()
    real_people = service_people._people

    async def paused_people(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> Any:
        inserted.set()  # runs after the insert and flush, before the commit
        await gate.wait()
        return await real_people(db, ctx, project_id)

    monkeypatch.setattr(service_people, "_people", paused_people)

    async def adder() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner.id, org.id)
            await db.commit()
            await service_people.add_team_members(db, ctx, project.id, [field.id])
        return "added"

    async def remover() -> str:
        await inserted.wait()
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner.id, org.id)
            await db.commit()
            await asyncio.wait_for(
                orgs.remove_member(db, ctx, membership_id=field_membership), timeout=15
            )
        return "removed"

    async def releaser() -> str:
        await inserted.wait()
        await asyncio.sleep(1)  # the removal either waits for the add or has already finished
        gate.set()
        return "released"

    try:
        results = await asyncio.gather(adder(), remover(), releaser())
        assert results == ["added", "removed", "released"]
        async with AsyncSession(test_engine) as db:
            left = await db.scalar(
                select(func.count()).where(
                    ProjectTeamMember.organization_id == org.id,
                    ProjectTeamMember.user_id == field.id,
                )
            )
            await add_member(db, org.id, field, Role.FIELD)  # invited back
            await db.commit()
            fctx = await tenant_context(db, field.id, org.id)
            with pytest.raises(NotFoundError):
                await service.require_visible_project(db, fctx, project.id)
        assert left == 0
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
            await db.execute(delete(User).where(User.id.in_([owner.id, field.id])))
            await db.commit()
