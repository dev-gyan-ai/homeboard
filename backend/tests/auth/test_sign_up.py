import pytest
from fastapi import FastAPI
from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.modules.auth.schemas import SignUpResponse
from tests.auth.helpers import SIGN_UP_BODY, count_users, token_from
from tests.factories import make_user
from tests.helpers.client import ApiClient, ip
from tests.helpers.memory_email import MemoryEmailSender


async def test_sign_up_creates_user_signs_in_and_sends_verification(
    client: ApiClient, db_session: AsyncSession, outbox: MemoryEmailSender
) -> None:
    response = await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY, headers=ip("10.0.0.1"))
    assert response.status_code == 200
    assert response.json() == {"status": "signed_in"}
    assert client.cookie("access_token")
    assert client.cookie("refresh_token")

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    user = me.json()["user"]
    assert user["email"] == "ann@example.com"
    assert user["name"] == "Ann Builder"
    assert user["email_verified"] is False
    assert user["has_password"] is True

    assert [m.to for m in outbox.outbox] == ["ann@example.com"]
    mail = outbox.outbox[0]
    assert "verify" in mail.subject.lower()
    assert "http://localhost:5173/verify-email#token=" in mail.text
    assert await count_users(db_session, "ann@example.com") == 1


async def test_sign_up_normalizes_email_and_trims_name(
    client: ApiClient, db_session: AsyncSession
) -> None:
    body = {"name": "  Ann  ", "email": "  Ann@Example.COM ", "password": "correct-horse-1"}
    assert (await client.post("/api/v1/auth/sign-up", json=body)).status_code == 200
    user = (await client.get("/api/v1/auth/me")).json()["user"]
    assert (user["email"], user["name"]) == ("ann@example.com", "Ann")


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("123456789", "password_too_short"),
        (" " * 10, "password_blank"),
        ("a" * 129, "password_too_long"),
    ],
)
async def test_password_rules(client: ApiClient, password: str, code: str) -> None:
    response = await client.post(
        "/api/v1/auth/sign-up", json={**SIGN_UP_BODY, "password": password}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    detail = error["details"][0]
    assert detail["field"] == "body.password"
    assert detail["code"] == code
    assert detail["message"].startswith("Password ")  # a clean message, no pydantic prefix
    if password.strip():
        assert password not in response.text  # input is never echoed back


async def test_password_is_never_stripped(client: ApiClient) -> None:
    padded = "  correct horse  "
    body = {**SIGN_UP_BODY, "password": padded}
    assert (await client.post("/api/v1/auth/sign-up", json=body)).status_code == 200
    await client.post("/api/v1/auth/sign-out")
    await client.get("/api/v1/auth/csrf")
    good = await client.post(
        "/api/v1/auth/sign-in", json={"email": body["email"], "password": padded}
    )
    bad = await client.post(
        "/api/v1/auth/sign-in", json={"email": body["email"], "password": padded.strip()}
    )
    assert (good.status_code, bad.status_code) == (200, 401)


@pytest.mark.parametrize(
    "body",
    [
        {**SIGN_UP_BODY, "email": "not-an-email"},
        {**SIGN_UP_BODY, "name": "   "},
        {**SIGN_UP_BODY, "name": "x" * 201},
        {"email": "a@example.com", "password": "correct-horse-1"},
    ],
)
async def test_invalid_fields_give_422_envelope(client: ApiClient, body: dict[str, str]) -> None:
    response = await client.post("/api/v1/auth/sign-up", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"].startswith("body.")


def _shape(response: Response) -> set[str]:
    SignUpResponse.model_validate(response.json())
    return set(response.json())


async def test_duplicate_email_same_status_and_shape(
    app: object,
    client: ApiClient,
    db_session: AsyncSession,
    settings: Settings,
    outbox: MemoryEmailSender,
) -> None:
    existing = await make_user(db_session, settings, email="owner@example.com", verified=True)
    users_before = await count_users(db_session)

    fresh = await client.post(
        "/api/v1/auth/sign-up",
        json={**SIGN_UP_BODY, "email": "fresh@example.com"},
        headers=ip("10.0.0.2"),
    )
    outbox.outbox.clear()
    async with ApiClient(app) as other:  # type: ignore[arg-type]
        await other.get("/api/v1/auth/csrf")
        before_cookies = len(other.cookies.jar)
        dup = await other.post(
            "/api/v1/auth/sign-up",
            json={**SIGN_UP_BODY, "email": existing.email},
            headers=ip("10.0.0.3"),
        )
        assert len(other.cookies.jar) == before_cookies  # no session cookies
        assert other.cookie("access_token") is None

    assert fresh.status_code == dup.status_code == 200
    assert _shape(fresh) == _shape(dup)
    assert dup.headers.get_list("set-cookie") == []  # none at all, not even CSRF
    assert fresh.headers.get_list("set-cookie")
    body = dup.text.lower()
    assert "already" not in body
    assert "registered" not in body
    assert "exists" not in body

    assert await count_users(db_session) == users_before + 1  # only the fresh one
    assert [m.to for m in outbox.outbox] == [existing.email]
    notice = outbox.outbox[0]
    assert "someone tried to sign up" in notice.subject.lower()
    assert "sign in" in notice.text.lower()
    assert "/forgot-password" in notice.text


async def test_duplicate_email_is_case_insensitive(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    await make_user(db_session, settings, email="owner@example.com")
    before = await count_users(db_session)
    response = await client.post(
        "/api/v1/auth/sign-up", json={**SIGN_UP_BODY, "email": "OWNER@Example.com"}
    )
    assert response.json() == {"status": "check_email"}
    assert await count_users(db_session) == before
    assert [m.to for m in outbox.outbox] == ["owner@example.com"]


async def test_sign_up_rate_limit_per_ip(client: ApiClient, db_session: AsyncSession) -> None:
    for n in range(10):
        response = await client.post(
            "/api/v1/auth/sign-up",
            json={**SIGN_UP_BODY, "email": f"person{n}@example.com"},
            headers=ip("10.9.9.9"),
        )
        assert response.status_code == 200, n
    before = await count_users(db_session)

    blocked = await client.post(
        "/api/v1/auth/sign-up",
        json={**SIGN_UP_BODY, "email": "eleventh@example.com"},
        headers=ip("10.9.9.9"),
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert 0 < int(blocked.headers["retry-after"]) <= 3600
    assert await count_users(db_session, "eleventh@example.com") == 0
    assert await count_users(db_session) == before

    other_ip = await client.post(
        "/api/v1/auth/sign-up",
        json={**SIGN_UP_BODY, "email": "eleventh@example.com"},
        headers=ip("10.9.9.10"),
    )
    assert other_ip.status_code == 200


async def test_invalid_requests_do_not_count_against_sign_up_limit(client: ApiClient) -> None:
    for _ in range(12):  # schema failures happen before the limiter
        bad = await client.post(
            "/api/v1/auth/sign-up",
            json={**SIGN_UP_BODY, "password": "short"},
            headers=ip("10.8.8.8"),
        )
        assert bad.status_code == 422
    ok = await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY, headers=ip("10.8.8.8"))
    assert ok.status_code == 200


async def test_verification_email_token_is_not_in_any_response(
    client: ApiClient, outbox: MemoryEmailSender
) -> None:
    response = await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY)
    token = token_from(outbox.outbox[0])
    assert token not in response.text


async def test_sign_up_rate_limit_uses_the_setting(
    app: FastAPI, client: ApiClient, settings: Settings
) -> None:
    # A local stack may raise (or lower) the limit; the check reads the setting, not a constant.
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(
        update={"app_env": "local", "signup_max_per_ip": 3}
    )
    for n in range(3):
        response = await client.post(
            "/api/v1/auth/sign-up",
            json={**SIGN_UP_BODY, "email": f"setting{n}@example.com"},
            headers=ip("10.7.7.7"),
        )
        assert response.status_code == 200, n
    blocked = await client.post(
        "/api/v1/auth/sign-up",
        json={**SIGN_UP_BODY, "email": "fourth@example.com"},
        headers=ip("10.7.7.7"),
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
