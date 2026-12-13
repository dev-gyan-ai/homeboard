"""AC6: who can read and who can change cost codes."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDeniedError
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from tests.catalog.cost_codes.conftest import URL, CodesWorld, create


async def _all_routes(c, cid: str) -> list[int]:  # type: ignore[no-untyped-def]
    other = uuid4()
    return [
        (await c.get(URL)).status_code,
        (await c.get(f"{URL}/{cid}")).status_code,
        (await c.post(URL, json={"code": f"P{uuid4().hex[:6]}", "name": "n"})).status_code,
        (await c.patch(f"{URL}/{cid}", json={"name": "x"})).status_code,
        (await c.post(f"{URL}/{cid}/restore")).status_code,
        (await c.delete(f"{URL}/{other}")).status_code,
    ]


@pytest.mark.parametrize("role", ["owner", "office"])
async def test_managers_do_everything(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld, role: str
) -> None:
    c = await world.api(app, db_session, role)
    row = await create(c, f"M-{role}")
    assert (await c.get(URL)).status_code == 200
    assert (await c.get(f"{URL}/{row['id']}")).status_code == 200
    assert (await c.patch(f"{URL}/{row['id']}", json={"name": "Edited"})).status_code == 200
    assert (await c.delete(f"{URL}/{row['id']}")).status_code == 204
    assert (await c.post(f"{URL}/{row['id']}/restore")).status_code == 200


async def test_project_manager_reads_but_cannot_change(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld
) -> None:
    owner = await world.api(app, db_session)
    row = await create(owner, "A")
    c = await world.api(app, db_session, "project_manager")
    assert (await c.get(URL)).status_code == 200
    assert (await c.get(f"{URL}/{row['id']}")).status_code == 200
    assert (await c.post(URL, json={"code": "B", "name": "n"})).status_code == 403
    assert (await c.patch(f"{URL}/{row['id']}", json={"name": "x"})).status_code == 403
    assert (await c.delete(f"{URL}/{row['id']}")).status_code == 403
    assert (await c.post(f"{URL}/{row['id']}/restore")).status_code == 403
    assert (await owner.get(f"{URL}/{row['id']}")).json()["name"] == "Name"


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_others_get_403_everywhere(
    app: FastAPI, db_session: AsyncSession, world: CodesWorld, role: str
) -> None:
    owner = await world.api(app, db_session)
    row = await create(owner, "A")
    c = await world.api(app, db_session, role)
    assert await _all_routes(c, row["id"]) == [403] * 6


async def test_service_checks_permissions_itself(db_session: AsyncSession, world: CodesWorld):
    pm = world.ctxs["project_manager"]
    with pytest.raises(PermissionDeniedError):
        await service.create_cost_code(db_session, pm, CostCodeCreate(code="X", name="x"))
    row = await service.create_cost_code(
        db_session, world.ctxs["owner"], CostCodeCreate(code="Y", name="y")
    )
    assert (await service.get_cost_code(db_session, pm, row.id)).code == "Y"
    for role in ("field", "client", "sub"):
        with pytest.raises(PermissionDeniedError):
            await service.list_cost_codes(db_session, world.ctxs[role])
