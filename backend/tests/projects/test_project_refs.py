"""S2-001: project read helpers for estimates (`get_project_refs`, `search_project_ids`,
`visible_project_ids_select`, `system_project_in_org`)."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import BusinessRuleError, PermissionDeniedError
from app.core.permissions import Perm
from app.modules.projects import service
from app.modules.projects.models import Project
from app.modules.projects.schemas import ProjectCreate, ProjectRefOut
from tests.factories import make_org, make_user, tenant_context
from tests.projects.conftest import Crew


async def test_refs_follow_visibility_and_flag_archived(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    office = await crew.ctx("office")
    field = await crew.ctx("field")
    mine = await crew.create(name="Mine", number="M-1")
    other = await crew.create(name="Other")
    gone = await crew.create(name="Gone")
    await service.add_team_member_rows(crew.db, owner, mine.id, [crew.field.id])
    await service.archive_project(crew.db, owner, gone.id)

    refs = await service.get_project_refs(crew.db, office, [mine.id, other.id, gone.id, uuid4()])
    assert refs[mine.id] == ProjectRefOut(id=mine.id, name="Mine", number="M-1", archived=False)
    assert refs[gone.id].archived is True
    assert set(refs) == {mine.id, other.id, gone.id}
    assert await service.get_project_refs(crew.db, office, []) == {}

    # A Field user holds neither leads.manage nor financials.view: denied outright.
    with pytest.raises(PermissionDeniedError):
        await service.get_project_refs(crew.db, field, [mine.id])


async def test_refs_hide_projects_the_caller_cannot_see(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    mine = await crew.create(name="Mine")
    other = await crew.create(name="Other")
    await service.add_team_member_rows(crew.db, owner, mine.id, [crew.field.id])
    # A Field-only custom context that also holds financials.view: sees only assigned projects.
    field = await crew.ctx("field")
    custom = replace(field, permissions=field.permissions | {Perm.FINANCIALS_VIEW.value})
    refs = await service.get_project_refs(crew.db, custom, [mine.id, other.id])
    assert set(refs) == {mine.id}
    assert set(await service.search_project_ids(crew.db, custom, "e")) == {mine.id}


async def test_foreign_projects_are_absent(crew: Crew, settings: Settings) -> None:
    owner = await crew.ctx("owner")
    mine = await crew.create(name="Mine")
    stranger = await make_user(crew.db, settings, name="Stranger")
    other_org = await make_org(crew.db, stranger)

    other_ctx = await tenant_context(crew.db, stranger.id, other_org.id)
    theirs = await service.create_project(crew.db, other_ctx, ProjectCreate(name="Theirs"))
    assert set(await service.get_project_refs(crew.db, owner, [mine.id, theirs.id])) == {mine.id}
    assert await service.search_project_ids(crew.db, owner, "Theirs") == []


async def test_search_project_ids(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    kitchen = await crew.create(name="Kitchen remodel")
    old = await crew.create(name="Old kitchen")
    await service.archive_project(crew.db, owner, old.id)
    await crew.create(name="Deck")
    assert set(await service.search_project_ids(crew.db, owner, "KITCHEN")) == {kitchen.id, old.id}
    assert await service.search_project_ids(crew.db, owner, " ") == []
    assert await service.search_project_ids(crew.db, owner, "100%") == []
    assert len(await service.search_project_ids(crew.db, owner, "kitchen", limit=1)) == 1
    with pytest.raises(BusinessRuleError):
        await service.search_project_ids(crew.db, owner, "a\x00b")


async def test_visible_project_ids_select_embeds_in_a_query(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    field = await crew.ctx("field")
    mine = await crew.create(name="Mine")
    other = await crew.create(name="Other")
    gone = await crew.create(name="Gone")
    await service.add_team_member_rows(crew.db, owner, mine.id, [crew.field.id])
    await service.archive_project(crew.db, owner, gone.id)

    async def names(ctx: object, **kw: bool) -> set[str]:
        sel = service.visible_project_ids_select(ctx, **kw)  # type: ignore[arg-type]
        return set(await crew.db.scalars(select(Project.name).where(Project.id.in_(sel))))

    assert await names(owner) == {"Mine", "Other"}
    assert await names(owner, include_archived=True) == {"Mine", "Other", "Gone"}
    assert await names(field) == {"Mine"}
    assert other.id


async def test_system_project_in_org(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    mine = await crew.create(name="Mine")
    gone = await crew.create(name="Gone")
    await service.archive_project(crew.db, owner, gone.id)
    assert await service.system_project_in_org(
        crew.db, organization_id=crew.org_id, project_id=mine.id
    )
    assert not await service.system_project_in_org(
        crew.db, organization_id=uuid4(), project_id=mine.id
    )
    assert not await service.system_project_in_org(
        crew.db, organization_id=crew.org_id, project_id=gone.id
    )
    assert not await service.system_project_in_org(
        crew.db, organization_id=crew.org_id, project_id=uuid4()
    )


async def test_ref_helpers_accept_proposals_view_when_defined(
    crew: Crew, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await crew.ctx("owner")
    mine = await crew.create(name="Mine")
    only = replace(owner, permissions=frozenset({"proposals.view", Perm.PROJECTS_VIEW_ALL.value}))
    with pytest.raises(PermissionDeniedError):
        await service.get_project_refs(crew.db, only, [mine.id])
    stand_in = SimpleNamespace(value="proposals.view")
    monkeypatch.setattr(service, "_REF_READ_PERMS", (*service._REF_READ_PERMS, stand_in))
    assert mine.id in await service.get_project_refs(crew.db, only, [mine.id])
