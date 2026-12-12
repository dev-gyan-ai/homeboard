from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.factories import make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def test_me_shape(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    user = await make_user(db_session, settings, name="Ann", verified=False)
    async with await signed_in_client(app, db_session, user.id) as client:
        response = await client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json() == {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "name": "Ann",
            "email_verified": False,
            "has_password": True,
        },
        "memberships": [],
        "default_organization_id": None,
    }


async def test_me_lists_memberships_and_default(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC5: memberships ordered by name; the default is the last-used one, else the only one,
    else null."""
    from sqlalchemy import update

    from app.core.permissions import Role
    from tests.factories import add_member, make_org

    user = await make_user(db_session, settings)
    other = await make_user(db_session, settings)

    # Exactly one membership with no last_active_at: it's the default.
    org_z = await make_org(db_session, other, name="Zulu Homes")
    await add_member(db_session, org_z.id, user, Role.PROJECT_MANAGER)
    async with await signed_in_client(app, db_session, user.id) as client:
        me = (await client.get("/api/v1/auth/me")).json()
    assert me["default_organization_id"] == str(org_z.id)

    # Two memberships, neither used yet: no default, so the app asks.
    org_b = await make_org(db_session, other, name="Bravo Builders")
    await add_member(db_session, org_b.id, user, Role.FIELD)
    async with await signed_in_client(app, db_session, user.id) as client:
        me = (await client.get("/api/v1/auth/me")).json()
    assert me["memberships"] == [
        {"organization_id": str(org_b.id), "organization_name": "Bravo Builders", "role": "field"},
        {
            "organization_id": str(org_z.id),
            "organization_name": "Zulu Homes",
            "role": "project_manager",
        },
    ]
    assert me["default_organization_id"] is None

    # Creating an organization makes it the most recently used one.
    async with await signed_in_client(app, db_session, user.id) as client:
        created = (await client.post("/api/v1/organizations", json={"name": "Alpha"})).json()
        me = (await client.get("/api/v1/auth/me")).json()
    assert [m["organization_name"] for m in me["memberships"]] == [
        "Alpha",
        "Bravo Builders",
        "Zulu Homes",
    ]
    assert me["default_organization_id"] == created["id"]

    # A soft-deleted organization disappears from the list.
    from app.modules.orgs.models import Organization

    await db_session.execute(
        update(Organization)
        .where(Organization.id == org_b.id)
        .values(deleted_at=Organization.created_at)
    )
    await db_session.commit()
    async with await signed_in_client(app, db_session, user.id) as client:
        me = (await client.get("/api/v1/auth/me")).json()
    assert str(org_b.id) not in {m["organization_id"] for m in me["memberships"]}


async def test_me_for_user_without_password(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, password=None)
    async with await signed_in_client(app, db_session, user.id) as client:
        assert (await client.get("/api/v1/auth/me")).json()["user"]["has_password"] is False


async def test_me_anonymous_is_401(client: ApiClient) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_me_ignores_authorization_header(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """The access token is read from the cookie only."""
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        token = client.cookie("access_token")
        client.cookies.delete("access_token")
        response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_me_with_garbage_cookie_is_401(client: ApiClient) -> None:
    client.put_cookie("access_token", "garbage", "/api")
    assert (await client.get("/api/v1/auth/me")).status_code == 401
