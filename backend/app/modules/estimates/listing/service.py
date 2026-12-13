"""estimates.listing service: the organization-wide estimates list (S2-013).

Rows are the latest version of each estimate (plus older versions when Superseded is chosen),
archived hidden. Every query shares one predicate built on `visible_estimates_clause`, so the
page, the count and the accepted total never include another organization's or an unseen
project's estimates.
"""

from datetime import UTC
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, literal, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import quantize_money
from app.core.pagination import (
    InvalidCursorError,
    cursor_datetime,
    cursor_decimal,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.estimates.enums import EstimateStatus, OwnerType
from app.modules.estimates.header.models import NAME_MAX, Estimate
from app.modules.estimates.header.schemas import EstimateOwnerOut
from app.modules.estimates.header.service import UNKNOWN_OWNER, visible_estimates_clause
from app.modules.estimates.listing.schemas import (
    EstimateListFilters,
    EstimateListItem,
    EstimateListPage,
)
from app.modules.leads import service as leads
from app.modules.projects import service as projects

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _sort_key(f: EstimateListFilters) -> tuple[Any, ...]:
    if f.sort == "name":
        return (Estimate.search_text, Estimate.id)
    if f.sort == "grand_total":
        return (Estimate.grand_total, Estimate.id)
    return (Estimate.updated_at, Estimate.id)


def _parse_cursor(cursor: str | None, sort: str) -> tuple[Any, UUID] | None:
    values = decode_cursor(cursor, arity=2)
    if values is None:
        return None
    first, row_id = values
    if sort == "name":
        if not isinstance(first, str) or len(first) > NAME_MAX * 3:
            raise InvalidCursorError
        return first, cursor_uuid(row_id)
    if sort == "grand_total":
        return cursor_decimal(first), cursor_uuid(row_id)
    return cursor_datetime(first), cursor_uuid(row_id)


def _cursor_for(row: Estimate, sort: str) -> str:
    if sort == "name":
        return encode_cursor([row.search_text, row.id])
    if sort == "grand_total":
        return encode_cursor([f"{quantize_money(row.grand_total):.2f}", row.id])
    return encode_cursor([row.updated_at.astimezone(UTC), row.id])


async def _predicate(
    db: AsyncSession, ctx: TenantContext, f: EstimateListFilters
) -> ColumnElement[bool]:
    wanted = sorted({s.value for s in f.statuses})
    parts: list[ColumnElement[bool]] = [
        visible_estimates_clause(ctx),
        Estimate.deleted_at.is_(None),
        or_(Estimate.is_latest, Estimate.status == EstimateStatus.SUPERSEDED.value),
        Estimate.status.in_(wanted),
    ]
    if f.owner_type == OwnerType.LEAD:
        parts.append(Estimate.lead_id.is_not(None))
    elif f.owner_type == OwnerType.PROJECT:
        parts.append(Estimate.project_id.is_not(None))
    search = f.q.strip() if f.q else ""
    if search:
        lead_ids = await leads.search_lead_ids(db, ctx, search)
        project_ids = await projects.search_project_ids(db, ctx, search)
        matches: list[ColumnElement[bool]] = [
            Estimate.search_text.like(func.lower(literal(_like_pattern(search))), escape="\\")
        ]
        if lead_ids:
            matches.append(Estimate.lead_id.in_(lead_ids))
        if project_ids:
            matches.append(Estimate.project_id.in_(project_ids))
        parts.append(or_(*matches))
    return and_(*parts)


async def list_org_estimates(
    db: AsyncSession,
    ctx: TenantContext,
    f: EstimateListFilters,
    *,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> EstimateListPage:
    ctx.require(Perm.FINANCIALS_VIEW)
    after = _parse_cursor(cursor, f.sort)
    limit = max(1, min(limit, MAX_LIMIT))
    predicate = await _predicate(db, ctx, f)

    stmt = select(Estimate).where(predicate)
    key = _sort_key(f)
    if after is not None:
        bound = tuple_(*key)
        values = tuple_(*after)
        stmt = stmt.where(bound < values if f.order == "desc" else bound > values)
    ordered = [k.desc() if f.order == "desc" else k.asc() for k in key]
    rows = list((await db.execute(stmt.order_by(*ordered).limit(limit + 1))).scalars())
    page, more = rows[:limit], len(rows) > limit

    count, accepted = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(
                    func.sum(Estimate.grand_total).filter(
                        Estimate.status == EstimateStatus.ACCEPTED.value
                    ),
                    0,
                ),
            ).where(predicate)
        )
    ).one()

    lead_refs = await leads.get_lead_refs(
        db, ctx, {r.lead_id for r in page if r.lead_id is not None}
    )
    project_refs = await projects.get_project_refs(
        db, ctx, {r.project_id for r in page if r.project_id is not None}
    )
    items: list[EstimateListItem] = []
    for r in page:
        if r.lead_id is not None:
            lead = lead_refs.get(r.lead_id)
            owner = EstimateOwnerOut(
                type=OwnerType.LEAD,
                id=r.lead_id,
                name=lead.title if lead else UNKNOWN_OWNER,
                archived=lead.archived if lead else False,
            )
        else:
            if r.project_id is None:  # the DB check: exactly one owner
                raise ValueError("Estimate has no owner")
            project = project_refs.get(r.project_id)
            owner = EstimateOwnerOut(
                type=OwnerType.PROJECT,
                id=r.project_id,
                name=project.name if project else UNKNOWN_OWNER,
                archived=project.archived if project else False,
            )
        items.append(
            EstimateListItem(
                id=r.id,
                chain_id=r.chain_id,
                name=r.name,
                version=r.version,
                status=EstimateStatus(r.status),
                owner=owner,
                grand_total=r.grand_total,
                updated_at=r.updated_at,
            )
        )
    return EstimateListPage(
        items=items,
        next_cursor=_cursor_for(page[-1], f.sort) if more else None,
        total_count=int(count),
        accepted_total=Decimal(accepted),
    )
