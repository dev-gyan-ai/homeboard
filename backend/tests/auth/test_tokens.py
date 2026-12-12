"""S0-009 AC5: the generic link-token service enforces purpose and scope."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import TokenInvalidError
from app.core.security import token_hash
from app.modules.auth import service
from app.modules.auth.models import AuthToken, TokenPurpose
from tests.factories import make_user

TTL = timedelta(minutes=30)


async def _consumed_at(db: AsyncSession, settings: Settings, token: str) -> object:
    stmt = select(AuthToken.consumed_at).where(AuthToken.token_hash == token_hash(settings, token))
    return (await db.execute(stmt)).scalar_one()


async def test_purpose_mismatch_rejected_and_not_consumed(
    db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    token = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.EMAIL_VERIFY,
        email=user.email,
        user_id=user.id,
        ttl=TTL,
    )
    with pytest.raises(TokenInvalidError):
        await service.consume_token(db_session, settings, token=token, purpose=TokenPurpose.SIGN_IN)
    assert await _consumed_at(db_session, settings, token) is None
    record = await service.consume_token(
        db_session, settings, token=token, purpose=TokenPurpose.EMAIL_VERIFY
    )
    assert record.user_id == user.id
    assert record.purpose == TokenPurpose.EMAIL_VERIFY.value


async def test_scope_mismatch_rejected(db_session: AsyncSession, settings: Settings) -> None:
    """A scoped token (a future portal link) cannot be used unscoped or with another scope, and
    an unscoped one cannot be used scoped. Mismatches leave the token usable."""
    scoped = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.SIGN_IN,
        email="contact@example.com",
        user_id=None,  # contacts who are not users yet
        ttl=TTL,
        scope="portal",
        scope_data={"project_id": "p-1", "contact_id": "c-1"},
    )
    unscoped = await service.issue_token(
        db_session,
        settings,
        purpose=TokenPurpose.SIGN_IN,
        email="contact@example.com",
        user_id=None,
        ttl=TTL,
    )
    for token, wrong in ((scoped, None), (scoped, "sub"), (unscoped, "portal")):
        with pytest.raises(TokenInvalidError):
            await service.consume_token(
                db_session, settings, token=token, purpose=TokenPurpose.SIGN_IN, scope=wrong
            )
        assert await _consumed_at(db_session, settings, token) is None

    record = await service.consume_token(
        db_session, settings, token=scoped, purpose=TokenPurpose.SIGN_IN, scope="portal"
    )
    assert record.user_id is None
    assert record.scope == "portal"
    assert record.scope_data == {"project_id": "p-1", "contact_id": "c-1"}
    plain = await service.consume_token(
        db_session, settings, token=unscoped, purpose=TokenPurpose.SIGN_IN
    )
    assert plain.scope is None
