"""estimates.listing schemas: filters, one list row and the page with its aggregates."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.money import Money
from app.core.pagination import CursorPage
from app.core.text import single_line
from app.modules.estimates.enums import EstimateStatus, OwnerType
from app.modules.estimates.header.schemas import EstimateOwnerOut

SEARCH_MAX = 100

SearchText = Annotated[
    str,
    StringConstraints(min_length=1, max_length=SEARCH_MAX),
    AfterValidator(single_line(bidi=True)),
]
SortField = Literal["updated_at", "name", "grand_total"]
SortOrder = Literal["asc", "desc"]
DEFAULT_STATUSES: tuple[EstimateStatus, ...] = (
    EstimateStatus.DRAFT,
    EstimateStatus.SENT,
    EstimateStatus.ACCEPTED,
)


class EstimateListFilters(BaseModel):
    statuses: list[EstimateStatus] = Field(default_factory=lambda: list(DEFAULT_STATUSES))
    owner_type: OwnerType | None = None
    q: SearchText | None = None
    sort: SortField = "updated_at"
    order: SortOrder = "desc"


class EstimateListItem(BaseModel):
    id: UUID
    chain_id: UUID
    name: str
    version: int
    status: EstimateStatus
    owner: EstimateOwnerOut
    grand_total: Money
    updated_at: datetime


class EstimateListPage(CursorPage[EstimateListItem]):
    total_count: int
    accepted_total: Money


__all__ = [
    "DEFAULT_STATUSES",
    "EstimateListFilters",
    "EstimateListItem",
    "EstimateListPage",
]
