"""TenantContext: who is calling and for which organization.

Every service function takes `ctx: TenantContext` as its first parameter. Global endpoints
(health, cron, jobs, auth, creating or activating an organization) are the documented exceptions.

The organization comes from the `X-Organization-Id` header, which is only a *selector*: access is
always granted by the verified session plus a membership row. A header (not a cookie) keeps the
choice per browser tab.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import AppError, NotFoundError, PermissionDeniedError, UnauthenticatedError
from app.core.permissions import Perm, Role

ORG_HEADER = "X-Organization-Id"
PERMISSION_DENIED_MESSAGE = "You don't have permission to do this."
ORG_NOT_FOUND_MESSAGE = "Organization not found."


class OrganizationRequiredError(AppError):
    status_code = 400
    code = "organization_required"
    default_message = "Choose an organization first."


@dataclass(frozen=True, slots=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID
    session_id: UUID
    membership_id: UUID
    role: Role
    permissions: frozenset[str]

    def has(self, perm: Perm) -> bool:
        return perm.value in self.permissions

    def require(self, perm: Perm) -> None:
        if not self.has(perm):
            raise PermissionDeniedError(PERMISSION_DENIED_MESSAGE)

    def has_any(self, *perms: Perm) -> bool:
        return any(perm.value in self.permissions for perm in perms)

    def require_any(self, *perms: Perm) -> None:
        """403 unless the caller holds at least one of `perms` (none given: always 403)."""
        if not self.has_any(*perms):
            raise PermissionDeniedError(PERMISSION_DENIED_MESSAGE)


@dataclass(frozen=True, slots=True)
class Principal:
    """The signed-in person (not yet tied to an organization)."""

    user_id: UUID
    session_id: UUID
    email: str
    email_verified: bool


async def get_principal(
    request: Request, db: DbSession, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    """Resolve the access-token cookie to a live session. Cookie only: no Authorization header."""
    from app.modules.auth import service  # lazy: auth.service imports this module

    token = request.cookies.get("access_token")
    if not token:
        raise UnauthenticatedError("Authentication required.")
    principal = await service.authenticate_access_token(db, settings, token)
    structlog.contextvars.bind_contextvars(user_id=str(principal.user_id))
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def _parse_org_id(raw: str) -> UUID:
    try:
        value = raw.strip()
        if not value.isascii():
            raise ValueError
        return UUID(value)
    except ValueError:
        raise NotFoundError(ORG_NOT_FOUND_MESSAGE) from None


async def get_tenant_context(
    request: Request, principal: CurrentPrincipal, db: DbSession
) -> TenantContext:
    """Resolve the active organization from the header, the session and a membership row.

    Missing header: 400 `organization_required`. Malformed, unknown, deleted or foreign
    organization: 404 (never 403, so existence is not revealed).

    MUST stay `async def`: it binds `organization_id` to the structlog context vars, and only an
    async dependency runs in the request's own context. A sync dependency runs in a threadpool
    with a copied context, so the binding would never reach the `request_completed` log line.
    """
    from app.modules.orgs import service as orgs  # lazy: the orgs module imports this module

    raw = request.headers.get(ORG_HEADER)
    if raw is None or not raw.strip():
        raise OrganizationRequiredError
    organization_id = _parse_org_id(raw)
    grant = await orgs.resolve_membership(
        db, user_id=principal.user_id, organization_id=organization_id
    )
    if grant is None:
        raise NotFoundError(ORG_NOT_FOUND_MESSAGE)
    ctx = TenantContext(
        organization_id=organization_id,
        user_id=principal.user_id,
        session_id=principal.session_id,
        membership_id=grant.membership_id,
        role=grant.role,
        permissions=grant.permissions,
    )
    bind_tenant_to_log(ctx)
    return ctx


def bind_tenant_to_log(ctx: TenantContext) -> None:
    structlog.contextvars.bind_contextvars(
        organization_id=str(ctx.organization_id), user_id=str(ctx.user_id)
    )


CurrentTenant = Annotated[TenantContext, Depends(get_tenant_context)]


async def require_app_access(ctx: CurrentTenant) -> TenantContext:
    """Builder-app gate: a member of the organization who also holds `app.access`."""
    ctx.require(Perm.APP_ACCESS)
    return ctx


# Builder-app endpoints MUST use `BuilderTenant` (or a stricter `require_permission(...)`), never
# bare `CurrentTenant`: Client and Sub members resolve a TenantContext too, and only `app.access`
# keeps them out of builder data (spec §4, rule 7). They get 403; non-members still get 404.
# `CurrentTenant` is only for endpoints every member may call (e.g. GET /organizations/current)
# and, later, the client and sub portals.
BuilderTenant = Annotated[TenantContext, Depends(require_app_access)]
