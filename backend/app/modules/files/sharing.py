"""Files: client/sub visibility rules (S1-012, AC6, AC8). One definition of "shared with an
audience", used by the client and sub portals (M13/M14) and by the photo gallery (S1-013).

A file is visible to an audience only if its own flag is on AND every folder above it (and the
folder it sits in) has the same flag on and is not removed. Turning a folder off hides everything
inside it from that audience without changing the flags of the files inside. A file that sits in
no folder uses only its own flag.

`is_visible` is the pure rule; `visible_to_audience` is the same rule as one SQL predicate (a test
checks both against every flag combination). The audience functions below do NOT check project
visibility or portal membership: the portal tickets call them after checking that the client or
sub belongs to the project. They never expose budget, contract or notes data (only `FileOut`).
"""

from collections.abc import Sequence
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ColumnElement, any_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.files import service
from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.schemas import FileOut, SignedLinkOut

MAX_AUDIENCE_FILES = 500


class Audience(StrEnum):
    CLIENT = "client"
    SUB = "sub"


def _flag_off_or_removed(audience: Audience, folder: type[FileFolder]) -> ColumnElement[bool]:
    flag = folder.visible_to_client if audience is Audience.CLIENT else folder.visible_to_subs
    return flag.is_(False) | folder.deleted_at.is_not(None)


def is_visible(file_flag: bool, ancestor_flags: Sequence[bool]) -> bool:
    """A file is shared only if it and every folder above it are shared. `ancestor_flags` holds
    the flags of the folder it sits in and all folders above that (empty for an unfiled file)."""
    return file_flag and all(ancestor_flags)


def visible_to_audience(audience: Audience) -> ColumnElement[bool]:
    """SQL predicate on `ProjectFile` (the query must select from `project_files`): the file's
    own flag is on, and no folder in its chain (its own folder included) has the flag off or is
    removed."""
    own = (
        ProjectFile.visible_to_client
        if audience is Audience.CLIENT
        else ProjectFile.visible_to_subs
    )
    folder = aliased(FileFolder)
    ancestor = aliased(FileFolder)
    # Fail closed: a filed file needs its folder to exist in the same organization and project
    # (and to list itself in its path); only then can "no blocking ancestor" make it visible.
    folder_ok = exists().where(
        folder.id == ProjectFile.folder_id,
        folder.organization_id == ProjectFile.organization_id,
        folder.project_id == ProjectFile.project_id,
        folder.id == any_(folder.path_ids),
        ~exists().where(
            ancestor.id == any_(folder.path_ids),
            _flag_off_or_removed(audience, ancestor),
        ),
    )
    return own.is_(True) & (ProjectFile.folder_id.is_(None) | folder_ok)


def folder_visible_to_audience(audience: Audience) -> ColumnElement[bool]:
    """SQL predicate on `FileFolder` (the query must select from `file_folders`): the folder and
    every folder above it have the flag on and are not removed (`path_ids` includes the folder
    itself)."""
    ancestor = aliased(FileFolder)
    blocked = exists().where(
        ancestor.id == any_(FileFolder.path_ids),
        _flag_off_or_removed(audience, ancestor),
    )
    return ~blocked


async def list_files_for_audience(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    project_id: UUID,
    audience: Audience,
    folder_id: UUID | None = None,
    limit: int = MAX_AUDIENCE_FILES,
) -> list[FileOut]:
    """The project's ready, not-removed files shared with `audience`, newest first (at most
    `limit`; `folder_id` narrows to files directly in one folder). Scoped to `ctx`'s
    organization. The caller must already have checked that this client or sub may see the
    project."""
    stmt = (
        select(ProjectFile)
        .where(
            ProjectFile.organization_id == ctx.organization_id,
            ProjectFile.project_id == project_id,
            ProjectFile.status == "ready",
            ProjectFile.deleted_at.is_(None),
            visible_to_audience(audience),
        )
        .order_by(ProjectFile.uploaded_at.desc(), ProjectFile.id.desc())
        .limit(max(1, min(limit, MAX_AUDIENCE_FILES)))
    )
    if folder_id is not None:
        stmt = stmt.where(ProjectFile.folder_id == folder_id)
    rows = list((await db.execute(stmt)).scalars())
    return await service.to_file_outs(db, ctx, rows)


async def get_download_link_for_audience(
    db: AsyncSession, ctx: TenantContext, *, project_id: UUID, file_id: UUID, audience: Audience
) -> SignedLinkOut:
    """A signed download link for a file of `project_id` shared with `audience`; NotFoundError
    for anything else (flag off, a folder above it off or removed, removed or pending file,
    another project or organization). Same caller duty as `list_files_for_audience`."""
    row = (
        await db.execute(
            select(ProjectFile).where(
                ProjectFile.id == file_id,
                ProjectFile.project_id == project_id,
                ProjectFile.organization_id == ctx.organization_id,
                ProjectFile.status == "ready",
                ProjectFile.deleted_at.is_(None),
                visible_to_audience(audience),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(service.FILE_NOT_FOUND)
    return service.sign_download(row, inline=False)
