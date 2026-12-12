"""Carry-forward from the S0-004 review: prove the per-test rollback isolation now that real
tables exist. Service code commits; the fixture turns those commits into savepoints."""

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.modules.auth.models import User
from tests.factories import make_user

MARKER = "isolation-marker@example.com"


async def _count(db: AsyncSession) -> int:
    return int(
        (
            await db.execute(select(func.count()).select_from(User).where(User.email == MARKER))
        ).scalar_one()
    )


async def test_commits_are_invisible_outside_the_test_transaction(
    db_session: AsyncSession, test_engine: AsyncEngine, settings: Settings
) -> None:
    await make_user(db_session, settings, email=MARKER)  # the service commits
    assert await _count(db_session) == 1
    async with test_engine.connect() as other:  # a second connection sees nothing
        seen = (
            await other.execute(text("SELECT count(*) FROM users WHERE email = :e"), {"e": MARKER})
        ).scalar_one()
    assert seen == 0


async def test_rows_from_the_previous_test_are_gone_a(
    db_session: AsyncSession, settings: Settings
) -> None:
    assert await _count(db_session) == 0
    await make_user(db_session, settings, email=MARKER)
    assert await _count(db_session) == 1


async def test_rows_from_the_previous_test_are_gone_b(db_session: AsyncSession) -> None:
    assert await _count(db_session) == 0  # whatever ran before left nothing behind
    total = (await db_session.execute(select(func.count()).select_from(User))).scalar_one()
    assert total == 0


async def test_failed_request_rolls_back_to_the_savepoint(
    db_session: AsyncSession, settings: Settings
) -> None:
    await make_user(db_session, settings, email=MARKER)
    await db_session.rollback()  # what the request-scoped override does after an error
    assert await _count(db_session) == 1  # rollback reaches the savepoint, not earlier commits


def test_engine_hides_bound_parameters_in_errors() -> None:
    """Review S0-006 round 2, A11: DB errors must not echo bound values into logs or Sentry."""
    from app.core.db import get_engine

    engine = get_engine()
    assert engine.sync_engine.hide_parameters is True
