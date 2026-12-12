"""Contacts request and response schemas."""

import unicodedata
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


# Control characters (Unicode category Cc, which includes NUL) and lone surrogates (Cs). NUL makes
# Postgres fail with "invalid byte sequence" and a lone surrogate can't be encoded as UTF-8, so
# either would otherwise surface as a 500 instead of a 422.
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})
# Multi-line fields (address, notes) may keep line breaks and tabs.
_MULTILINE_ALLOWED = frozenset({"\n", "\r", "\t"})
INVALID_CHARACTERS = "invalid_characters"
INVALID_CHARACTERS_MESSAGE = "Remove unsupported characters."


def has_forbidden_characters(value: str, *, multiline: bool = False) -> bool:
    """True when `value` holds a control character or a lone surrogate. With `multiline`, line
    breaks and tabs are allowed. Also used by the service for the search text."""
    allowed = _MULTILINE_ALLOWED if multiline else frozenset()
    return any(
        unicodedata.category(char) in _FORBIDDEN_CATEGORIES and char not in allowed
        for char in value
    )


def _clean(value: Any, *, multiline: bool) -> Any:
    """Trim strings; an empty or whitespace-only string means "not given". Rejects control
    characters (NUL included) and lone surrogates with a 422 `invalid_characters`."""
    if isinstance(value, str):
        value = value.strip()
        if has_forbidden_characters(value, multiline=multiline):
            raise PydanticCustomError(INVALID_CHARACTERS, INVALID_CHARACTERS_MESSAGE)
        return value or None
    return value


def _blank_to_none(value: Any) -> Any:
    """Single-line text: no control characters at all."""
    return _clean(value, multiline=False)


def _blank_to_none_multiline(value: Any) -> Any:
    """Multi-line text (address, notes): newline, carriage return and tab are allowed."""
    return _clean(value, multiline=True)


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
    BeforeValidator(_blank_to_none_multiline),
]
Notes = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTES_MAX)] | None,
    BeforeValidator(_blank_to_none_multiline),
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
        # `company` is missing from `info.data` only when it failed its own validation (an
        # omitted company is present with its default None). Then the user did enter a company
        # and its own error is reported on `company`; don't add a misleading one on `name`.
        if "company" not in info.data:
            return value
        if value is None and info.data["company"] is None:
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
