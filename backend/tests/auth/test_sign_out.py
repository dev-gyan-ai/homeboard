from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.auth.models import AuthSession, RevokedReason
from tests.auth.helpers import cookies_of
from tests.factories import make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def test_sign_out_revokes(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        refresh, access = client.cookie("refresh_token"), client.cookie("access_token")
        assert refresh
        assert access

        response = await client.post("/api/v1/auth/sign-out")
        assert response.status_code == 204
        cleared = cookies_of(response)
        assert set(cleared) == {"access_token", "refresh_token", "csrf_token"}
        assert all(int(c[n]["max-age"]) == 0 for n, c in cleared.items())
        assert client.cookie("refresh_token") is None  # the browser dropped them

        # replay the old tokens from another place
        await client.get("/api/v1/auth/csrf")
        client.put_cookie("refresh_token", refresh, "/api/v1/auth")
        client.put_cookie("access_token", access, "/api")
        assert (await client.post("/api/v1/auth/refresh")).status_code == 401
        client.put_cookie("access_token", access, "/api")
        assert (await client.get("/api/v1/auth/me")).status_code == 401

    session = (await db_session.execute(select(AuthSession))).scalars().one()
    assert session.revoked_reason == RevokedReason.SIGN_OUT


async def test_sign_out_idempotent(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        refresh = client.cookie("refresh_token")
        assert (await client.post("/api/v1/auth/sign-out")).status_code == 204
        await client.get("/api/v1/auth/csrf")
        client.put_cookie("refresh_token", refresh or "", "/api/v1/auth")
        assert (await client.post("/api/v1/auth/sign-out")).status_code == 204  # already revoked

    async with ApiClient(app) as anonymous:  # no session at all
        await anonymous.get("/api/v1/auth/csrf")
        assert (await anonymous.post("/api/v1/auth/sign-out")).status_code == 204


async def test_sign_out_with_only_the_refresh_cookie_revokes(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        client.cookies.delete("access_token")
        assert (await client.post("/api/v1/auth/sign-out")).status_code == 204
    session = (await db_session.execute(select(AuthSession))).scalars().one()
    assert session.revoked_at is not None
