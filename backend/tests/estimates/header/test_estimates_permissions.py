"""S2-005 AC8: Owner and Project Manager write, Office reads, Field/Client/Sub get 403, and a
project manager sees only the projects they can see."""

from dataclasses import replace
from uuid import UUID

import pytest

from app.core.errors import NotFoundError
from app.modules.estimates.header import service
from app.modules.estimates.header.schemas import EstimateHeaderUpdate
from app.modules.projects import service as projects
from tests.estimates.header.kit import ESTIMATES, Crew, insert_estimate


def _routes(
    lead_id: UUID, project_id: UUID, estimate_id: UUID
) -> list[tuple[str, str, dict | None]]:
    return [
        ("GET", f"/api/v1/leads/{lead_id}/estimates", None),
        ("GET", f"/api/v1/projects/{project_id}/estimates", None),
        ("POST", ESTIMATES, {"lead_id": str(lead_id)}),
        ("GET", f"{ESTIMATES}/{estimate_id}", None),
        ("PATCH", f"{ESTIMATES}/{estimate_id}", {"name": "Renamed"}),
        ("DELETE", f"{ESTIMATES}/{estimate_id}", None),  # last: it archives
    ]


@pytest.mark.parametrize("role", ["owner", "project_manager"])
async def test_owner_and_pm_reach_every_route(crew: Crew, role: str) -> None:
    lead_id, project_id = await crew.lead(), await crew.project()
    row = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id)
    row_id = row.id
    async with await crew.client(role) as c:
        for method, url, body in _routes(lead_id, project_id, row_id):
            r = await c.request(method, url, json=body)
            assert r.is_success, (method, url, r.status_code, r.text)


async def test_office_reads_but_cannot_write(crew: Crew) -> None:
    lead_id, project_id = await crew.lead(), await crew.project()
    row = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id)
    row_id = row.id
    async with await crew.client("office") as c:
        for method, url, body in _routes(lead_id, project_id, row_id):
            r = await c.request(method, url, json=body)
            if method == "GET":
                assert r.status_code == 200, (url, r.text)
            else:
                assert r.status_code == 403, (method, url, r.status_code)
                assert r.json()["error"]["code"] == "permission_denied"
        got = await c.get(f"{ESTIMATES}/{row_id}")
        assert got.json()["editable"] is False
    await crew.db.refresh(row)
    assert row.name == "Estimate"
    assert row.deleted_at is None


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_get_403_on_all_routes(crew: Crew, role: str) -> None:
    lead_id, project_id = await crew.lead(), await crew.project()
    row = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id)
    row_id = row.id
    async with await crew.client(role) as c:
        for method, url, body in _routes(lead_id, project_id, row_id):
            r = await c.request(method, url, json=body)
            assert r.status_code == 403, (method, url, r.status_code)
            assert str(row_id) not in r.text
    await crew.db.refresh(row)
    assert row.deleted_at is None
    assert row.name == "Estimate"


async def test_unseen_project_is_404(crew: Crew) -> None:
    """A caller with only `projects.view_assigned` sees estimates of projects they are on."""
    seen, unseen = await crew.project("Mine"), await crew.project("Not mine")
    on_seen = await insert_estimate(crew.db, crew.org_id, project_id=seen)
    on_unseen = await insert_estimate(crew.db, crew.org_id, project_id=unseen)
    owner_ctx = await crew.ctx("owner")
    pm = crew.users["project_manager"]
    await projects.add_team_member_rows(crew.db, owner_ctx, seen, [pm.id])
    base = await crew.ctx("project_manager")
    ctx = replace(
        base,
        permissions=frozenset(
            {"app.access", "financials.view", "estimates.manage", "projects.view_assigned"}
        ),
    )
    assert (await service.get_estimate(crew.db, ctx, on_seen.id)).id == on_seen.id
    with pytest.raises(NotFoundError):
        await service.get_estimate(crew.db, ctx, on_unseen.id)
    with pytest.raises(NotFoundError):
        await service.list_estimates_for_parent(crew.db, ctx, project_id=unseen)
    with pytest.raises(NotFoundError):
        await service.update_estimate_header(
            crew.db, ctx, on_unseen.id, EstimateHeaderUpdate(name="X")
        )
    assert [
        e.id for e in await service.list_estimates_for_parent(crew.db, ctx, project_id=seen)
    ] == [on_seen.id]
