"""TenantContext: who is calling and for which organization.

Every service function takes `ctx: TenantContext` as its first parameter. Global endpoints
(health, cron, jobs) are the documented exceptions.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import PermissionDeniedError, UnauthenticatedError


@dataclass(frozen=True, slots=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID  # S0-007 adds role and permissions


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


async def get_tenant_context(principal: CurrentPrincipal) -> TenantContext:
    # S0-007 resolves the active organization and membership. Until organizations exist, a
    # signed-in user has no tenant, so this fails closed.
    raise PermissionDeniedError("No active organization.")


def bind_tenant_to_log(ctx: TenantContext) -> None:
    structlog.contextvars.bind_contextvars(
        organization_id=str(ctx.organization_id), user_id=str(ctx.user_id)
    )


CurrentTenant = Annotated[TenantContext, Depends(get_tenant_context)]
