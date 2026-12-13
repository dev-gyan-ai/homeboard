"""S1-013 photo gallery and viewer links: tenant isolation of `project_files` through the media
routes (no new table, column or migration)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.files import service_media
from tests.files.helpers import make_project, make_ready_file
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_project_photo(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    """A ready image on a new project of the org (no stored object needed: links are only
    signed)."""
    project_id = await make_project(session, org.organization_id, org.owner_user_id)
    row = await make_ready_file(
        session, org.ctx, project_id, name="isolation.jpg", uploaded_at=datetime.now(UTC)
    )
    return RecordRef(row.id, {"project_id": project_id})


async def _view(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await service_media.get_view_links(db, ctx, file_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project_photo",
        table="project_files",
        create=create_project_photo,
        service=ServiceOps(get=_view),
        api=ApiOps(
            list="GET /api/v1/projects/{project_id}/photos",
            get="GET /api/v1/files/{id}/view",
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = []
