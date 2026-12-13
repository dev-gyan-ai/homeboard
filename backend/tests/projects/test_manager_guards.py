"""S1-015: project manager and membership guards (AC1-AC4, AC7).

AC1/AC2: a role change or removal that would leave a project without an Owner or Project
Manager is a 409 `sole_project_manager` listing the projects. AC3 (two sessions) is in
`test_manager_guards_concurrency.py`. AC4: removal also clears the person's project teams, and a
member invited back starts with none."""

from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.schemas import UserOut
from app.modules.orgs import service as orgs
from app.modules.orgs.models import Membership
from app.modules.orgs.service import SoleProjectManagerError
from app.modules.projects import service
from app.modules.projects.models import ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.projects.conftest import PROJECTS, Crew


async def membership_of(crew: Crew, user: UserOut) -> UUID:
    found = await crew.db.scalar(
        select(Membership.id).where(
            Membership.organization_id == crew.org_id, Membership.user_id == user.id
        )
    )
    assert found is not None
    return found


async def teams_of(crew: Crew, user: UserOut) -> int:
    return int(
        await crew.db.scalar(
            select(func.count()).where(
                ProjectTeamMember.organization_id == crew.org_id,
                ProjectTeamMember.user_id == user.id,
            )
        )
        or 0
    )


async def audit_count(crew: Crew, action: str) -> int:
    return int(
        await crew.db.scalar(
            select(func.count()).where(
                AuditLog.organization_id == crew.org_id, AuditLog.action == action
            )
        )
        or 0
    )


async def role_of(crew: Crew, user: UserOut) -> str:
    role = await crew.db.scalar(
        select(Membership.role).where(
            Membership.organization_id == crew.org_id, Membership.user_id == user.id
        )
    )
    assert role is not None
    return str(role)


# --- AC1: role change --------------------------------------------------------------------------


async def test_demoting_sole_manager_is_409_with_project_list(crew: Crew) -> None:
    kitchen = await crew.create("project_manager", name="Kitchen")
    bath = await crew.create("project_manager", name="Bath")
    shared = await crew.create("owner", name="Shared")  # owner on the team, not the PM
    ctx = await crew.ctx("owner")
    pm_membership = await membership_of(crew, crew.pm)

    with pytest.raises(SoleProjectManagerError) as exc:
        await orgs.change_member_role(crew.db, ctx, membership_id=pm_membership, role=Role.FIELD)

    assert exc.value.status_code == 409
    assert exc.value.code == "sole_project_manager"
    assert exc.value.details is not None
    listed = {d.field: d.message for d in exc.value.details}
    assert listed == {str(kitchen.id): "Kitchen", str(bath.id): "Bath"}
    assert str(shared.id) not in listed
    assert await role_of(crew, crew.pm) == "project_manager"
    assert await audit_count(crew, "membership.role_changed") == 0


async def test_demoting_sole_manager_is_409_over_http_shape(crew: Crew) -> None:
    """The envelope the member screens read: code, message and one detail per project."""
    from app.core.errors import AppError

    project = await crew.create("project_manager", name="Garage")
    ctx = await crew.ctx("owner")
    with pytest.raises(AppError) as exc:
        await orgs.change_member_role(
            crew.db, ctx, membership_id=await membership_of(crew, crew.pm), role=Role.OFFICE
        )
    assert exc.value.status_code == 409
    assert [(d.field, d.message, d.code) for d in exc.value.details or []] == [
        (str(project.id), "Garage", "sole_project_manager")
    ]


async def test_demotion_allowed_when_another_manager_is_on_the_team(crew: Crew) -> None:
    project = await crew.create("project_manager")
    await service.add_team_member_rows(
        crew.db, await crew.ctx("owner"), project.id, [crew.owner.id]
    )
    await orgs.change_member_role(
        crew.db,
        await crew.ctx("owner"),
        membership_id=await membership_of(crew, crew.pm),
        role=Role.FIELD,
    )
    assert await role_of(crew, crew.pm) == "field"
    assert await audit_count(crew, "membership.role_changed") == 1


async def test_other_member_who_is_not_a_manager_does_not_count(crew: Crew) -> None:
    project = await crew.create("project_manager")
    await service.add_team_member_rows(
        crew.db, await crew.ctx("owner"), project.id, [crew.field.id, crew.office.id]
    )
    with pytest.raises(SoleProjectManagerError):
        await orgs.change_member_role(
            crew.db,
            await crew.ctx("owner"),
            membership_id=await membership_of(crew, crew.pm),
            role=Role.OFFICE,
        )


@pytest.mark.parametrize("new_role", [Role.OWNER, Role.PROJECT_MANAGER])
async def test_staying_a_manager_is_never_blocked(crew: Crew, new_role: Role) -> None:
    await crew.create("project_manager")
    await orgs.change_member_role(
        crew.db,
        await crew.ctx("owner"),
        membership_id=await membership_of(crew, crew.pm),
        role=new_role,
    )
    assert await role_of(crew, crew.pm) == new_role.value


async def test_non_manager_role_change_is_not_checked(crew: Crew) -> None:
    project = await crew.create("owner")
    await service.add_team_member_rows(
        crew.db, await crew.ctx("owner"), project.id, [crew.field.id]
    )
    await orgs.change_member_role(
        crew.db,
        await crew.ctx("owner"),
        membership_id=await membership_of(crew, crew.field),
        role=Role.OFFICE,
    )
    assert await role_of(crew, crew.field) == "office"


async def test_archived_projects_are_not_listed(crew: Crew) -> None:
    live = await crew.create("project_manager", name="Live")
    old = await crew.create("project_manager", name="Old")
    await service.archive_project(crew.db, await crew.ctx("owner"), old.id)
    with pytest.raises(SoleProjectManagerError) as exc:
        await orgs.change_member_role(
            crew.db,
            await crew.ctx("owner"),
            membership_id=await membership_of(crew, crew.pm),
            role=Role.OFFICE,
        )
    assert [d.field for d in exc.value.details or []] == [str(live.id)]


# --- AC2: removal ------------------------------------------------------------------------------


async def test_removing_sole_manager_is_409_and_nothing_changes(crew: Crew) -> None:
    project = await crew.create("project_manager", name="Deck")
    membership_id = await membership_of(crew, crew.pm)
    with pytest.raises(SoleProjectManagerError) as exc:
        await orgs.remove_member(crew.db, await crew.ctx("owner"), membership_id=membership_id)
    assert [d.field for d in exc.value.details or []] == [str(project.id)]
    assert await crew.db.get(Membership, membership_id) is not None
    assert await teams_of(crew, crew.pm) == 1
    assert await audit_count(crew, "membership.removed") == 0


# --- AC4: removal clears the teams -------------------------------------------------------------


async def test_removal_deletes_team_rows_and_audits_the_count(crew: Crew) -> None:
    p1 = await crew.create("owner", name="One")
    p2 = await crew.create("owner", name="Two")
    ctx = await crew.ctx("owner")
    for project in (p1, p2):
        await service.add_team_member_rows(crew.db, ctx, project.id, [crew.field.id])
    archived = await crew.create("owner", name="Archived")
    await service.add_team_member_rows(crew.db, ctx, archived.id, [crew.field.id])
    await service.archive_project(crew.db, ctx, archived.id)
    assert await teams_of(crew, crew.field) == 3

    await orgs.remove_member(crew.db, ctx, membership_id=await membership_of(crew, crew.field))

    assert await teams_of(crew, crew.field) == 0
    row = (
        await crew.db.execute(select(AuditLog).where(AuditLog.action == "membership.removed"))
    ).scalar_one()
    assert row.actor_user_id == crew.owner.id
    assert row.metadata_ == {
        "user_id": str(crew.field.id),
        "role": "field",
        "project_teams_left": 3,
    }


async def test_removal_leaves_other_people_on_the_team(crew: Crew) -> None:
    project = await crew.create("owner")
    ctx = await crew.ctx("owner")
    await service.add_team_member_rows(crew.db, ctx, project.id, [crew.field.id, crew.office.id])
    await orgs.remove_member(crew.db, ctx, membership_id=await membership_of(crew, crew.field))
    assert await teams_of(crew, crew.office) == 1
    assert await teams_of(crew, crew.owner) == 1


async def test_reinvited_field_user_starts_with_no_projects(crew: Crew) -> None:
    project = await crew.create("owner")
    ctx = await crew.ctx("owner")
    await service.add_team_member_rows(crew.db, ctx, project.id, [crew.field.id])
    async with await crew.client("field") as c:
        assert (await c.get(f"{PROJECTS}/{project.id}")).status_code == 200

    await orgs.remove_member(crew.db, ctx, membership_id=await membership_of(crew, crew.field))
    await add_member(crew.db, crew.org_id, crew.field, Role.FIELD)  # invited back

    assert await teams_of(crew, crew.field) == 0
    async with await crew.client("field") as c:
        assert (await c.get(f"{PROJECTS}/{project.id}")).status_code == 404
        listing = await c.get(PROJECTS)
        assert listing.status_code == 200
        assert listing.json()["items"] == []


async def test_creating_a_membership_deletes_stale_team_rows(crew: Crew) -> None:
    """Safeguard: a team row left for a removed person (a removal made before S1-015, or a lost
    race) is deleted when their membership is created again."""
    project = await crew.create("owner")
    ctx = await crew.ctx("owner")
    await orgs.remove_member(crew.db, ctx, membership_id=await membership_of(crew, crew.field))
    crew.db.add(
        ProjectTeamMember(organization_id=crew.org_id, project_id=project.id, user_id=crew.field.id)
    )
    await crew.db.commit()
    assert await teams_of(crew, crew.field) == 1

    await add_member(crew.db, crew.org_id, crew.field, Role.FIELD)

    assert await teams_of(crew, crew.field) == 0
    async with await crew.client("field") as c:
        assert (await c.get(f"{PROJECTS}/{project.id}")).status_code == 404


# --- AC7: tenancy ------------------------------------------------------------------------------


async def test_409_lists_only_this_organizations_projects(crew: Crew, settings: Settings) -> None:
    mine = await crew.create("project_manager", name="Mine")
    # The same person is also the only manager of a project in another organization.
    other_owner = await make_user(crew.db, settings)
    other_org = await make_org(crew.db, other_owner, name="Other Co")
    await add_member(crew.db, other_org.id, crew.pm, Role.PROJECT_MANAGER)
    other_ctx = await tenant_context(crew.db, crew.pm.id, other_org.id)
    theirs = await service.create_project(crew.db, other_ctx, ProjectCreate(name="Theirs"))

    with pytest.raises(SoleProjectManagerError) as exc:
        await orgs.change_member_role(
            crew.db,
            await crew.ctx("owner"),
            membership_id=await membership_of(crew, crew.pm),
            role=Role.OFFICE,
        )
    assert [d.field for d in exc.value.details or []] == [str(mine.id)]
    assert str(theirs.id) not in str(exc.value.details)

    # And removing them here never touches the other organization's team rows.
    await service.add_team_member_rows(crew.db, await crew.ctx("owner"), mine.id, [crew.owner.id])
    await orgs.remove_member(
        crew.db, await crew.ctx("owner"), membership_id=await membership_of(crew, crew.pm)
    )
    left = await crew.db.scalar(
        select(func.count()).where(
            ProjectTeamMember.organization_id == other_org.id,
            ProjectTeamMember.user_id == crew.pm.id,
        )
    )
    assert left == 1
