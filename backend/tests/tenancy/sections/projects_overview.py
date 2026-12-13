"""S1-010: the project overview route. No new tables; the read is a resource on `projects`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.projects import service_overview
from tests.tenancy.sections.projects_core import create_project_row
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_overview_ref(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    project_id = await create_project_row(world, org, session)
    return RecordRef(id=project_id, path_params={"project_id": project_id})


async def _get_overview(ctx: TenantContext, session: AsyncSession, project_id: UUID) -> Any:
    return await service_overview.get_overview(session, ctx, project_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project_overview",
        table="projects",
        create=create_overview_ref,
        service=ServiceOps(get=_get_overview),
        api=ApiOps(get="GET /api/v1/projects/{project_id}/overview"),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = []
