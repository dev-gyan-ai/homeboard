"""S2-007 catalog lines: the add-from-catalog, sources and apply-price routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.estimates.catalog_lines import service
from app.modules.estimates.catalog_lines.schemas import AddFromCatalogIn
from app.modules.estimates.lines.schemas import BaseVersionIn
from tests.estimates.catalog_lines.kit import make_item
from tests.estimates.lines.kit import make_estimate
from tests.tenancy.spec import ApiAction, ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_catalog_line(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    item_id = await make_item(session, org.ctx)
    estimate_id = await make_estimate(session, org.ctx)
    sheet = await service.add_lines_from_catalog(
        session,
        org.ctx,
        estimate_id,
        AddFromCatalogIn.model_validate({"items": [{"catalog_item_id": str(item_id)}]}),
    )
    return RecordRef(sheet.lines[0].id, {"estimate_id": estimate_id})


async def _apply(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    return await service.apply_catalog_price(db, ctx, line_id, BaseVersionIn())


async def _sources(ctx: TenantContext, db: AsyncSession, line_id: UUID) -> Any:
    from sqlalchemy import select

    from app.modules.estimates.lines.models import EstimateLine

    estimate_id = await db.scalar(
        select(EstimateLine.estimate_id).where(EstimateLine.id == line_id)
    )
    if estimate_id is None:
        raise NotFoundError("Line not found.")
    found = await service.list_catalog_sources(db, ctx, estimate_id)
    return next(s for s in found if s.line_id == line_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate_line_catalog",
        table="estimate_lines",
        create=create_catalog_line,
        service=ServiceOps(get=_sources, actions=(_apply,)),
        api=ApiOps(
            actions=(
                ApiAction("POST /api/v1/estimate-lines/{line_id}/apply-catalog-price", lambda: {}),
            ),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

_BASE = "tests/estimates/catalog_lines"
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/estimates/{estimate_id}/lines/from-catalog",
        f"{_BASE}/test_from_catalog.py::test_foreign_item_or_estimate_404_nothing_saved",
    ),
    ScopedRoute(
        "GET /api/v1/estimates/{estimate_id}/catalog-sources",
        f"{_BASE}/test_permissions.py::test_sources_foreign_estimate_404",
    ),
]
