"""Tenant isolation for the new tables: organizations, memberships and role_permissions.

Two organizations A and B; every access path from A must never reach B's rows.
"""

from dataclasses import dataclass
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.modules.auth.schemas import UserOut
from app.modules.orgs import service
from app.modules.orgs.models import RolePermission
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client


@dataclass
class TwoOrgs:
    user_a: UserOut
    user_b: UserOut
    org_a: UUID
    org_b: UUID
    member_b: UUID  # a non-owner membership in B


@pytest.fixture
async def two_orgs(db_session: AsyncSession, settings: Settings) -> TwoOrgs:
    user_a = await make_user(db_session, settings)
    user_b = await make_user(db_session, settings)
    field_b = await make_user(db_session, settings)
    org_a = await make_org(db_session, user_a, name="Alpha")
    org_b = await make_org(db_session, user_b, name="Bravo")
    member_b = await add_member(db_session, org_b.id, field_b, Role.FIELD)
    return TwoOrgs(user_a, user_b, org_a.id, org_b.id, member_b)


async def test_organizations_isolated(
    app: FastAPI, db_session: AsyncSession, two_orgs: TwoOrgs
) -> None:
    ctx_a = await tenant_context(db_session, two_orgs.user_a.id, two_orgs.org_a)
    current = await service.get_current_organization(db_session, ctx_a)
    assert current.id == two_orgs.org_a
    async with await signed_in_client(
        app, db_session, two_orgs.user_a.id, org_id=two_orgs.org_b
    ) as c:
        response = await c.get("/api/v1/organizations/current")
    assert response.status_code == 404
    assert "Bravo" not in response.text


async def test_memberships_isolated(db_session: AsyncSession, two_orgs: TwoOrgs) -> None:
    assert (
        await service.resolve_membership(
            db_session, user_id=two_orgs.user_a.id, organization_id=two_orgs.org_b
        )
        is None
    )
    mine = await service.list_memberships(db_session, user_id=two_orgs.user_a.id)
    assert [m.organization_id for m in mine] == [two_orgs.org_a]

    ctx_a = await tenant_context(db_session, two_orgs.user_a.id, two_orgs.org_a)
    with pytest.raises(NotFoundError):
        await service.change_member_role(
            db_session, ctx_a, membership_id=two_orgs.member_b, role=Role.OWNER
        )
    with pytest.raises(NotFoundError):
        await service.remove_member(db_session, ctx_a, membership_id=two_orgs.member_b)


async def test_role_permissions_isolated(db_session: AsyncSession, two_orgs: TwoOrgs) -> None:
    """Editing B's permission rows never changes what A's members can do."""
    before = await tenant_context(db_session, two_orgs.user_a.id, two_orgs.org_a)
    await db_session.execute(
        delete(RolePermission).where(RolePermission.organization_id == two_orgs.org_b)
    )
    await db_session.commit()
    after = await tenant_context(db_session, two_orgs.user_a.id, two_orgs.org_a)
    assert after.permissions == before.permissions
    assert after.permissions  # still seeded
    b_owner = await tenant_context(db_session, two_orgs.user_b.id, two_orgs.org_b)
    assert b_owner.permissions == frozenset()
