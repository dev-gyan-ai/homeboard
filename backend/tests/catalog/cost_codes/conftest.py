from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

URL = "/api/v1/catalog/cost-codes"


@dataclass
class CodesWorld:
    org_id: UUID
    owner: UUID
    users: dict[str, UUID]
    ctxs: dict[str, TenantContext]
    clients: list[ApiClient] = field(default_factory=list)

    async def api(self, app: FastAPI, db: AsyncSession, role: str = "owner") -> ApiClient:
        client = await signed_in_client(app, db, self.users[role], org_id=self.org_id)
        self.clients.append(client)
        return client


async def create(c: ApiClient, code: str, name: str = "Name", parent: str | None = None) -> Any:
    r = await c.post(URL, json={"code": code, "name": name, "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def world(db_session: AsyncSession, settings: Settings) -> AsyncIterator[CodesWorld]:
    owner = await make_user(db_session, settings, name="Owner")
    org = await make_org(db_session, owner)
    users = {"owner": owner.id}
    ctxs = {"owner": await tenant_context(db_session, owner.id, org.id)}
    for role in (Role.PROJECT_MANAGER, Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB):
        user = await make_user(db_session, settings, name=role.value)
        await add_member(db_session, org.id, user, role)
        users[role.value] = user.id
        ctxs[role.value] = await tenant_context(db_session, user.id, org.id)
    w = CodesWorld(org_id=org.id, owner=owner.id, users=users, ctxs=ctxs)
    yield w
    for c in w.clients:
        await c.aclose()


@pytest.fixture
async def other_world(db_session: AsyncSession, settings: Settings) -> CodesWorld:
    owner = await make_user(db_session, settings, name="Other Owner")
    org = await make_org(db_session, owner, name="Other Builders")
    ctx = await tenant_context(db_session, owner.id, org.id)
    return CodesWorld(org_id=org.id, owner=owner.id, users={"owner": owner.id}, ctxs={"owner": ctx})
