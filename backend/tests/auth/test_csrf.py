from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.factories import DEFAULT_PASSWORD, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def test_sign_in_requires_matching_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    body = {"email": user.email, "password": DEFAULT_PASSWORD}
    async with ApiClient(app, auto_csrf=False) as client:
        assert (await client.get("/api/v1/auth/csrf")).status_code == 204
        token = client.cookie("csrf_token")
        assert token

        missing = await client.post("/api/v1/auth/sign-in", json=body)
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "csrf_failed"

        wrong = await client.post(
            "/api/v1/auth/sign-in", json=body, headers={"X-CSRF-Token": token + "x"}
        )
        assert wrong.status_code == 403
        assert wrong.json()["error"]["code"] == "csrf_failed"

        empty = await client.post("/api/v1/auth/sign-in", json=body, headers={"X-CSRF-Token": ""})
        assert empty.status_code == 403

        ok = await client.post("/api/v1/auth/sign-in", json=body, headers={"X-CSRF-Token": token})
        assert ok.status_code == 200


async def test_header_without_cookie_is_rejected(app: FastAPI) -> None:
    async with ApiClient(app, auto_csrf=False) as client:
        response = await client.post(
            "/api/v1/auth/sign-in",
            json={"email": "a@example.com", "password": "x"},
            headers={"X-CSRF-Token": "anything"},
        )
        assert response.status_code == 403


async def test_authenticated_sign_out_requires_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        client.auto_csrf = False
        token = client.cookie("csrf_token")
        assert token
        assert (await client.post("/api/v1/auth/sign-out")).status_code == 403
        wrong = await client.post("/api/v1/auth/sign-out", headers={"X-CSRF-Token": "nope"})
        assert wrong.status_code == 403
        assert (await client.get("/api/v1/auth/me")).status_code == 200  # still signed in
        ok = await client.post("/api/v1/auth/sign-out", headers={"X-CSRF-Token": token})
        assert ok.status_code == 204


async def test_get_never_requires_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        client.auto_csrf = False
        client.cookies.delete("csrf_token")
        assert (await client.get("/api/v1/auth/me")).status_code == 200
        assert (await client.get("/api/v1/auth/csrf")).status_code == 204


async def test_csrf_endpoint_sets_cookie_only_when_absent(app: FastAPI) -> None:
    async with ApiClient(app) as client:
        first = await client.get("/api/v1/auth/csrf")
        assert first.status_code == 204
        header = first.headers["set-cookie"]
        assert "csrf_token=" in header
        assert "HttpOnly" not in header
        assert "Path=/;" in header
        second = await client.get("/api/v1/auth/csrf")
        assert second.headers.get_list("set-cookie") == []


async def test_every_unsafe_v1_route_is_csrf_protected(app: FastAPI) -> None:
    async with ApiClient(app, auto_csrf=False) as client:
        checked = 0
        for path, operations in app.openapi()["paths"].items():
            if not path.startswith("/api/v1/"):
                continue
            for method in operations:
                if method.upper() in {"GET", "HEAD", "OPTIONS"}:
                    continue
                response = await client.request(method.upper(), path, json={})
                assert response.status_code == 403, (method, path)
                assert response.json()["error"]["code"] == "csrf_failed"
                checked += 1
        assert checked >= 7
