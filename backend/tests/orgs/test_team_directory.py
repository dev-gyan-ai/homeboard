"""S1-001 AC6, AC7, AC9: the team directory (`GET /api/v1/organizations/current/members`) and the
`list_team_members` / `get_team_member` / `get_display_names` services."""

import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.modules.audit import service as audit
from app.modules.orgs import service
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

URL = "/api/v1/organizations/current/members"


async def test_lists_members_sorted_without_email(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC6: id (membership), user id, name and role of each member, sorted by name
    (case-insensitive); never email or password data."""
    owner = await make_user(db_session, settings, name="Morgan Owner")
    pm = await make_user(db_session, settings, name="alex PM")
    field = await make_user(db_session, settings, name="Zoe Field")
    office = await make_user(db_session, settings, name="Beth Office")
    unnamed = await make_user(db_session, settings, name="   ")
    org = await make_org(db_session, owner)
    pm_id = await add_member(db_session, org.id, pm, Role.PROJECT_MANAGER)
    field_id = await add_member(db_session, org.id, field, Role.FIELD)
    office_id = await add_member(db_session, org.id, office, Role.OFFICE)
    unnamed_id = await add_member(db_session, org.id, unnamed, Role.FIELD)

    async with await signed_in_client(app, db_session, field.id, org_id=org.id) as c:
        response = await c.get(URL)
    assert response.status_code == 200
    body = response.json()
    owner_ctx = await tenant_context(db_session, owner.id, org.id)
    assert body == [
        {"id": str(pm_id), "user_id": str(pm.id), "name": "alex PM", "role": "project_manager"},
        {"id": str(office_id), "user_id": str(office.id), "name": "Beth Office", "role": "office"},
        {
            "id": str(owner_ctx.membership_id),
            "user_id": str(owner.id),
            "name": "Morgan Owner",
            "role": "owner",
        },
        {
            "id": str(unnamed_id),
            "user_id": str(unnamed.id),
            "name": "Unnamed teammate",
            "role": "field",
        },
        {"id": str(field_id), "user_id": str(field.id), "name": "Zoe Field", "role": "field"},
    ]
    assert "@" not in response.text
    for item in body:
        assert set(item) == {"id", "user_id", "name", "role"}


async def test_excludes_client_and_sub_roles(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings, name="Owner")
    client_user = await make_user(db_session, settings, name="Client")
    sub_user = await make_user(db_session, settings, name="Sub")
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, client_user, Role.CLIENT)
    await add_member(db_session, org.id, sub_user, Role.SUB)
    ctx = await tenant_context(db_session, owner.id, org.id)

    members = await service.list_team_members(db_session, ctx)
    assert [m.user_id for m in members] == [owner.id]
    assert await service.get_team_member(db_session, ctx, client_user.id) is None
    assert await service.get_team_member(db_session, ctx, sub_user.id) is None


@pytest.mark.parametrize("role", [Role.CLIENT, Role.SUB])
async def test_client_and_sub_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    """AC7: portal roles are members (so not 404) but have no app access."""
    owner = await make_user(db_session, settings)
    portal = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, portal, role)
    async with await signed_in_client(app, db_session, portal.id, org_id=org.id) as c:
        response = await c.get(URL)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"

    ctx = await tenant_context(db_session, portal.id, org.id)
    with pytest.raises(PermissionDeniedError):  # the service checks too
        await service.list_team_members(db_session, ctx)
    with pytest.raises(PermissionDeniedError):
        await service.get_team_member(db_session, ctx, owner.id)


async def test_non_member_404(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    """AC7: a signed-in user of another organization asking for this one gets 404, and no
    member data."""
    owner = await make_user(db_session, settings, name="Secret Owner")
    outsider = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await make_org(db_session, outsider, name="Outsider Co")
    async with await signed_in_client(app, db_session, outsider.id, org_id=org.id) as c:
        response = await c.get(URL)
        unknown = await c.get(URL, headers={"X-Organization-Id": str(uuid.uuid4())})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "Secret Owner" not in response.text
    assert str(owner.id) not in response.text
    assert unknown.status_code == 404


async def test_anonymous_401(client: ApiClient) -> None:
    response = await client.get(URL, headers={"X-Organization-Id": str(uuid.uuid4())})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_other_org_members_never_listed(db_session: AsyncSession, settings: Settings) -> None:
    """AC7 (service level; the API level runs in the tenancy suite as `membership-list-api`)."""
    a_owner = await make_user(db_session, settings, name="A Owner")
    b_owner = await make_user(db_session, settings, name="B Owner")
    org_a = await make_org(db_session, a_owner, name="A")
    org_b = await make_org(db_session, b_owner, name="B")
    shared = await make_user(db_session, settings, name="In Both")
    await add_member(db_session, org_a.id, shared, Role.FIELD)
    await add_member(db_session, org_b.id, shared, Role.OFFICE)
    ctx = await tenant_context(db_session, a_owner.id, org_a.id)

    members = await service.list_team_members(db_session, ctx)
    assert {m.user_id for m in members} == {a_owner.id, shared.id}
    assert {m.role for m in members if m.user_id == shared.id} == {Role.FIELD}
    assert await service.get_team_member(db_session, ctx, b_owner.id) is None


async def test_single_member_org(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC9: an organization with only its owner returns a list of one."""
    owner = await make_user(db_session, settings, name="Solo")
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.get(URL)
    assert response.status_code == 200
    assert [(m["user_id"], m["name"], m["role"]) for m in response.json()] == [
        (str(owner.id), "Solo", "owner")
    ]


async def test_removed_member_not_listed(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC9: a removed member drops out of the list and of `get_team_member`; their name stays
    resolvable for history through `get_display_names`."""
    owner = await make_user(db_session, settings, name="Owner")
    leaver = await make_user(db_session, settings, name="Leaver")
    org = await make_org(db_session, owner)
    leaver_membership = await add_member(db_session, org.id, leaver, Role.FIELD)
    ctx = await tenant_context(db_session, owner.id, org.id)
    assert await service.get_team_member(db_session, ctx, leaver.id) is not None

    await service.remove_member(db_session, ctx, membership_id=leaver_membership)

    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.get(URL)
    assert [m["user_id"] for m in response.json()] == [str(owner.id)]
    assert await service.get_team_member(db_session, ctx, leaver.id) is None
    assert await service.get_display_names(db_session, ctx, [leaver.id, uuid.uuid4()]) == {
        leaver.id: "Leaver"
    }


async def test_get_team_member_returns_one(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings, name="Owner")
    pm = await make_user(db_session, settings, name="Pat")
    org = await make_org(db_session, owner)
    membership_id = await add_member(db_session, org.id, pm, Role.PROJECT_MANAGER)
    ctx = await tenant_context(db_session, owner.id, org.id)
    member = await service.get_team_member(db_session, ctx, pm.id)
    assert member is not None
    assert (member.id, member.user_id, member.name, member.role) == (
        membership_id,
        pm.id,
        "Pat",
        Role.PROJECT_MANAGER,
    )
    assert await service.get_team_member(db_session, ctx, uuid.uuid4()) is None


async def test_display_names_empty_and_unnamed(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings, name="")
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    assert await service.get_display_names(db_session, ctx, []) == {}
    assert await service.get_display_names(db_session, ctx, [owner.id]) == {
        owner.id: "Unnamed teammate"
    }


@pytest.mark.parametrize("header", ["not-a-uuid", "\u00b2".encode("latin-1") * 32, "x" * 5000])
async def test_bad_org_header_is_404_not_500(
    app: FastAPI, db_session: AsyncSession, settings: Settings, header: str | bytes
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.get(URL, headers={"X-Organization-Id": header})
    assert response.status_code == 404


async def test_display_names_are_org_scoped(db_session: AsyncSession, settings: Settings) -> None:
    """Review A1: names only for users tied to this organization (a current member of any role,
    or someone its audit trail names); another organization's user stays hidden even when the
    caller passes their id, and so does a user who only acted in the other organization."""
    owner = await make_user(db_session, settings, name="Owner")
    client_user = await make_user(db_session, settings, name="Client Carla")
    former_actor = await make_user(db_session, settings, name="Former Actor")
    outsider = await make_user(db_session, settings, name="Outsider Olga")
    org = await make_org(db_session, owner)
    other_org = await make_org(db_session, outsider)
    await add_member(db_session, org.id, client_user, Role.CLIENT)
    # A former teammate whose membership row is gone but who acted in this organization.
    await audit.record(
        db_session, action="lead.created", actor_user_id=former_actor.id, organization_id=org.id
    )
    # The outsider is active (and audited) only in the other organization.
    await audit.record(
        db_session, action="lead.created", actor_user_id=outsider.id, organization_id=other_org.id
    )
    await db_session.commit()
    ctx = await tenant_context(db_session, owner.id, org.id)

    names = await service.get_display_names(
        db_session, ctx, [owner.id, client_user.id, former_actor.id, outsider.id, uuid.uuid4()]
    )
    assert names == {
        owner.id: "Owner",
        client_user.id: "Client Carla",
        former_actor.id: "Former Actor",
    }
    other_ctx = await tenant_context(db_session, outsider.id, other_org.id)
    assert await service.get_display_names(db_session, other_ctx, [owner.id, outsider.id]) == {
        outsider.id: "Outsider Olga"
    }


async def test_display_names_of_member_removed_from_another_org_stay_hidden(
    db_session: AsyncSession, settings: Settings
) -> None:
    """A `membership.removed` row only vouches for its own organization."""
    owner = await make_user(db_session, settings, name="Owner")
    other_owner = await make_user(db_session, settings, name="Other Owner")
    leaver = await make_user(db_session, settings, name="Left Elsewhere")
    org = await make_org(db_session, owner)
    other_org = await make_org(db_session, other_owner)
    leaver_membership = await add_member(db_session, other_org.id, leaver, Role.FIELD)
    other_ctx = await tenant_context(db_session, other_owner.id, other_org.id)
    await service.remove_member(db_session, other_ctx, membership_id=leaver_membership)

    ctx = await tenant_context(db_session, owner.id, org.id)
    assert await service.get_display_names(db_session, ctx, [leaver.id]) == {}
    assert await service.get_display_names(db_session, other_ctx, [leaver.id]) == {
        leaver.id: "Left Elsewhere"
    }
