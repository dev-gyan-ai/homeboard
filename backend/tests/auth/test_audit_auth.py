from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.audit.models import AuditLog
from tests.auth.helpers import SIGN_UP_BODY, token_from
from tests.factories import DEFAULT_PASSWORD, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient, ip
from tests.helpers.memory_email import MemoryEmailSender


async def _rows(db: AsyncSession, action: str) -> list[AuditLog]:
    return list(
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.action == action)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )


def _check(row: AuditLog, user_id: object, address: str | None) -> None:
    assert row.actor_user_id == user_id
    assert row.ip == address
    assert row.created_at is not None
    assert row.organization_id is None


async def test_sign_in_success_is_audited(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    await client.post(
        "/api/v1/auth/sign-in",
        json={"email": user.email, "password": DEFAULT_PASSWORD},
        headers={**ip("203.0.113.5"), "user-agent": "pytest-agent"},
    )
    [row] = await _rows(db_session, "auth.sign_in.succeeded")
    _check(row, user.id, "203.0.113.5")
    assert row.user_agent == "pytest-agent"
    assert row.metadata_ == {"method": "password"}


async def test_sign_in_failure_persists_despite_the_401(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    wrong_password = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": user.email, "password": "wrong-password-1"},
        headers=ip("203.0.113.6"),
    )
    unknown = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": "ghost@example.com", "password": "wrong-password-1"},
        headers=ip("203.0.113.6"),
    )
    assert wrong_password.status_code == unknown.status_code == 401
    rows = await _rows(db_session, "auth.sign_in.failed")
    assert len(rows) == 2
    known = next(r for r in rows if r.actor_user_id is not None)
    _check(known, user.id, "203.0.113.6")
    assert known.metadata_["reason"] == "wrong_password"
    ghost = next(r for r in rows if r.actor_user_id is None)
    assert ghost.ip == "203.0.113.6"
    assert ghost.metadata_["reason"] == "unknown_email"
    assert "ghost@example.com" not in str(ghost.metadata_)  # no raw email in the log
    assert "wrong-password-1" not in str([r.metadata_ for r in rows])


async def test_sign_up_is_audited(client: ApiClient, db_session: AsyncSession) -> None:
    await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY, headers=ip("203.0.113.7"))
    [row] = await _rows(db_session, "auth.sign_up")
    assert row.actor_user_id is not None
    assert row.ip == "203.0.113.7"
    assert row.entity_type == "user"
    assert row.entity_id == row.actor_user_id


async def test_sign_out_is_audited_once(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        await client.post("/api/v1/auth/sign-out", headers=ip("203.0.113.8"))
        [row] = await _rows(db_session, "auth.sign_out")
        _check(row, user.id, "203.0.113.8")
        await client.get("/api/v1/auth/csrf")
        await client.post("/api/v1/auth/sign-out")  # idempotent: nothing more to record
    assert len(await _rows(db_session, "auth.sign_out")) == 1


async def test_password_reset_is_audited(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings)
    await client.post("/api/v1/auth/password/forgot", json={"email": user.email})
    token = token_from(outbox.outbox[0])
    await client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "new_password": "brand-new-password-9"},
        headers=ip("203.0.113.9"),
    )
    [row] = await _rows(db_session, "auth.password_reset")
    _check(row, user.id, "203.0.113.9")
    assert token not in str(row.metadata_)


async def test_email_verification_is_audited(
    client: ApiClient, db_session: AsyncSession, outbox: MemoryEmailSender
) -> None:
    await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY)
    await client.post("/api/v1/auth/email/verify", json={"token": token_from(outbox.outbox[0])})
    [row] = await _rows(db_session, "auth.email_verified")
    assert row.actor_user_id is not None
