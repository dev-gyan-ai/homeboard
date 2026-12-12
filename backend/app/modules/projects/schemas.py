"""Projects request and response schemas (S1-008).

Text inputs are trimmed; control characters are rejected (NUL would otherwise reach Postgres
and fail as a 500). `contract_value` takes the strict `MoneyInput` (a JSON string, at most 2
decimals, not negative) and is returned as a 2-decimal string.

`ProjectOut.contract_value` is set only for callers with `financials.view`; routes returning
`ProjectOut` use `response_model_exclude_unset=True`, so the key is absent for everyone else.
Every other field is always set explicitly.
"""

import unicodedata
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    WithJsonSchema,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.money import Money, MoneyInput
from app.core.pagination import CursorPage
from app.modules.projects.models import ContractType, ProjectStatus

NAME_MAX = 120
NUMBER_MAX = 20
NUMBER_PATTERN = r"^[A-Za-z0-9\-_/. ]+$"
SEARCH_MAX = 100
_NUMBER_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_/. ")
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})  # control characters and lone surrogates
# Bidi embedding/override (U+202A-U+202E) and isolate (U+2066-U+2069) controls: they can make
# text display differently from what is stored (spoofing in lists, PDFs and emails).
_BIDI_CONTROLS = frozenset(chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))


def has_control_chars(value: str) -> bool:
    return any(
        c in _BIDI_CONTROLS or unicodedata.category(c) in _FORBIDDEN_CATEGORIES for c in value
    )


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _no_control_chars(value: str) -> str:
    if has_control_chars(value):
        raise PydanticCustomError("text_invalid", "Remove control characters from this text.")
    return value


def _check_name(value: str) -> str:
    if not value:
        raise PydanticCustomError("name_required", "Project name is required.")
    if len(value) > NAME_MAX:
        raise PydanticCustomError("name_too_long", "Use at most 120 characters.")
    return _no_control_chars(value)


def _check_number(value: str) -> str:
    if not value:
        raise PydanticCustomError("number_required", "Project number can't be empty.")
    if len(value) > NUMBER_MAX:
        raise PydanticCustomError("number_too_long", "Use at most 20 characters.")
    if any(c not in _NUMBER_CHARS for c in value):
        raise PydanticCustomError("number_invalid", "Use letters, digits, spaces and - _ / . only.")
    return value


ProjectName = Annotated[
    str,
    BeforeValidator(_strip),
    AfterValidator(_check_name),
    WithJsonSchema({"type": "string", "minLength": 1, "maxLength": NAME_MAX}),
]

ProjectNumber = Annotated[
    str,
    BeforeValidator(_strip),
    AfterValidator(_check_number),
    WithJsonSchema(
        {"type": "string", "minLength": 1, "maxLength": NUMBER_MAX, "pattern": NUMBER_PATTERN}
    ),
]

Street = Annotated[
    Annotated[str, StringConstraints(max_length=200), AfterValidator(_no_control_chars)] | None,
    BeforeValidator(_blank_to_none),
]
City = Annotated[
    Annotated[str, StringConstraints(max_length=100), AfterValidator(_no_control_chars)] | None,
    BeforeValidator(_blank_to_none),
]
State = Annotated[
    Annotated[str, StringConstraints(max_length=50), AfterValidator(_no_control_chars)] | None,
    BeforeValidator(_blank_to_none),
]
PostalCode = Annotated[
    Annotated[str, StringConstraints(max_length=20), AfterValidator(_no_control_chars)] | None,
    BeforeValidator(_blank_to_none),
]


class Address(BaseModel):
    """All parts optional; blank parts are stored (and returned) as null."""

    street: Street = None
    city: City = None
    state: State = None
    postal_code: PostalCode = None


def _check_completion(value: date | None, info: ValidationInfo) -> date | None:
    start = info.data.get("start_date")
    if value is not None and isinstance(start, date) and value < start:
        raise PydanticCustomError(
            "completion_before_start", "Projected completion can't be earlier than the start date."
        )
    return value


class ProjectCreate(BaseModel):
    """A blank or missing `number` gets the next `P-0001`-style number."""

    model_config = ConfigDict(extra="ignore")

    name: ProjectName
    number: Annotated[ProjectNumber | None, BeforeValidator(_blank_to_none)] = None
    address: Address | None = None
    contract_type: ContractType | None = None
    contract_value: MoneyInput | None = None
    start_date: date | None = None
    projected_completion_date: date | None = None

    _completion = field_validator("projected_completion_date")(_check_completion)


class ProjectUpdate(BaseModel):
    """PATCH: only the fields sent change. `name` and `number` can't be cleared (null or blank is
    a 422); `address` replaces all four parts (null clears them); other nulls clear the field.
    A completion date earlier than the start (sent or stored) is a 422 on
    `projected_completion_date`."""

    model_config = ConfigDict(extra="ignore")

    name: ProjectName | None = None
    number: ProjectNumber | None = None
    address: Address | None = None
    contract_type: ContractType | None = None
    contract_value: MoneyInput | None = None
    start_date: date | None = None
    projected_completion_date: date | None = None

    @field_validator("name")
    @classmethod
    def _name_not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise PydanticCustomError("name_required", "Project name is required.")
        return value

    @field_validator("number")
    @classmethod
    def _number_not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise PydanticCustomError("number_required", "Project number can't be empty.")
        return value

    _completion = field_validator("projected_completion_date")(_check_completion)


class ProjectStatusChange(BaseModel):
    status: ProjectStatus


class PersonRef(BaseModel):
    id: UUID  # user id
    name: str


class ProjectPeopleSummary(BaseModel):
    team: list[PersonRef]
    client_names: list[str]


class ProjectOut(BaseModel):
    id: UUID
    number: str
    name: str
    address: Address
    contract_type: ContractType | None
    contract_value: Money | None = Field(
        default=None,
        description=(
            "Contract value as a 2-decimal string. The key is absent for callers without "
            "`financials.view`."
        ),
    )
    start_date: date | None
    projected_completion_date: date | None
    status: ProjectStatus
    status_changed_at: datetime
    created_at: datetime
    people: ProjectPeopleSummary


class ProjectPage(CursorPage[ProjectOut]):
    pass


class ProjectRef(BaseModel):
    """What other modules get from `require_visible_project`."""

    id: UUID
    name: str
    number: str
    status: ProjectStatus
