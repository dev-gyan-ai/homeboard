"""The ONLY file in the tenancy harness that knows how users, organizations, memberships and
sessions are made (S0-006 auth, S0-007 orgs). The registry's sample-row factories and service
adapters live here too, so `harness.py` and `registry.py` stay generic.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.core.tenancy import ORG_HEADER, Principal, TenantContext
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.orgs import service as orgs
from tests.factories import make_user as factory_make_user
from tests.helpers.client import ApiClient, ip

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld

# --- World building ---------------------------------------------------------------------------


async def make_user(
    session: AsyncSession, settings: Settings, *, email: str, password: str
) -> UUID:
    """A verified user with a password (committed to the test savepoint)."""
    user = await factory_make_user(session, settings, email=email, password=password)
    return user.id


async def make_org(
    session: AsyncSession, *, owner_user_id: UUID, owner_email: str, name: str
) -> UUID:
    """Create an organization through the S0-007 service: Owner membership, seeded permission
    rows and the `org.created` audit row, committed."""
    owner = Principal(
        user_id=owner_user_id, session_id=uuid4(), email=owner_email, email_verified=True
    )
    org = await orgs.create_organization(session, owner, name=name)
    return org.id


async def tenant_context(
    session: AsyncSession, *, user_id: UUID, organization_id: UUID
) -> TenantContext:
    """The TenantContext `get_tenant_context` would build. Raises NotFoundError for a
    non-member, exactly like the request dependency."""
    grant = await orgs.resolve_membership(session, user_id=user_id, organization_id=organization_id)
    if grant is None:
        raise NotFoundError
    return TenantContext(
        organization_id=organization_id,
        user_id=user_id,
        session_id=uuid4(),
        membership_id=grant.membership_id,
        role=grant.role,
        permissions=grant.permissions,
    )


async def signed_in_client(
    app: FastAPI, *, email: str, password: str, organization_id: UUID, client_ip: str
) -> httpx.AsyncClient:
    """A browser signed in through the real `POST /api/v1/auth/sign-in` (cookies), echoing the
    CSRF cookie on unsafe methods and sending `X-Organization-Id` on every request. The caller
    closes it."""
    client = await ApiClient(app).__aenter__()
    try:
        csrf = await client.get("/api/v1/auth/csrf")
        assert csrf.status_code == 204, csrf.text
        response = await client.post(
            "/api/v1/auth/sign-in",
            json={"email": email, "password": password},
            headers=ip(client_ip),
        )
        assert response.status_code == 200, response.text
    except BaseException:
        await client.aclose()
        raise
    client.headers[ORG_HEADER] = str(organization_id)
    return client


# --- Sample rows for the registry (TenantResource.create) -------------------------------------


async def create_organization_row(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> UUID:
    """The tenant root: the organization's own row."""
    return org.organization_id


async def create_membership_row(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    """A Field member (not the owner), so update/delete never hit the last-owner rule."""
    settings = world.extras["settings"]
    assert isinstance(settings, Settings)
    user = await factory_make_user(session, settings)
    membership_id = await orgs.system_add_member(
        session, organization_id=org.organization_id, user_id=user.id, role=Role.FIELD
    )
    await session.commit()
    return membership_id


async def create_role_permission_rows(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> UUID:
    """`create_organization` already seeded this organization's rows (composite key, no id):
    the organization id stands for them."""
    return org.organization_id


async def create_audit_row(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    marker = uuid4()
    await audit.record(
        session,
        action="isolation.probe",
        actor_user_id=org.owner_user_id,
        organization_id=org.organization_id,
        entity_type="probe",
        entity_id=marker,
    )
    await session.commit()
    row_id = await session.scalar(select(AuditLog.id).where(AuditLog.entity_id == marker))
    assert row_id is not None
    return row_id


# --- Service adapters: (ctx, session[, id]) -> the real service call --------------------------


async def current_organization_as_list(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    """`get_current_organization` returns the caller's one organization: a one-item list."""
    return [await orgs.get_current_organization(session, ctx)]


async def select_organization(ctx: TenantContext, session: AsyncSession, org_id: UUID) -> Any:
    """What a request with `X-Organization-Id: org_id` does: resolve the caller's membership
    there (not found for a non-member), then read the current organization."""
    selected = await tenant_context(session, user_id=ctx.user_id, organization_id=org_id)
    return await orgs.get_current_organization(session, selected)


async def change_member_role(ctx: TenantContext, session: AsyncSession, membership_id: UUID) -> Any:
    await orgs.change_member_role(session, ctx, membership_id=membership_id, role=Role.OFFICE)


async def remove_member(ctx: TenantContext, session: AsyncSession, membership_id: UUID) -> Any:
    await orgs.remove_member(session, ctx, membership_id=membership_id)


async def update_organization_timezone(
    ctx: TenantContext, session: AsyncSession, org_id: UUID
) -> Any:
    """What `PUT /organizations/current/timezone` with `X-Organization-Id: org_id` does: resolve
    the caller's membership there (not found for a non-member), then change the zone."""
    selected = await tenant_context(session, user_id=ctx.user_id, organization_id=org_id)
    return await orgs.update_timezone(session, selected, timezone="America/Chicago")


async def list_team_members(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    return await orgs.list_team_members(session, ctx)
