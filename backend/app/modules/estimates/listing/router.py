"""Routes for estimates.listing (full paths, no prefix). `GET /estimates` is the
organization-wide list; `POST /estimates` belongs to estimates.header."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.db import DbSession
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.enums import EstimateStatus, OwnerType
from app.modules.estimates.listing import service
from app.modules.estimates.listing.schemas import (
    DEFAULT_STATUSES,
    EstimateListFilters,
    EstimateListPage,
    SearchText,
    SortField,
    SortOrder,
)

router = APIRouter(tags=["estimates"])

EstimateReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]


@router.get("/estimates")
async def listing_estimates(
    ctx: EstimateReader,
    db: DbSession,
    status: Annotated[list[EstimateStatus] | None, Query()] = None,
    owner_type: OwnerType | None = None,
    q: Annotated[SearchText | None, Query()] = None,
    sort: SortField = "updated_at",
    order: SortOrder = "desc",
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> EstimateListPage:
    """Latest version of each estimate across leads and projects the caller can see, archived
    hidden. `status` is repeatable (default Draft, Sent, Accepted; add Superseded for older
    versions). `total_count` and `accepted_total` cover the whole filtered list, not the page."""
    filters = EstimateListFilters(
        statuses=status or list(DEFAULT_STATUSES),
        owner_type=owner_type,
        q=q,
        sort=sort,
        order=order,
    )
    return await service.list_org_estimates(db, ctx, filters, cursor=cursor, limit=limit)
