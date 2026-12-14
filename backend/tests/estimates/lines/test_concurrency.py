"""S2-006 AC7 with real sessions: edits lock the estimate row, so of two racers with the same
`base_version` exactly one wins; a stale `base_version` changes nothing."""

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from app.modules.estimates.header import service as header
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import EstimateCreate
from app.modules.estimates.lines import service
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.lines.schemas import GroupCreate, LineCreate, LineUpdate
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects import service as projects
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context

Race = tuple[UUID, UUID, UUID, UUID, UUID]  # org, owner, pm, estimate, line


@pytest.fixture
async def race(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Race]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm, Role.PROJECT_MANAGER)
        ctx = await tenant_context(db, owner.id, org.id)
        project = await projects.create_project(db, ctx, ProjectCreate(name="Race"))
        made = await header.create_estimate(db, ctx, EstimateCreate(project_id=project.id))
        code = await cost_codes.create_cost_code(db, ctx, CostCodeCreate(code="R1", name="Race"))
        await service.add_group(db, ctx, made.id, GroupCreate(name="G"))
        sheet = await service.add_line(
            db,
            ctx,
            made.id,
            LineCreate.model_validate(
                {
                    "description": "L",
                    "cost_code_id": code.id,
                    "quantity": "1",
                    "unit": "ea",
                    "unit_cost": "10.00",
                }
            ),
        )
        line_id = sheet.lines[0].id
    try:
        yield org.id, owner.id, pm.id, made.id, line_id
    finally:
        async with AsyncSession(test_engine) as db:
            for model in (
                AuditLog,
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


async def _lock_version(engine: AsyncEngine, estimate_id: UUID) -> int:
    async with AsyncSession(engine) as db:
        value = await db.scalar(select(Estimate.lock_version).where(Estimate.id == estimate_id))
        assert value is not None
        return value


async def test_two_sessions_serialised(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, estimate_id, line_id = race
    base = await _lock_version(test_engine, estimate_id)

    async def edit(user_id: UUID, quantity: str) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            try:
                await service.update_line(
                    db,
                    ctx,
                    line_id,
                    LineUpdate.model_validate({"quantity": quantity, "base_version": base}),
                )
            except ConflictError as exc:
                return exc.code
            return "ok"

    results = await asyncio.gather(edit(owner_id, "2"), edit(pm_id, "3"))
    assert sorted(results) == ["estimate_stale", "ok"]
    assert await _lock_version(test_engine, estimate_id) == base + 1


async def test_stale_base_version_409_nothing_changed(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, _, estimate_id, line_id = race
    base = await _lock_version(test_engine, estimate_id)
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        ctx = await tenant_context(db, owner_id, org_id)
        await service.update_line(
            db, ctx, line_id, LineUpdate.model_validate({"quantity": "2", "base_version": base})
        )
        with pytest.raises(ConflictError) as err:
            await service.update_line(
                db,
                ctx,
                line_id,
                LineUpdate.model_validate({"quantity": "9", "base_version": base}),
            )
        assert err.value.code == "estimate_stale"
        assert "reload" in err.value.message
        with pytest.raises(ConflictError):
            await service.delete_line(db, ctx, line_id, base_version=base)
    async with AsyncSession(test_engine) as db:
        row = await db.scalar(select(EstimateLine).where(EstimateLine.id == line_id))
        assert row is not None
        assert row.quantity == Decimal("2.000")  # the first writer's value survived
    assert await _lock_version(test_engine, estimate_id) == base + 1


async def test_edit_and_delete_race_leaves_one_outcome(
    test_engine: AsyncEngine, race: Race
) -> None:
    org_id, owner_id, pm_id, estimate_id, line_id = race
    base = await _lock_version(test_engine, estimate_id)

    async def update() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            try:
                await service.update_line(
                    db, ctx, line_id, LineUpdate.model_validate({"quantity": "5"})
                )
            except Exception as exc:
                return type(exc).__name__
            return "ok"

    async def remove() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, pm_id, org_id)
            try:
                await service.delete_line(db, ctx, line_id, base_version=None)
            except Exception as exc:
                return type(exc).__name__
            return "ok"

    results = await asyncio.gather(update(), remove())
    assert results.count("ok") >= 1
    assert set(results) <= {"ok", "NotFoundError"}
    assert await _lock_version(test_engine, estimate_id) in {base + 1, base + 2}
