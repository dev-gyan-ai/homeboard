"""Fixtures for the tenant-isolation suite (builds on the root conftest)."""

import secrets
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.tenancy import adapters
from tests.tenancy.harness import OrgHandle, TenantWorld, populate
from tests.tenancy.registry import TENANT_RESOURCES


@pytest.fixture
def isolation_app(app: FastAPI) -> FastAPI:
    """The shipped app with the test session, settings and email overrides and NO test-only
    routes, so the route scan sees exactly what production serves. Tests in this package must
    never add routes to it."""
    return app


@pytest.fixture
async def tenant_world(
    isolation_app: FastAPI, db_session: AsyncSession, settings: Settings
) -> AsyncIterator[TenantWorld]:
    """AC1: organizations "Org A" and "Org B", each with an owner who signed in through the API
    (cookies, CSRF, `X-Organization-Id` set), and one sample row of every registered resource.
    The clients share the test's session, so everything is rolled back after the test."""
    async with AsyncExitStack() as stack:
        handles = []
        for n, label in enumerate(("A", "B")):
            email = f"isolation-{label.lower()}-{uuid4().hex[:12]}@example.com"
            password = secrets.token_urlsafe(18)
            user_id = await adapters.make_user(db_session, settings, email=email, password=password)
            org_id = await adapters.make_org(
                db_session, owner_user_id=user_id, owner_email=email, name=f"Org {label}"
            )
            ctx = await adapters.tenant_context(db_session, user_id=user_id, organization_id=org_id)
            client = await adapters.signed_in_client(
                isolation_app,
                email=email,
                password=password,
                organization_id=org_id,
                client_ip=f"203.0.113.{10 + n}",
            )
            stack.push_async_callback(client.aclose)
            handles.append(OrgHandle(org_id, user_id, ctx, client))
        world = TenantWorld(a=handles[0], b=handles[1], extras={"settings": settings})
        await populate(world, TENANT_RESOURCES, db_session)
        yield world


@pytest.fixture
async def live_tables(db_session: AsyncSession) -> set[str]:
    """Tables that exist in the migrated test database (catches migration-only tables)."""
    rows = await db_session.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        )
    )
    return set(rows.scalars())


@pytest.fixture
async def live_tables_with_org_column(db_session: AsyncSession) -> set[str]:
    rows = await db_session.execute(
        text(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'organization_id'"
        )
    )
    return set(rows.scalars())
