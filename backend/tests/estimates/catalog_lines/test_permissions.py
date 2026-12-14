"""S2-007 AC6, AC7: who can add, read sources and apply prices; foreign estimates are 404."""

from typing import Any
from uuid import uuid4

import pytest

from tests.estimates.catalog_lines.kit import apply_url, make_item, sources_url, url
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_estimate


class Ids:
    def __init__(self, estimate: Any, item: Any, line: Any) -> None:
        self.estimate, self.item, self.line = estimate, item, line

    def writes(self) -> list[tuple[str, dict[str, Any]]]:
        return [
            (url(self.estimate), {"items": [{"catalog_item_id": str(self.item)}]}),
            (apply_url(self.line), {}),
        ]


@pytest.fixture
async def ids(crew: Crew) -> Ids:
    ctx = await crew.ctx("owner")
    item = await make_item(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        out = (
            await c.post(url(estimate_id), json={"items": [{"catalog_item_id": str(item)}]})
        ).json()
    return Ids(estimate_id, item, out["lines"][0]["id"])


@pytest.mark.parametrize("role", ["owner", "project_manager"])
async def test_owner_and_pm_allowed(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        for path, payload in ids.writes():
            r = await c.post(path, json=payload)
            assert r.status_code == 200, (path, r.text)
        assert (await c.get(sources_url(ids.estimate))).status_code == 200


async def test_office_reads_sources_but_cannot_write(crew: Crew, ids: Ids) -> None:
    async with await crew.client("office") as c:
        assert (await c.get(sources_url(ids.estimate))).status_code == 200
        for path, payload in ids.writes():
            assert (await c.post(path, json=payload)).status_code == 403


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_403(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        assert (await c.get(sources_url(ids.estimate))).status_code == 403
        assert (await c.get(sources_url(uuid4()))).status_code == 403
        for path, payload in ids.writes():
            assert (await c.post(path, json=payload)).status_code == 403


async def test_unauthenticated_401(crew: Crew, ids: Ids, app: Any) -> None:
    from tests.helpers.client import ApiClient

    async with ApiClient(app) as anonymous:
        assert (await anonymous.get(sources_url(ids.estimate))).status_code == 401


async def test_sources_foreign_estimate_404(crew: Crew, other_crew: Crew) -> None:
    b_ctx = await other_crew.ctx("owner")
    b_item = await make_item(other_crew.db, b_ctx)
    b_estimate = await make_estimate(other_crew.db, b_ctx)
    async with await other_crew.client("owner") as c:
        await c.post(url(b_estimate), json={"items": [{"catalog_item_id": str(b_item)}]})
    async with await crew.client("owner") as c:
        assert (await c.get(sources_url(b_estimate))).status_code == 404
        assert (await c.get(sources_url(uuid4()))).status_code == 404
    async with await other_crew.client("owner") as c:
        assert len((await c.get(sources_url(b_estimate))).json()) == 1


async def test_apply_foreign_line_404(crew: Crew, other_crew: Crew) -> None:
    b_ctx = await other_crew.ctx("owner")
    b_item = await make_item(other_crew.db, b_ctx)
    b_estimate = await make_estimate(other_crew.db, b_ctx)
    async with await other_crew.client("owner") as c:
        line = (
            await c.post(url(b_estimate), json={"items": [{"catalog_item_id": str(b_item)}]})
        ).json()["lines"][0]["id"]
    async with await crew.client("owner") as c:
        assert (await c.post(apply_url(line), json={})).status_code == 404
