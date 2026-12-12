import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tests._guard import assert_test_database

try:
    _TEST_URL = assert_test_database(os.environ.get("TEST_DATABASE_URL"))
except ValueError as _exc:
    pytest.exit(f"Test database guard: {_exc}", returncode=2)

# Must happen before `app` is imported: app.main builds the app from the environment.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = _TEST_URL
os.environ["DATABASE_URL_UNPOOLED"] = _TEST_URL
os.environ.pop("SENTRY_DSN", None)

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.main import create_app

BACKEND = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    return Config(str(BACKEND / "alembic.ini"))


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def _migrated_database(test_settings: Settings) -> None:
    engine = create_engine(test_settings.sync_database_url, poolclass=NullPool)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    command.upgrade(alembic_config(), "head")


@pytest.fixture(scope="session")
async def test_engine(test_settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(test_settings.async_database_url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Each test runs in a transaction that is rolled back; service commits become savepoints."""
    async with test_engine.connect() as conn:
        transaction = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
def app(test_settings: Settings, db_session: AsyncSession) -> FastAPI:
    application = create_app(test_settings)

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[get_db_session] = _session
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
