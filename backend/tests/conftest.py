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
# Deterministic auth configuration: cheap Argon2, inline jobs, a per-request client IP header.
os.environ.update(
    {
        "SECRET_KEY": "test-secret-key-0123456789abcdef-not-real",
        "APP_BASE_URL": "http://localhost:5173",
        "JOBS_BACKEND": "inline",
        "ARGON2_TIME_COST": "1",
        "ARGON2_MEMORY_KIB": "8192",
        "CLIENT_IP_HEADER": "x-test-client-ip",
        "SMTP_HOST": os.environ.get("SMTP_HOST", "mailpit"),
        "RESEND_API_KEY": "",
        # .env may enable the local shortcut; it is refused outside APP_ENV=local.
        "DEV_LOGIN": "false",
        # .env raises the sign-up limit for the local e2e suite; refused outside APP_ENV=local.
        "SIGNUP_MAX_PER_IP": "10",
        "MAGIC_LINK_TTL_MINUTES": "30",
    }
)
# S1-011: presigned URLs are signed for the host the client uses; tests PUT/GET them from inside
# the api container, so sign against the internal MinIO address.
os.environ["S3_PUBLIC_ENDPOINT_URL"] = os.environ.get("S3_ENDPOINT_URL", "http://minio:9000")
os.environ.setdefault("UPSTASH_REDIS_REST_URL", "http://redis-http:80")
os.environ.setdefault("UPSTASH_REDIS_REST_TOKEN", "local-redis-token")

import uuid

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.core.email import get_email_sender
from app.main import create_app
from tests.helpers.client import ApiClient
from tests.helpers.memory_email import MemoryEmailSender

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
def settings(test_settings: Settings) -> Settings:
    """Per-test settings with a unique rate-limit prefix, so tests never share Redis counters."""
    return test_settings.model_copy(update={"rate_limit_prefix": f"test-{uuid.uuid4().hex}"})


@pytest.fixture
def outbox() -> MemoryEmailSender:
    return MemoryEmailSender()


@pytest.fixture
def app(settings: Settings, db_session: AsyncSession, outbox: MemoryEmailSender) -> FastAPI:
    application = create_app(settings)

    async def _session() -> AsyncIterator[AsyncSession]:
        # Mirrors get_db_session: roll back when the request fails.
        try:
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    application.dependency_overrides[get_db_session] = _session
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_email_sender] = lambda: outbox
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[ApiClient]:
    """Anonymous browser: keeps cookies and echoes the CSRF cookie into the header."""
    async with ApiClient(app) as c:
        assert (await c.get("/api/v1/auth/csrf")).status_code == 204
        yield c
