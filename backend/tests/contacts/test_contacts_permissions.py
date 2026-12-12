"""AC6: only contacts.manage roles reach the endpoints and the endpoint-facing services."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDeniedError
from app.modules.contacts import service
from app.modules.contacts.schemas import ContactCreate, ContactUpdate
from tests.contacts.conftest import URL, ContactsWorld


@pytest.mark.parametrize("role", ["owner", "project_manager", "office"])
async def test_managers_allowed(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, role: str
) -> None:
    c = await world.api(app, db_session, role)
    created = await c.post(URL, json={"type": "client", "name": "X"})
    assert created.status_code == 201
    cid = created.json()["id"]
    assert (await c.get(URL)).status_code == 200
    assert (await c.get(f"{URL}/{cid}")).status_code == 200
    assert (await c.patch(f"{URL}/{cid}", json={"notes": "n"})).status_code == 200
    assert (await c.delete(f"{URL}/{cid}")).status_code == 204


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_others_get_403_everywhere(
    app: FastAPI, db_session: AsyncSession, world: ContactsWorld, role: str
) -> None:
    owner = await world.api(app, db_session)
    cid = (await owner.post(URL, json={"type": "client", "name": "X"})).json()["id"]
    c = await world.api(app, db_session, role)
    calls = [
        await c.get(URL),
        await c.post(URL, json={"type": "client", "name": "Y"}),
        await c.get(f"{URL}/{cid}"),
        await c.patch(f"{URL}/{cid}", json={"notes": "n"}),
        await c.delete(f"{URL}/{cid}"),
    ]
    assert [r.status_code for r in calls] == [403] * 5
    assert all(r.json()["error"]["code"] == "permission_denied" for r in calls)


async def test_unauthenticated_is_401(client) -> None:  # type: ignore[no-untyped-def]
    assert (await client.get(URL)).status_code == 401


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_services_refuse_without_permission(
    db_session: AsyncSession, world: ContactsWorld, role: str
) -> None:
    ctx = world.ctxs[role]
    some = uuid4()
    with pytest.raises(PermissionDeniedError):
        await service.list_contacts(db_session, ctx, q=None, type=None, cursor=None)
    with pytest.raises(PermissionDeniedError):
        await service.get_contact(db_session, ctx, some)
    with pytest.raises(PermissionDeniedError):
        await service.create_contact(db_session, ctx, ContactCreate(type="client", name="n"))
    with pytest.raises(PermissionDeniedError):
        await service.update_contact(db_session, ctx, some, ContactUpdate(notes="x"))
    with pytest.raises(PermissionDeniedError):
        await service.archive_contact(db_session, ctx, some)
