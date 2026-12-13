"""estimates.lines schemas (S2-006). Money, percents and quantities are strings in JSON, never
numbers. Component names are generic because estimate templates (S2-010) reuse them.

`ProposalEstimateSnapshot` is the only client-safe shape: an explicit allow-list with no cost,
unit cost, markup, margin, cost code, cost type or catalog field (and no per-unit price)."""

from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.money import Money, MoneyInput
from app.core.numbers import Percent, PercentInput, Quantity, QuantityInput
from app.core.text import single_line
from app.modules.catalog.cost_codes.schemas import CostCodeRef
from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import EstimateStatus, LineType
from app.modules.estimates.header.schemas import BaseVersion, EstimateOut
from app.modules.estimates.lines.models import (
    ALTERNATE_TO_MAX,
    DESCRIPTION_MAX,
    GROUP_NAME_MAX,
    MAX_GROUPS,
    UNIT_MAX,
)
from app.modules.estimates.pricing_schemas import EstimateTotalsOut, GroupTotalsOut

GroupName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=GROUP_NAME_MAX),
    AfterValidator(single_line()),
]
Description = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=DESCRIPTION_MAX),
    AfterValidator(single_line()),
]
Unit = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=UNIT_MAX),
    AfterValidator(single_line()),
]
AlternateTo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=ALTERNATE_TO_MAX),
    AfterValidator(single_line()),
]


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore")


# --- Requests -----------------------------------------------------------------------------------


class BaseVersionIn(_Body):
    base_version: BaseVersion | None = None


class GroupCreate(_Body):
    """`name` is required unless `cost_code_id` is given ("by cost code": the name defaults to
    `"<code> <name>"` of that code)."""

    cost_code_id: UUID | None = None
    name: Annotated[GroupName | None, Field(validate_default=True)] = None
    base_version: BaseVersion | None = None

    @field_validator("name", mode="after")
    @classmethod
    def _name_or_code(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None and info.data.get("cost_code_id") is None:
            raise PydanticCustomError("name_required", "Enter a group name or choose a cost code")
        return value


class GroupUpdate(_Body):
    name: GroupName
    base_version: BaseVersion | None = None


class ReorderGroupsIn(_Body):
    group_ids: Annotated[list[UUID], Field(max_length=MAX_GROUPS)]
    base_version: BaseVersion | None = None


class LineCreate(_Body):
    group_id: UUID | None = None
    description: Description
    cost_code_id: UUID
    quantity: QuantityInput
    unit: Unit
    unit_cost: MoneyInput
    markup_pct: PercentInput | None = None
    line_type: LineType = LineType.STANDARD
    is_included: StrictBool = False
    is_taxable: StrictBool | None = None
    alternate_to: AlternateTo | None = None
    base_version: BaseVersion | None = None


class LineUpdate(_Body):
    """PATCH: only the fields that are sent change (`model_fields_set`). `markup_pct: null`
    clears the override (the line inherits the global markup again)."""

    description: Description | None = None
    cost_code_id: UUID | None = None
    quantity: QuantityInput | None = None
    unit: Unit | None = None
    unit_cost: MoneyInput | None = None
    markup_pct: PercentInput | None = None
    line_type: LineType | None = None
    is_included: StrictBool | None = None
    is_taxable: StrictBool | None = None
    alternate_to: AlternateTo | None = None
    base_version: BaseVersion | None = None

    @field_validator(
        "description",
        "cost_code_id",
        "quantity",
        "unit",
        "unit_cost",
        "line_type",
        "is_included",
        "is_taxable",
        mode="before",
    )
    @classmethod
    def _no_null_for_required(cls, value: object) -> object:
        if value is None:
            raise PydanticCustomError("not_nullable", "This field can't be empty")
        return value


class MoveLineIn(_Body):
    group_id: UUID
    position: Annotated[int, Field(ge=0, le=100000, strict=True)]
    base_version: BaseVersion | None = None


# --- Sheet responses ----------------------------------------------------------------------------


class SheetLineOut(BaseModel):
    id: UUID
    group_id: UUID
    position: int
    description: str
    cost_code: CostCodeRef | None
    quantity: Quantity
    unit: str
    unit_cost: Money
    markup_pct: Percent | None
    markup_pct_applied: Percent
    is_custom_markup: bool
    line_type: LineType
    is_included: bool
    is_taxable: bool
    alternate_to: str | None
    cost_type: CostType | None
    catalog_item_id: UUID | None
    cost: Money
    markup: Money
    price: Money
    counted: bool


class SheetGroupOut(BaseModel):
    id: UUID
    name: str
    position: int
    cost_code_id: UUID | None
    totals: GroupTotalsOut


class EstimateSheetOut(BaseModel):
    estimate: EstimateOut
    groups: list[SheetGroupOut]
    lines: list[SheetLineOut]
    totals: EstimateTotalsOut


# --- Interfaces for Sprint 3, 5 and 6 -----------------------------------------------------------


class ProposalGroupOut(BaseModel):
    id: UUID
    name: str
    price: Money  # counted lines only


class ProposalLineOut(BaseModel):
    id: UUID
    group_id: UUID
    description: str
    quantity: Quantity
    unit: str
    price: Money
    line_type: LineType
    is_included: bool
    selected: bool  # counted in this snapshot
    is_taxable: bool
    alternate_to: str | None


class ProposalTotalsOut(BaseModel):
    price_subtotal: Money
    allowance_subtotal: Money
    optional_total: Money
    alternates_total: Money
    taxable_subtotal: Money
    tax: Money
    grand_total: Money


class ProposalEstimateSnapshot(BaseModel):
    estimate_id: UUID
    name: str
    version: int
    status: EstimateStatus
    line_count: int
    tax_rate_pct: Percent
    groups: list[ProposalGroupOut]
    lines: list[ProposalLineOut]
    totals: ProposalTotalsOut


class BudgetSourceLine(BaseModel):
    line_id: UUID
    group_id: UUID
    group_name: str
    group_position: int
    position: int
    cost_code_id: UUID | None
    description: str
    line_type: LineType
    is_allowance: bool
    quantity: Quantity
    unit: str
    unit_cost: Money
    cost: Money
    markup: Money
    price: Money


class BudgetSource(BaseModel):
    estimate_id: UUID
    status: EstimateStatus
    lead_id: UUID | None
    project_id: UUID | None
    origin_lead_id: UUID | None
    lines: list[BudgetSourceLine]
