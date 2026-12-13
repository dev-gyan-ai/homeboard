"""Files: folders, moving files and sharing flags (S1-012). Full paths, tag `files`; handler
names are prefixed `folders_` (operation ids are `files_folders_<name>`). Thin: permission
dependency, then the service (which checks again)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.security import client_ip
from app.core.tenancy import TenantContext
from app.modules.files import service_folders as service
from app.modules.files.schemas import FileOut
from app.modules.files.schemas_folders import (
    FileSharingUpdate,
    FolderCreate,
    FolderOut,
    FolderUpdate,
    MoveFileIn,
    ShareImpactOut,
)
from app.modules.files.sharing import Audience

router = APIRouter(tags=["files"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
FilesManager = Annotated[TenantContext, require_permission(Perm.FILES_MANAGE)]


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.get("/projects/{project_id}/folders")
async def folders_list(project_id: UUID, ctx: FilesManager, db: DbSession) -> list[FolderOut]:
    """The project's folder tree as a flat list. The default folders (Plans, Contracts, Permits,
    Photos) are created the first time this is called."""
    return await service.list_folders(db, ctx, project_id)


@router.post("/projects/{project_id}/folders", status_code=201)
async def folders_create(
    project_id: UUID, body: FolderCreate, ctx: FilesManager, db: DbSession
) -> FolderOut:
    """Create a folder at the top level or inside another folder (3 levels at most). 422
    `folder_name_taken` for a sibling with the same name (any case), 422 `folder_too_deep`."""
    return await service.create_folder(db, ctx, project_id, body)


@router.get("/folders/{id}")
async def folders_get(id: UUID, ctx: FilesManager, db: DbSession) -> FolderOut:
    return await service.get_folder(db, ctx, id)


@router.patch("/folders/{id}")
async def folders_update(
    id: UUID,
    body: FolderUpdate,
    request: Request,
    ctx: FilesManager,
    db: DbSession,
    settings: SettingsDep,
) -> FolderOut:
    """Rename a folder and/or change its sharing flags (changes are audited)."""
    return await service.update_folder(
        db, ctx, id, body, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )


@router.delete("/folders/{id}", status_code=204, response_class=Response)
async def folders_remove(id: UUID, ctx: FilesManager, db: DbSession) -> None:
    """Remove an empty folder (soft delete). 422 `folder_not_empty` otherwise."""
    await service.remove_folder(db, ctx, id)


@router.get("/folders/{id}/share-impact")
async def folders_share_impact(
    id: UUID, ctx: FilesManager, db: DbSession, audience: Audience = Audience.CLIENT
) -> ShareImpactOut:
    """How many files are inside the folder (all levels) and how many already have this
    audience's flag on."""
    return await service.share_impact(db, ctx, id, audience)


@router.post("/files/{id}/move")
async def folders_move_file(
    id: UUID, body: MoveFileIn, ctx: FilesManager, db: DbSession
) -> FileOut:
    """Move a file into a folder of its project (`folder_id: null` moves it to Unfiled)."""
    return await service.move_file(db, ctx, id, body.folder_id)


@router.patch("/files/{id}/sharing")
async def folders_set_file_sharing(
    id: UUID,
    body: FileSharingUpdate,
    request: Request,
    ctx: FilesManager,
    db: DbSession,
    settings: SettingsDep,
) -> FileOut:
    """Turn "Share with client" / "Share with subs" on or off for one file (audited)."""
    return await service.set_file_sharing(
        db, ctx, id, body, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )
