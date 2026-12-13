"""catalog.items request and response schemas (S2-004)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

from app.core.money import Money, MoneyInput
from app.core.numbers import Percent, PercentInput
from app.core.pagination import CursorPage
from app.core.text import single_line
from app.modules.catalog.cost_codes.schemas import CostCodeRef, SeedKey
from app.modules.catalog.enums import CostType

NAME_MAX = 160
UNIT_MAX = 20
SEARCH_MAX = 100
_CENT = Decimal("0.01")
_MONEY_LIMIT = Decimal(10) ** 12
_PCT_MAX = Decimal("999.99")

ItemName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX),
    AfterValidator(single_line()),
]
ItemUnit = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=UNIT_MAX),
    AfterValidator(single_line()),
]


class CatalogItemCreate(BaseModel):
    name: ItemName
    cost_code_id: UUID
    cost_type: CostType
    unit: ItemUnit
    unit_cost: MoneyInput
    default_markup_pct: PercentInput | None = None


class CatalogItemUpdate(BaseModel):
    """PATCH: only fields that are sent change (`model_fields_set`). `default_markup_pct: null`
    clears the markup (use the estimate's); every other field can't be null."""

    name: ItemName | None = None
    cost_code_id: UUID | None = None
    cost_type: CostType | None = None
    unit: ItemUnit | None = None
    unit_cost: MoneyInput | None = None
    default_markup_pct: PercentInput | None = None

    @field_validator("name", "cost_code_id", "cost_type", "unit", "unit_cost", mode="after")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise PydanticCustomError("not_null", "This field can't be empty.")
        return value


class CatalogItemOut(BaseModel):
    id: UUID
    name: str
    cost_code: CostCodeRef
    cost_type: CostType
    unit: str
    unit_cost: Money
    default_markup_pct: Percent | None
    archived: bool
    created_at: datetime
    updated_at: datetime


class CatalogItemPage(CursorPage[CatalogItemOut]):
    total_count: int


class ItemFilters(BaseModel):
    q: str | None = None
    cost_type: CostType | None = None
    cost_code_id: UUID | None = None
    include_descendants: bool = True
    include_archived: bool = False
    sort: Literal["name", "cost_code"] = "name"
    order: Literal["asc", "desc"] = "asc"


class CatalogItemSnapshot(BaseModel):
    """Copy source for estimate lines (prices are copied, never referenced)."""

    id: UUID
    name: str
    cost_code_id: UUID
    cost_type: CostType
    unit: str
    unit_cost: Decimal
    default_markup_pct: Decimal | None


class CatalogItemRef(BaseModel):
    id: UUID
    name: str
    unit_cost: Decimal
    archived: bool


class ItemSeedRow(BaseModel):
    key: SeedKey
    name: ItemName
    cost_code_key: SeedKey
    cost_type: CostType
    unit: ItemUnit
    unit_cost: Decimal
    default_markup_pct: Decimal | None = None

    @field_validator("unit_cost")
    @classmethod
    def _check_cost(cls, value: Decimal) -> Decimal:
        if (
            not value.is_finite()
            or value < 0
            or value >= _MONEY_LIMIT
            or value != value.quantize(_CENT)
        ):
            raise ValueError("unit_cost must be 0 to 999999999999.99 with at most 2 decimals")
        return value

    @field_validator("default_markup_pct")
    @classmethod
    def _check_markup(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return value
        if not value.is_finite() or value < 0 or value > _PCT_MAX or value != value.quantize(_CENT):
            raise ValueError("default_markup_pct must be 0 to 999.99 with at most 2 decimals")
        return value


class SkippedItemRow(BaseModel):
    kind: Literal["catalog_item"] = "catalog_item"
    key: str
    reason: Literal["exists", "archived", "cost_code_unavailable", "name_taken"]


class ItemImportResult(BaseModel):
    ids_by_key: dict[str, UUID]
    created: int
    skipped: list[SkippedItemRow]
