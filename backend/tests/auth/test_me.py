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
        }
    }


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
