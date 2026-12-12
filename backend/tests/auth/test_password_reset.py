from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.auth import service
from app.modules.auth.models import (
    AuthSession,
    AuthToken,
    PasswordCredential,
    RevokedReason,
    TokenPurpose,
)
from tests.auth.helpers import token_from
from tests.factories import DEFAULT_PASSWORD, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient, ip
from tests.helpers.memory_email import MemoryEmailSender

FORGOT = "/api/v1/auth/password/forgot"
RESET = "/api/v1/auth/password/reset"
NEW_PASSWORD = "brand-new-password-9"  # noqa: S105


async def _request_reset(client: ApiClient, email: str, address: str = "10.0.1.1") -> str:
    response = await client.post(FORGOT, json={"email": email}, headers=ip(address))
    assert response.status_code == 202
    return response.text


async def test_forgot_is_identical_for_known_and_unknown_emails(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    known = await client.post(FORGOT, json={"email": user.email}, headers=ip("10.0.1.1"))
    unknown = await client.post(
        FORGOT, json={"email": "nobody@example.com"}, headers=ip("10.0.1.1")
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json() == {"status": "accepted"}
    assert known.headers.get_list("set-cookie") == unknown.headers.get_list("set-cookie") == []
    assert [m.to for m in outbox.outbox] == [user.email]
    mail = outbox.outbox[0]
    assert "http://localhost:5173/reset-password#token=" in mail.text
    assert "30 minutes" in mail.text


async def test_reset_sets_password_revokes_sessions_and_consumes_link(
    app: FastAPI,
    client: ApiClient,
    db_session: AsyncSession,
    settings: Settings,
    outbox: MemoryEmailSender,
) -> None:
    user = await make_user(db_session, settings, verified=False)
    async with await signed_in_client(app, db_session, user.id) as other_device:
        assert (await other_device.get("/api/v1/auth/me")).status_code == 200
        await _request_reset(client, user.email)
        token = token_from(outbox.outbox[0])

        response = await client.post(RESET, json={"token": token, "new_password": NEW_PASSWORD})
        assert response.status_code == 204
        assert response.headers.get_list("set-cookie") == []  # not signed in automatically

        assert (await other_device.get("/api/v1/auth/me")).status_code == 401  # revoked at once
        assert (await other_device.post("/api/v1/auth/refresh")).status_code == 401

    sessions = (await db_session.execute(select(AuthSession))).scalars().all()
    assert sessions
    assert all(s.revoked_reason == RevokedReason.PASSWORD_RESET for s in sessions)

    old = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": DEFAULT_PASSWORD}
    )
    new = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": NEW_PASSWORD}
    )
    assert (old.status_code, new.status_code) == (401, 200)
    assert new.json()["user"]["email_verified"] is True  # they proved control of the inbox


async def test_reused_link_is_token_used(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_reset(client, user.email)
    token = token_from(outbox.outbox[0])
    assert (
        await client.post(RESET, json={"token": token, "new_password": NEW_PASSWORD})
    ).status_code == 204
    again = await client.post(RESET, json={"token": token, "new_password": "another-password-1"})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "token_used"
    # the second attempt changed nothing
    ok = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": NEW_PASSWORD}
    )
    assert ok.status_code == 200


async def test_expired_link_is_token_expired(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.PASSWORD_RESET,
        email=user.email,
        user_id=user.id,
        ttl=timedelta(seconds=-5),
    )
    await db_session.commit()
    response = await client.post(RESET, json={"token": token, "new_password": NEW_PASSWORD})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_expired"


async def test_tampered_or_wrong_purpose_link_is_token_invalid(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_reset(client, user.email)
    token = token_from(outbox.outbox[0])
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    verify_token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.EMAIL_VERIFY,
        email=user.email,
        user_id=user.id,
        ttl=timedelta(hours=1),
    )
    await db_session.commit()
    for bad in (tampered, "garbage", verify_token):
        response = await client.post(RESET, json={"token": bad, "new_password": NEW_PASSWORD})
        assert response.status_code == 400, bad
        assert response.json()["error"]["code"] == "token_invalid"
    # the verify token must still work for its own purpose
    assert (
        await client.post("/api/v1/auth/email/verify", json={"token": verify_token})
    ).status_code == 204


async def test_new_request_voids_the_previous_link(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_reset(client, user.email)
    await _request_reset(client, user.email)
    first, second = (token_from(m) for m in outbox.outbox)
    stale = await client.post(RESET, json={"token": first, "new_password": NEW_PASSWORD})
    assert stale.json()["error"]["code"] == "token_used"
    fresh = await client.post(RESET, json={"token": second, "new_password": NEW_PASSWORD})
    assert fresh.status_code == 204


async def test_reset_validates_the_new_password(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await _request_reset(client, user.email)
    token = token_from(outbox.outbox[0])
    response = await client.post(RESET, json={"token": token, "new_password": "short"})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.new_password"
    # a validation failure does not burn the link
    assert (
        await client.post(RESET, json={"token": token, "new_password": NEW_PASSWORD})
    ).status_code == 204


async def test_reset_for_user_without_password_adds_one(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, password=None)
    await _request_reset(client, user.email)
    await client.post(
        RESET, json={"token": token_from(outbox.outbox[0]), "new_password": NEW_PASSWORD}
    )
    assert await db_session.get(PasswordCredential, user.id) is not None


async def test_sixth_request_for_one_email_is_429(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    for n in range(5):
        await _request_reset(client, user.email, address=f"10.0.2.{n}")
    blocked = await client.post(FORGOT, json={"email": user.email}, headers=ip("10.0.2.99"))
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers
    assert len(outbox.outbox) == 5  # nothing sent for the blocked request
    # unknown emails are limited the same way: no enumeration through the limiter
    for _ in range(5):
        await _request_reset(client, "ghost@example.com", address="10.0.3.1")
    assert (
        await client.post(FORGOT, json={"email": "ghost@example.com"}, headers=ip("10.0.3.2"))
    ).status_code == 429


async def test_per_ip_limit_is_twenty(client: ApiClient) -> None:
    for n in range(20):
        await _request_reset(client, f"person{n}@example.com", address="10.0.4.1")
    blocked = await client.post(FORGOT, json={"email": "p99@example.com"}, headers=ip("10.0.4.1"))
    assert blocked.status_code == 429


@pytest.mark.parametrize("token", ["", "x" * 201])
async def test_reset_rejects_malformed_token_field(client: ApiClient, token: str) -> None:
    response = await client.post(RESET, json={"token": token, "new_password": NEW_PASSWORD})
    assert response.status_code == 422


async def test_limited_ip_does_not_charge_email_quota(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    """Review S0-009 A1: an IP over its limit cannot burn another account's per-email quota."""
    victim = await make_user(db_session, settings)
    for n in range(20):
        await _request_reset(client, f"filler{n}@example.com", address="10.0.5.5")
    for _ in range(10):
        blocked = await client.post(FORGOT, json={"email": victim.email}, headers=ip("10.0.5.5"))
        assert blocked.status_code == 429
    assert outbox.outbox == []
    for n in range(5):  # the victim still has the full per-email quota from elsewhere
        await _request_reset(client, victim.email, address=f"10.0.6.{n}")
    assert len(outbox.outbox) == 5


async def test_reset_voids_outstanding_sign_in_links(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    """Review S0-009 A2: a sign-in link harvested before a password reset no longer works."""
    user = await make_user(db_session, settings)
    other = await make_user(db_session, settings)
    links = []
    for who in (user, user, other):
        response = await client.post(
            "/api/v1/auth/magic-link", json={"email": who.email}, headers=ip("10.0.7.1")
        )
        assert response.status_code == 202
        links.append(token_from(outbox.outbox[-1]))

    await _request_reset(client, user.email)
    reset = await client.post(
        RESET, json={"token": token_from(outbox.outbox[-1]), "new_password": NEW_PASSWORD}
    )
    assert reset.status_code == 204

    rows = (
        (
            await db_session.execute(
                select(AuthToken).where(AuthToken.purpose == TokenPurpose.SIGN_IN.value)
            )
        )
        .scalars()
        .all()
    )
    assert all(r.consumed_at is not None for r in rows if r.user_id == user.id)
    for token in links[:2]:
        used = await client.post("/api/v1/auth/magic-link/consume", json={"token": token})
        assert used.status_code == 400
        assert used.json()["error"]["code"] == "token_used"
    # another user's links are untouched
    assert (
        await client.post("/api/v1/auth/magic-link/consume", json={"token": links[2]})
    ).status_code == 200
