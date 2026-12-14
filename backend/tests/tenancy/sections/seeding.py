"""Seeding (starter packs) tenancy section (S2-012)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.seeding import service
from app.modules.seeding.packs import PackId
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_applied(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    out = await service.apply_starter_pack(session, org.ctx, PackId.SPECIALTY)
    return RecordRef(out.applied_pack_id)


async def _list(ctx: TenantContext, db: AsyncSession) -> Any:
    return await service.list_applied_packs(db, ctx)


async def _get(ctx: TenantContext, db: AsyncSession, applied_id: UUID) -> Any:
    return await service.get_applied_pack(db, ctx, applied_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="applied_starter_pack",
        table="applied_starter_packs",
        create=create_applied,
        service=ServiceOps(list=_list, get=_get),
        api=ApiOps(list="GET /api/v1/starter-packs/applied"),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/starter-packs/{pack_id}/apply",
        "tests/seeding/apply/test_apply_api.py::test_apply_leaves_other_org_untouched",
    ),
    ScopedRoute(
        "GET /api/v1/starter-packs",
        "tests/seeding/apply/test_apply_api.py::test_list_packs_has_no_org_data",
    ),
]
