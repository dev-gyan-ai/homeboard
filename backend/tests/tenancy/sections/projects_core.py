"""S1-008: projects (and their internal number counter)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.projects import service as projects
from app.modules.projects.models import ProjectStatus
from app.modules.projects.schemas import ProjectCreate, ProjectUpdate
from tests.tenancy.spec import ApiAction, ApiOps, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_project_row(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    """A project created by the org's owner through the service (auto number, owner on team)."""
    out = await projects.create_project(
        session,
        org.ctx,
        ProjectCreate.model_validate(
            {
                "name": f"Isolation project {uuid4().hex[:8]}",
                "address": {"street": "1 Main St", "city": "Springfield"},
                "contract_value": "1000.00",
            }
        ),
    )
    return out.id


async def create_number_sequence_row(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> UUID:
    """The counter row is keyed by the organization id; creating a project makes it exist."""
    await create_project_row(world, org, session)
    return org.organization_id


async def _list(ctx: TenantContext, session: AsyncSession) -> Any:
    return await projects.list_projects(session, ctx)


async def _get(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    return await projects.get_project(session, ctx, project_id)


async def _update(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    return await projects.update_project(
        session, ctx, project_id, ProjectUpdate(name="Changed", contract_value=None)
    )


async def _archive(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    await projects.archive_project(session, ctx, project_id)


async def _change_status(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    return await projects.change_status(session, ctx, project_id, ProjectStatus.IN_PROGRESS)


async def _require_visible(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    return await projects.require_visible_project(session, ctx, project_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project",
        table="projects",
        create=create_project_row,
        service=ServiceOps(
            list=_list,
            get=_get,
            update=_update,
            delete=_archive,
            actions=(_change_status, _require_visible),
        ),
        api=ApiOps(
            list="GET /api/v1/projects",
            get="GET /api/v1/projects/{id}",
            update=("PATCH /api/v1/projects/{id}", lambda: {"name": "Changed"}),
            delete="DELETE /api/v1/projects/{id}",
            actions=(
                ApiAction("POST /api/v1/projects/{id}/status", lambda: {"status": "in_progress"}),
            ),
        ),
    ),
    TenantResource(
        name="project_number_sequence",
        table="project_number_sequences",
        id_column="organization_id",
        create=create_number_sequence_row,
        no_access_path_reason=(
            "internal counter, never returned; only projects.service._next_auto_number touches "
            "it, keyed by ctx.organization_id"
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        route="POST /api/v1/projects",
        proof="tests/projects/test_projects_isolation.py::test_create_is_scoped_to_callers_org",
    ),
]
