"""S2-006 AC8 and AC9: who can read and edit the sheet; locked estimates are read-only."""

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.modules.estimates.header.models import Estimate
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, GROUPS, LINES, body, make_cost_code, make_estimate


class Ids:
    def __init__(self, estimate: Any, group: Any, line: Any, code: Any) -> None:
        self.estimate, self.group, self.line, self.code = estimate, group, line, code

    def routes(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        e, g, line = self.estimate, self.group, self.line
        return [
            ("POST", f"{ESTIMATES}/{e}/groups", {"name": "New"}),
            ("POST", f"{ESTIMATES}/{e}/groups/reorder", {"group_ids": [str(g)]}),
            ("PATCH", f"{GROUPS}/{g}", {"name": "Renamed"}),
            ("DELETE", f"{GROUPS}/{g}", None),
            ("POST", f"{ESTIMATES}/{e}/lines", body(self.code)),
            ("PATCH", f"{LINES}/{line}", {"quantity": "2"}),
            ("DELETE", f"{LINES}/{line}", None),
            ("POST", f"{LINES}/{line}/duplicate", {}),
            ("POST", f"{LINES}/{line}/move", {"group_id": str(g), "position": 0}),
        ]


@pytest.fixture
async def ids(crew: Crew) -> Ids:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        out = (await c.post(f"{ESTIMATES}/{estimate_id}/groups", json={"name": "G"})).json()
        group_id = out["groups"][0]["id"]
        out = (
            await c.post(f"{ESTIMATES}/{estimate_id}/lines", json=body(code, group_id=group_id))
        ).json()
    return Ids(estimate_id, group_id, out["lines"][0]["id"], code)


@pytest.mark.parametrize("role", ["owner", "project_manager"])
async def test_owner_and_pm_can_edit(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        assert (await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")).status_code == 200
        routes = ids.routes()
        for method, url, payload in (routes[0], routes[4], routes[5], routes[7]):
            r = await c.request(method, url, json=payload)
            assert r.status_code == 200, (method, url, r.text)


async def test_office_reads_but_cannot_write(crew: Crew, ids: Ids) -> None:
    async with await crew.client("office") as c:
        r = await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")
        assert r.status_code == 200
        assert r.json()["estimate"]["editable"] is False
        assert r.json()["totals"]["markup_pct"] is not None
        for method, url, payload in ids.routes():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 403, (method, url, r.status_code)
    async with await crew.client("owner") as c:
        out = (await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")).json()
        assert [g["name"] for g in out["groups"]] == ["G"]
        assert len(out["lines"]) == 1


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_get_403_everywhere(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        r = await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")
        assert r.status_code == 403
        assert "price" not in r.text
        assert "cost" not in r.text
        for method, url, payload in ids.routes():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 403, (role, method, url, r.status_code)
        # unknown ids are 403 too: the permission check comes before any lookup
        assert (await c.get(f"{ESTIMATES}/{uuid4()}/sheet")).status_code == 403


async def test_unauthenticated_is_401(crew: Crew, ids: Ids, app: Any) -> None:
    from tests.helpers.client import ApiClient

    async with ApiClient(app) as anonymous:
        assert (await anonymous.get(f"{ESTIMATES}/{ids.estimate}/sheet")).status_code == 401


@pytest.mark.parametrize("status", ["sent", "accepted", "superseded"])
async def test_non_draft_409_on_every_mutation(crew: Crew, ids: Ids, status: str) -> None:
    await crew.db.execute(update(Estimate).where(Estimate.id == ids.estimate).values(status=status))
    await crew.db.commit()
    async with await crew.client("owner") as c:
        before = (await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")).json()
        assert before["estimate"]["editable"] is False
        for method, url, payload in ids.routes():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 409, (method, url, r.status_code, r.text)
            assert r.json()["error"]["code"] == "estimate_locked"
        assert (await c.get(f"{ESTIMATES}/{ids.estimate}/sheet")).json() == before
