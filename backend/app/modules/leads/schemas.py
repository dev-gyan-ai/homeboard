"""Leads request and response schemas.

Text inputs are trimmed; an empty optional field becomes null. Control characters are rejected
(Postgres can't store NUL, so it would otherwise be a 500); multi-line fields (notes, lost reason)
allow newlines and tabs. Money comes in as `MoneyInput` (a JSON string) and goes out as `Money`.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Context, Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    EmailStr,
    Field,
    PlainSerializer,
    PlainValidator,
    StringConstraints,
    WithJsonSchema,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.core.money import CENT, Money, MoneyInput
from app.core.pagination import CursorPage
from app.modules.contacts.schemas import ContactType
from app.modules.leads.options import LeadOrigin, LeadSource, LeadStatus, ProjectType

TITLE_MAX = 200
ADDRESS_MAX = 300
NOTES_MAX = 5000
LOST_REASON_MAX = 500
CONTACT_NAME_MAX = 120
PHONE_MAX = 40
MAX_CONTACTS = 10
SEARCH_MAX = 100

_FORBIDDEN = frozenset({"Cc", "Cs"})  # control characters and lone surrogates
_MULTILINE_OK = frozenset("\n\r\t")


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _single_line(value: str) -> str:
    if any(unicodedata.category(c) in _FORBIDDEN for c in value):
        raise PydanticCustomError("text_invalid", "Remove control characters from this text.")
    return value


def _multi_line(value: str) -> str:
    if any(unicodedata.category(c) in _FORBIDDEN and c not in _MULTILINE_OK for c in value):
        raise PydanticCustomError("text_invalid", "Remove control characters from this text.")
    return value


Line200 = Annotated[str, StringConstraints(max_length=TITLE_MAX), AfterValidator(_single_line)]
Line300 = Annotated[str, StringConstraints(max_length=ADDRESS_MAX), AfterValidator(_single_line)]
Block5000 = Annotated[str, StringConstraints(max_length=NOTES_MAX), AfterValidator(_multi_line)]
Block500 = Annotated[
    str, StringConstraints(max_length=LOST_REASON_MAX), AfterValidator(_multi_line)
]
Phone = Annotated[str, StringConstraints(max_length=PHONE_MAX, pattern=r"^[0-9+().\- xX#]*$")]

OptTitle = Annotated[Line200 | None, BeforeValidator(_blank_to_none)]
OptAddress = Annotated[Line300 | None, BeforeValidator(_blank_to_none)]
OptNotes = Annotated[Block5000 | None, BeforeValidator(_blank_to_none)]
OptLostReason = Annotated[Block500 | None, BeforeValidator(_blank_to_none)]
OptPhone = Annotated[Phone | None, BeforeValidator(_blank_to_none)]
ContactName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=CONTACT_NAME_MAX),
    AfterValidator(_single_line),
]
Confidence = Annotated[int, Field(ge=0, le=100, strict=True)]

SALE_DATE_MIN = date(2000, 1, 1)
SALE_DATE_MAX = date(2100, 12, 31)
_DATE_ONLY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # ASCII digits only (never `\d`)


def _date_only(value: object) -> object:
    """A calendar date as `YYYY-MM-DD` (or a `date` from Python); datetimes are rejected rather
    than silently truncated (pydantic's lax mode would accept "2026-12-12T00:00:00")."""
    if isinstance(value, datetime):
        raise PydanticCustomError("date_only", "Enter a date like 2027-04-01, without a time.")
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _DATE_ONLY_RE.fullmatch(value):
        return value
    raise PydanticCustomError("date_only", "Enter a date like 2027-04-01, without a time.")


def _sale_date_in_range(value: date) -> date:
    if not SALE_DATE_MIN <= value <= SALE_DATE_MAX:
        raise PydanticCustomError(
            "date_out_of_range", "Enter a date between 2000-01-01 and 2100-12-31."
        )
    return value


SaleDate = Annotated[date, BeforeValidator(_date_only), AfterValidator(_sale_date_in_range)]


# --- Output-only aggregate money ----------------------------------------------------------------

_TOTAL_CONTEXT = Context(prec=60)  # a sum of NUMERIC(14,2) values never needs more digits


def _money_total(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int):
        raise ValueError("A money total must be a Decimal")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("A money total must be finite")
    return result


def _money_total_str(value: Decimal) -> str:
    result = value.quantize(CENT, rounding=ROUND_HALF_UP, context=_TOTAL_CONTEXT)
    return f"{Decimal('0.00') if result == 0 else result:f}"


MoneyTotal = Annotated[
    Decimal,
    PlainValidator(_money_total),
    PlainSerializer(_money_total_str, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": r"^-?[0-9]+\.[0-9]{2}$"}),
]
"""Response-only sum of `Money` values (S1-003 review B2): a 2-decimal string in JSON, never a
float, and with no 12-digit bound, because a sum of valid NUMERIC(14,2) amounts can pass $1T
(`Money`'s single-column bound would turn that into a 500). Never use it for input. Kept local to
leads until another module needs aggregate totals; then move it next to `Money` in
`app.core.money`."""


# --- Requests ---------------------------------------------------------------------------------


class NewContactIn(BaseModel):
    """A contact created inline with the lead (a `client` contact)."""

    name: ContactName
    email: Annotated[EmailStr | None, BeforeValidator(_blank_to_none)] = None
    phone: OptPhone = None


class LeadContactIn(BaseModel):
    """Exactly one of `contact_id` (an existing contact) or `new_contact`."""

    contact_id: UUID | None = None
    new_contact: NewContactIn | None = None
    is_primary: bool

    @model_validator(mode="after")
    def _one_of(self) -> "LeadContactIn":
        if (self.contact_id is None) == (self.new_contact is None):
            raise PydanticCustomError(
                "contact_choice", "Choose an existing contact or enter a new contact's name."
            )
        return self


def _check_contacts(value: list[LeadContactIn]) -> list[LeadContactIn]:
    if not 1 <= len(value) <= MAX_CONTACTS:
        raise PydanticCustomError(
            "contacts_count", "A lead has between 1 and {max} contacts.", {"max": MAX_CONTACTS}
        )
    if sum(1 for item in value if item.is_primary) != 1:
        raise PydanticCustomError("primary_contact", "Mark exactly one contact as primary.")
    ids = [item.contact_id for item in value if item.contact_id is not None]
    if len(ids) != len(set(ids)):
        raise PydanticCustomError("duplicate_contact", "Each contact can be added only once.")
    return value


class _LeadFields(BaseModel):
    title: OptTitle = None
    address: OptAddress = None
    source: LeadSource | None = None
    project_type: ProjectType | None = None
    estimated_value: MoneyInput | None = None
    confidence: Confidence | None = None
    projected_sale_date: SaleDate | None = None
    salesperson_user_id: UUID | None = None
    notes: OptNotes = None


class LeadCreate(_LeadFields):
    """`title` defaults to the primary contact's name. Status is always New."""

    contacts: list[LeadContactIn] = Field(min_length=1, max_length=MAX_CONTACTS)

    @field_validator("contacts")
    @classmethod
    def _contacts(cls, value: list[LeadContactIn]) -> list[LeadContactIn]:
        return _check_contacts(value)


class LeadUpdate(_LeadFields):
    """PATCH: only the fields sent change; `null` clears an optional field (a null `title`
    resets it to the primary contact's name). `contacts`, when sent, replaces the whole set."""

    contacts: list[LeadContactIn] | None = None

    @field_validator("contacts")
    @classmethod
    def _contacts(cls, value: list[LeadContactIn] | None) -> list[LeadContactIn] | None:
        if value is None:  # sent as null; leaving it out keeps the contacts
            raise PydanticCustomError("contacts_required", "Add at least one contact.")
        return _check_contacts(value)


class LeadStatusChangeIn(BaseModel):
    """`lost_reason` is kept only when `status` is `lost`."""

    status: LeadStatus
    lost_reason: OptLostReason = None


SortField = Literal["created_at", "estimated_value", "projected_sale_date"]
SortOrder = Literal["asc", "desc"]


@dataclass(frozen=True)
class LeadFilters:
    """List filters (already validated by the router or the calling module). `q` is matched
    case-insensitively against title, address and the lead contacts' name, company, email and
    phone."""

    statuses: Sequence[LeadStatus] = ()
    source: LeadSource | None = None
    salesperson_user_id: UUID | None = None
    project_type: ProjectType | None = None
    q: str | None = None
    sort: SortField = "created_at"
    order: SortOrder = "desc"


# --- Responses --------------------------------------------------------------------------------


class PersonRef(BaseModel):
    id: UUID
    display_name: str


class LeadContactOut(BaseModel):
    contact_id: UUID
    display_name: str
    type: ContactType
    email: str | None
    phone: str | None
    is_primary: bool
    archived: bool


class LeadOut(BaseModel):
    id: UUID
    title: str
    status: LeadStatus
    source: LeadSource | None
    project_type: ProjectType | None
    address: str | None
    estimated_value: Money | None
    confidence: int | None
    projected_sale_date: date | None
    salesperson: PersonRef | None
    notes: str | None
    lost_reason: str | None
    origin: LeadOrigin
    is_unseen: bool
    contacts: list[LeadContactOut]
    created_at: datetime
    created_by: PersonRef | None
    updated_at: datetime
    updated_by: PersonRef | None


class LeadListItem(BaseModel):
    id: UUID
    title: str
    status: LeadStatus
    source: LeadSource | None
    project_type: ProjectType | None
    address: str | None
    estimated_value: Money | None
    confidence: int | None
    projected_sale_date: date | None
    salesperson: PersonRef | None
    primary_contact: LeadContactOut | None
    is_unseen: bool
    created_at: datetime


class LeadPage(CursorPage[LeadListItem]):
    """Totals cover every lead matching the filters (all pages), not just this page.
    `open_estimated_value_total` counts only open statuses (not Won or Lost)."""

    total_count: int
    estimated_value_total: MoneyTotal
    open_estimated_value_total: MoneyTotal


class LeadStatusChangeOut(BaseModel):
    id: UUID
    from_status: LeadStatus | None
    to_status: LeadStatus
    lost_reason: str | None
    changed_by: PersonRef | None
    origin: LeadOrigin
    changed_at: datetime


class LeadBrief(BaseModel):
    """For other modules (S1-005): enough to label and authorize work on a lead."""

    id: UUID
    title: str
    status: LeadStatus
    salesperson_user_id: UUID | None
