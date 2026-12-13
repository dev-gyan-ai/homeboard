"""Files: media routes (S1-013). Full paths, tag `files`; handler names start with `media_`."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.pagination import CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.files import service_media
from app.modules.files.schemas_media import FileViewOut, PhotoPage

router = APIRouter(tags=["files"])

FilesManager = Annotated[TenantContext, require_permission(Perm.FILES_MANAGE)]


@router.get("/files/{id}/view")
async def media_view(id: UUID, ctx: FilesManager, db: DbSession) -> FileViewOut:
    """Short-lived (5 minute) links to preview, view (PDF) or download one file."""
    return await service_media.get_view_links(db, ctx, id)


@router.get("/projects/{project_id}/photos")
async def media_photos(
    project_id: UUID,
    ctx: FilesManager,
    db: DbSession,
    folder_id: UUID | None = None,
    cursor: CursorParam = None,
    limit: LimitParam = service_media.DEFAULT_PHOTO_LIMIT,
) -> PhotoPage:
    """The project's images, newest day first (the day taken, else the upload day in the
    organization's zone). `folder_id` limits the grid to one folder."""
    return await service_media.list_photos(
        db, ctx, project_id, folder_id=folder_id, cursor=cursor, limit=limit
    )
