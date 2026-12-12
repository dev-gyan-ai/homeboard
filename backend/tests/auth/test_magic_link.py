"""S0-009: emailed sign-in links (AC1 to AC4) through the real routes."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import RateLimitedError, TokenUsedError
from app.core.ratelimit import RateLimiter
from app.core.security import token_hash
from app.modules.audit.models import AuditLog
from app.modules.auth import service
from app.modules.auth.models import AuthMethod, AuthSession, AuthToken, TokenPurpose, User
from tests.auth.helpers import cookies_of, token_from
from tests.factories import make_user
from tests.helpers.client import ApiClient, ip
from tests.helpers.memory_email import MemoryEmailSender

REQUEST = "/api/v1/auth/magic-link"
CONSUME = "/api/v1/auth/magic-link/consume"


async def _request_link(
    client: ApiClient, email: str, redirect: str | None = None, address: str = "10.9.0.1"
) -> None:
    body: dict[str, Any] = {"email": email}
    if redirect is not None:
        body["redirect"] = redirect
    response = await client.post(REQUEST, json=body, headers=ip(address))
    assert response.status_code == 202, response.text


async def _session_count(db: AsyncSession, user_id: UUID) -> int:
    stmt = select(func.count()).select_from(AuthSession).where(AuthSession.user_id == user_id)
    return int((await db.execute(stmt)).scalar_one())


async def _sign_in_token_rows(db: AsyncSession, user_id: UUID) -> list[AuthToken]:
    stmt = select(AuthToken).where(
        AuthToken.user_id == user_id, AuthToken.purpose == TokenPurpose.SIGN_IN.value
    )
    return list((await db.execute(stmt)).scalars().all())


# --- AC1: request ------------------------------------------------------------------------


async def test_request_identical_for_known_and_unknown(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    known = await client.post(REQUEST, json={"email": user.email}, headers=ip("10.9.0.1"))
    unknown = await client.post(
        REQUEST, json={"email": "nobody@example.com"}, headers=ip("10.9.0.1")
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json() == {"status": "accepted"}
    assert known.headers.get_list("set-cookie") == unknown.headers.get_list("set-cookie") == []
    assert [m.to for m in outbox.outbox] == [user.email]
    mail = outbox.outbox[0]
    assert "http://localhost:5173/auth/magic#token=" in mail.text
    assert "/auth/magic#token=" in mail.html
    assert "30 minutes" in mail.text
    assert "works once" in mail.text
    assert mail.subject == "Your sign-in link"


async def test_request_normalizes_email(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, email="mixed.case@example.com")
    await _request_link(client, "  Mixed.Case@Example.COM ")
    assert [m.to for m in outbox.outbox] == [user.email]


class _RecordingQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, name: str, payload: BaseModel) -> None:
        self.jobs.append((name, payload.model_dump()))


async def test_job_payload_carries_no_token_and_a_safe_redirect(settings: Settings) -> None:
    rl = RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )
    queue = _RecordingQueue()
    db: Any = None  # the request path never touches the database
    for redirect in ("/projects/1?tab=a", "https://evil.example/x", None):
        await service.request_sign_in_link(
            db, rl, queue, email="Someone@Example.com", redirect=redirect, ip="10.9.9.9"
        )
    assert queue.jobs == [
        (
            "auth.send_sign_in_link",
            {"email": "someone@example.com", "redirect": "/projects/1?tab=a"},
        ),
        ("auth.send_sign_in_link", {"email": "someone@example.com", "redirect": "/"}),
        ("auth.send_sign_in_link", {"email": "someone@example.com", "redirect": "/"}),
    ]


# --- AC2: consume ------------------------------------------------------------------------


async def test_consume_signs_in_and_returns_redirect(
    client: ApiClient,
    db_session: AsyncSession,
    settings: Settings,
    outbox: MemoryEmailSender,
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email, redirect="/projects?tab=open")
    token = token_from(outbox.outbox[0])

    response = await client.post(CONSUME, json={"token": token})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["redirect"] == "/projects?tab=open"
    assert body["me"]["user"]["email"] == user.email
    assert {"access_token", "refresh_token", "csrf_token"} <= set(cookies_of(response))
    assert (await client.get("/api/v1/auth/me")).status_code == 200

    session = (
        await db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
    ).scalar_one()
    assert session.auth_method == AuthMethod.MAGIC_LINK.value
    audit_row = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.actor_user_id == user.id, AuditLog.action == "auth.sign_in.succeeded"
            )
        )
    ).scalar_one()
    assert audit_row.metadata_ == {"method": "magic_link"}
    assert token not in json.dumps(audit_row.metadata_)


@pytest.mark.parametrize(
    "redirect", ["https://evil.example/", "//evil.example/x", "/\\evil", "javascript:alert(1)"]
)
async def test_unsafe_redirect_becomes_root(
    client: ApiClient,
    db_session: AsyncSession,
    settings: Settings,
    outbox: MemoryEmailSender,
    redirect: str,
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email, redirect=redirect)
    response = await client.post(CONSUME, json={"token": token_from(outbox.outbox[0])})
    assert response.status_code == 200
    assert response.json()["redirect"] == "/"


async def test_missing_redirect_becomes_root(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    response = await client.post(CONSUME, json={"token": token_from(outbox.outbox[0])})
    assert response.json()["redirect"] == "/"


async def test_second_use_returns_token_used(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    assert (await client.post(CONSUME, json={"token": token})).status_code == 200
    again = await client.post(CONSUME, json={"token": token})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "token_used"
    assert again.headers.get_list("set-cookie") == []
    assert await _session_count(db_session, user.id) == 1


async def test_issued_link_stays_unconsumed_until_consume(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    """Opening the emailed link never reaches the API (the token is in the URL fragment), so
    only the Continue POST spends it. After sending: unconsumed, and no session exists."""
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    [row] = await _sign_in_token_rows(db_session, user.id)
    assert row.consumed_at is None
    assert await _session_count(db_session, user.id) == 0

    assert (await client.post(CONSUME, json={"token": token})).status_code == 200
    await db_session.refresh(row)
    assert row.consumed_at is not None
    assert await _session_count(db_session, user.id) == 1


async def test_no_get_route_touches_link_tokens(app: FastAPI) -> None:
    spec = app.openapi()["paths"]
    for path, operations in spec.items():
        if "magic" in path:
            assert set(operations) == {"post"}, path


async def test_older_links_stay_valid_after_requesting_another(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    """Links are not superseded: opening an older email must not report 'already used'."""
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    await _request_link(client, user.email)
    first, second = (token_from(m) for m in outbox.outbox)
    assert (await client.post(CONSUME, json={"token": first})).status_code == 200
    assert (await client.post(CONSUME, json={"token": second})).status_code == 200


async def test_consume_verifies_the_email(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, verified=False)
    await _request_link(client, user.email)
    response = await client.post(CONSUME, json={"token": token_from(outbox.outbox[0])})
    assert response.json()["me"]["user"]["email_verified"] is True


async def test_link_for_changed_address_is_invalid(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    await db_session.execute(
        update(User).where(User.id == user.id).values(email="moved@example.com")
    )
    await db_session.commit()
    response = await client.post(CONSUME, json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"
    assert await _session_count(db_session, user.id) == 0


async def test_consume_requires_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    async with ApiClient(app, auto_csrf=False) as c:
        await c.get("/api/v1/auth/csrf")
        response = await c.post(CONSUME, json={"token": "x" * 43})
        assert response.status_code == 403
        assert (await c.post(REQUEST, json={"email": user.email})).status_code == 403
    assert outbox.outbox == []


@pytest.fixture
async def committed_link(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, str]]:
    """A user and a sign-in token committed for real (outside the per-test rollback)."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        user = await make_user(db, test_settings)
        token = await service.issue_token(
            db,
            test_settings,
            purpose=TokenPurpose.SIGN_IN,
            email=user.email,
            user_id=user.id,
            ttl=timedelta(minutes=30),
            scope_data={"redirect": "/"},
        )
        await db.commit()
    try:
        yield user.id, token
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.actor_user_id == user.id))
            await db.execute(delete(User).where(User.id == user.id))  # cascades tokens, sessions
            await db.commit()


async def test_concurrent_consumes_sign_in_once(
    test_engine: AsyncEngine, test_settings: Settings, committed_link: tuple[UUID, str]
) -> None:
    """Two Continue presses racing (two tabs): the atomic UPDATE lets exactly one through."""
    user_id, token = committed_link

    async def consume() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service.sign_in_with_link(
                    db, test_settings, token=token, ip=None, user_agent=None
                )
            except TokenUsedError:
                return "used"
            return "ok"

    results = await asyncio.gather(*(consume() for _ in range(5)))
    assert sorted(results) == ["ok", "used", "used", "used", "used"]
    async with AsyncSession(test_engine) as db:
        assert await _session_count(db, user_id) == 1


# --- AC3: expiry, tampering, storage -----------------------------------------------------


async def test_expired_link(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    await db_session.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id)
        .values(expires_at=func.now() - timedelta(seconds=1))
    )
    await db_session.commit()
    response = await client.post(CONSUME, json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_expired"
    assert response.headers.get_list("set-cookie") == []
    assert await _session_count(db_session, user.id) == 0


async def test_link_expires_after_configured_ttl(
    db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    custom = settings.model_copy(update={"magic_link_ttl_minutes": 45})
    user = await make_user(db_session, custom)
    await service.send_sign_in_link(db_session, outbox, custom, email=user.email, redirect="/")
    [row] = await _sign_in_token_rows(db_session, user.id)
    lifetime = row.expires_at - row.created_at
    assert timedelta(minutes=45) <= lifetime < timedelta(minutes=45, seconds=60)
    assert "45 minutes" in outbox.outbox[0].text
    assert "45 minutes" in outbox.outbox[0].html


async def test_tampered_link(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    response = await client.post(CONSUME, json={"token": tampered})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"
    assert await _session_count(db_session, user.id) == 0
    [row] = await _sign_in_token_rows(db_session, user.id)
    assert row.consumed_at is None  # the real link still works
    assert (await client.post(CONSUME, json={"token": token})).status_code == 200


async def test_password_reset_token_rejected_at_magic_consume(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.PASSWORD_RESET,
        email=user.email,
        user_id=user.id,
        ttl=timedelta(minutes=30),
    )
    await db_session.commit()
    response = await client.post(CONSUME, json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"
    assert await _session_count(db_session, user.id) == 0


async def test_token_stored_only_as_hash(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email, redirect="/somewhere")
    token = token_from(outbox.outbox[0])
    [row] = await _sign_in_token_rows(db_session, user.id)
    assert row.token_hash == token_hash(settings, token)
    assert row.token_hash != token.encode()
    stored = [row.purpose, row.email, row.scope, json.dumps(row.scope_data), row.token_hash.hex()]
    assert all(token not in str(value) for value in stored)
    assert row.scope is None
    assert row.scope_data == {"redirect": "/somewhere"}


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"token": ""}, 422),
        ({"token": "x" * 201}, 422),
        ({"token": 12345}, 422),
        ({}, 422),
        ({"token": "٣٤٥٦٧٨"}, 400),  # non-ASCII digits: just an unknown token
        ({"token": "a\x00b"}, 400),
    ],
)
async def test_consume_bad_input_is_4xx(
    client: ApiClient, body: dict[str, Any], status: int
) -> None:
    response = await client.post(CONSUME, json=body)
    assert response.status_code == status, response.text
    assert "error" in response.json()


@pytest.mark.parametrize(
    "body",
    [
        {"email": ""},
        {"email": "not-an-email"},
        {"email": "a" * 400 + "@example.com"},
        {"email": 1e309},
        {"email": "ann@example.com", "redirect": "/" + "x" * 2000},
        {"email": "ann@example.com", "redirect": 5},
    ],
)
async def test_request_bad_input_is_422(
    client: ApiClient, outbox: MemoryEmailSender, body: dict[str, Any]
) -> None:
    response = await client.post(
        REQUEST, content=json.dumps(body), headers={"content-type": "application/json"}
    )
    assert response.status_code == 422, response.text
    assert outbox.outbox == []


# --- AC4: rate limits --------------------------------------------------------------------


async def test_sixth_request_429_and_no_email(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    for n in range(5):
        await _request_link(client, user.email, address=f"10.9.1.{n}")
    sixth = await client.post(REQUEST, json={"email": user.email}, headers=ip("10.9.1.99"))
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "rate_limited"
    assert int(sixth.headers["retry-after"]) > 0
    assert len(outbox.outbox) == 5
    assert len(await _sign_in_token_rows(db_session, user.id)) == 5


async def test_unknown_email_is_limited_the_same_way(
    client: ApiClient, outbox: MemoryEmailSender
) -> None:
    for _ in range(5):
        await _request_link(client, "ghost@example.com")
    sixth = await client.post(REQUEST, json={"email": "ghost@example.com"}, headers=ip("10.9.0.1"))
    assert sixth.status_code == 429
    assert outbox.outbox == []


async def test_per_ip_limit(client: ApiClient, outbox: MemoryEmailSender) -> None:
    for n in range(20):
        await _request_link(client, f"spray{n}@example.com", address="10.9.2.2")
    blocked = await client.post(
        REQUEST, json={"email": "spray-last@example.com"}, headers=ip("10.9.2.2")
    )
    assert blocked.status_code == 429


async def test_parallel_requests_send_at_most_five(settings: Settings) -> None:
    rl = RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )
    queue = _RecordingQueue()
    db: Any = None
    results = await asyncio.gather(
        *(
            service.request_sign_in_link(
                db, rl, queue, email="burst@example.com", redirect=None, ip=f"10.9.3.{n}"
            )
            for n in range(30)
        ),
        return_exceptions=True,
    )
    assert len(queue.jobs) == 5
    assert sum(isinstance(r, RateLimitedError) for r in results) == 25


# --- /auth/config ------------------------------------------------------------------------


async def test_auth_config_reports_dev_login_off_in_test(client: ApiClient) -> None:
    response = await client.get("/api/v1/auth/config")
    assert response.status_code == 200
    body = response.json()
    # `providers` depends on the environment's Google settings (S0-008, tests/auth/oidc).
    assert set(body) == {"providers", "dev_login"}
    assert body["dev_login"] is False


async def test_limited_ip_does_not_charge_email_quota(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    """Review S0-009 A1: an IP over its limit cannot burn another account's per-email quota."""
    victim = await make_user(db_session, settings)
    for n in range(20):
        await _request_link(client, f"filler{n}@example.com", address="10.9.4.4")
    for _ in range(10):
        blocked = await client.post(REQUEST, json={"email": victim.email}, headers=ip("10.9.4.4"))
        assert blocked.status_code == 429
    assert outbox.outbox == []
    for n in range(5):  # the victim still has the full per-email quota from elsewhere
        await _request_link(client, victim.email, address=f"10.9.5.{n}")
    assert len(outbox.outbox) == 5


# --- Review S0-009 A6: consume rate limit ------------------------------------------------


async def test_consume_per_ip_limit_is_429_and_spends_nothing(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_link(client, user.email)
    token = token_from(outbox.outbox[0])
    for n in range(30):
        bad = await client.post(CONSUME, json={"token": f"bogus-{n}"}, headers=ip("10.9.6.6"))
        assert bad.status_code == 400
    limited = await client.post(CONSUME, json={"token": token}, headers=ip("10.9.6.6"))
    assert limited.status_code == 429
    body = limited.json()
    assert body["error"]["code"] == "rate_limited"
    assert "request_id" in body["error"]
    assert int(limited.headers["retry-after"]) > 0
    assert limited.headers.get_list("set-cookie") == []
    [row] = await _sign_in_token_rows(db_session, user.id)
    assert row.consumed_at is None  # the limited request did not spend the link
    assert await _session_count(db_session, user.id) == 0

    other = await client.post(CONSUME, json={"token": token}, headers=ip("10.9.6.7"))
    assert other.status_code == 200, other.text
