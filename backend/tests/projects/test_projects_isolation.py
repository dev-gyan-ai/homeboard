"""S1-008 AC10: another organization can't list, read, update, change status or archive these
projects (404), creation is scoped to the caller's organization, and team rows never cross
organizations. The generic per-route cases run in `tests/tenancy/test_isolation.py`
(`project-*`)."""

from typing import Any

from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.modules.projects import service, service_people
from app.modules.projects.models import Project, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.projects.conftest import PROJECTS, Crew


async def _snapshot(db: AsyncSession, project_id: Any) -> dict[str, Any]:
    row = (await db.execute(select(Project.__table__).where(Project.id == project_id))).one()
    return dict(row._mapping)


async def test_create_is_scoped_to_callers_org(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Proof for the `POST /api/v1/projects` scoped route: the row gets the caller's
    organization; a body `organization_id` (B's) is ignored; B's rows are unchanged; A creating
    with B's organization selected (not a member) is 404."""
    a_owner = await make_user(db_session, settings)
    b_owner = await make_user(db_session, settings)
    org_a = await make_org(db_session, a_owner, name="A")
    org_b = await make_org(db_session, b_owner, name="B")
    b_project = await service.create_project(
        db_session,
        await tenant_context(db_session, b_owner.id, org_b.id),
        ProjectCreate(name="B job"),
    )
    before = await _snapshot(db_session, b_project.id)
    b_count = await db_session.scalar(
        select(func.count()).select_from(Project).where(Project.organization_id == org_b.id)
    )

    async with await signed_in_client(app, db_session, a_owner.id, org_id=org_a.id) as c:
        created = await c.post(
            PROJECTS, json={"name": "A job", "organization_id": str(org_b.id), "number": "P-0001"}
        )
        foreign = await c.post(
            PROJECTS, json={"name": "Sneaky"}, headers={"X-Organization-Id": str(org_b.id)}
        )
    assert created.status_code == 201, created.text
    row = await db_session.scalar(select(Project).where(Project.id == created.json()["id"]))
    assert row is not None
    assert row.organization_id == org_a.id
    # Same typed number as B's auto number: allowed in another organization.
    assert created.json()["number"] == "P-0001"
    team = await db_session.scalar(
        select(ProjectTeamMember).where(ProjectTeamMember.project_id == row.id)
    )
    assert team is not None
    assert team.organization_id == org_a.id
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "not_found"
    assert await _snapshot(db_session, b_project.id) == before
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Project).where(Project.organization_id == org_b.id)
        )
        == b_count
    )


async def test_other_org_cannot_reach_projects(
    crew: Crew, db_session: AsyncSession, settings: Settings
) -> None:
    """List, read, update, status and archive on another organization's project: 404, row
    unchanged, nothing listed."""
    project = await crew.create(contract_value="500.00")
    before = await _snapshot(db_session, project.id)
    outsider = await make_user(db_session, settings)
    other = await make_org(db_session, outsider, name="Other")
    async with await signed_in_client(crew.app, db_session, outsider.id, org_id=other.id) as c:
        url = f"{PROJECTS}/{project.id}"
        responses = [
            await c.get(url),
            await c.patch(url, json={"name": "Hijack"}),
            await c.post(f"{url}/status", json={"status": "closed"}),
            await c.delete(url),
        ]
        listed = await c.get(PROJECTS, params={"q": "Kitchen"})
        # Selecting the victim's organization without a membership is a 404 too.
        selected = await c.get(url, headers={"X-Organization-Id": str(crew.org_id)})
    for response in responses:
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "not_found"
        assert str(project.id) not in response.text
    assert listed.json()["items"] == []
    assert selected.status_code == 404
    assert await _snapshot(db_session, project.id) == before


async def test_team_rows_are_org_scoped(
    crew: Crew, db_session: AsyncSession, settings: Settings
) -> None:
    """The team helpers never read or write another organization's rows."""
    project = await crew.create()
    outsider = await make_user(db_session, settings)
    other = await make_org(db_session, outsider, name="Other")
    other_ctx = await tenant_context(db_session, outsider.id, other.id)

    assert await service.list_team_user_ids(db_session, other_ctx, project.id) == []
    assert not await service.is_team_member(db_session, other_ctx, project.id, crew.owner.id)
    assert not await service.remove_team_member_row(
        db_session, other_ctx, project.id, crew.owner.id
    )
    try:
        await service.add_team_member_rows(db_session, other_ctx, project.id, [outsider.id])
    except NotFoundError:
        pass
    else:
        raise AssertionError("adding a team row to another organization's project must 404")
    owner_ctx = await crew.ctx("owner")
    assert await service.list_team_user_ids(db_session, owner_ctx, project.id) == [crew.owner.id]
    summaries = await service_people.summaries_for(db_session, other_ctx, [project.id])
    assert summaries[project.id].team == []
