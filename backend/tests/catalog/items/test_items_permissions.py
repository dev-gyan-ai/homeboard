"""AC8: Owner and Office manage, Project Manager reads, everyone else is refused."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDeniedError
from app.modules.catalog.cost_codes import service as codes
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from app.modules.catalog.enums import CostType
from app.modules.catalog.items import service
from app.modules.catalog.items.schemas import CatalogItemCreate, ItemFilters
from tests.catalog.items.conftest import URL, World, body, make_code, make_item


async def _six(c, item_id: str, code_id: str) -> list[int]:  # type: ignore[no-untyped-def]
    return [
        (await c.get(URL)).status_code,
        (await c.get(f"{URL}/{item_id}")).status_code,
        (await c.post(URL, json=body(code_id, f"N{uuid4().hex[:6]}"))).status_code,
        (await c.patch(f"{URL}/{item_id}", json={"unit": "x"})).status_code,
        (await c.delete(f"{URL}/{uuid4()}")).status_code,
        (await c.post(f"{URL}/{item_id}/restore")).status_code,
    ]


@pytest.mark.parametrize("role", ["owner", "office"])
async def test_managers_do_everything(
    app: FastAPI, db_session: AsyncSession, world: World, role: str
) -> None:
    c = await world.api(app, db_session, role)
    code = (await make_code(c, f"M-{role}"))["id"]
    item = await make_item(c, code, f"I-{role}")
    assert (await c.get(URL)).status_code == 200
    assert (await c.get(f"{URL}/{item['id']}")).status_code == 200
    assert (await c.patch(f"{URL}/{item['id']}", json={"unit": "LF"})).status_code == 200
    assert (await c.delete(f"{URL}/{item['id']}")).status_code == 204
    assert (await c.post(f"{URL}/{item['id']}/restore")).status_code == 200


async def test_project_manager_reads_but_cannot_change(
    app: FastAPI, db_session: AsyncSession, world: World
) -> None:
    owner = await world.api(app, db_session)
    code = (await make_code(owner, "A"))["id"]
    item = await make_item(owner, code)
    c = await world.api(app, db_session, "project_manager")
    assert (await c.get(URL)).status_code == 200
    assert (await c.get(f"{URL}?q=stud&cost_type=material")).status_code == 200
    assert (await c.get(f"{URL}/{item['id']}")).status_code == 200
    assert (await c.post(URL, json=body(code, "B"))).status_code == 403
    assert (await c.patch(f"{URL}/{item['id']}", json={"unit": "x"})).status_code == 403
    assert (await c.delete(f"{URL}/{item['id']}")).status_code == 403
    assert (await c.post(f"{URL}/{item['id']}/restore")).status_code == 403
    assert (await owner.get(f"{URL}/{item['id']}")).json()["unit"] == "ea"


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_others_get_403_everywhere(
    app: FastAPI, db_session: AsyncSession, world: World, role: str
) -> None:
    owner = await world.api(app, db_session)
    code = (await make_code(owner, "A"))["id"]
    item = await make_item(owner, code)
    c = await world.api(app, db_session, role)
    assert await _six(c, item["id"], code) == [403] * 6


async def test_service_checks_permissions_itself(db_session: AsyncSession, world: World) -> None:
    owner, pm = world.ctxs["owner"], world.ctxs["project_manager"]
    code = await codes.create_cost_code(db_session, owner, CostCodeCreate(code="X", name="x"))
    data = CatalogItemCreate.model_validate(
        {
            "name": "n",
            "cost_code_id": code.id,
            "cost_type": CostType.OTHER,
            "unit": "ea",
            "unit_cost": "1",
        }
    )
    with pytest.raises(PermissionDeniedError):
        await service.create_item(db_session, pm, data)
    item = await service.create_item(db_session, owner, data)
    assert (await service.get_item(db_session, pm, item.id)).name == "n"
    with pytest.raises(PermissionDeniedError):
        await service.archive_item(db_session, pm, item.id)
    for role in ("field", "client", "sub"):
        with pytest.raises(PermissionDeniedError):
            await service.search_items(db_session, world.ctxs[role], ItemFilters())
        with pytest.raises(PermissionDeniedError):
            await service.get_item_snapshots(db_session, world.ctxs[role], [item.id])
        with pytest.raises(PermissionDeniedError):
            await service.get_item_refs(db_session, world.ctxs[role], [item.id])
