"""Routes for estimates.catalog_lines (S2-007; full paths, no prefix). Reading the sources needs
`financials.view`; adding and applying a price need `estimates.manage` (the service checks both)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.catalog_lines import service
from app.modules.estimates.catalog_lines.schemas import AddFromCatalogIn, LineCatalogSourceOut
from app.modules.estimates.lines.schemas import BaseVersionIn, EstimateSheetOut

router = APIRouter(tags=["estimates"])

SheetReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]
SheetEditor = Annotated[TenantContext, require_permission(Perm.ESTIMATES_MANAGE)]


@router.post("/estimates/{estimate_id}/lines/from-catalog")
async def catalog_lines_add(
    estimate_id: UUID, body: AddFromCatalogIn, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """One line per catalog item (values copied), in order, in one save. 404 for an unknown,
    foreign or archived item (nothing is saved); 409 when the estimate isn't a Draft."""
    return await service.add_lines_from_catalog(db, ctx, estimate_id, body)


@router.get("/estimates/{estimate_id}/catalog-sources")
async def catalog_lines_sources(
    estimate_id: UUID, ctx: SheetReader, db: DbSession
) -> list[LineCatalogSourceOut]:
    """The catalog item behind each catalog line, with its current price."""
    return await service.list_catalog_sources(db, ctx, estimate_id)


@router.post("/estimate-lines/{line_id}/apply-catalog-price")
async def catalog_lines_apply_price(
    line_id: UUID, body: BaseVersionIn, ctx: SheetEditor, db: DbSession
) -> EstimateSheetOut:
    """Set the line's unit cost to the item's current unit cost (409 when the item is archived)."""
    return await service.apply_catalog_price(db, ctx, line_id, body)
