import unicodedata
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, WithJsonSchema
from pydantic_core import PydanticCustomError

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


class CreateOrganizationRequest(BaseModel):
    """Name only: trade type, logo, markup and tax rate belong to the Phase 1 onboarding wizard.
    Unknown fields are ignored."""

    name: OrganizationName


class OrganizationOut(BaseModel):
    id: UUID
    name: str
    role: Role


class CurrentOrganizationOut(BaseModel):
    id: UUID
    name: str
    role: Role
    permissions: list[str]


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
