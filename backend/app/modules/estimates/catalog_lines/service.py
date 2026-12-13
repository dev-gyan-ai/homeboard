"""estimates.catalog_lines service (S2-007): add estimate lines from the cost catalog.

A line copies the item's values when it is created (a snapshot) and keeps `catalog_item_id` so the
editor can say where it came from. Later catalog edits never touch a line; the only way a line's
price follows the catalog is the explicit `apply_catalog_price`. Items are read through
`catalog.items.service` (never its table). Writes follow the sheet write protocol of
`estimates.lines.service` (lock, one `lock_version` bump, totals, one audit row, one commit).
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.catalog.items import service as items
from app.modules.estimates.catalog_lines.schemas import AddFromCatalogIn, LineCatalogSourceOut
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.lines.models import EstimateLine
from app.modules.estimates.lines.schemas import BaseVersionIn, EstimateSheetOut

ITEM_NOT_FOUND = "Catalog item not found."


class ItemArchivedError(ConflictError):
    code = "item_archived"
    default_message = "This catalog item is archived"


class NoCatalogItemError(BusinessRuleError):
    code = "no_catalog_item"
    default_message = "This line did not come from the catalog."


async def add_lines_from_catalog(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, data: AddFromCatalogIn
) -> EstimateSheetOut:
    """One line per requested item, in order, all or nothing. An unknown, foreign or archived
    item is a 404 naming `body.items[i].catalog_item_id`."""
    async with sheet._rollback_on_error(db):
        edit = await sheet.begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        snapshots = await items.get_item_snapshots(db, ctx, {i.catalog_item_id for i in data.items})
        for index, entry in enumerate(data.items):
            if entry.catalog_item_id not in snapshots:
                field = f"body.items[{index}].catalog_item_id"
                raise NotFoundError(
                    ITEM_NOT_FOUND,
                    details=[ErrorDetail(field=field, message=ITEM_NOT_FOUND, code="not_found")],
                )
        group_id = await sheet.ensure_group(
            db, ctx, edit, group_id=data.group_id, new_group_name=data.new_group_name
        )
        rows = []
        for entry in data.items:
            item = snapshots[entry.catalog_item_id]
            rows.append(
                {
                    "description": item.name,
                    "cost_code_id": item.cost_code_id,
                    "quantity": entry.quantity,
                    "unit": item.unit,
                    "unit_cost": item.unit_cost,
                    "markup_pct": item.default_markup_pct,
                    "cost_type": item.cost_type,
                    "catalog_item_id": item.id,
                }
            )
        line_ids = await sheet.insert_lines(db, ctx, edit, group_id, rows)
        return await sheet.finish_sheet_edit(
            db,
            ctx,
            edit,
            op="line.add_from_catalog",
            details={
                "group_id": str(group_id),
                "items": [str(e.catalog_item_id) for e in data.items],
                "line_ids": [str(i) for i in line_ids],
                "count": len(line_ids),
            },
        )


async def list_catalog_sources(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID
) -> list[LineCatalogSourceOut]:
    """Where each catalog line came from, with the item's current price (archived items too)."""
    ctx.require(Perm.FINANCIALS_VIEW)
    estimate = await sheet._load_visible(db, ctx, estimate_id)
    stmt = (
        select(EstimateLine)
        .where(
            EstimateLine.organization_id == ctx.organization_id,
            EstimateLine.estimate_id == estimate.id,
            EstimateLine.catalog_item_id.is_not(None),
        )
        .order_by(EstimateLine.group_id, EstimateLine.position, EstimateLine.id)
    )
    lines = list((await db.execute(stmt)).scalars())
    refs = await items.get_item_refs(
        db, ctx, {r.catalog_item_id for r in lines if r.catalog_item_id is not None}
    )
    out: list[LineCatalogSourceOut] = []
    for row in lines:
        if row.catalog_item_id is None or row.catalog_item_id not in refs:
            continue
        ref = refs[row.catalog_item_id]
        out.append(
            LineCatalogSourceOut(
                line_id=row.id,
                catalog_item_id=ref.id,
                item_name=ref.name,
                item_archived=ref.archived,
                catalog_unit_cost=ref.unit_cost,
                price_differs=ref.unit_cost != row.unit_cost,
            )
        )
    return out


async def apply_catalog_price(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, data: BaseVersionIn
) -> EstimateSheetOut:
    """Set this one line's unit cost to the item's current unit cost (nothing else changes)."""
    async with sheet._rollback_on_error(db):
        sheet._require_write(ctx)
        estimate_id = await sheet._estimate_id_of_line(db, ctx, line_id)
        edit = await sheet.begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        line = await sheet._line_in_estimate(db, edit, line_id)
        if line.catalog_item_id is None:
            raise NoCatalogItemError
        ref = (await items.get_item_refs(db, ctx, [line.catalog_item_id])).get(line.catalog_item_id)
        if ref is None:
            raise NotFoundError(ITEM_NOT_FOUND)
        if ref.archived:
            raise ItemArchivedError
        if ref.unit_cost == line.unit_cost:
            return await sheet._finish_unchanged(db, ctx, edit)
        old = line.unit_cost
        line.unit_cost = ref.unit_cost
        line.updated_by_user_id = ctx.user_id
        await db.flush()
        return await sheet.finish_sheet_edit(
            db,
            ctx,
            edit,
            op="line.apply_catalog_price",
            details={
                "line_id": str(line_id),
                "catalog_item_id": str(ref.id),
                "unit_cost": [f"{old:.2f}", f"{ref.unit_cost:.2f}"],
            },
        )
