"""catalog.cost_codes request and response schemas."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

from app.core.text import single_line

CODE_MAX = 20
NAME_MAX = 120

Code = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=CODE_MAX),
    AfterValidator(single_line()),
]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX),
    AfterValidator(single_line()),
]
SeedKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
    AfterValidator(single_line()),
]


class CostCodeCreate(BaseModel):
    code: Code
    name: Name
    parent_id: UUID | None = None


class CostCodeUpdate(BaseModel):
    """PATCH: only fields that are sent change (`model_fields_set`); `parent_id: null` moves the
    code to the top level. `code` and `name` can't be null."""

    code: Code | None = None
    name: Name | None = None
    parent_id: UUID | None = None

    @field_validator("code", "name", mode="after")
    @classmethod
    def _not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise PydanticCustomError("not_null", "This field can't be empty.")
        return value


class CostCodeOut(BaseModel):
    id: UUID
    code: str
    name: str
    parent_id: UUID | None
    depth: int
    archived: bool
    has_active_children: bool
    created_at: datetime
    updated_at: datetime


class CostCodeRef(BaseModel):
    """Cross-module read shape (estimate lines, budgets)."""

    id: UUID
    code: str
    name: str
    parent_id: UUID | None
    archived: bool


class CostCodeSeedRow(BaseModel):
    key: SeedKey
    code: Code
    name: Name
    parent_key: SeedKey | None = None


class SkippedSeedRow(BaseModel):
    kind: Literal["cost_code"] = "cost_code"
    key: str
    reason: Literal["exists", "archived", "parent_unavailable"]


class CostCodeImportResult(BaseModel):
    ids_by_key: dict[str, UUID]
    created: int
    skipped: list[SkippedSeedRow]
