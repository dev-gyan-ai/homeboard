"""S1-012 file folders: `file_folders`, folder routes, and the move and sharing routes on
`project_files`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.files import service_folders
from app.modules.files.schemas_folders import FileSharingUpdate, FolderCreate, FolderUpdate
from app.modules.files.sharing import Audience
from tests.files.helpers import make_project
from tests.tenancy.sections.files_core import create_project_file
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_file_folder(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    """An empty user-made folder on a new project of the org."""
    project_id = await make_project(session, org.organization_id, org.owner_user_id)
    folder = await service_folders.create_folder(
        session, org.ctx, project_id, FolderCreate(name="Isolation folder")
    )
    return RecordRef(folder.id, {"project_id": project_id})


async def _get(ctx: TenantContext, db: AsyncSession, folder_id: UUID) -> Any:
    return await service_folders.get_folder(db, ctx, folder_id)


async def _rename(ctx: TenantContext, db: AsyncSession, folder_id: UUID) -> Any:
    return await service_folders.update_folder(db, ctx, folder_id, FolderUpdate(name="Renamed"))


async def _remove(ctx: TenantContext, db: AsyncSession, folder_id: UUID) -> Any:
    return await service_folders.remove_folder(db, ctx, folder_id)


async def _share_impact(ctx: TenantContext, db: AsyncSession, folder_id: UUID) -> Any:
    return await service_folders.share_impact(db, ctx, folder_id, Audience.CLIENT)


async def _move(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await service_folders.move_file(db, ctx, file_id, None)


async def _share_file(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await service_folders.set_file_sharing(
        db, ctx, file_id, FileSharingUpdate(visible_to_client=True)
    )


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="file_folder",
        table="file_folders",
        create=create_file_folder,
        service=ServiceOps(
            get=_get,
            update=_rename,
            delete=_remove,
            actions=(_share_impact,),
        ),
        api=ApiOps(
            list="GET /api/v1/projects/{project_id}/folders",
            get="GET /api/v1/folders/{id}",
            update=("PATCH /api/v1/folders/{id}", lambda: {"name": "Renamed"}),
            delete="DELETE /api/v1/folders/{id}",
            actions=(ApiAction("GET /api/v1/folders/{id}/share-impact"),),
        ),
    ),
    TenantResource(
        name="project_file_sharing",
        table="project_files",
        create=create_project_file,
        service=ServiceOps(actions=(_move, _share_file)),
        api=ApiOps(
            actions=(
                ApiAction("POST /api/v1/files/{id}/move", lambda: {"folder_id": None}),
                ApiAction("PATCH /api/v1/files/{id}/sharing", lambda: {"visible_to_client": True}),
            ),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/projects/{project_id}/folders",
        "tests/files/test_folders_isolation.py::test_create_folder_foreign_project_404",
    ),
]
