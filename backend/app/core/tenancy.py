"""TenantContext: who is calling and for which organization.

Every service function takes `ctx: TenantContext` as its first parameter. Global endpoints
(health, cron, jobs) are the documented exceptions.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request

from app.core.errors import UnauthenticatedError


@dataclass(frozen=True, slots=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID  # S0-007 adds role and permissions


async def get_tenant_context(request: Request) -> TenantContext:
    # No authentication exists yet, so this fails closed. S0-006 resolves the session to a
    # user; S0-007 resolves the active organization and membership.
    raise UnauthenticatedError("Authentication required.")


def bind_tenant_to_log(ctx: TenantContext) -> None:
    structlog.contextvars.bind_contextvars(
        organization_id=str(ctx.organization_id), user_id=str(ctx.user_id)
    )


CurrentTenant = Annotated[TenantContext, Depends(get_tenant_context)]
