"""S2-009 AC10 with real sessions: the row lock serialises two "Create new version" requests."""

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
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.versions import service
from app.modules.estimates.versions.models import EstimateStatusChange
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects import service as projects
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.estimates.versions.kit import draft_with_lines
from tests.factories import add_member, make_org, make_user, tenant_context

Race = tuple[UUID, UUID, UUID, UUID]  # org, owner, pm, sent estimate


@pytest.fixture
async def race(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Race]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm, Role.PROJECT_MANAGER)
        ctx = await tenant_context(db, owner.id, org.id)
        project = await projects.create_project(db, ctx, ProjectCreate(name="Race"))
        estimate_id = await draft_with_lines(db, ctx, project_id=project.id)
        await service.mark_sent(db, ctx, estimate_id)
    try:
        yield org.id, owner.id, pm.id, estimate_id
    finally:
        async with AsyncSession(test_engine) as db:
            for model in (
                AuditLog,
                EstimateStatusChange,
                EstimateLine,
                EstimateGroup,
                Estimate,
                CostCode,
                ProjectTeamMember,
                Project,
                ProjectNumberSequence,
            ):
                await db.execute(
                    delete(model).where(model.organization_id == org.id)  # type: ignore[attr-defined]
                )
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([owner.id, pm.id])))
            await db.commit()


async def _new_version(
    engine: AsyncEngine, org_id: UUID, user_id: UUID, estimate_id: UUID, base: int | None
) -> str:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        ctx = await tenant_context(db, user_id, org_id)
        try:
            await service.create_new_version(db, ctx, estimate_id, base_version=base)
        except ConflictError as exc:
            return exc.code
        return "ok"


async def test_two_new_version_requests_one_wins(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, estimate_id = race
    results = await asyncio.gather(
        _new_version(test_engine, org_id, owner_id, estimate_id, None),
        _new_version(test_engine, org_id, pm_id, estimate_id, None),
    )
    assert sorted(results) == ["invalid_transition", "ok"]
    async with AsyncSession(test_engine) as db:
        rows = list(
            (
                await db.execute(
                    select(Estimate)
                    .where(Estimate.organization_id == org_id)
                    .order_by(Estimate.version)
                )
            ).scalars()
        )
    assert [(r.version, r.status, r.is_latest) for r in rows] == [
        (1, "superseded", False),
        (2, "draft", True),
    ]


async def test_stale_status_change_409(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, estimate_id = race
    async with AsyncSession(test_engine) as db:
        base = await db.scalar(select(Estimate.lock_version).where(Estimate.id == estimate_id))
    assert base is not None
    first = await _new_version(test_engine, org_id, owner_id, estimate_id, base - 1)
    assert first == "estimate_stale"
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        ctx = await tenant_context(db, pm_id, org_id)
        await service.mark_accepted(db, ctx, estimate_id, base_version=base)
        with pytest.raises(ConflictError) as err:
            await service.mark_accepted(db, ctx, estimate_id, base_version=base)
        assert err.value.code == "estimate_stale"
    async with AsyncSession(test_engine) as db:
        row = await db.scalar(select(Estimate).where(Estimate.id == estimate_id))
        assert row is not None
        assert row.status == "accepted"
        assert row.lock_version == base + 1
        changes = (
            await db.execute(
                select(EstimateStatusChange).where(EstimateStatusChange.estimate_id == estimate_id)
            )
        ).all()
        assert len(changes) == 2  # sent, accepted: the stale call changed nothing


async def test_accept_and_new_version_race_has_one_outcome(
    test_engine: AsyncEngine, race: Race
) -> None:
    org_id, owner_id, pm_id, estimate_id = race

    async def accept() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, pm_id, org_id)
            try:
                await service.mark_accepted(db, ctx, estimate_id)
            except ConflictError as exc:
                return exc.code
            return "ok"

    results = await asyncio.gather(
        accept(), _new_version(test_engine, org_id, owner_id, estimate_id, None)
    )
    assert sorted(results) == ["invalid_transition", "ok"]
