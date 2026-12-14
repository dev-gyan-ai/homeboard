"""S2-012 AC12: two Owners applying at the same moment produce one set of records."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.items.models import CatalogItem
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.seeding import service
from app.modules.seeding.models import AppliedStarterPack
from app.modules.seeding.packs import PACKS, PackId
from tests.factories import add_member, make_org, make_user, tenant_context


async def _cleanup(engine: AsyncEngine, org_id: UUID, user_ids: list[UUID]) -> None:
    async with AsyncSession(engine) as db:
        for model in (
            AuditLog,
            AppliedStarterPack,
            EstimateTemplateLine,
            EstimateTemplateGroup,
            EstimateTemplate,
            CatalogItem,
            CostCode,
            RolePermission,
            Membership,
        ):
            await db.execute(
                delete(model).where(model.organization_id == org_id)  # type: ignore[attr-defined]
            )
        await db.execute(delete(Organization).where(Organization.id == org_id))
        await db.execute(delete(User).where(User.id.in_(user_ids)))
        await db.commit()


@pytest.fixture
async def org(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, UUID, UUID]]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        first = await make_user(db, test_settings)
        second = await make_user(db, test_settings)
        organization = await make_org(db, first)
        await add_member(db, organization.id, second, Role.OWNER)
        try:
            yield organization.id, first.id, second.id
        finally:
            await _cleanup(test_engine, organization.id, [first.id, second.id])


async def test_two_simultaneous_applies_one_set(
    test_engine: AsyncEngine, org: tuple[UUID, UUID, UUID]
) -> None:
    org_id, first, second = org

    async def run(user_id: UUID) -> int:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, user_id, org_id)
            out = await service.apply_starter_pack(db, ctx, PackId.REMODELER)
            return out.cost_codes.added + out.items.added + out.templates.added

    added = await asyncio.gather(run(first), run(second))
    pack = PACKS[PackId.REMODELER]
    assert sorted(added) == [0, len(pack.cost_codes) + len(pack.items) + len(pack.templates)]
    async with AsyncSession(test_engine) as db:
        for model, expected in (
            (CostCode, len(pack.cost_codes)),
            (CatalogItem, len(pack.items)),
            (EstimateTemplate, len(pack.templates)),
            (AppliedStarterPack, 2),
        ):
            n = await db.scalar(
                select(func.count()).select_from(model).where(model.organization_id == org_id)  # type: ignore[attr-defined]
            )
            assert n == expected, model
