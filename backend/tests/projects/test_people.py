"""S1-009: project team and clients (AC1-AC7, AC9). Isolation (AC8) is in
`test_people_isolation.py` and the registry section `tests/tenancy/sections/projects_people.py`."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.errors import PermissionDeniedError
from app.core.permissions import DEFAULT_ROLE_PERMISSIONS, Perm, Role
from app.modules.audit.models import AuditLog
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactCreate
from app.modules.orgs import service as orgs
from app.modules.orgs.models import Membership
from app.modules.projects import service_people
from app.modules.projects.models import ProjectClient, ProjectTeamMember
from tests.helpers.client import ApiClient
from tests.projects.conftest import PROJECTS, Crew
from tests.tenancy.harness import app_routes


def people_url(project_id: UUID) -> str:
    return f"{PROJECTS}/{project_id}/people"


def team_url(project_id: UUID, user_id: UUID | None = None) -> str:
    base = f"{PROJECTS}/{project_id}/team"
    return base if user_id is None else f"{base}/{user_id}"


def clients_url(project_id: UUID, contact_id: UUID | None = None) -> str:
    base = f"{PROJECTS}/{project_id}/clients"
    return base if contact_id is None else f"{base}/{contact_id}"


async def make_contact(crew: Crew, type: str = "client", **fields: Any) -> UUID:
    body = {"type": type, "name": f"Contact {uuid4().hex[:6]}", **fields}
    out = await contacts.create_contact(
        crew.db, await crew.ctx("owner"), ContactCreate.model_validate(body)
    )
    return out.id


async def team_rows(crew: Crew, project_id: UUID) -> list[UUID]:
    return list(
        (
            await crew.db.scalars(
                select(ProjectTeamMember.user_id)
                .where(ProjectTeamMember.project_id == project_id)
                .order_by(ProjectTeamMember.created_at, ProjectTeamMember.id)
            )
        ).all()
    )


async def client_rows(crew: Crew, project_id: UUID) -> list[UUID]:
    return list(
        (
            await crew.db.scalars(
                select(ProjectClient.contact_id).where(ProjectClient.project_id == project_id)
            )
        ).all()
    )


async def audit_rows(crew: Crew, action: str, project_id: UUID) -> list[AuditLog]:
    return list(
        (
            await crew.db.scalars(
                select(AuditLog)
                .where(AuditLog.action == action, AuditLog.entity_id == project_id)
                .order_by(AuditLog.created_at)
            )
        ).all()
    )


async def add_team(c: ApiClient, project_id: UUID, *user_ids: UUID) -> Any:
    return await c.post(team_url(project_id), json={"user_ids": [str(u) for u in user_ids]})


# --- AC1: team add / remove ---------------------------------------------------------------------


async def test_add_team_members_shows_name_and_role(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("project_manager") as c:
        added = await add_team(c, project.id, crew.field.id, crew.office.id)
        read = await c.get(people_url(project.id))
    assert added.status_code == 200, added.text
    assert added.json() == read.json()
    team = {m["user_id"]: m for m in read.json()["team"]}
    assert team == {
        str(crew.owner.id): {
            "user_id": str(crew.owner.id),
            "name": "Olive Owner",
            "role": "owner",
            "is_former_member": False,
        },
        str(crew.field.id): {
            "user_id": str(crew.field.id),
            "name": "Fran Field",
            "role": "field",
            "is_former_member": False,
        },
        str(crew.office.id): {
            "user_id": str(crew.office.id),
            "name": "Oscar Office",
            "role": "office",
            "is_former_member": False,
        },
    }
    assert [m["name"] for m in read.json()["team"]] == ["Fran Field", "Olive Owner", "Oscar Office"]


async def test_add_team_members_idempotent(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        first = await add_team(c, project.id, crew.field.id)
        second = await add_team(c, project.id, crew.field.id, crew.owner.id)
    assert first.status_code == 200
    assert second.status_code == 200, second.text  # already on the project: no error
    assert sorted(await team_rows(crew, project.id)) == sorted([crew.owner.id, crew.field.id])
    added = await audit_rows(crew, "project.team_member_added", project.id)
    assert [row.metadata_["user_id"] for row in added] == [str(crew.field.id)]


async def test_remove_team_member(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.field.id)
        removed = await c.delete(team_url(project.id, crew.field.id))
        again = await c.delete(team_url(project.id, crew.field.id))
    assert removed.status_code == 200, removed.text
    assert [m["user_id"] for m in removed.json()["team"]] == [str(crew.owner.id)]
    assert await team_rows(crew, project.id) == [crew.owner.id]
    assert again.status_code == 404  # not on the team (any more)
    assert again.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("bad", ["client", "sub", "unknown"])
async def test_non_teammate_ids_422_and_nothing_saved(crew: Crew, bad: str) -> None:
    project = await crew.create()
    bad_id = uuid4() if bad == "unknown" else crew.user(bad).id
    async with await crew.client("owner") as c:
        response = await add_team(c, project.id, crew.field.id, bad_id)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "not_a_team_member"
    assert error["details"][0]["field"] == "body.user_ids.1"
    assert await team_rows(crew, project.id) == [crew.owner.id]  # field was not saved either
    assert await audit_rows(crew, "project.team_member_added", project.id) == []


async def test_removed_org_member_cannot_be_added(crew: Crew) -> None:
    project = await crew.create()
    membership = await crew.db.scalar(
        select(Membership.id).where(
            Membership.organization_id == crew.org_id, Membership.user_id == crew.field.id
        )
    )
    assert membership is not None
    await orgs.remove_member(crew.db, await crew.ctx("owner"), membership_id=membership)
    async with await crew.client("owner") as c:
        response = await add_team(c, project.id, crew.field.id)
    assert response.status_code == 422
    assert await team_rows(crew, project.id) == [crew.owner.id]


@pytest.mark.parametrize(
    "body",
    [
        {"user_ids": []},
        {"user_ids": "not-a-list"},
        {"user_ids": ["not-a-uuid"]},
        {"user_ids": [None]},
        {"user_ids": ["\u0000"]},
        {},
        "dup",
        "too-many",
    ],
)
async def test_add_team_bad_bodies_422(crew: Crew, body: Any) -> None:
    project = await crew.create()
    if body == "dup":
        body = {"user_ids": [str(crew.field.id), str(crew.field.id)]}
    elif body == "too-many":
        body = {"user_ids": [str(uuid4()) for _ in range(51)]}
    async with await crew.client("owner") as c:
        response = await c.post(team_url(project.id), json=body)
    assert response.status_code == 422, response.text
    assert await team_rows(crew, project.id) == [crew.owner.id]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/projects/not-a-uuid/people",
        "/api/v1/projects/{p}/team/not-a-uuid",
        "/api/v1/projects/{p}/clients/%00",
    ],
)
async def test_crafted_path_ids_422(crew: Crew, path: str) -> None:
    project = await crew.create()
    url = path.replace("{p}", str(project.id))
    async with await crew.client("owner") as c:
        response = await (c.get(url) if url.endswith("people") else c.delete(url))
    assert response.status_code == 422, response.text


# --- AC2: clients -------------------------------------------------------------------------------


async def test_add_client(crew: Crew) -> None:
    project = await crew.create()
    contact_id = await make_contact(
        crew, name="Hana Homeowner", company="Homeowner LLC", email="hana@example.com", phone="555"
    )
    async with await crew.client("project_manager") as c:
        response = await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
        again = await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
    assert response.status_code == 200, response.text
    assert response.json()["clients"] == [
        {
            "contact_id": str(contact_id),
            "display_name": "Hana Homeowner",
            "company": "Homeowner LLC",
            "email": "hana@example.com",
            "phone": "555",
            "is_archived": False,
        }
    ]
    assert again.status_code == 200  # linking again changes nothing
    assert await client_rows(crew, project.id) == [contact_id]
    assert len(await audit_rows(crew, "project.client_added", project.id)) == 1


async def test_contact_on_two_projects(crew: Crew) -> None:
    first = await crew.create(name="First")
    second = await crew.create(name="Second")
    contact_id = await make_contact(crew)
    async with await crew.client("owner") as c:
        for project in (first, second):
            r = await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
            assert r.status_code == 200, r.text
    assert await client_rows(crew, first.id) == [contact_id]
    assert await client_rows(crew, second.id) == [contact_id]


async def test_two_clients_on_project(crew: Crew) -> None:
    project = await crew.create()
    zed = await make_contact(crew, name="Zed Client")
    amy = await make_contact(crew, name="Amy Client")
    async with await crew.client("owner") as c:
        await c.post(clients_url(project.id), json={"contact_id": str(zed)})
        response = await c.post(clients_url(project.id), json={"contact_id": str(amy)})
    names = [cl["display_name"] for cl in response.json()["clients"]]
    assert names == ["Amy Client", "Zed Client"]


@pytest.mark.parametrize("contact_type", ["sub", "vendor"])
async def test_sub_or_vendor_contact_422(crew: Crew, contact_type: str) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew, type=contact_type, company="Trade Co")
    async with await crew.client("owner") as c:
        response = await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "contact_not_client"
    assert response.json()["error"]["details"][0]["field"] == "body.contact_id"
    assert await client_rows(crew, project.id) == []


async def test_archived_or_unknown_contact_cannot_be_added(crew: Crew) -> None:
    project = await crew.create()
    archived = await make_contact(crew)
    await contacts.archive_contact(crew.db, await crew.ctx("owner"), archived)
    async with await crew.client("owner") as c:
        archived_r = await c.post(clients_url(project.id), json={"contact_id": str(archived)})
        unknown_r = await c.post(clients_url(project.id), json={"contact_id": str(uuid4())})
        bad_r = await c.post(clients_url(project.id), json={"contact_id": "nope"})
    assert archived_r.status_code == 422
    assert archived_r.json()["error"]["code"] == "contact_archived"
    assert unknown_r.status_code == 404
    assert bad_r.status_code == 422
    assert await client_rows(crew, project.id) == []


async def test_remove_client(crew: Crew) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew)
    async with await crew.client("owner") as c:
        await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
        removed = await c.delete(clients_url(project.id, contact_id))
        again = await c.delete(clients_url(project.id, contact_id))
    assert removed.status_code == 200
    assert removed.json()["clients"] == []
    assert again.status_code == 404
    assert await client_rows(crew, project.id) == []
    # the contact itself stays
    summaries = await contacts.get_contact_summaries(crew.db, await crew.ctx("owner"), [contact_id])
    assert contact_id in summaries
    removed_audit = await audit_rows(crew, "project.client_removed", project.id)
    assert [r.metadata_ for r in removed_audit] == [{"contact_id": str(contact_id)}]


# --- AC3: Field visibility follows the team ------------------------------------------------------


async def test_field_gains_and_loses_visibility(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("field") as field:
        before = await field.get(PROJECTS)
        assert before.json()["items"] == []
        async with await crew.client("owner") as owner:
            assert (await add_team(owner, project.id, crew.field.id)).status_code == 200
            during = await field.get(PROJECTS)
            read = await field.get(f"{PROJECTS}/{project.id}")
            people = await field.get(people_url(project.id))
            removed = await owner.delete(team_url(project.id, crew.field.id))
            assert removed.status_code == 200
        after = await field.get(PROJECTS)
        read_after = await field.get(f"{PROJECTS}/{project.id}")
        people_after = await field.get(people_url(project.id))
    assert [p["id"] for p in during.json()["items"]] == [str(project.id)]
    assert read.status_code == 200
    assert people.status_code == 200
    assert after.json()["items"] == []
    assert read_after.status_code == 404
    assert people_after.status_code == 404


# --- AC4: project manager of record ------------------------------------------------------------


async def test_cannot_remove_last_manager(crew: Crew) -> None:
    project = await crew.create()  # owner is the only manager on the team
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.field.id, crew.office.id)
        response = await c.delete(team_url(project.id, crew.owner.id))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "last_project_manager"
    assert error["message"] == (
        "Add another Owner or Project Manager to this project before removing this person."
    )
    assert crew.owner.id in await team_rows(crew, project.id)
    assert await audit_rows(crew, "project.team_member_removed", project.id) == []


async def test_can_remove_when_another_pm_remains(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.pm.id)
        response = await c.delete(team_url(project.id, crew.owner.id))
    assert response.status_code == 200, response.text
    assert [m["user_id"] for m in response.json()["team"]] == [str(crew.pm.id)]
    # The owner still sees (and manages) every project without being on its team.
    async with await crew.client("owner") as c:
        assert (await c.get(people_url(project.id))).status_code == 200
        blocked = await c.delete(team_url(project.id, crew.pm.id))
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "last_project_manager"


async def test_former_member_does_not_count(crew: Crew) -> None:
    """A PM removed from the organization keeps a team row (shown as a former member), but it no
    longer counts as the project's manager."""
    project = await crew.create()
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.pm.id)
    membership = await crew.db.scalar(
        select(Membership.id).where(
            Membership.organization_id == crew.org_id, Membership.user_id == crew.pm.id
        )
    )
    assert membership is not None
    await orgs.remove_member(crew.db, await crew.ctx("owner"), membership_id=membership)
    # Team rows left behind by removals made before S1-015 (now they are deleted with the member).
    crew.db.add(
        ProjectTeamMember(organization_id=crew.org_id, project_id=project.id, user_id=crew.pm.id)
    )
    await crew.db.commit()
    async with await crew.client("owner") as c:
        people = await c.get(people_url(project.id))
        blocked = await c.delete(team_url(project.id, crew.owner.id))
        former_removed = await c.delete(team_url(project.id, crew.pm.id))
    former = [m for m in people.json()["team"] if m["user_id"] == str(crew.pm.id)]
    assert former == [
        {"user_id": str(crew.pm.id), "name": "Pat Manager", "role": None, "is_former_member": True}
    ]
    assert blocked.status_code == 422
    assert former_removed.status_code == 200  # former members can always be removed


async def test_field_member_does_not_count_as_manager(crew: Crew) -> None:
    project = await crew.create("project_manager")
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.field.id)
        blocked = await c.delete(team_url(project.id, crew.pm.id))
        field_removed = await c.delete(team_url(project.id, crew.field.id))
    assert blocked.status_code == 422
    assert field_removed.status_code == 200


# --- AC5: audit ---------------------------------------------------------------------------------


async def test_team_changes_audited(crew: Crew) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew)
    async with await crew.client("project_manager") as c:
        await add_team(c, project.id, crew.field.id)
        await c.delete(team_url(project.id, crew.field.id))
        await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
        await c.delete(clients_url(project.id, contact_id))
    expected = [
        ("project.team_member_added", {"user_id": str(crew.field.id)}),
        ("project.team_member_removed", {"user_id": str(crew.field.id)}),
        ("project.client_added", {"contact_id": str(contact_id)}),
        ("project.client_removed", {"contact_id": str(contact_id)}),
    ]
    for action, metadata in expected:
        rows = await audit_rows(crew, action, project.id)
        assert len(rows) == 1, action
        row = rows[0]
        assert row.actor_user_id == crew.pm.id
        assert row.organization_id == crew.org_id
        assert row.entity_type == "project"
        assert row.entity_id == project.id
        assert row.metadata_ == metadata


# --- AC6: permissions ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["office", "field"])
async def test_office_field_read_only_403_on_change(crew: Crew, role: str) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew)
    async with await crew.client("owner") as owner:
        await add_team(owner, project.id, crew.field.id)
        await owner.post(clients_url(project.id), json={"contact_id": str(contact_id)})
    async with await crew.client(role) as c:
        read = await c.get(people_url(project.id))
        responses = [
            await add_team(c, project.id, crew.office.id),
            await c.delete(team_url(project.id, crew.field.id)),
            await c.post(clients_url(project.id), json={"contact_id": str(contact_id)}),
            await c.delete(clients_url(project.id, contact_id)),
        ]
    assert read.status_code == 200
    assert [cl["contact_id"] for cl in read.json()["clients"]] == [str(contact_id)]
    for response in responses:
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "permission_denied"
    assert sorted(await team_rows(crew, project.id)) == sorted([crew.owner.id, crew.field.id])
    assert await client_rows(crew, project.id) == [contact_id]


async def test_field_can_read_people_of_assigned_project(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as owner:
        await add_team(owner, project.id, crew.field.id)
    async with await crew.client("field") as c:
        response = await c.get(people_url(project.id))
    assert response.status_code == 200
    assert {m["name"] for m in response.json()["team"]} == {"Olive Owner", "Fran Field"}


@pytest.mark.parametrize("role", ["client", "sub"])
async def test_client_and_sub_get_403_everywhere(crew: Crew, role: str) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew)
    async with await crew.client(role) as c:
        responses = [
            await c.get(people_url(project.id)),
            await add_team(c, project.id, crew.field.id),
            await c.delete(team_url(project.id, crew.owner.id)),
            await c.post(clients_url(project.id), json={"contact_id": str(contact_id)}),
            await c.delete(clients_url(project.id, contact_id)),
        ]
    for response in responses:
        assert response.status_code == 403, response.text
    assert await team_rows(crew, project.id) == [crew.owner.id]


async def test_service_rechecks_permissions(crew: Crew) -> None:
    project = await crew.create()
    office = await crew.ctx("office")
    with pytest.raises(PermissionDeniedError):
        await service_people.add_team_members(crew.db, office, project.id, [crew.field.id])
    with pytest.raises(PermissionDeniedError):
        await service_people.remove_team_member(crew.db, office, project.id, crew.owner.id)
    client_ctx = await crew.ctx("client")
    with pytest.raises(PermissionDeniedError):
        await service_people.get_people(crew.db, client_ctx, project.id)


# --- AC7: what Field sees about clients ----------------------------------------------------------


async def test_field_sees_only_name_and_phone_of_clients(crew: Crew) -> None:
    project = await crew.create(contract_value="50000.00")
    contact_id = await make_contact(
        crew,
        name="Hana Homeowner",
        company="Homeowner LLC",
        email="hana@example.com",
        phone="555-0100",
        address="9 Elm St",
        notes="Gate code 1234",
    )
    async with await crew.client("owner") as owner:
        await add_team(owner, project.id, crew.field.id)
        await owner.post(clients_url(project.id), json={"contact_id": str(contact_id)})
    async with await crew.client("field") as c:
        response = await c.get(people_url(project.id))
    assert response.json()["clients"] == [
        {
            "contact_id": str(contact_id),
            "display_name": "Hana Homeowner",
            "phone": "555-0100",
            "is_archived": False,
        }
    ]
    for secret in ("hana@example.com", "Homeowner LLC", "9 Elm St", "Gate code", "50000"):
        assert secret not in response.text


@pytest.mark.parametrize("role", ["owner", "project_manager", "office"])
async def test_builder_roles_see_full_client_details(crew: Crew, role: str) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew, company="Co", email="x@example.com", phone="1")
    async with await crew.client("owner") as owner:
        await owner.post(clients_url(project.id), json={"contact_id": str(contact_id)})
    async with await crew.client(role) as c:
        response = await c.get(people_url(project.id))
    (client,) = response.json()["clients"]
    assert client["email"] == "x@example.com"
    assert client["company"] == "Co"
    assert "contract_value" not in response.text


async def test_field_not_on_project_gets_404(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("field") as c:
        response = await c.get(people_url(project.id))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


PEOPLE_ROUTES = {
    ("GET", "/api/v1/projects/{project_id}/people"),
    ("POST", "/api/v1/projects/{project_id}/team"),
    ("DELETE", "/api/v1/projects/{project_id}/team/{user_id}"),
    ("POST", "/api/v1/projects/{project_id}/clients"),
    ("DELETE", "/api/v1/projects/{project_id}/clients/{contact_id}"),
}


def test_people_routes_need_builder_permissions(crew: Crew) -> None:
    """No people route is public or reachable with a portal permission: all five exist, each
    resolves the tenant through a project-permission dependency, and the Client and Sub roles
    hold no project permission (the 403s are proven in `test_client_and_sub_get_403_everywhere`)."""
    served = set(app_routes(crew.app))
    found = {(method, path) for method, path in PEOPLE_ROUTES if f"{method} {path}" in served}
    assert found == PEOPLE_ROUTES
    for role in (Role.CLIENT, Role.SUB):
        perms = DEFAULT_ROLE_PERMISSIONS[role]
        assert not perms & {
            Perm.PROJECTS_VIEW_ALL,
            Perm.PROJECTS_VIEW_ASSIGNED,
            Perm.PROJECTS_MANAGE,
            Perm.CONTACTS_MANAGE,
        }


# --- AC9: names on lists and detail --------------------------------------------------------------


async def test_archived_contact_name_still_shown(crew: Crew) -> None:
    project = await crew.create()
    contact_id = await make_contact(crew, name="Archie Archived")
    async with await crew.client("owner") as c:
        await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
        await contacts.archive_contact(crew.db, await crew.ctx("owner"), contact_id)
        people = await c.get(people_url(project.id))
        detail = await c.get(f"{PROJECTS}/{project.id}")
        listed = await c.get(PROJECTS)
    (client,) = people.json()["clients"]
    assert client["display_name"] == "Archie Archived"
    assert client["is_archived"] is True
    assert detail.json()["people"]["client_names"] == ["Archie Archived"]
    assert listed.json()["items"][0]["people"]["client_names"] == ["Archie Archived"]


async def test_list_summary_includes_clients_and_team(crew: Crew) -> None:
    project = await crew.create()
    other = await crew.create(name="Other")
    contact_id = await make_contact(crew, name="Hana Homeowner")
    async with await crew.client("owner") as c:
        await add_team(c, project.id, crew.field.id)
        await c.post(clients_url(project.id), json={"contact_id": str(contact_id)})
        listed = await c.get(PROJECTS)
    by_id = {p["id"]: p["people"] for p in listed.json()["items"]}
    assert by_id[str(project.id)]["client_names"] == ["Hana Homeowner"]
    assert [t["name"] for t in by_id[str(project.id)]["team"]] == ["Fran Field", "Olive Owner"]
    assert by_id[str(other.id)]["client_names"] == []


async def test_summary_reads_many_clients_in_chunks(
    crew: Crew, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More client links on one page than the contacts interface reads at once (500)."""
    project = await crew.create()
    owner = await crew.ctx("owner")
    for i in range(3):
        contact_id = await make_contact(crew, name=f"C{i:03d}")
        await service_people.add_client(crew.db, owner, project.id, contact_id)
    monkeypatch.setattr(service_people, "SUMMARY_CHUNK", 2)
    summaries = await service_people.summaries_for(crew.db, owner, [project.id])
    assert summaries[project.id].client_names == ["C000", "C001", "C002"]
    people = await service_people.get_people(crew.db, owner, project.id)
    assert [c.display_name for c in people.clients] == ["C000", "C001", "C002"]
