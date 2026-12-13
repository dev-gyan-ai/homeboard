"""estimates.header schemas. Money and percents are strings in JSON (never numbers)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.money import Money
from app.core.numbers import Percent, PercentInput
from app.core.text import single_line
from app.modules.estimates.enums import EstimateStatus, OwnerType
from app.modules.estimates.header.models import NAME_MAX

DEFAULT_NAME = "Estimate"
MAX_VERSION_TOKEN = 2_147_483_647

EstimateName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX),
    AfterValidator(single_line()),
]
BaseVersion = Annotated[int, Field(ge=1, le=MAX_VERSION_TOKEN, strict=True)]


class EstimateCreate(BaseModel):
    """Exactly one of `lead_id` / `project_id` (checked by the service: 422 `owner_required`)."""

    name: EstimateName = DEFAULT_NAME
    lead_id: UUID | None = None
    project_id: UUID | None = None


class EstimateHeaderUpdate(BaseModel):
    name: EstimateName | None = None
    global_markup_pct: PercentInput | None = None
    tax_rate_pct: PercentInput | None = None
    base_version: BaseVersion | None = None


class PersonRef(BaseModel):
    id: UUID
    display_name: str


class EstimateOwnerOut(BaseModel):
    type: OwnerType
    id: UUID
    name: str
    archived: bool


class EstimateOut(BaseModel):
    id: UUID
    chain_id: UUID
    version: int
    is_latest: bool
    name: str
    owner: EstimateOwnerOut
    origin_lead_id: UUID | None
    status: EstimateStatus
    global_markup_pct: Percent
    tax_rate_pct: Percent
    cost_total: Money
    markup_total: Money
    price_subtotal: Money
    tax_total: Money
    grand_total: Money
    line_count: int
    lock_version: int
    editable: bool
    source_template_id: UUID | None
    sent_at: datetime | None
    accepted_at: datetime | None
    superseded_at: datetime | None
    created_at: datetime
    created_by: PersonRef | None
    updated_at: datetime
    updated_by: PersonRef | None


class EstimateSummaryOut(BaseModel):
    id: UUID
    chain_id: UUID
    name: str
    version: int
    status: EstimateStatus
    grand_total: Money
    line_count: int
    updated_at: datetime
