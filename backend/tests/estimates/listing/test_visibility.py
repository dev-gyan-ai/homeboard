"""S2-013 AC3: who may read the organization-wide list, and which rows they see."""

from dataclasses import replace
from decimal import Decimal

import pytest

from app.core.errors import PermissionDeniedError
from app.modules.estimates.listing import service
from app.modules.estimates.listing.schemas import EstimateListFilters
from app.modules.projects import service as projects
from tests.estimates.header.kit import ESTIMATES, Crew, insert_estimate


@pytest.mark.parametrize("role", ["owner", "office", "project_manager"])
async def test_owner_and_office_see_all(crew: Crew, role: str) -> None:
    lead, project = await crew.lead(), await crew.project()
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="L")
    await insert_estimate(crew.db, crew.org_id, project_id=project, name="P")
    async with await crew.client(role) as c:
        r = await c.get(ESTIMATES)
    assert r.status_code == 200, r.text
    assert sorted(i["name"] for i in r.json()["items"]) == ["L", "P"]


async def test_restricted_ctx_hides_invisible_project_from_rows_counts_totals(crew: Crew) -> None:
    seen, unseen = await crew.project("Mine"), await crew.project("Not mine")
    owner_ctx = await crew.ctx("owner")
    pm = crew.users["project_manager"]
    await projects.add_team_member_rows(crew.db, owner_ctx, seen, [pm.id])
    await insert_estimate(
        crew.db,
        crew.org_id,
        project_id=seen,
        name="Seen",
        status="accepted",
        grand_total=Decimal("10.00"),
    )
    await insert_estimate(
        crew.db,
        crew.org_id,
        project_id=unseen,
        name="Hidden",
        status="accepted",
        grand_total=Decimal("777.00"),
    )
    base = await crew.ctx("project_manager")
    ctx = replace(
        base,
        permissions=frozenset({"app.access", "financials.view", "projects.view_assigned"}),
    )
    page = await service.list_org_estimates(crew.db, ctx, EstimateListFilters())
    assert [i.name for i in page.items] == ["Seen"]
    assert page.total_count == 1
    assert page.accepted_total == Decimal("10.00")
    searched = await service.list_org_estimates(crew.db, ctx, EstimateListFilters(q="Not mine"))
    assert searched.items == []
    assert searched.total_count == 0


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_403(crew: Crew, role: str) -> None:
    lead = await crew.lead()
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="Secret")
    async with await crew.client(role) as c:
        r = await c.get(ESTIMATES)
    assert r.status_code == 403
    assert "Secret" not in r.text
    with pytest.raises(PermissionDeniedError):
        await service.list_org_estimates(crew.db, await crew.ctx(role), EstimateListFilters())
