"""estimates.catalog_lines schemas (S2-007). Money and quantities are strings in JSON."""

from decimal import Decimal
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.core.money import Money
from app.core.numbers import QuantityInput
from app.modules.estimates.header.schemas import BaseVersion
from app.modules.estimates.lines.schemas import GroupName

MAX_ITEMS = 50


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CatalogLineItemIn(_Body):
    catalog_item_id: UUID
    quantity: QuantityInput = Decimal("1.000")


class AddFromCatalogIn(_Body):
    """Exactly one of `group_id` / `new_group_name`, or neither (the group "General"). The same
    item may appear twice (two lines)."""

    group_id: UUID | None = None
    new_group_name: GroupName | None = None
    items: Annotated[list[CatalogLineItemIn], Field(min_length=1, max_length=MAX_ITEMS)]
    base_version: BaseVersion | None = None

    @model_validator(mode="after")
    def _one_group(self) -> Self:
        if self.group_id is not None and self.new_group_name is not None:
            raise PydanticCustomError(
                "group_conflict", "Choose an existing group or a new group name, not both"
            )
        return self


class LineCatalogSourceOut(BaseModel):
    line_id: UUID
    catalog_item_id: UUID
    item_name: str
    item_archived: bool
    catalog_unit_cost: Money
    price_differs: bool
