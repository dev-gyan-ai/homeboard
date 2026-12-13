"""S1-009: project people. `project_team_members` (table from S1-008) and `project_clients`, with
the team and client removal routes; the people read and the two add routes are scoped routes with
proofs in `tests/projects/test_people_isolation.py`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactCreate
from app.modules.orgs import service as orgs
from app.modules.projects import service_people
from app.modules.projects.models import ProjectClient, ProjectTeamMember
from tests.factories import make_user
from tests.tenancy.sections.projects_core import create_project_row
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld

PROOFS = "tests/projects/test_people_isolation.py"


# --- project_team_member ----------------------------------------------------------------------


async def create_team_member_row(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    """A Field teammate added to a new project (not its creator, so removing the sample never
    hits the last-manager rule)."""
    settings = world.extras["settings"]
    assert isinstance(settings, Settings)
    project_id = await create_project_row(world, org, session)
    user = await make_user(session, settings)
    await orgs.system_add_member(
        session, organization_id=org.organization_id, user_id=user.id, role=Role.FIELD
    )
    await session.commit()
    await service_people.add_team_members(session, org.ctx, project_id, [user.id])
    row_id = await session.scalar(
        select(ProjectTeamMember.id).where(
            ProjectTeamMember.project_id == project_id, ProjectTeamMember.user_id == user.id
        )
    )
    assert row_id is not None
    return RecordRef(id=row_id, path_params={"project_id": project_id, "user_id": user.id})


async def _team_row(session: AsyncSession, row_id: UUID) -> ProjectTeamMember:
    row = await session.get(ProjectTeamMember, row_id, populate_existing=True)
    assert row is not None, "the sample team row must exist"
    return row


async def _get_team_member(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    row = await _team_row(session, row_id)
    people = await service_people.get_people(session, ctx, row.project_id)
    if not any(m.user_id == row.user_id for m in people.team):
        raise NotFoundError
    return people


async def _remove_team_member(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    row = await _team_row(session, row_id)
    return await service_people.remove_team_member(session, ctx, row.project_id, row.user_id)


async def _readd_team_member(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    """Adding the same person again (a no-op on A's own row)."""
    row = await _team_row(session, row_id)
    return await service_people.add_team_members(session, ctx, row.project_id, [row.user_id])


# --- project_client ---------------------------------------------------------------------------


async def create_project_client_row(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    project_id = await create_project_row(world, org, session)
    contact = await contacts.create_contact(
        session, org.ctx, ContactCreate(type="client", name=f"Isolation client {uuid4().hex[:8]}")
    )
    await service_people.add_client(session, org.ctx, project_id, contact.id)
    row_id = await session.scalar(
        select(ProjectClient.id).where(
            ProjectClient.project_id == project_id, ProjectClient.contact_id == contact.id
        )
    )
    assert row_id is not None
    return RecordRef(id=row_id, path_params={"project_id": project_id, "contact_id": contact.id})


async def _client_row(session: AsyncSession, row_id: UUID) -> ProjectClient:
    row = await session.get(ProjectClient, row_id, populate_existing=True)
    assert row is not None, "the sample client link must exist"
    return row


async def _get_project_client(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    row = await _client_row(session, row_id)
    people = await service_people.get_people(session, ctx, row.project_id)
    if not any(c.contact_id == row.contact_id for c in people.clients):
        raise NotFoundError
    return people


async def _remove_project_client(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    row = await _client_row(session, row_id)
    return await service_people.remove_client(session, ctx, row.project_id, row.contact_id)


async def _relink_project_client(ctx: TenantContext, session: AsyncSession, row_id: UUID) -> Any:
    """Linking the same contact again (a no-op on A's own row)."""
    row = await _client_row(session, row_id)
    return await service_people.add_client(session, ctx, row.project_id, row.contact_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project_team_member",
        table="project_team_members",
        create=create_team_member_row,
        service=ServiceOps(
            get=_get_team_member, delete=_remove_team_member, actions=(_readd_team_member,)
        ),
        api=ApiOps(delete="DELETE /api/v1/projects/{project_id}/team/{user_id}"),
    ),
    TenantResource(
        name="project_client",
        table="project_clients",
        create=create_project_client_row,
        service=ServiceOps(
            get=_get_project_client,
            delete=_remove_project_client,
            actions=(_relink_project_client,),
        ),
        api=ApiOps(delete="DELETE /api/v1/projects/{project_id}/clients/{contact_id}"),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        route="GET /api/v1/projects/{project_id}/people",
        proof=f"{PROOFS}::test_other_org_cannot_read_or_change_people",
    ),
    ScopedRoute(
        route="POST /api/v1/projects/{project_id}/team",
        proof=f"{PROOFS}::test_foreign_teammate_or_project_never_saved",
    ),
    ScopedRoute(
        route="POST /api/v1/projects/{project_id}/clients",
        proof=f"{PROOFS}::test_foreign_contact_or_project_never_saved",
    ),
]
