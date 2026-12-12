"""Fixtures for the files tests (S1-011)."""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.factories import make_org, make_user, tenant_context
from tests.files.helpers import FilesOrg, make_project
from tests.helpers.auth import signed_in_client


async def _files_org(
    app: FastAPI, db: AsyncSession, settings: Settings, name: str
) -> AsyncIterator[FilesOrg]:
    owner = await make_user(db, settings, name=f"{name} Owner")
    org = await make_org(db, owner, name=name)
    project_id = await make_project(db, org.id, owner.id)
    ctx = await tenant_context(db, owner.id, org.id)
    async with await signed_in_client(app, db, owner.id, org_id=org.id) as client:
        yield FilesOrg(org.id, owner.id, project_id, ctx, client)


@pytest.fixture
async def org_a(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> AsyncIterator[FilesOrg]:
    async for handle in _files_org(app, db_session, settings, "Org A Builders"):
        yield handle


@pytest.fixture
async def org_b(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> AsyncIterator[FilesOrg]:
    async for handle in _files_org(app, db_session, settings, "Org B Builders"):
        yield handle
