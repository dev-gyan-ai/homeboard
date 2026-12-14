"""estimates.templates schemas. Money, percents and quantities are strings in JSON. The sheet
shapes (`SheetGroupOut`, `SheetLineOut`) and the content request bodies are S2-006's, reused as
they are, so a template reads and edits exactly like an estimate sheet.

`TemplateData` and `TemplateLineData` are service-level inputs for seeding and later sprints
(Decimals, never strings); they are not part of the HTTP API."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.money import Money
from app.core.numbers import Percent, PercentInput
from app.core.pagination import CursorPage
from app.core.text import multi_line, single_line
from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType
from app.modules.estimates.header.schemas import BaseVersion, EstimateName
from app.modules.estimates.lines.schemas import SheetGroupOut, SheetLineOut
from app.modules.estimates.pricing_schemas import EstimateTotalsOut
from app.modules.estimates.templates.models import (
    TEMPLATE_DESCRIPTION_MAX,
    TEMPLATE_NAME_MAX,
)

TemplateName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=TEMPLATE_NAME_MAX),
    AfterValidator(single_line()),
]
TemplateDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=TEMPLATE_DESCRIPTION_MAX),
    AfterValidator(multi_line()),
]


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore")


# --- Requests -----------------------------------------------------------------------------------


class TemplateFromEstimateIn(_Body):
    estimate_id: UUID
    name: TemplateName
    description: TemplateDescription | None = None


class TemplateUpdate(_Body):
    """PATCH: only the fields that are sent change. `description: null` (or empty) clears it."""

    name: TemplateName | None = None
    description: TemplateDescription | None = None
    global_markup_pct: PercentInput | None = None
    tax_rate_pct: PercentInput | None = None
    base_version: BaseVersion | None = None

    @field_validator("name", "global_markup_pct", "tax_rate_pct", mode="before")
    @classmethod
    def _no_null(cls, value: object) -> object:
        if value is None:
            raise PydanticCustomError("not_nullable", "This field can't be empty")
        return value


class StartFromTemplateIn(_Body):
    """Exactly one of `lead_id` / `project_id` (checked by the estimate service: 422)."""

    lead_id: UUID | None = None
    project_id: UUID | None = None
    name: EstimateName | None = None


# --- Responses ----------------------------------------------------------------------------------


class TemplateOut(BaseModel):
    id: UUID
    name: str
    description: str | None
    global_markup_pct: Percent
    tax_rate_pct: Percent
    line_count: int
    grand_total: Money
    lock_version: int
    editable: bool
    archived: Annotated[
        bool,
        Field(description="Always false today: archived templates are not returned (404)."),
    ]
    created_at: datetime
    updated_at: datetime


class TemplatePage(CursorPage[TemplateOut]):
    pass


class TemplateSheetOut(BaseModel):
    template: TemplateOut
    groups: list[SheetGroupOut]
    lines: list[SheetLineOut]
    totals: EstimateTotalsOut


# --- Service-level input (seeding, Sprint 3) ----------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class TemplateLineData:
    """Exactly `lines.fields.LINE_VALUE_FIELDS` (a test checks it)."""

    description: str
    quantity: Decimal
    unit: str
    unit_cost: Decimal
    cost_code_id: UUID | None = None
    markup_pct: Decimal | None = None
    line_type: LineType = LineType.STANDARD
    is_included: bool = False
    is_taxable: bool | None = None  # None: the default for the cost type
    alternate_to: str | None = None
    cost_type: CostType | None = None
    catalog_item_id: UUID | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TemplateGroupData:
    name: str
    cost_code_id: UUID | None = None
    lines: list[TemplateLineData] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class TemplateData:
    name: str
    description: str | None = None
    global_markup_pct: Decimal = Decimal("0.00")
    tax_rate_pct: Decimal = Decimal("0.00")
    groups: list[TemplateGroupData] = field(default_factory=list)
