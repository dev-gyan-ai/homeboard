from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.auth import service
from app.modules.auth.models import TokenPurpose, User
from tests.auth.helpers import SIGN_UP_BODY, token_from
from tests.factories import make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient
from tests.helpers.memory_email import MemoryEmailSender

VERIFY = "/api/v1/auth/email/verify"
RESEND = "/api/v1/auth/email/verify/resend"


async def test_verification_link_sets_flag_and_is_single_use(
    client: ApiClient, outbox: MemoryEmailSender
) -> None:
    await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY)
    assert (await client.get("/api/v1/auth/me")).json()["user"]["email_verified"] is False
    token = token_from(outbox.outbox[0])

    assert (await client.post(VERIFY, json={"token": token})).status_code == 204
    assert (await client.get("/api/v1/auth/me")).json()["user"]["email_verified"] is True

    again = await client.post(VERIFY, json={"token": token})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "token_used"


async def test_verification_works_without_being_signed_in(
    app: FastAPI, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, verified=False)
    async with await signed_in_client(app, db_session, user.id) as client:
        assert (await client.post(RESEND)).status_code == 202
    async with ApiClient(app) as anonymous:  # e.g. the link opened on another device
        await anonymous.get("/api/v1/auth/csrf")
        token = token_from(outbox.outbox[0])
        assert (await anonymous.post(VERIFY, json={"token": token})).status_code == 204


async def test_expired_link(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, verified=False)
    token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.EMAIL_VERIFY,
        email=user.email,
        user_id=user.id,
        ttl=timedelta(seconds=-1),
    )
    await db_session.commit()
    response = await client.post(VERIFY, json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_expired"


async def test_link_for_a_changed_email_is_invalid(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, verified=False)
    token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.EMAIL_VERIFY,
        email=user.email,
        user_id=user.id,
        ttl=timedelta(hours=1),
    )
    await db_session.execute(
        update(User).where(User.id == user.id).values(email="changed@example.com")
    )
    await db_session.commit()
    response = await client.post(VERIFY, json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"
    user_row = await db_session.get(User, user.id, populate_existing=True)
    assert user_row is not None
    assert user_row.email_verified_at is None


async def test_garbage_token_is_invalid(client: ApiClient) -> None:
    response = await client.post(VERIFY, json={"token": "nope"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"


async def test_resend_works_and_fourth_call_is_429(
    app: FastAPI, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, verified=False)
    async with await signed_in_client(app, db_session, user.id) as client:
        for _ in range(3):
            response = await client.post(RESEND)
            assert response.status_code == 202
            assert response.json() == {"status": "accepted"}
        assert len(outbox.outbox) == 3
        blocked = await client.post(RESEND)
        assert blocked.status_code == 429
        assert "retry-after" in blocked.headers
        assert len(outbox.outbox) == 3
        # only the newest link works
        first, _, newest = (token_from(m) for m in outbox.outbox)
        assert (await client.post(VERIFY, json={"token": first})).json()["error"][
            "code"
        ] == "token_used"
        assert (await client.post(VERIFY, json={"token": newest})).status_code == 204


async def test_resend_is_a_noop_when_already_verified(
    app: FastAPI, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, verified=True)
    async with await signed_in_client(app, db_session, user.id) as client:
        for _ in range(5):  # never rate limited either: nothing to protect
            assert (await client.post(RESEND)).status_code == 202
    assert outbox.outbox == []


async def test_resend_requires_sign_in(client: ApiClient) -> None:
    assert (await client.post(RESEND)).status_code == 401
