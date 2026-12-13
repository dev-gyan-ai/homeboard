from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from tests.catalog.cost_codes.conftest import CodesWorld
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.client import ApiClient

URL = "/api/v1/catalog/items"
CODES = "/api/v1/catalog/cost-codes"

World = CodesWorld


async def make_code(c: ApiClient, code: str, parent: str | None = None) -> dict[str, Any]:
    r = await c.post(CODES, json={"code": code, "name": f"Code {code}", "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def body(code_id: str, name: str = "2x4 stud", **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "cost_code_id": code_id,
        "cost_type": "material",
        "unit": "ea",
        "unit_cost": "3.50",
        **extra,
    }


async def make_item(c: ApiClient, code_id: str, name: str = "2x4 stud", **extra: Any) -> Any:
    r = await c.post(URL, json=body(code_id, name, **extra))
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def world(db_session: AsyncSession, settings: Settings) -> AsyncIterator[World]:
    owner = await make_user(db_session, settings, name="Owner")
    org = await make_org(db_session, owner)
    users = {"owner": owner.id}
    ctxs = {"owner": await tenant_context(db_session, owner.id, org.id)}
    for role in (Role.PROJECT_MANAGER, Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB):
        user = await make_user(db_session, settings, name=role.value)
        await add_member(db_session, org.id, user, role)
        users[role.value] = user.id
        ctxs[role.value] = await tenant_context(db_session, user.id, org.id)
    w = World(org_id=org.id, owner=owner.id, users=users, ctxs=ctxs)
    yield w
    for c in w.clients:
        await c.aclose()


@pytest.fixture
async def other_world(db_session: AsyncSession, settings: Settings) -> World:
    owner = await make_user(db_session, settings, name="Other Owner")
    org = await make_org(db_session, owner, name="Other Builders")
    ctx = await tenant_context(db_session, owner.id, org.id)
    return World(org_id=org.id, owner=owner.id, users={"owner": owner.id}, ctxs={"owner": ctx})
