"""Files: folders, moving files and sharing flags (S1-012).

Folders form a tree of at most 3 levels per project. They never move, so `path_ids` (ancestor
ids, then the folder's own id) is written once. Every public function except
`resolve_target_folder` (called by the upload service after its own permission check) and
`ensure_default_folders` (called by `list_folders`) checks `files.manage` and the caller's
visibility of the project first. Folders or files outside the caller's organization or project
are "not found" (404).

Sharing flags (`visible_to_client`, `visible_to_subs`) default off everywhere; changing one is
recorded in the audit log (`files.sharing_changed`). What an audience actually sees is decided by
`files.sharing`.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.files import service as files_service
from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.schemas import FileOut
from app.modules.files.schemas_folders import (
    FileSharingUpdate,
    FolderCreate,
    FolderOut,
    FolderUpdate,
    ShareImpactOut,
)
from app.modules.files.sharing import Audience
from app.modules.files.types import clean_name
from app.modules.projects import service as projects

FOLDER_NOT_FOUND = "Folder not found."
MAX_DEPTH = 3
MAX_FOLDER_NAME = 80
NAME_UNIQUE_INDEX = "uq_file_folders_sibling_name"
SHARING_ACTION = "files.sharing_changed"

# (system_key, name), in display order
DEFAULT_FOLDERS: tuple[tuple[str, str], ...] = (
    ("plans", "Plans"),
    ("contracts", "Contracts"),
    ("permits", "Permits"),
    ("photos", "Photos"),
)


class FolderTooDeepError(BusinessRuleError):
    code = "folder_too_deep"
    default_message = "Folders can be at most 3 levels deep."


class FolderNotEmptyError(BusinessRuleError):
    code = "folder_not_empty"
    default_message = "Move or remove the files first."


class FolderNameTakenError(BusinessRuleError):
    code = "folder_name_taken"
    default_message = "A folder with this name already exists here."


# --- Helpers ----------------------------------------------------------------------------------


def _name_problem(message: str) -> BusinessRuleError:
    return BusinessRuleError(
        message, details=[ErrorDetail(field="body.name", code="name_invalid", message=message)]
    )


def _clean_folder_name(raw: str) -> str:
    """Same rules as file names (control, zero-width and bidi characters dropped, slashes
    replaced), then 1 to 80 characters."""
    name = clean_name(raw)
    if not name:
        raise _name_problem("A folder needs a name.")
    if len(name) > MAX_FOLDER_NAME:
        raise _name_problem(f"The name is longer than {MAX_FOLDER_NAME} characters.")
    return name


def _name_taken(name: str) -> FolderNameTakenError:
    message = f'A folder named "{name}" already exists here.'
    return FolderNameTakenError(
        message, details=[ErrorDetail(field="body.name", code="folder_name_taken", message=message)]
    )


def _is_name_conflict(exc: IntegrityError) -> bool:
    orig = exc.orig
    for candidate in (getattr(orig, "__cause__", None), orig):
        constraint = getattr(candidate, "constraint_name", None)
        if constraint:
            return bool(constraint == NAME_UNIQUE_INDEX)
    return NAME_UNIQUE_INDEX in str(orig)


async def _require_project(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> None:
    """The folder's project must be visible to `ctx`; otherwise the FOLDER is not found."""
    try:
        await projects.require_visible_project(db, ctx, project_id)
    except NotFoundError:
        raise NotFoundError(FOLDER_NOT_FOUND) from None


async def _load_folder(
    db: AsyncSession, ctx: TenantContext, folder_id: UUID, *, for_update: bool = False
) -> FileFolder:
    stmt = select(FileFolder).where(
        FileFolder.id == folder_id,
        FileFolder.organization_id == ctx.organization_id,
        FileFolder.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    folder = (await db.execute(stmt)).scalar_one_or_none()
    if folder is None:
        raise NotFoundError(FOLDER_NOT_FOUND)
    await _require_project(db, ctx, folder.project_id)
    return folder


async def _to_outs(
    db: AsyncSession, ctx: TenantContext, folders: Sequence[FileFolder]
) -> list[FolderOut]:
    """Response models with direct file and child counts (two grouped queries)."""
    if not folders:
        return []
    ids = [folder.id for folder in folders]
    file_counts: dict[UUID, int] = {
        folder_id: count
        for folder_id, count in (
            await db.execute(
                select(ProjectFile.folder_id, func.count())
                .where(
                    ProjectFile.organization_id == ctx.organization_id,
                    ProjectFile.folder_id.in_(ids),
                    ProjectFile.status == "ready",
                    ProjectFile.deleted_at.is_(None),
                )
                .group_by(ProjectFile.folder_id)
            )
        ).all()
        if folder_id is not None
    }
    child_counts: dict[UUID, int] = {
        parent_id: count
        for parent_id, count in (
            await db.execute(
                select(FileFolder.parent_id, func.count())
                .where(
                    FileFolder.organization_id == ctx.organization_id,
                    FileFolder.parent_id.in_(ids),
                    FileFolder.deleted_at.is_(None),
                )
                .group_by(FileFolder.parent_id)
            )
        ).all()
        if parent_id is not None
    }
    return [
        FolderOut(
            id=folder.id,
            parent_id=folder.parent_id,
            name=folder.name,
            depth=folder.depth,
            is_default=folder.system_key is not None,
            visible_to_client=folder.visible_to_client,
            visible_to_subs=folder.visible_to_subs,
            file_count=file_counts.get(folder.id, 0),
            child_count=child_counts.get(folder.id, 0),
        )
        for folder in folders
    ]


async def _record_sharing(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    entity_type: str,
    entity_id: UUID,
    name: str,
    project_id: UUID,
    changes: Iterable[tuple[Audience, bool, bool]],
    ip: str | None,
    user_agent: str | None,
) -> None:
    """One audit row per flag that actually changed, in the caller's transaction."""
    for audience, before, after in changes:
        await audit.record(
            db,
            action=SHARING_ACTION,
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            ip=ip,
            user_agent=user_agent,
            metadata={
                "audience": audience.value,
                "from": before,
                "to": after,
                "name": name,
                "project_id": str(project_id),
            },
        )


def _flag_changes(
    row: FileFolder | ProjectFile, data: FolderUpdate | FileSharingUpdate
) -> list[tuple[Audience, bool, bool]]:
    """Apply the flags in `data` to `row`; return `(audience, before, after)` for each change."""
    changes: list[tuple[Audience, bool, bool]] = []
    if data.visible_to_client is not None and data.visible_to_client != row.visible_to_client:
        changes.append((Audience.CLIENT, row.visible_to_client, data.visible_to_client))
        row.visible_to_client = data.visible_to_client
    if data.visible_to_subs is not None and data.visible_to_subs != row.visible_to_subs:
        changes.append((Audience.SUB, row.visible_to_subs, data.visible_to_subs))
        row.visible_to_subs = data.visible_to_subs
    return changes


# --- Folders ----------------------------------------------------------------------------------


async def ensure_default_folders(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> None:
    """AC1: Plans, Contracts, Permits and Photos exist once per project. Safe to call at the same
    moment from two requests (the unique `system_key` and sibling-name indexes make the second
    insert a no-op), and a removed or renamed default is never created again. Commits when it
    inserted anything. Callers check the permission and the project first."""
    existing = (
        await db.execute(
            select(func.count()).where(
                FileFolder.organization_id == ctx.organization_id,
                FileFolder.project_id == project_id,
                FileFolder.system_key.is_not(None),
            )
        )
    ).scalar_one()
    if existing >= len(DEFAULT_FOLDERS):
        return
    values: list[dict[str, Any]] = []
    for key, name in DEFAULT_FOLDERS:
        folder_id = uuid7()
        values.append(
            {
                "id": folder_id,
                "organization_id": ctx.organization_id,
                "project_id": project_id,
                "parent_id": None,
                "path_ids": [folder_id],
                "depth": 1,
                "name": name,
                "system_key": key,
                "created_by_user_id": ctx.user_id,
            }
        )
    await db.execute(pg_insert(FileFolder).values(values).on_conflict_do_nothing())
    await db.commit()


async def list_folders(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> list[FolderOut]:
    """The project's whole folder tree as a flat list (parents have `parent_id` null or an id
    in the list), A to Z. Creates the default folders on first use."""
    ctx.require(Perm.FILES_MANAGE)
    project = await projects.require_visible_project(db, ctx, project_id)
    await ensure_default_folders(db, ctx, project.id)
    folders = (
        (
            await db.execute(
                select(FileFolder)
                .where(
                    FileFolder.organization_id == ctx.organization_id,
                    FileFolder.project_id == project.id,
                    FileFolder.deleted_at.is_(None),
                )
                .order_by(FileFolder.depth, func.lower(FileFolder.name), FileFolder.id)
            )
        )
        .scalars()
        .all()
    )
    return await _to_outs(db, ctx, folders)


async def get_folder(db: AsyncSession, ctx: TenantContext, folder_id: UUID) -> FolderOut:
    ctx.require(Perm.FILES_MANAGE)
    folder = await _load_folder(db, ctx, folder_id)
    return (await _to_outs(db, ctx, [folder]))[0]


async def create_folder(
    db: AsyncSession, ctx: TenantContext, project_id: UUID, data: FolderCreate
) -> FolderOut:
    """AC2: a folder in the root or in another folder (up to 3 levels). 404 for a parent that is
    missing, removed or in another project or organization; 422 `folder_too_deep` and 422
    `folder_name_taken` (case-insensitive among siblings)."""
    ctx.require(Perm.FILES_MANAGE)
    project = await projects.require_visible_project(db, ctx, project_id)
    name = _clean_folder_name(data.name)
    depth = 1
    ancestors: list[UUID] = []
    if data.parent_id is not None:
        parent = (
            await db.execute(
                select(FileFolder)
                .where(
                    FileFolder.id == data.parent_id,
                    FileFolder.organization_id == ctx.organization_id,
                    FileFolder.project_id == project.id,
                    FileFolder.deleted_at.is_(None),
                )
                .with_for_update(read=True)  # a concurrent remove of the parent waits
            )
        ).scalar_one_or_none()
        if parent is None:
            raise NotFoundError(FOLDER_NOT_FOUND)
        depth = parent.depth + 1
        ancestors = list(parent.path_ids)
        if depth > MAX_DEPTH:
            raise FolderTooDeepError(
                details=[
                    ErrorDetail(
                        field="body.parent_id",
                        code="folder_too_deep",
                        message=FolderTooDeepError.default_message,
                    )
                ]
            )
    folder_id = uuid7()
    folder = FileFolder(
        id=folder_id,
        organization_id=ctx.organization_id,
        project_id=project.id,
        parent_id=data.parent_id,
        path_ids=[*ancestors, folder_id],
        depth=depth,
        name=name,
        system_key=None,
        visible_to_client=False,
        visible_to_subs=False,
        created_by_user_id=ctx.user_id,
    )
    try:
        async with db.begin_nested():
            db.add(folder)
            await db.flush()
    except IntegrityError as exc:
        if _is_name_conflict(exc):
            raise _name_taken(name) from None
        raise
    await db.commit()
    return (await _to_outs(db, ctx, [folder]))[0]


async def update_folder(
    db: AsyncSession,
    ctx: TenantContext,
    folder_id: UUID,
    data: FolderUpdate,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> FolderOut:
    """AC3, AC5, AC7: rename and/or change the sharing flags. Each flag that really changes
    writes a `files.sharing_changed` audit row in the same transaction."""
    ctx.require(Perm.FILES_MANAGE)
    folder = await _load_folder(db, ctx, folder_id, for_update=True)
    new_name = _clean_folder_name(data.name) if data.name is not None else None
    if new_name is not None and new_name != folder.name:
        folder.name = new_name
        try:
            async with db.begin_nested():
                await db.flush()
        except IntegrityError as exc:
            if _is_name_conflict(exc):
                raise _name_taken(new_name) from None
            raise
    changes = _flag_changes(folder, data)
    await _record_sharing(
        db,
        ctx,
        entity_type="folder",
        entity_id=folder.id,
        name=folder.name,
        project_id=folder.project_id,
        changes=changes,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()
    return (await _to_outs(db, ctx, [folder]))[0]


async def remove_folder(db: AsyncSession, ctx: TenantContext, folder_id: UUID) -> None:
    """AC3: soft delete an empty folder (no ready files, no live sub-folders), else 422
    `folder_not_empty`. Default folders are removable. Unfinished uploads that were headed here
    go to Unfiled, so a late `complete` never leaves a file inside a removed folder."""
    ctx.require(Perm.FILES_MANAGE)
    folder = await _load_folder(db, ctx, folder_id, for_update=True)
    # Lock the folder's live file rows (after the folder row; `complete_upload` locks only the
    # file row, so the order cannot deadlock). This waits for an in-flight `complete`, so the
    # statuses read here are final and a finishing upload cannot land ready in a removed folder.
    locked = (
        await db.execute(
            select(ProjectFile.id, ProjectFile.status)
            .where(
                ProjectFile.organization_id == ctx.organization_id,
                ProjectFile.folder_id == folder.id,
                ProjectFile.deleted_at.is_(None),
            )
            .order_by(ProjectFile.id)
            .with_for_update()
        )
    ).all()
    has_files = next((r for r in locked if r.status == "ready"), None)
    pending_ids = [r.id for r in locked if r.status == "pending"]
    has_children = (
        await db.execute(
            select(FileFolder.id)
            .where(
                FileFolder.organization_id == ctx.organization_id,
                FileFolder.parent_id == folder.id,
                FileFolder.deleted_at.is_(None),
            )
            .limit(1)
        )
    ).first()
    if has_files is not None or has_children is not None:
        raise FolderNotEmptyError
    if pending_ids:
        await db.execute(
            update(ProjectFile).where(ProjectFile.id.in_(pending_ids)).values(folder_id=None)
        )
    folder.deleted_at = datetime.now(UTC)
    folder.deleted_by_user_id = ctx.user_id
    await db.commit()


async def share_impact(
    db: AsyncSession, ctx: TenantContext, folder_id: UUID, audience: Audience
) -> ShareImpactOut:
    """AC7: how many files are inside the folder (all levels) and how many of them already have
    this audience's flag on, so turning the folder on can warn what becomes visible."""
    ctx.require(Perm.FILES_MANAGE)
    folder = await _load_folder(db, ctx, folder_id)
    flag = (
        ProjectFile.visible_to_client
        if audience is Audience.CLIENT
        else ProjectFile.visible_to_subs
    )
    subtree = select(FileFolder.id).where(
        FileFolder.organization_id == ctx.organization_id,
        FileFolder.project_id == folder.project_id,
        FileFolder.path_ids.contains([folder.id]),
        FileFolder.deleted_at.is_(None),
    )
    total, shared = (
        await db.execute(
            select(func.count(), func.count().filter(flag.is_(True))).where(
                ProjectFile.organization_id == ctx.organization_id,
                ProjectFile.folder_id.in_(subtree),
                ProjectFile.status == "ready",
                ProjectFile.deleted_at.is_(None),
            )
        )
    ).one()
    return ShareImpactOut(file_count=int(total), shared_file_count=int(shared))


# --- Files ------------------------------------------------------------------------------------


async def resolve_target_folder(
    db: AsyncSession, ctx: TenantContext, *, project_id: UUID, folder_id: UUID | None
) -> UUID | None:
    """AC4: the folder a file goes into (upload or move): `None` is Unfiled. The folder must be
    live and belong to this organization and project, else NotFoundError. It is locked until the
    end of the transaction, so a concurrent remove of it waits."""
    if folder_id is None:
        return None
    found = (
        await db.execute(
            select(FileFolder.id)
            .where(
                FileFolder.id == folder_id,
                FileFolder.organization_id == ctx.organization_id,
                FileFolder.project_id == project_id,
                FileFolder.deleted_at.is_(None),
            )
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError(FOLDER_NOT_FOUND)
    return found


async def move_file(
    db: AsyncSession, ctx: TenantContext, file_id: UUID, folder_id: UUID | None
) -> FileOut:
    """AC4: move a file into a folder of its own project (`None`: Unfiled). The file's sharing
    flags don't change."""
    ctx.require(Perm.FILES_MANAGE)
    row = await files_service.load_visible_file(db, ctx, file_id, for_update=True)
    row.folder_id = await resolve_target_folder(
        db, ctx, project_id=row.project_id, folder_id=folder_id
    )
    await db.commit()
    return (await files_service.to_file_outs(db, ctx, [row]))[0]


async def set_file_sharing(
    db: AsyncSession,
    ctx: TenantContext,
    file_id: UUID,
    data: FileSharingUpdate,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> FileOut:
    """AC5, AC7: turn "Share with client" and/or "Share with subs" on or off for one file. Each
    flag that really changes writes a `files.sharing_changed` audit row."""
    ctx.require(Perm.FILES_MANAGE)
    row = await files_service.load_visible_file(db, ctx, file_id, for_update=True)
    changes = _flag_changes(row, data)
    await _record_sharing(
        db,
        ctx,
        entity_type="file",
        entity_id=row.id,
        name=row.name,
        project_id=row.project_id,
        changes=changes,
        ip=ip,
        user_agent=user_agent,
    )
    await db.commit()
    return (await files_service.to_file_outs(db, ctx, [row]))[0]
