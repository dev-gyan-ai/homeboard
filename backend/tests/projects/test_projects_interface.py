"""S1-008 AC11: the projects service interface other modules use (files, dashboard, people)."""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.modules.projects import service
from app.modules.projects.models import Project, ProjectStatus
from app.modules.projects.schemas import ProjectRef
from tests.factories import make_org, make_user, tenant_context
from tests.projects.conftest import Crew


async def test_require_visible_project_cases(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    field = await crew.ctx("field")
    visible = await crew.create(name="Visible", number="V-1")
    assigned = await crew.create(name="Assigned")
    await service.add_team_member_rows(crew.db, owner, assigned.id, [crew.field.id])
    archived = await crew.create(name="Archived")
    await service.archive_project(crew.db, owner, archived.id)
    closed = await crew.create(name="Closed")
    await service.change_status(crew.db, owner, closed.id, ProjectStatus.CLOSED)

    ref = await service.require_visible_project(crew.db, owner, visible.id)
    assert ref == ProjectRef(
        id=visible.id, name="Visible", number="V-1", status=ProjectStatus.PRE_CONSTRUCTION
    )
    # Closed projects remain visible.
    assert (await service.require_visible_project(crew.db, owner, closed.id)).status == "closed"
    # Field: assigned yes, unassigned no.
    assert (await service.require_visible_project(crew.db, field, assigned.id)).id == assigned.id
    with pytest.raises(NotFoundError):
        await service.require_visible_project(crew.db, field, visible.id)
    # Archived and unknown: not found for everyone.
    with pytest.raises(NotFoundError):
        await service.require_visible_project(crew.db, owner, archived.id)
    with pytest.raises(NotFoundError):
        await service.require_visible_project(crew.db, owner, crew.org_id)


async def test_visible_projects_clause_with_field_ctx(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    field = await crew.ctx("field")
    mine = await crew.create(name="Mine")
    await crew.create(name="Not mine")
    await service.add_team_member_rows(crew.db, owner, mine.id, [crew.field.id])

    field_ids = set(
        await crew.db.scalars(select(Project.id).where(service.visible_projects_clause(field)))
    )
    owner_ids = set(
        await crew.db.scalars(select(Project.id).where(service.visible_projects_clause(owner)))
    )
    client_ids = set(
        await crew.db.scalars(
            select(Project.id).where(service.visible_projects_clause(await crew.ctx("client")))
        )
    )
    assert field_ids == {mine.id}
    assert len(owner_ids) == 2
    assert client_ids == set()


async def test_list_active_jobs_and_org_has_projects(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    field = await crew.ctx("field")
    assert await service.org_has_projects(crew.db, owner) is False
    early = await crew.create(name="Early", start_date="2027-01-01")
    late = await crew.create(name="Late", start_date="2027-05-01")
    undated = await crew.create(name="Undated")
    await crew.create(name="Pre-con")  # not in progress
    for project in (early, late, undated):
        await service.change_status(crew.db, owner, project.id, ProjectStatus.IN_PROGRESS)

    jobs = await service.list_active_jobs(crew.db, owner)
    assert [j.name for j in jobs] == ["Late", "Early", "Undated"]
    assert jobs[0].start_date == date(2027, 5, 1)
    assert [j.name for j in await service.list_active_jobs(crew.db, owner, limit=1)] == ["Late"]
    assert await service.list_active_jobs(crew.db, field) == []  # Field: not on any team
    assert await service.org_has_projects(crew.db, owner) is True
    assert await service.org_has_projects(crew.db, field) is True  # org-wide fact


async def test_team_row_helpers(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    project = await crew.create()
    added = await service.add_team_member_rows(
        crew.db, owner, project.id, [crew.field.id, crew.pm.id, crew.field.id, crew.owner.id]
    )
    assert set(added) == {crew.field.id, crew.pm.id}  # the owner (creator) was already there
    assert await service.add_team_member_rows(crew.db, owner, project.id, [crew.pm.id]) == []
    assert await service.is_team_member(crew.db, owner, project.id, crew.field.id)
    ids = await service.list_team_user_ids(crew.db, owner, project.id, lock=True)
    assert ids[0] == crew.owner.id
    assert set(ids) == {crew.owner.id, crew.field.id, crew.pm.id}
    assert await service.remove_team_member_row(crew.db, owner, project.id, crew.field.id)
    assert not await service.remove_team_member_row(crew.db, owner, project.id, crew.field.id)
    assert not await service.is_team_member(crew.db, owner, project.id, crew.field.id)
    out = await service.get_project(crew.db, owner, project.id)
    assert sorted(p.name for p in out.people.team) == ["Olive Owner", "Pat Manager"]
    await service.archive_project(crew.db, owner, project.id)
    with pytest.raises(NotFoundError):
        await service.add_team_member_rows(crew.db, owner, project.id, [crew.field.id])


async def test_team_rows_only_take_org_teammates(crew: Crew, settings: Settings) -> None:
    """Ids that aren't current builder-side members of the organization are ignored."""
    owner = await crew.ctx("owner")
    project = await crew.create()
    outsider = await make_user(crew.db, settings, name="Out Sider")
    await make_org(crew.db, outsider, name="Other")
    added = await service.add_team_member_rows(
        crew.db,
        owner,
        project.id,
        [outsider.id, crew.client_user.id, crew.sub_user.id, uuid4(), crew.field.id],
    )
    assert added == [crew.field.id]
    ids = await service.list_team_user_ids(crew.db, owner, project.id)
    assert set(ids) == {crew.owner.id, crew.field.id}
    assert await service.add_team_member_rows(crew.db, owner, project.id, [outsider.id]) == []
    assert not await service.is_team_member(crew.db, owner, project.id, outsider.id)
    out = await service.get_project(crew.db, owner, project.id)
    assert sorted(p.name for p in out.people.team) == ["Fran Field", "Olive Owner"]


async def test_other_org_ctx_cannot_see(crew: Crew, settings: Settings) -> None:
    project = await crew.create()

    outsider = await make_user(crew.db, settings)
    other = await make_org(crew.db, outsider, name="Other")
    ctx = await tenant_context(crew.db, outsider.id, other.id)
    with pytest.raises(NotFoundError):
        await service.require_visible_project(crew.db, ctx, project.id)
    with pytest.raises(NotFoundError):
        await service.get_project(crew.db, ctx, project.id)
    assert (await service.list_projects(crew.db, ctx)).items == []
    assert await service.list_active_jobs(crew.db, ctx) == []
