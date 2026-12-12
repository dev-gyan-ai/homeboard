"""Contacts request and response schemas."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    EmailStr,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.errors import ErrorBody
from app.core.pagination import CursorPage

ContactType = Literal["client", "sub", "vendor"]

NAME_MAX = 120
NOTES_MAX = 2000
PHONE_PATTERN = r"^[0-9+().\-\s xX#]*$"


def _blank_to_none(value: Any) -> Any:
    """Trim strings; an empty or whitespace-only string means "not given"."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


Name = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=NAME_MAX)] | None,
    BeforeValidator(_blank_to_none),
]
Trade = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None,
    BeforeValidator(_blank_to_none),
]
Address = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None,
    BeforeValidator(_blank_to_none),
]
Notes = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTES_MAX)] | None,
    BeforeValidator(_blank_to_none),
]
Phone = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=PHONE_PATTERN)]
    | None,
    BeforeValidator(_blank_to_none),
]
Email = Annotated[
    EmailStr | None,
    BeforeValidator(_blank_to_none),
]


class ContactCreate(BaseModel):
    type: ContactType
    company: Name = None
    name: Name = Field(default=None, validate_default=True)  # after `company`, so it can see it
    email: Email = None
    phone: Phone = None
    trade: Trade = None
    address: Address = None
    notes: Notes = None
    confirm_duplicate: bool = False

    @field_validator("name", mode="after")
    @classmethod
    def _name_or_company(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None and info.data.get("company") is None:
            raise PydanticCustomError("name_or_company_required", "Enter a name or a company.")
        return value


class ContactUpdate(BaseModel):
    """PATCH: only fields that are sent change (`model_fields_set`); `null` clears a field.
    The name-or-company rule is checked on the merged result in the service."""

    type: ContactType | None = None
    company: Name = None
    name: Name = None
    email: Email = None
    phone: Phone = None
    trade: Trade = None
    address: Address = None
    notes: Notes = None

    @field_validator("type", mode="after")
    @classmethod
    def _type_not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise PydanticCustomError("type_required", "Choose a contact type.")
        return value


class ContactSummary(BaseModel):
    """Compact view for other modules and pickers: no notes, address or trade."""

    id: UUID
    type: ContactType
    name: str | None
    company: str | None
    display_name: str
    email: str | None
    phone: str | None
    archived: bool


class ContactOut(BaseModel):
    id: UUID
    type: ContactType
    name: str | None
    company: str | None
    display_name: str
    email: str | None
    phone: str | None
    trade: str | None
    address: str | None
    notes: str | None
    archived: bool
    created_at: datetime
    updated_at: datetime


class ContactPage(CursorPage[ContactOut]):
    pass


class ContactDuplicateConflict(BaseModel):
    """409 body: the standard `error` envelope plus the existing contacts with this email."""

    error: ErrorBody
    duplicates: list[ContactSummary]
