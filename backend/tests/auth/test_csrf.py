import pytest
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
            if path.startswith("/api/v1/public/"):
                continue  # cookie-less public routes, deliberately outside CSRF (S1-001, S1-006)
            for method in operations:
                if method.upper() in {"GET", "HEAD", "OPTIONS"}:
                    continue
                response = await client.request(method.upper(), path, json={})
                assert response.status_code == 403, (method, path)
                assert response.json()["error"]["code"] == "csrf_failed"
                checked += 1
        assert checked >= 7


# --- Cookie name per environment (S0-006 A5): `__Host-csrf_token` when Secure ----------------


def test_csrf_cookie_name_per_environment(settings: Settings) -> None:
    from app.core.csrf import csrf_cookie_name

    for env, name in (
        ("production", "__Host-csrf_token"),
        ("staging", "__Host-csrf_token"),
        ("preview", "__Host-csrf_token"),
        ("local", "csrf_token"),
        ("test", "csrf_token"),
    ):
        assert csrf_cookie_name(settings.model_copy(update={"app_env": env})) == name, env


def test_host_prefixed_cookie_attributes(settings: Settings) -> None:
    """`__Host-` requires Secure, Path=/ and no Domain, or browsers drop the cookie."""
    from fastapi import Response

    from app.modules.auth.cookies import clear_session_cookies, ensure_csrf_cookie

    secure = settings.model_copy(update={"app_env": "production"})

    class _NoCookies:
        cookies: dict[str, str] = {}  # noqa: RUF012

    response = Response()
    ensure_csrf_cookie(_NoCookies(), response, secure)  # type: ignore[arg-type]
    header = response.headers["set-cookie"]
    assert header.startswith("__Host-csrf_token=")
    assert "; Secure" in header
    assert "Path=/;" in header or header.endswith("Path=/")
    assert "Domain" not in header
    assert "HttpOnly" not in header

    cleared = Response()
    clear_session_cookies(cleared, secure)
    names = [v.decode().split("=")[0] for k, v in cleared.raw_headers if k == b"set-cookie"]
    assert "__Host-csrf_token" in names
    assert "csrf_token" not in names


def _secure_app(app: FastAPI, settings: Settings) -> Settings:
    from app.core.config import get_settings

    secure = settings.model_copy(update={"app_env": "staging"})
    app.dependency_overrides[get_settings] = lambda: secure
    return secure


async def test_secure_mode_issues_and_checks_host_cookie(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    _secure_app(app, settings)
    user = await make_user(db_session, settings)
    body = {"email": user.email, "password": DEFAULT_PASSWORD}
    async with ApiClient(app, auto_csrf=False, base_url="https://test") as client:
        first = await client.get("/api/v1/auth/csrf")
        assert first.headers["set-cookie"].startswith("__Host-csrf_token=")
        token = client.cookie("__Host-csrf_token")
        assert token
        assert client.cookie("csrf_token") is None

        missing = await client.post("/api/v1/auth/sign-in", json=body)
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "csrf_failed"

        ok = await client.post("/api/v1/auth/sign-in", json=body, headers={"X-CSRF-Token": token})
        assert ok.status_code == 200
        # The session's fresh CSRF cookie uses the same name.
        rotated = [h for h in ok.headers.get_list("set-cookie") if "csrf_token=" in h]
        assert len(rotated) == 1
        assert rotated[0].startswith("__Host-csrf_token=")


@pytest.mark.parametrize(
    ("secure", "cookie_name", "passes"),
    [
        (True, "__Host-csrf_token", True),  # control: the right name passes
        (True, "csrf_token", False),  # tossed unprefixed cookie is ignored
        (False, "csrf_token", True),  # control
        (False, "__Host-csrf_token", False),  # local and test read `csrf_token` only
    ],
)
async def test_check_reads_only_the_environment_cookie_name(
    app: FastAPI, settings: Settings, secure: bool, cookie_name: str, passes: bool
) -> None:
    if secure:
        _secure_app(app, settings)
    base_url = "https://test" if secure else "http://test"
    async with ApiClient(app, auto_csrf=False, base_url=base_url) as client:
        client.put_cookie(cookie_name, "planted-value", "/")
        assert client.cookie(cookie_name) == "planted-value"
        response = await client.post(
            "/api/v1/auth/sign-in",
            json={"email": "nobody@example.com", "password": "wrong-password"},
            headers={"X-CSRF-Token": "planted-value"},
        )
    if passes:
        assert response.status_code == 401  # got past CSRF to the credential check
        assert response.json()["error"]["code"] == "invalid_credentials"
    else:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_failed"
