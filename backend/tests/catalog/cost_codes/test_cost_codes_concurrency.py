"""Races: two opposite moves can't make a cycle, and a code can't be created twice.

These tests commit for real (outside the per-test rollback) and clean up after themselves."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.tenancy import TenantContext
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.cost_codes.schemas import CostCodeCreate, CostCodeUpdate
from app.modules.orgs.models import Membership, Organization, RolePermission
from tests.factories import make_org, make_user, tenant_context


@dataclass
class Committed:
    ctx: TenantContext


@pytest.fixture
async def committed(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Committed]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        org = await make_org(db, owner)
        ctx = await tenant_context(db, owner.id, org.id)
    try:
        yield Committed(ctx)
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(
                update(CostCode).where(CostCode.organization_id == org.id).values(parent_id=None)
            )
            await db.execute(delete(CostCode).where(CostCode.organization_id == org.id))
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()


async def test_opposite_moves_never_make_a_cycle(
    test_engine: AsyncEngine, committed: Committed
) -> None:
    ctx = committed.ctx
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        a = await service.create_cost_code(db, ctx, CostCodeCreate(code="A", name="a"))
        b = await service.create_cost_code(db, ctx, CostCodeCreate(code="B", name="b"))

    async def move(child: UUID, parent: UUID) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service.update_cost_code(db, ctx, child, CostCodeUpdate(parent_id=parent))
            except AppError as exc:
                return exc.code
            return "ok"

    results = await asyncio.gather(move(a.id, b.id), move(b.id, a.id))
    assert sorted(results) == ["invalid_parent", "ok"]


async def test_same_code_created_concurrently_once(
    test_engine: AsyncEngine, committed: Committed
) -> None:
    ctx = committed.ctx

    async def create(code: str) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service.create_cost_code(db, ctx, CostCodeCreate(code=code, name="n"))
            except AppError as exc:
                return exc.code
            return "ok"

    results = await asyncio.gather(*(create(c) for c in ("Dup", "DUP", "dup", "dUp")))
    assert sorted(results) == ["code_taken"] * 3 + ["ok"]
    async with AsyncSession(test_engine) as db:
        count = await db.scalar(
            select(func.count())
            .select_from(CostCode)
            .where(CostCode.organization_id == ctx.organization_id)
        )
    assert count == 1
