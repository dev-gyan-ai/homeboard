"""Catalog item services (S2-004): `ctx: TenantContext` first, permission check before anything.

Reads need `financials.view` or `catalog.manage`; writes need `catalog.manage`. Every query
filters on `ctx.organization_id`. Prices are internal cost data: never shown to clients or subs.
Estimate lines copy an item's price (S2-007), so editing an item never touches a line.

Cost codes are used only through `cost_codes.service`; the sorted list joins `cost_codes` for
its `sort_key` (same module). Validation errors carry `details[].field` as `body.<field>`.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, func, literal, select, text, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError
from app.core.pagination import (
    DEFAULT_LIMIT,
    InvalidCursorError,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.seed_origin import SeedOrigin
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.cost_codes.schemas import CostCodeRef
from app.modules.catalog.enums import CostType
from app.modules.catalog.items.models import CatalogItem
from app.modules.catalog.items.schemas import (
    SEARCH_MAX,
    CatalogItemCreate,
    CatalogItemOut,
    CatalogItemPage,
    CatalogItemRef,
    CatalogItemSnapshot,
    CatalogItemUpdate,
    ItemFilters,
    ItemImportResult,
    ItemSeedRow,
    SkippedItemRow,
)

ENTITY = "catalog_item"
UNIQUE_INDEX = "uq_catalog_items_active_name"
DUPLICATE_MESSAGE = "An item with this name already exists under this cost code"
NOT_FOUND = "Catalog item not found."


class DuplicateItemError(BusinessRuleError):
    code = "duplicate_item"
    default_message = DUPLICATE_MESSAGE


def _duplicate() -> BusinessRuleError:
    error = DuplicateItemError()
    error.details = [ErrorDetail(field="body.name", message=error.message, code=error.code)]
    return error


def _require_read(ctx: TenantContext) -> None:
    ctx.require_any(Perm.FINANCIALS_VIEW, Perm.CATALOG_MANAGE)


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def _opt_money(value: Decimal | None) -> str | None:
    return None if value is None else _money(value)


async def _require_code(db: AsyncSession, ctx: TenantContext, cost_code_id: UUID) -> None:
    """The cost code must be an active code of this organization (foreign: 404, archived: 422)."""
    try:
        await cost_codes.require_active_cost_codes(db, ctx, [cost_code_id])
    except BusinessRuleError as exc:
        if exc.code == "cost_code_archived":
            exc.details = [
                ErrorDetail(field="body.cost_code_id", message=exc.message, code=exc.code)
            ]
        raise


async def _outs(
    db: AsyncSession, ctx: TenantContext, rows: Sequence[CatalogItem]
) -> list[CatalogItemOut]:
    refs: dict[UUID, CostCodeRef] = await cost_codes.get_cost_code_refs(
        db, ctx, {r.cost_code_id for r in rows}
    )
    return [
        CatalogItemOut(
            id=r.id,
            name=r.name,
            cost_code=refs[r.cost_code_id],
            cost_type=CostType(r.cost_type),
            unit=r.unit,
            unit_cost=r.unit_cost,
            default_markup_pct=r.default_markup_pct,
            archived=r.deleted_at is not None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


async def _load(
    db: AsyncSession, ctx: TenantContext, item_id: UUID, *, for_update: bool = False
) -> CatalogItem:
    stmt = select(CatalogItem).where(
        CatalogItem.organization_id == ctx.organization_id, CatalogItem.id == item_id
    )
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError(NOT_FOUND)
    return row


async def _name_taken(
    db: AsyncSession,
    ctx: TenantContext,
    cost_code_id: UUID,
    name: str,
    *,
    except_id: UUID | None = None,
) -> bool:
    stmt = select(CatalogItem.id).where(
        CatalogItem.organization_id == ctx.organization_id,
        CatalogItem.cost_code_id == cost_code_id,
        CatalogItem.deleted_at.is_(None),
        func.lower(CatalogItem.name) == func.lower(name),
    )
    if except_id is not None:
        stmt = stmt.where(CatalogItem.id != except_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def _flush_or_duplicate(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if UNIQUE_INDEX in str(exc.orig):
            raise _duplicate() from None
        raise


# --- reads -----------------------------------------------------------------------------------


def _clean_query(q: str | None) -> str | None:
    if q is None:
        return None
    q = q.strip()
    if not q:
        return None
    if len(q) > SEARCH_MAX or has_forbidden_characters(q, bidi=True):
        raise BusinessRuleError(
            "Search text is not valid.",
            details=[
                ErrorDetail(
                    field="query.q",
                    code="search_invalid",
                    message=f"Use at most {SEARCH_MAX} characters, without control characters.",
                )
            ],
        )
    return q


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _cursor_text(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidCursorError
    return value


async def search_items(
    db: AsyncSession,
    ctx: TenantContext,
    f: ItemFilters,
    *,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> CatalogItemPage:
    """Items in the organization, keyset-paginated. Sort `name`: (lower(name), id); sort
    `cost_code`: (cost code natural order, lower(name), id)."""
    _require_read(ctx)
    org = ctx.organization_id
    search = _clean_query(f.q)
    limit = max(1, min(limit, 100))
    name_l = func.lower(CatalogItem.name)

    conds: list[ColumnElement[bool]] = [
        CatalogItem.organization_id == org,
        CostCode.organization_id == org,
    ]
    if not f.include_archived:
        conds.append(CatalogItem.deleted_at.is_(None))
    if f.cost_type is not None:
        conds.append(CatalogItem.cost_type == f.cost_type.value)
    if f.cost_code_id is not None:
        if f.include_descendants:
            ids = await cost_codes.descendant_ids(db, ctx, f.cost_code_id)
            conds.append(CatalogItem.cost_code_id.in_(ids))
        else:
            conds.append(CatalogItem.cost_code_id == f.cost_code_id)
    if search is not None:
        pattern = _like_pattern(search)
        conds.append(
            CatalogItem.search_text.like(func.lower(literal(pattern)), escape="\\")
            | CostCode.code.ilike(pattern, escape="\\")
            | CostCode.name.ilike(pattern, escape="\\")
        )

    sort_cols: list[Any]
    if f.sort == "cost_code":
        sort_cols = [CostCode.sort_key, name_l, CatalogItem.id]
    else:
        sort_cols = [name_l, CatalogItem.id]

    total = await db.scalar(
        select(func.count())
        .select_from(CatalogItem)
        .join(CostCode, CostCode.id == CatalogItem.cost_code_id)
        .where(*conds)
    )

    values = decode_cursor(cursor, arity=len(sort_cols))
    page_conds = list(conds)
    if values is not None:
        bound: list[Any] = [_cursor_text(v) for v in values[:-1]] + [cursor_uuid(values[-1])]
        key = tuple_(*sort_cols)
        page_conds.append(key < tuple_(*bound) if f.order == "desc" else key > tuple_(*bound))

    ordered = [c.desc() if f.order == "desc" else c.asc() for c in sort_cols]
    stmt = (
        select(CatalogItem, *sort_cols[:-1])
        .join(CostCode, CostCode.id == CatalogItem.cost_code_id)
        .where(*page_conds)
        .order_by(*ordered)
        .limit(limit + 1)
    )
    rows = list((await db.execute(stmt)).all())
    page, more = rows[:limit], len(rows) > limit
    next_cursor = None
    if more:
        last = page[-1]
        next_cursor = encode_cursor([*last[1:], last[0].id])
    return CatalogItemPage(
        items=await _outs(db, ctx, [r[0] for r in page]),
        next_cursor=next_cursor,
        total_count=total or 0,
    )


async def get_item(db: AsyncSession, ctx: TenantContext, item_id: UUID) -> CatalogItemOut:
    """One item, archived included; another organization's id is not found."""
    _require_read(ctx)
    (out,) = await _outs(db, ctx, [await _load(db, ctx, item_id)])
    return out


# --- writes ----------------------------------------------------------------------------------


async def create_item(
    db: AsyncSession, ctx: TenantContext, data: CatalogItemCreate
) -> CatalogItemOut:
    ctx.require(Perm.CATALOG_MANAGE)
    await _require_code(db, ctx, data.cost_code_id)
    if await _name_taken(db, ctx, data.cost_code_id, data.name):
        raise _duplicate()
    row = CatalogItem(
        organization_id=ctx.organization_id,
        cost_code_id=data.cost_code_id,
        name=data.name,
        cost_type=data.cost_type.value,
        unit=data.unit,
        unit_cost=data.unit_cost,
        default_markup_pct=data.default_markup_pct,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
    )
    db.add(row)
    await _flush_or_duplicate(db)
    await audit.record(
        db,
        action="catalog_item.created",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={
            "name": row.name,
            "cost_code_id": str(row.cost_code_id),
            "cost_type": row.cost_type,
            "unit": row.unit,
            "unit_cost": _money(row.unit_cost),
            "default_markup_pct": _opt_money(row.default_markup_pct),
        },
    )
    (out,) = await _outs(db, ctx, [row])
    await db.commit()
    return out


async def update_item(
    db: AsyncSession, ctx: TenantContext, item_id: UUID, data: CatalogItemUpdate
) -> CatalogItemOut:
    ctx.require(Perm.CATALOG_MANAGE)
    row = await _load(db, ctx, item_id, for_update=True)
    sent = data.model_fields_set
    changes: dict[str, list[str | None]] = {}

    # Validate everything first, then apply, so a rejected request leaves nothing half-changed.
    if data.cost_code_id is not None and data.cost_code_id != row.cost_code_id:
        await _require_code(db, ctx, data.cost_code_id)
        changes["cost_code_id"] = [str(row.cost_code_id), str(data.cost_code_id)]
    if "name" in sent and data.name is not None and data.name != row.name:
        changes["name"] = [row.name, data.name]
    if "cost_type" in sent and data.cost_type is not None and data.cost_type.value != row.cost_type:
        changes["cost_type"] = [row.cost_type, data.cost_type.value]
    if "unit" in sent and data.unit is not None and data.unit != row.unit:
        changes["unit"] = [row.unit, data.unit]
    if "unit_cost" in sent and data.unit_cost is not None and data.unit_cost != row.unit_cost:
        changes["unit_cost"] = [_money(row.unit_cost), _money(data.unit_cost)]
    if "default_markup_pct" in sent and data.default_markup_pct != row.default_markup_pct:
        changes["default_markup_pct"] = [
            _opt_money(row.default_markup_pct),
            _opt_money(data.default_markup_pct),
        ]

    if not changes:
        (out,) = await _outs(db, ctx, [row])
        return out

    new_code = data.cost_code_id if "cost_code_id" in changes and data.cost_code_id else None
    new_name = data.name if "name" in changes and data.name else None
    if (
        (new_code or new_name)
        and row.deleted_at is None
        and await _name_taken(
            db, ctx, new_code or row.cost_code_id, new_name or row.name, except_id=row.id
        )
    ):
        raise _duplicate()
    if new_code is not None:
        row.cost_code_id = new_code
    if new_name is not None:
        row.name = new_name
    if "cost_type" in changes and data.cost_type is not None:
        row.cost_type = data.cost_type.value
    if "unit" in changes and data.unit is not None:
        row.unit = data.unit
    if "unit_cost" in changes and data.unit_cost is not None:
        row.unit_cost = data.unit_cost
    if "default_markup_pct" in changes:
        row.default_markup_pct = data.default_markup_pct
    row.updated_by_user_id = ctx.user_id
    await _flush_or_duplicate(db)
    await audit.record(
        db,
        action="catalog_item.updated",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"changes": changes},
    )
    (out,) = await _outs(db, ctx, [row])
    await db.commit()
    return out


async def archive_item(db: AsyncSession, ctx: TenantContext, item_id: UUID) -> None:
    """Soft delete; archiving twice is a no-op."""
    ctx.require(Perm.CATALOG_MANAGE)
    row = await _load(db, ctx, item_id, for_update=True)
    if row.deleted_at is not None:
        return
    row.deleted_at = datetime.now(UTC)
    row.updated_by_user_id = ctx.user_id
    await audit.record(
        db,
        action="catalog_item.archived",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"name": row.name},
    )
    await db.commit()


async def restore_item(db: AsyncSession, ctx: TenantContext, item_id: UUID) -> CatalogItemOut:
    ctx.require(Perm.CATALOG_MANAGE)
    row = await _load(db, ctx, item_id, for_update=True)
    if row.deleted_at is None:
        (out,) = await _outs(db, ctx, [row])
        return out
    if await _name_taken(db, ctx, row.cost_code_id, row.name, except_id=row.id):
        raise _duplicate()
    row.deleted_at = None
    row.updated_by_user_id = ctx.user_id
    await _flush_or_duplicate(db)
    await audit.record(
        db,
        action="catalog_item.restored",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"name": row.name},
    )
    (out,) = await _outs(db, ctx, [row])
    await db.commit()
    return out


# --- interface for other modules (S2-007, S2-012, Sprint 5) ------------------------------------


async def get_item_snapshots(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, CatalogItemSnapshot]:
    """Current values of the given ACTIVE items (the copy source for estimate lines). Archived
    and other organizations' ids are simply absent."""
    _require_read(ctx)
    wanted = set(ids)
    if not wanted:
        return {}
    stmt = select(CatalogItem).where(
        CatalogItem.organization_id == ctx.organization_id,
        CatalogItem.id.in_(wanted),
        CatalogItem.deleted_at.is_(None),
    )
    return {
        r.id: CatalogItemSnapshot(
            id=r.id,
            name=r.name,
            cost_code_id=r.cost_code_id,
            cost_type=CostType(r.cost_type),
            unit=r.unit,
            unit_cost=r.unit_cost,
            default_markup_pct=r.default_markup_pct,
        )
        for r in (await db.execute(stmt)).scalars()
    }


async def get_item_refs(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, CatalogItemRef]:
    """Name, current price and archived flag, archived items included (they stay readable on
    existing lines). Other organizations' ids are absent."""
    _require_read(ctx)
    wanted = set(ids)
    if not wanted:
        return {}
    stmt = select(CatalogItem).where(
        CatalogItem.organization_id == ctx.organization_id, CatalogItem.id.in_(wanted)
    )
    return {
        r.id: CatalogItemRef(
            id=r.id, name=r.name, unit_cost=r.unit_cost, archived=r.deleted_at is not None
        )
        for r in (await db.execute(stmt)).scalars()
    }


async def import_items(
    db: AsyncSession,
    ctx: TenantContext,
    rows: Sequence[ItemSeedRow],
    *,
    cost_code_ids_by_key: Mapping[str, UUID],
    origin: SeedOrigin,
    commit: bool = False,
) -> ItemImportResult:
    """Create the starter-pack items that don't exist yet (S2-012). Matches by `seed_key`
    (skipped `exists` or `archived`) or by active (cost code, name) (skipped `name_taken`). A
    row whose cost code key is unknown, archived or not this organization's is skipped
    `cost_code_unavailable`. Commits only when `commit=True`."""
    ctx.require(Perm.CATALOG_MANAGE)
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"catalog_items:{ctx.organization_id}"},
    )
    refs = await cost_codes.get_cost_code_refs(db, ctx, set(cost_code_ids_by_key.values()))
    existing = (
        await db.execute(
            select(
                CatalogItem.id,
                CatalogItem.seed_key,
                CatalogItem.cost_code_id,
                func.lower(CatalogItem.name),
                CatalogItem.deleted_at,
            ).where(CatalogItem.organization_id == ctx.organization_id)
        )
    ).all()
    by_seed = {r[1]: r for r in existing if r[1] is not None}
    taken = {(r[2], r[3]) for r in existing if r[4] is None}
    ids_by_key: dict[str, UUID] = {}
    skipped: list[SkippedItemRow] = []
    created = 0
    for row in rows:
        match = by_seed.get(row.key)
        if match is not None:
            if match[4] is None:
                ids_by_key[row.key] = match[0]
                skipped.append(SkippedItemRow(key=row.key, reason="exists"))
            else:
                skipped.append(SkippedItemRow(key=row.key, reason="archived"))
            continue
        code_id = cost_code_ids_by_key.get(row.cost_code_key)
        ref = refs.get(code_id) if code_id is not None else None
        if code_id is None or ref is None or ref.archived:
            skipped.append(SkippedItemRow(key=row.key, reason="cost_code_unavailable"))
            continue
        pair = (code_id, row.name.lower())
        if pair in taken:
            skipped.append(SkippedItemRow(key=row.key, reason="name_taken"))
            continue
        item = CatalogItem(
            organization_id=ctx.organization_id,
            cost_code_id=code_id,
            name=row.name,
            cost_type=row.cost_type.value,
            unit=row.unit,
            unit_cost=row.unit_cost,
            default_markup_pct=row.default_markup_pct,
            seed_key=row.key,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
        )
        try:
            async with db.begin_nested():  # a failed insert rolls back only itself
                db.add(item)
                await db.flush()
        except IntegrityError as exc:
            if UNIQUE_INDEX not in str(exc.orig):
                raise
            taken.add(pair)
            skipped.append(SkippedItemRow(key=row.key, reason="name_taken"))
            continue
        taken.add(pair)
        ids_by_key[row.key] = item.id
        created += 1
        await audit.record(
            db,
            action="catalog_item.created",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type=ENTITY,
            entity_id=item.id,
            metadata={
                "name": item.name,
                "cost_code_id": str(code_id),
                "cost_type": item.cost_type,
                "unit": item.unit,
                "unit_cost": _money(item.unit_cost),
                "default_markup_pct": _opt_money(item.default_markup_pct),
                **origin.audit_metadata(),
            },
        )
    if commit:
        await db.commit()
    return ItemImportResult(ids_by_key=ids_by_key, created=created, skipped=skipped)
