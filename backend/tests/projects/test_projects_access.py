"""S1-008 AC8 (who sees and who changes which project) and AC9 (no financial fields for roles
without `financials.view`)."""

import pytest
from sqlalchemy import select

from app.core.errors import NotFoundError, PermissionDeniedError
from app.modules.projects import service
from app.modules.projects.models import ProjectStatus, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate, ProjectUpdate
from tests.projects.conftest import PROJECTS, Crew


@pytest.mark.parametrize("role", ["owner", "project_manager", "office"])
async def test_view_all_roles_see_every_project(crew: Crew, role: str) -> None:
    mine = await crew.create("owner", name="Owner job")
    other = await crew.create("project_manager", name="PM job")
    async with await crew.client(role) as c:
        listed = await c.get(PROJECTS)
        read = await c.get(f"{PROJECTS}/{mine.id}")
    assert {p["id"] for p in listed.json()["items"]} == {str(mine.id), str(other.id)}
    assert read.status_code == 200


async def test_field_sees_only_team_projects(crew: Crew) -> None:
    assigned = await crew.create(name="Assigned")
    hidden = await crew.create(name="Hidden")
    owner_ctx = await crew.ctx("owner")
    await service.add_team_member_rows(crew.db, owner_ctx, assigned.id, [crew.field.id])
    async with await crew.client("field") as c:
        listed = await c.get(PROJECTS)
        read = await c.get(f"{PROJECTS}/{assigned.id}")
        other = await c.get(f"{PROJECTS}/{hidden.id}")
        searched = await c.get(PROJECTS, params={"q": "hidden"})
    assert [p["id"] for p in listed.json()["items"]] == [str(assigned.id)]
    assert read.status_code == 200
    assert other.status_code == 404  # not 403: existence is not revealed
    assert other.json()["error"]["code"] == "not_found"
    assert searched.json()["items"] == []


async def test_field_with_no_assignments_gets_empty_list(crew: Crew) -> None:
    await crew.create()
    async with await crew.client("field") as c:
        listed = await c.get(PROJECTS)
    assert listed.status_code == 200
    assert listed.json() == {"items": [], "next_cursor": None}


async def test_creator_added_to_team(crew: Crew) -> None:
    project = await crew.create("project_manager")
    members = (
        await crew.db.scalars(
            select(ProjectTeamMember).where(ProjectTeamMember.project_id == project.id)
        )
    ).all()
    assert [(m.user_id, m.added_by_user_id, m.organization_id) for m in members] == [
        (crew.pm.id, crew.pm.id, crew.org_id)
    ]
    assert [p.id for p in project.people.team] == [crew.pm.id]


@pytest.mark.parametrize("role", ["office", "field"])
async def test_office_and_field_writes_403(crew: Crew, role: str) -> None:
    project = await crew.create()
    owner_ctx = await crew.ctx("owner")
    await service.add_team_member_rows(crew.db, owner_ctx, project.id, [crew.user(role).id])
    async with await crew.client(role) as c:
        url = f"{PROJECTS}/{project.id}"
        responses = [
            await c.post(PROJECTS, json={"name": "Nope"}),
            await c.patch(url, json={"name": "Nope"}),
            await c.post(f"{url}/status", json={"status": "closed"}),
            await c.delete(url),
        ]
        still = await c.get(url)
    for response in responses:
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "permission_denied"
    assert still.json()["name"] == "Kitchen remodel"
    assert still.json()["status"] == "pre_construction"

    ctx = await crew.ctx(role)  # the service checks too
    with pytest.raises(PermissionDeniedError):
        await service.create_project(crew.db, ctx, ProjectCreate(name="Nope"))
    with pytest.raises(PermissionDeniedError):
        await service.update_project(crew.db, ctx, project.id, ProjectUpdate(name="Nope"))
    with pytest.raises(PermissionDeniedError):
        await service.change_status(crew.db, ctx, project.id, ProjectStatus.CLOSED)
    with pytest.raises(PermissionDeniedError):
        await service.archive_project(crew.db, ctx, project.id)


async def test_write_permission_checked_before_lookup(crew: Crew) -> None:
    """Field on an unknown project: 403 for writes (permission first), 404 for reads."""
    async with await crew.client("field") as c:
        url = f"{PROJECTS}/00000000-0000-7000-8000-000000000000"
        assert (await c.patch(url, json={"name": "x"})).status_code == 403
        assert (await c.get(url)).status_code == 404


@pytest.mark.parametrize("role", ["client", "sub"])
async def test_portal_roles_get_403(crew: Crew, role: str) -> None:
    project = await crew.create()
    async with await crew.client(role) as c:
        assert (await c.get(PROJECTS)).status_code == 403
        assert (await c.get(f"{PROJECTS}/{project.id}")).status_code == 403
    ctx = await crew.ctx(role)
    with pytest.raises(PermissionDeniedError):
        await service.list_projects(crew.db, ctx)
    with pytest.raises(NotFoundError):  # the cross-module check never reveals anything
        await service.require_visible_project(crew.db, ctx, project.id)


async def test_anonymous_401(crew: Crew) -> None:
    from tests.helpers.client import ApiClient

    async with ApiClient(crew.app) as c:
        response = await c.get(PROJECTS, headers={"X-Organization-Id": str(crew.org_id)})
    assert response.status_code == 401


async def test_create_and_patch_require_csrf(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        c.auto_csrf = False
        created = await c.post(PROJECTS, json={"name": "No token"})
        patched = await c.patch(f"{PROJECTS}/{project.id}", json={"name": "No token"})
    assert created.status_code == 403
    assert created.json()["error"]["code"] == "csrf_failed"
    assert patched.status_code == 403


# --- AC9 ----------------------------------------------------------------------------------------


async def test_field_response_has_no_contract_value_key(crew: Crew) -> None:
    project = await crew.create(contract_value="123456.78", contract_type="fixed_price")
    owner_ctx = await crew.ctx("owner")
    await service.add_team_member_rows(crew.db, owner_ctx, project.id, [crew.field.id])
    async with await crew.client("field") as c:
        read = await c.get(f"{PROJECTS}/{project.id}")
        listed = await c.get(PROJECTS)
    assert read.status_code == 200
    assert "contract_value" not in read.json()
    assert "123456" not in read.text
    item = listed.json()["items"][0]
    assert "contract_value" not in item
    assert "123456" not in listed.text
    # Non-financial fields are still all there.
    assert {"id", "number", "name", "address", "contract_type", "status", "people"} <= set(item)

    for role in ("owner", "project_manager", "office"):
        async with await crew.client(role) as c:
            assert (await c.get(f"{PROJECTS}/{project.id}")).json()["contract_value"] == (
                "123456.78"
            )
    # The service object for Field leaves the field unset too.
    field_out = await service.get_project(crew.db, await crew.ctx("field"), project.id)
    assert "contract_value" not in field_out.model_fields_set


async def test_status_change_response_hides_money_for_roles_without_financials(
    crew: Crew,
) -> None:
    """A custom role with projects.manage but no financials.view: writes work, money stays
    hidden, and it can't set a contract value."""
    from dataclasses import replace

    project = await crew.create(contract_value="10.00")
    pm_ctx = await crew.ctx("project_manager")
    no_money = replace(pm_ctx, permissions=pm_ctx.permissions - {"financials.view"})
    out = await service.change_status(crew.db, no_money, project.id, ProjectStatus.WARRANTY)
    assert "contract_value" not in out.model_dump(exclude_unset=True)
    with pytest.raises(PermissionDeniedError):
        await service.update_project(
            crew.db, no_money, project.id, ProjectUpdate.model_validate({"contract_value": "1"})
        )
    with pytest.raises(PermissionDeniedError):
        await service.create_project(
            crew.db, no_money, ProjectCreate.model_validate({"name": "x", "contract_value": "1"})
        )
