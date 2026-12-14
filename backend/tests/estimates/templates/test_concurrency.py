"""S2-010 AC5 with real sessions: template edits lock the template row, so of two racers with the
same `base_version` exactly one wins, and the stored total always matches the lines."""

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
from app.modules.estimates.lines.schemas import LineCreate, LineUpdate
from app.modules.estimates.templates import service
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from app.modules.estimates.templates.schemas import (
    TemplateData,
    TemplateGroupData,
    TemplateLineData,
    TemplateUpdate,
)
from app.modules.orgs.models import Membership, Organization, RolePermission
from tests.factories import add_member, make_org, make_user, tenant_context

Race = tuple[UUID, UUID, UUID, UUID, UUID, UUID]  # org, owner, pm, template, line, code


@pytest.fixture
async def race(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Race]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        pm = await make_user(db, test_settings)
        org = await make_org(db, owner)
        await add_member(db, org.id, pm, Role.PROJECT_MANAGER)
        ctx = await tenant_context(db, owner.id, org.id)
        code = await cost_codes.create_cost_code(db, ctx, CostCodeCreate(code="R1", name="Race"))
        template = await service.create_template_from_data(
            db,
            ctx,
            TemplateData(
                name="Race",
                groups=[
                    TemplateGroupData(
                        name="G",
                        lines=[
                            TemplateLineData(
                                description="L",
                                cost_code_id=code.id,
                                quantity=Decimal("1"),
                                unit="ea",
                                unit_cost=Decimal("10.00"),
                            )
                        ],
                    )
                ],
            ),
        )
        sheet = await service.get_template_sheet(db, ctx, template.id)
        line_id = sheet.lines[0].id
    try:
        yield org.id, owner.id, pm.id, template.id, line_id, code.id
    finally:
        async with AsyncSession(test_engine) as db:
            for model in (
                AuditLog,
                EstimateTemplateLine,
                EstimateTemplateGroup,
                EstimateTemplate,
                CostCode,
            ):
                await db.execute(
                    delete(model).where(model.organization_id == org.id)  # type: ignore[attr-defined]
                )
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([owner.id, pm.id])))
            await db.commit()


async def _state(engine: AsyncEngine, template_id: UUID) -> tuple[int, Decimal, int]:
    async with AsyncSession(engine) as db:
        row = (
            await db.execute(select(EstimateTemplate).where(EstimateTemplate.id == template_id))
        ).scalar_one()
        return row.lock_version, row.grand_total, row.line_count


async def test_two_sessions_serialised(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, template_id, line_id, _ = race
    base, _, _ = await _state(test_engine, template_id)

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
    assert sorted(results) == ["ok", "template_stale"]
    version, total, _ = await _state(test_engine, template_id)
    assert version == base + 1
    assert total in (Decimal("20.00"), Decimal("30.00"))  # exactly the winner's quantity


async def test_concurrent_adds_keep_total_and_count_consistent(
    test_engine: AsyncEngine, race: Race
) -> None:
    org_id, owner_id, pm_id, template_id, _, code_id = race
    async with AsyncSession(test_engine) as db:
        group_id = await db.scalar(
            select(EstimateTemplateGroup.id).where(EstimateTemplateGroup.template_id == template_id)
        )

    async def add(user_id: UUID, unit_cost: str) -> None:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            await service.add_line(
                db,
                ctx,
                template_id,
                LineCreate.model_validate(
                    {
                        "description": "N",
                        "group_id": str(group_id),
                        "cost_code_id": str(code_id),
                        "quantity": "1",
                        "unit": "ea",
                        "unit_cost": unit_cost,
                    }
                ),
            )

    base, _, _ = await _state(test_engine, template_id)
    await asyncio.gather(add(owner_id, "5.00"), add(pm_id, "7.00"), add(owner_id, "11.00"))
    version, total, count = await _state(test_engine, template_id)
    assert (version, count) == (base + 3, 4)
    assert total == Decimal("33.00")  # 10 + 5 + 7 + 11, never a lost update
    async with AsyncSession(test_engine) as db:
        positions = sorted(
            (
                await db.execute(
                    select(EstimateTemplateLine.position).where(
                        EstimateTemplateLine.template_id == template_id
                    )
                )
            ).scalars()
        )
    assert positions == [0, 1, 2, 3]  # no duplicate slots


async def test_rename_race_one_name_wins(test_engine: AsyncEngine, race: Race) -> None:
    org_id, owner_id, pm_id, template_id, _, _ = race
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        ctx = await tenant_context(db, owner_id, org_id)
        second = await service.create_template_from_data(db, ctx, TemplateData(name="Second"))

    async def rename(user_id: UUID, tid: UUID) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            try:
                await service.update_template(db, ctx, tid, TemplateUpdate(name="Same name"))
            except service.TemplateNameTakenError:
                return "taken"
            return "ok"

    results = await asyncio.gather(rename(owner_id, template_id), rename(pm_id, second.id))
    assert sorted(results) == ["ok", "taken"]
