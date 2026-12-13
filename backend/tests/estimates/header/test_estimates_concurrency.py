"""S2-005 AC6/AC7 with two real sessions: header edits and archive lock the estimate row, so of
two racers using the same `base_version` exactly one wins and the other gets 409."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.estimates.header import service
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import EstimateCreate, EstimateHeaderUpdate
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects import service as projects
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context

Race = tuple[UUID, UUID, UUID, UUID]  # org, owner, pm, estimate


@pytest.fixture
async def race(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Race]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm, Role.PROJECT_MANAGER)
        ctx = await tenant_context(db, owner.id, org.id)
        project = await projects.create_project(db, ctx, ProjectCreate(name="Race"))
        made = await service.create_estimate(db, ctx, EstimateCreate(project_id=project.id))
    try:
        yield org.id, owner.id, pm.id, made.id
    finally:
        async with AsyncSession(test_engine) as db:
            for model in (AuditLog, Estimate, ProjectTeamMember, Project, ProjectNumberSequence):
                await db.execute(
                    delete(model).where(model.organization_id == org.id)  # type: ignore[attr-defined]
                )
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([owner.id, pm.id])))
            await db.commit()


async def test_same_base_version_one_winner(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, estimate_id = race

    async def edit(user_id: UUID, name: str) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            try:
                await service.update_estimate_header(
                    db, ctx, estimate_id, EstimateHeaderUpdate(name=name, base_version=1)
                )
            except ConflictError as exc:
                return exc.code
            return "ok"

    results = await asyncio.gather(edit(owner_id, "Owner"), edit(pm_id, "Manager"))
    assert sorted(results) == ["estimate_stale", "ok"]
    async with AsyncSession(test_engine) as db:
        row = await db.scalar(select(Estimate).where(Estimate.id == estimate_id))
        assert row is not None
        assert row.lock_version == 2
        assert row.name in {"Owner", "Manager"}


async def test_edit_and_archive_race_leaves_one_outcome(
    test_engine: AsyncEngine, race: Race
) -> None:
    org_id, owner_id, pm_id, estimate_id = race

    async def edit() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            try:
                await service.update_estimate_header(
                    db, ctx, estimate_id, EstimateHeaderUpdate(name="Edited", base_version=1)
                )
            except Exception as exc:  # noqa: BLE001 (either 404 or 409 is a valid loser)
                return type(exc).__name__
            return "ok"

    async def archive() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, pm_id, org_id)
            try:
                await service.archive_estimate(db, ctx, estimate_id, base_version=1)
            except Exception as exc:  # noqa: BLE001
                return type(exc).__name__
            return "ok"

    results = await asyncio.gather(edit(), archive())
    assert results.count("ok") == 1
    async with AsyncSession(test_engine) as db:
        row = await db.scalar(select(Estimate).where(Estimate.id == estimate_id))
        assert row is not None
        archived = row.deleted_at is not None
        assert archived == (results[1] == "ok")
