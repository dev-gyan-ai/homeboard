"""Files routes. No router prefix: routes declare full paths (`/files/...`,
`/projects/{project_id}/files`).

Sub-routers (one file per ticket area) are included here, so their tickets never edit this file.
Route function names must be unique within the module (operation ids are `files_<name>`)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.db import DbSession
from app.core.errors import ErrorResponse
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.files import router_folders, router_media, service
from app.modules.files.schemas import (
    CreateUploadsIn,
    CreateUploadsOut,
    FileOut,
    FilePage,
    RenameFileIn,
    SignedLinkOut,
)
from app.modules.files.types import FileKind

router = APIRouter(tags=["files"])
router.include_router(router_folders.router)  # S1-012
router.include_router(router_media.router)  # S1-013

FilesManager = Annotated[TenantContext, require_permission(Perm.FILES_MANAGE)]

_STORAGE: dict[int | str, dict[str, object]] = {
    503: {"model": ErrorResponse, "description": "File storage unavailable (storage_unavailable)"}
}
_COMPLETE: dict[int | str, dict[str, object]] = {
    409: {
        "model": ErrorResponse,
        "description": "The file hasn't reached storage yet (upload_incomplete)",
    },
    **_STORAGE,
}


@router.post("/projects/{project_id}/files/uploads", status_code=201, responses=_STORAGE)
async def create_uploads(
    project_id: UUID, body: CreateUploadsIn, ctx: FilesManager, db: DbSession
) -> CreateUploadsOut:
    """Start uploading 1-20 files: one presigned PUT per file. PUT the raw file to `upload.url`
    with exactly `upload.headers`, then call `POST /files/{id}/complete`. Any invalid file (type,
    size, name) gives one 422 whose `details` name each file; nothing is created then."""
    return await service.create_uploads(db, ctx, project_id, body)


@router.post("/files/{id}/complete", responses=_COMPLETE)
async def complete_upload(id: UUID, ctx: FilesManager, db: DbSession) -> FileOut:
    """Confirm an upload finished; only then is the file listed. 409 `upload_incomplete` when
    storage has no object yet; 422 `upload_size_mismatch` when its size differs (the file is
    discarded: start a new upload)."""
    return await service.complete_upload(db, ctx, id)


@router.get("/projects/{project_id}/files")
async def list_files(
    project_id: UUID,
    ctx: FilesManager,
    db: DbSession,
    folder_id: UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    kind: FileKind | None = None,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> FilePage:
    """A project's files, newest first. `q` searches names across the project."""
    return await service.list_files(
        db, ctx, project_id, folder_id=folder_id, q=q, kind=kind, cursor=cursor, limit=limit
    )


@router.get("/files/{id}")
async def get_file(id: UUID, ctx: FilesManager, db: DbSession) -> FileOut:
    return await service.get_file(db, ctx, id)


@router.get("/files/{id}/download-link", responses=_STORAGE)
async def get_download_link(
    id: UUID,
    ctx: FilesManager,
    db: DbSession,
    inline: bool = False,
) -> SignedLinkOut:
    """A signed link valid for a few minutes. `inline=true` opens PDFs and common images in the
    browser; everything else always downloads."""
    return await service.get_download_link(db, ctx, id, inline=inline)


@router.patch("/files/{id}")
async def rename_file(
    id: UUID,
    body: RenameFileIn,
    ctx: FilesManager,
    db: DbSession,
) -> FileOut:
    """Rename a file (the stored file is kept)."""
    return await service.rename_file(db, ctx, id, body.name)


@router.delete("/files/{id}", status_code=204, response_class=Response)
async def remove_file(id: UUID, ctx: FilesManager, db: DbSession) -> None:
    """Remove a file from lists (soft delete; the stored file is kept for recovery)."""
    await service.remove_file(db, ctx, id)
