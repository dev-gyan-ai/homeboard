"""AC5: memberships in /me, the remembered choice and GET /organizations/current."""

from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import DEFAULT_ROLE_PERMISSIONS, Role
from tests.factories import add_member, make_org, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def test_activate_is_remembered(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    other = await make_user(db_session, settings)
    org_a = await make_org(db_session, user, name="Alpha")  # last_active_at set on creation
    org_b = await make_org(db_session, other, name="Bravo")
    await add_member(db_session, org_b.id, user, Role.OFFICE)
    async with await signed_in_client(app, db_session, user.id) as c:
        assert (await c.get("/api/v1/auth/me")).json()["default_organization_id"] == str(org_a.id)
        response = await c.post(f"/api/v1/organizations/{org_b.id}/activate")
        assert response.status_code == 204
        assert response.content == b""
        assert (await c.get("/api/v1/auth/me")).json()["default_organization_id"] == str(org_b.id)
        await c.post(f"/api/v1/organizations/{org_a.id}/activate")
        assert (await c.get("/api/v1/auth/me")).json()["default_organization_id"] == str(org_a.id)


async def test_activate_non_member_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    other = await make_user(db_session, settings)
    await make_org(db_session, user)
    foreign = await make_org(db_session, other, name="Foreign Secret")
    async with await signed_in_client(app, db_session, user.id) as c:
        for org_id in (foreign.id, uuid4()):
            response = await c.post(f"/api/v1/organizations/{org_id}/activate")
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "not_found"
            assert "Foreign" not in response.text
        bad = await c.post("/api/v1/organizations/not-a-uuid/activate")
        assert bad.status_code == 422


async def test_activate_requires_sign_in_and_csrf(
    app: FastAPI, client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    org = await make_org(db_session, user)
    assert (await client.post(f"/api/v1/organizations/{org.id}/activate")).status_code == 401
    async with await signed_in_client(app, db_session, user.id) as c:
        c.auto_csrf = False
        response = await c.post(f"/api/v1/organizations/{org.id}/activate")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_current_org_shape(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    field = await make_user(db_session, settings)
    org = await make_org(db_session, owner, name="Shape Co")
    await add_member(db_session, org.id, field, Role.FIELD)
    async with await signed_in_client(app, db_session, field.id, org_id=org.id) as c:
        response = await c.get("/api/v1/organizations/current")
    assert response.status_code == 200
    assert response.json() == {
        "id": str(org.id),
        "name": "Shape Co",
        "role": "field",
        "permissions": sorted(p.value for p in DEFAULT_ROLE_PERMISSIONS[Role.FIELD]),
        "timezone": "America/New_York",  # S1-001 AC11: every member can read the zone
    }


async def test_current_org_reads_per_org_rows_not_the_constant(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Permissions come from `role_permissions`, so a later role editor only edits rows."""
    from sqlalchemy import delete

    from app.modules.orgs.models import RolePermission

    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await db_session.execute(
        delete(RolePermission).where(
            RolePermission.organization_id == org.id,
            RolePermission.role == "owner",
            RolePermission.permission == "billing.manage",
        )
    )
    await db_session.commit()
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        perms = (await c.get("/api/v1/organizations/current")).json()["permissions"]
    assert "billing.manage" not in perms
    assert "members.manage" in perms
