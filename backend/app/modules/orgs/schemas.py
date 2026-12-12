import unicodedata
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, WithJsonSchema
from pydantic_core import PydanticCustomError

from app.core.localtime import TIMEZONE_MAX_LENGTH, is_valid_timezone
from app.core.permissions import Role

ORG_NAME_MAX = 120
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})  # control characters and lone surrogates


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _check_name(value: str) -> str:
    if not value:
        raise PydanticCustomError("org_name_required", "Company name is required.")
    if len(value) > ORG_NAME_MAX:
        raise PydanticCustomError(
            "org_name_too_long", "Company name must be 120 characters or fewer."
        )
    if any(unicodedata.category(char) in _FORBIDDEN_CATEGORIES for char in value):
        # NUL would otherwise reach Postgres and fail as a 500.
        raise PydanticCustomError(
            "org_name_invalid", "Company name can't contain control characters."
        )
    return value


OrganizationName = Annotated[
    str,
    BeforeValidator(_strip),
    AfterValidator(_check_name),
    WithJsonSchema({"type": "string", "minLength": 1, "maxLength": ORG_NAME_MAX}),
]


def _lenient_timezone(value: object) -> str | None:
    """Creation must never fail on the browser's zone: anything that isn't a known IANA name
    (wrong type, empty, unknown, too long) becomes None, and the service stores the default."""
    if isinstance(value, str) and is_valid_timezone(value.strip()):
        return value.strip()
    return None


def _check_timezone(value: str) -> str:
    if not is_valid_timezone(value):
        raise PydanticCustomError("timezone_invalid", "Choose a time zone from the list.")
    return value


_TIMEZONE_SCHEMA = {
    "type": "string",
    "minLength": 1,
    "maxLength": TIMEZONE_MAX_LENGTH,
    "description": "IANA time zone name, e.g. America/Chicago",
    "examples": ["America/Chicago"],
}

TimezoneName = Annotated[
    str,
    BeforeValidator(_strip),
    AfterValidator(_check_timezone),
    WithJsonSchema(_TIMEZONE_SCHEMA),
]
"""A known IANA zone name (strict: anything else is a 422 field error)."""


class CreateOrganizationRequest(BaseModel):
    """Name and the browser's time zone. Trade type, logo, markup and tax rate belong to the
    Phase 1 onboarding wizard. Unknown fields are ignored."""

    name: OrganizationName
    timezone: Annotated[
        str | None,
        BeforeValidator(_lenient_timezone),
        WithJsonSchema(
            {
                "anyOf": [_TIMEZONE_SCHEMA, {"type": "null"}],
                "description": (
                    "The browser's IANA time zone (Intl.DateTimeFormat().resolvedOptions()"
                    ".timeZone). Missing or unknown: America/New_York is stored."
                ),
            }
        ),
    ] = None


class UpdateTimezoneRequest(BaseModel):
    timezone: TimezoneName


class OrganizationOut(BaseModel):
    id: UUID
    name: str
    role: Role


class CurrentOrganizationOut(BaseModel):
    id: UUID
    name: str
    role: Role
    permissions: list[str]
    timezone: str  # the organization's IANA zone (America/New_York when never set)


class TeamMemberOut(BaseModel):
    """One teammate for pickers. Never carries email or credential data."""

    id: UUID  # membership id
    user_id: UUID
    name: str
    role: Role


class MembershipSummary(BaseModel):
    organization_id: UUID
    organization_name: str
    role: Role


@dataclass(frozen=True, slots=True)
class MembershipGrant:
    """What `resolve_membership` returns: enough to build a TenantContext."""

    membership_id: UUID
    role: Role
    permissions: frozenset[str]
