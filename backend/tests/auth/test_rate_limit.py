import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.ratelimit import RateLimiter, get_rate_limiter
from app.modules.audit.models import AuditLog
from tests.factories import DEFAULT_PASSWORD, make_user
from tests.helpers.client import ApiClient, ip

SIGN_IN = "/api/v1/auth/sign-in"
WRONG = "wrong-password-1"


async def _fail(client: ApiClient, email: str, address: str) -> int:
    response = await client.post(
        SIGN_IN, json={"email": email, "password": WRONG}, headers=ip(address)
    )
    return response.status_code


async def test_five_failures_same_email_then_429_from_any_ip(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    for _ in range(5):
        assert await _fail(client, user.email, "10.1.0.1") == 401

    blocked = await client.post(
        SIGN_IN, json={"email": user.email, "password": DEFAULT_PASSWORD}, headers=ip("10.1.0.2")
    )  # even with the right password, from a different IP
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert 0 < int(blocked.headers["retry-after"]) <= 900

    # a 429 is not itself counted: still blocked, and other emails are unaffected
    assert (await _fail(client, user.email, "10.1.0.3")) == 429
    other = await make_user(db_session, settings)
    ok = await client.post(
        SIGN_IN, json={"email": other.email, "password": DEFAULT_PASSWORD}, headers=ip("10.1.0.2")
    )
    assert ok.status_code == 200


async def test_email_limit_applies_to_unknown_emails_too(client: ApiClient) -> None:
    for _ in range(5):
        assert await _fail(client, "ghost@example.com", "10.2.0.1") == 401
    assert await _fail(client, "ghost@example.com", "10.2.0.2") == 429  # no enumeration signal


async def test_thirty_failures_same_ip_then_429(client: ApiClient) -> None:
    for n in range(30):
        assert await _fail(client, f"victim{n}@example.com", "10.3.0.1") == 401, n
    assert await _fail(client, "brand-new@example.com", "10.3.0.1") == 429
    assert await _fail(client, "brand-new@example.com", "10.3.0.2") == 401  # another IP is fine


async def test_below_limits_never_429(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    for _ in range(4):
        assert await _fail(client, user.email, "10.4.0.1") == 401
    assert await _fail(client, user.email, "10.4.0.1") == 401  # the 5th failure itself is a 401

    # 5 failures from one IP across 5 different emails do not lock the IP
    for n in range(5):
        assert await _fail(client, f"someone{n}@example.com", "10.4.0.9") == 401
    good = await make_user(db_session, settings)
    ok = await client.post(
        SIGN_IN, json={"email": good.email, "password": DEFAULT_PASSWORD}, headers=ip("10.4.0.9")
    )
    assert ok.status_code == 200


async def test_successful_sign_ins_are_not_counted(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    for _ in range(8):
        ok = await client.post(
            SIGN_IN,
            json={"email": user.email, "password": DEFAULT_PASSWORD},
            headers=ip("10.5.0.1"),
        )
        assert ok.status_code == 200


async def test_redis_unavailable_fails_open(
    app: FastAPI, client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    dead = RateLimiter("http://127.0.0.1:1", "t", "rl", "test")
    app.dependency_overrides[get_rate_limiter] = lambda: dead
    for _ in range(8):  # would be 429 from the 6th on if the limiter were enforcing
        assert await _fail(client, user.email, "10.6.0.1") == 401
    ok = await client.post(
        SIGN_IN, json={"email": user.email, "password": DEFAULT_PASSWORD}, headers=ip("10.6.0.1")
    )
    assert ok.status_code == 200


@pytest.mark.parametrize("path", ["/api/v1/auth/sign-in", "/api/v1/auth/password/forgot"])
async def test_429_has_error_envelope(client: ApiClient, path: str) -> None:
    body: dict[str, str] = {"email": "x@example.com", "password": WRONG}
    status = 0
    for _ in range(25):
        response = await client.post(path, json=body, headers=ip("10.7.0.1"))
        status = response.status_code
        if status == 429:
            break
    assert status == 429
    error = response.json()["error"]
    assert error["code"] == "rate_limited"
    assert error["request_id"] == response.headers["x-request-id"]
    assert "retry-after" in response.headers


async def test_failed_sign_ins_are_audited_even_when_limited(
    client: ApiClient, db_session: AsyncSession
) -> None:
    for _ in range(7):
        await _fail(client, "ghost2@example.com", "10.8.0.1")
    count = (
        await db_session.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "auth.sign_in.failed")
        )
    ).scalar_one()
    assert count == 5  # the two blocked attempts never reached the credential check
