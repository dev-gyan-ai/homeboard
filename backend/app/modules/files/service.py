"""Files services: `ctx: TenantContext` first (after the session), `ctx.require(...)` before
anything else (S1-011).

Uploads go straight from the browser to storage:
1. `create_uploads` validates the batch, inserts one `pending` row per file and returns one
   presigned PUT per file (one key, one content type, one length, 15 minutes).
2. The browser PUTs the file.
3. `complete_upload` checks the stored object (exists, same size) and marks the row `ready`.
Only `ready`, not-removed rows are ever listed or returned; abandoned `pending` rows stay
invisible (a cleanup cron is a follow-up).

Public interface for other modules (AC10): `get_file`, `get_files`, `get_download_link`,
`get_storage_usage_bytes`. In-module helpers for S1-012/S1-013 (not for other modules):
`load_visible_file`, `to_file_outs`, `sign_download`.

Every lookup is scoped to `ctx.organization_id` and to a project the caller can see
(`projects.service.require_visible_project`); anything else is "not found".
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import get_settings
from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.pagination import DEFAULT_LIMIT, InvalidCursorError, decode_cursor, encode_cursor
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.files import service_folders, service_media
from app.modules.files.models import ProjectFile
from app.modules.files.schemas import (
    CreateUploadsIn,
    CreateUploadsOut,
    FileOut,
    FilePage,
    PresignedUploadOut,
    SignedLinkOut,
    UploadIntentIn,
    UploadTicketOut,
    UserRef,
)
from app.modules.files.types import (
    ALLOWED,
    MAX_BATCH_FILES,
    MAX_FILE_BYTES,
    MAX_FILE_MB,
    MAX_NAME_LENGTH,
    FileKind,
    FileType,
    clean_name,
    declared_type_ok,
    extension_of,
)
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects

FILE_NOT_FOUND = "File not found."
FORMER_TEAMMATE = "Former teammate"
MAX_GET_FILES = 500


class UploadIncompleteError(ConflictError):
    code = "upload_incomplete"
    default_message = "The upload hasn't reached storage. Upload the file again."


class UploadSizeMismatchError(BusinessRuleError):
    code = "upload_size_mismatch"
    default_message = "The uploaded file isn't the size that was announced. Upload it again."


def storage_key(organization_id: UUID, project_id: UUID, file_id: UUID) -> str:
    """Server-built from ids only; no client-supplied text is ever part of a key (AC9)."""
    return f"org/{organization_id}/project/{project_id}/files/{file_id}/original"


# --- Validation -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Intent:
    name: str
    extension: str
    file_type: FileType
    size_bytes: int


def _shown(name: str) -> str:
    """A file name as quoted in a message (long names shortened)."""
    return name if len(name) <= 80 else name[:77] + "..."


def _detail(field: str, code: str, message: str) -> ErrorDetail:
    return ErrorDetail(field=field, code=code, message=message)


def _check_intent(
    index: int, intent: UploadIntentIn, problems: list[ErrorDetail]
) -> _Intent | None:
    at = f"body.files.{index}"
    name = clean_name(intent.name)
    if not name:
        problems.append(_detail(f"{at}.name", "name_invalid", "A file needs a name."))
        return None
    shown = _shown(name)
    if len(name) > MAX_NAME_LENGTH:
        problems.append(
            _detail(
                f"{at}.name",
                "name_too_long",
                f"{shown}: the name is longer than {MAX_NAME_LENGTH} characters.",
            )
        )
        return None
    ext = extension_of(name)
    file_type = ALLOWED.get(ext) if ext else None
    if ext is None or file_type is None:
        message = (
            f"{shown} has no file type (like .pdf or .jpg)."
            if ext is None
            else f"{shown}: this type of file can't be uploaded."
        )
        problems.append(_detail(f"{at}.name", "file_type_not_allowed", message))
        return None
    ok = True
    if not declared_type_ok(file_type, intent.declared_type):
        problems.append(
            _detail(
                f"{at}.declared_type",
                "declared_type_mismatch",
                f"{shown} doesn't look like a .{ext} file.",
            )
        )
        ok = False
    if intent.size_bytes > MAX_FILE_BYTES:
        problems.append(
            _detail(
                f"{at}.size_bytes",
                "file_too_large",
                f"{shown} is larger than {MAX_FILE_MB} MB.",
            )
        )
        ok = False
    return _Intent(name, ext, file_type, intent.size_bytes) if ok else None


def _validate_batch(data: CreateUploadsIn) -> list[_Intent]:
    """Every file must pass, or one 422 lists every problem and nothing is created (AC3)."""
    if len(data.files) > MAX_BATCH_FILES:
        message = f"You can upload up to {MAX_BATCH_FILES} files at a time."
        raise BusinessRuleError(message, details=[_detail("body.files", "too_many_files", message)])
    problems: list[ErrorDetail] = []
    intents = [_check_intent(i, intent, problems) for i, intent in enumerate(data.files)]
    if problems:
        raise BusinessRuleError("Some files can't be uploaded.", details=problems)
    return [intent for intent in intents if intent is not None]


def _valid_name(raw: str) -> str:
    name = clean_name(raw)
    if not name or len(name) > MAX_NAME_LENGTH:
        message = (
            "A file needs a name."
            if not name
            else f"The name is longer than {MAX_NAME_LENGTH} characters."
        )
        raise BusinessRuleError(message, details=[_detail("body.name", "name_invalid", message)])
    return name


# --- Loading ----------------------------------------------------------------------------------


async def _require_project(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> None:
    """The file's project must be visible to `ctx`; otherwise the FILE is not found."""
    try:
        await projects.require_visible_project(db, ctx, project_id)
    except NotFoundError:
        raise NotFoundError(FILE_NOT_FOUND) from None


async def _load_row(
    db: AsyncSession, ctx: TenantContext, file_id: UUID, *, ready_only: bool, for_update: bool
) -> ProjectFile:
    stmt = select(ProjectFile).where(
        ProjectFile.id == file_id,
        ProjectFile.organization_id == ctx.organization_id,
        ProjectFile.deleted_at.is_(None),
    )
    if ready_only:
        stmt = stmt.where(ProjectFile.status == "ready")
    if for_update:
        stmt = stmt.with_for_update()
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError(FILE_NOT_FOUND)
    await _require_project(db, ctx, row.project_id)
    return row


async def load_visible_file(
    db: AsyncSession, ctx: TenantContext, file_id: UUID, *, for_update: bool = False
) -> ProjectFile:
    """A `ready`, not-removed file of this organization on a project `ctx` can see, else
    NotFoundError. In-module helper (S1-012/S1-013); callers check the permission first."""
    return await _load_row(db, ctx, file_id, ready_only=True, for_update=for_update)


async def to_file_outs(
    db: AsyncSession, ctx: TenantContext, rows: Sequence[ProjectFile]
) -> list[FileOut]:
    """Response models for `rows` (uploader names in one query, media through the hook)."""
    if not rows:
        return []
    names = await orgs.get_display_names(db, ctx, {row.uploaded_by_user_id for row in rows})
    media = service_media.media_for(rows)
    outs: list[FileOut] = []
    for row in rows:
        if row.uploaded_at is None:  # never true for a ready row (CHECK ready_uploaded_at)
            raise NotFoundError(FILE_NOT_FOUND)
        outs.append(
            FileOut(
                id=row.id,
                project_id=row.project_id,
                folder_id=row.folder_id,
                name=row.name,
                extension=row.extension,
                kind=FileKind(row.kind),
                mime_type=row.mime_type,
                size_bytes=row.size_bytes,
                uploaded_by=UserRef(
                    id=row.uploaded_by_user_id,
                    name=names.get(row.uploaded_by_user_id, FORMER_TEAMMATE),
                ),
                uploaded_at=row.uploaded_at,
                visible_to_client=row.visible_to_client,
                visible_to_subs=row.visible_to_subs,
                media=media[row.id],
            )
        )
    return outs


def download_name(row: ProjectFile) -> str:
    """The display name, plus `.ext` when the name doesn't already end with it."""
    suffix = f".{row.extension}"
    return row.name if row.name.lower().endswith(suffix) else row.name + suffix


def sign_download(row: ProjectFile, *, inline: bool) -> SignedLinkOut:
    """A short-lived (minutes) GET link. Callers must have loaded `row` with
    `load_visible_file` (or an equivalent visibility check) first."""
    ttl = get_settings().file_link_ttl_seconds
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    url = storage.presign_get(
        row.storage_key,
        ttl_s=ttl,
        download_name=download_name(row),
        inline=inline,
        content_type=row.mime_type,
    )
    return SignedLinkOut(url=url, expires_at=expires_at)


# --- Upload -----------------------------------------------------------------------------------


async def create_uploads(
    db: AsyncSession, ctx: TenantContext, project_id: UUID, data: CreateUploadsIn
) -> CreateUploadsOut:
    """AC1, AC3, AC7: one pending row and one presigned PUT per file. Same names are fine (each
    upload is a new file; nothing is overwritten)."""
    ctx.require(Perm.FILES_MANAGE)
    project = await projects.require_visible_project(db, ctx, project_id)
    intents = _validate_batch(data)
    folder_id = await service_folders.resolve_target_folder(
        db, ctx, project_id=project.id, folder_id=data.folder_id
    )
    rows: list[ProjectFile] = []
    for intent in intents:
        file_id = uuid7()
        rows.append(
            ProjectFile(
                id=file_id,
                organization_id=ctx.organization_id,
                project_id=project.id,
                folder_id=folder_id,
                name=intent.name,
                extension=intent.extension,
                mime_type=intent.file_type.mime,
                kind=intent.file_type.kind.value,
                size_bytes=intent.size_bytes,
                storage_key=storage_key(ctx.organization_id, project.id, file_id),
                status="pending",
                uploaded_by_user_id=ctx.user_id,
                visible_to_client=False,
                visible_to_subs=False,
            )
        )
    db.add_all(rows)
    await db.commit()

    ttl = get_settings().file_upload_url_ttl_seconds
    tickets: list[UploadTicketOut] = []
    for row in rows:
        signed = storage.presign_put(
            row.storage_key, content_type=row.mime_type, ttl_s=ttl, content_length=row.size_bytes
        )
        tickets.append(
            UploadTicketOut(
                file_id=row.id,
                name=row.name,
                upload=PresignedUploadOut(
                    url=signed.url,
                    method=signed.method,
                    headers=dict(signed.headers),
                    expires_at=signed.expires_at,
                ),
            )
        )
    return CreateUploadsOut(uploads=tickets)


async def complete_upload(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> FileOut:
    """AC2, AC3: the uploader confirms the PUT finished. Missing object: 409 `upload_incomplete`
    (the row stays pending and unlisted). Wrong size: the object is deleted, the row removed,
    422 `upload_size_mismatch`. Completing a ready file returns it (idempotent)."""
    ctx.require(Perm.FILES_MANAGE)
    row = await _load_row(db, ctx, file_id, ready_only=False, for_update=True)
    if row.status == "ready":
        await db.commit()  # nothing changed; releases the row lock
        return (await to_file_outs(db, ctx, [row]))[0]
    if row.uploaded_by_user_id != ctx.user_id:  # someone else's unfinished upload
        raise NotFoundError(FILE_NOT_FOUND)

    info = await storage.head_object(row.storage_key)
    if info is None:
        raise UploadIncompleteError
    if info.size != row.size_bytes or info.size > MAX_FILE_BYTES:
        await storage.delete_object(row.storage_key)
        row.deleted_at = datetime.now(UTC)
        row.deleted_by_user_id = ctx.user_id
        await db.commit()
        raise UploadSizeMismatchError

    row.status = "ready"
    row.uploaded_at = datetime.now(UTC)
    await db.commit()
    await service_media.after_upload_committed(db, ctx, row.id)
    return (await to_file_outs(db, ctx, [row]))[0]


# --- Read -------------------------------------------------------------------------------------


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# The exact shapes `encode_cursor` writes for this list: `uploaded_at.isoformat()` of the UTC
# value asyncpg returns (`+00:00`, microseconds only when non-zero) and `str(UUID)`.
_CURSOR_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{6})?\+00:00", re.ASCII)
_CURSOR_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.ASCII)


def _decode_list_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    """The `(uploaded_at, id)` sort bounds of a list cursor, or `InvalidCursorError` (422).

    Only the exact formats the server writes are accepted (a UTC `+00:00` timestamp and a
    canonical lower-case UUID). Anything else, including other offsets, `Z`, ISO week dates,
    `{uuid}` or `urn:uuid:` forms, is rejected. Parsing and the conversion to UTC both happen
    inside the `try`, so an extreme value can't overflow later while asyncpg binds it (a 500;
    S1-011 review B1, the same rule as `projects.service._cursor_datetime`, which is private to
    that module)."""
    values = decode_cursor(cursor, arity=2)
    if values is None:
        return None
    raw_time, raw_id = values
    if not isinstance(raw_time, str) or not isinstance(raw_id, str):
        raise InvalidCursorError
    if not _CURSOR_TIME.fullmatch(raw_time) or not _CURSOR_ID.fullmatch(raw_id):
        raise InvalidCursorError
    try:
        parsed = datetime.fromisoformat(raw_time)
        if parsed.utcoffset() is None:
            raise InvalidCursorError
        uploaded_at = parsed.astimezone(UTC)
        last_id = UUID(raw_id)
    except (ValueError, OverflowError):
        raise InvalidCursorError from None
    return uploaded_at, last_id


async def list_files(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    *,
    folder_id: UUID | None = None,
    q: str | None = None,
    kind: FileKind | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> FilePage:
    """AC4: ready, not-removed files, newest first. A folder lists that folder; no folder and no
    search lists the top level (every file before S1-012); a search spans the whole project."""
    ctx.require(Perm.FILES_MANAGE)
    project = await projects.require_visible_project(db, ctx, project_id)
    after = _decode_list_cursor(cursor)
    search = clean_name(q or "").lower()

    stmt: Select[Any] = select(ProjectFile).where(
        ProjectFile.organization_id == ctx.organization_id,
        ProjectFile.project_id == project.id,
        ProjectFile.status == "ready",
        ProjectFile.deleted_at.is_(None),
    )
    if folder_id is not None:
        stmt = stmt.where(ProjectFile.folder_id == folder_id)
    elif not search:
        stmt = stmt.where(ProjectFile.folder_id.is_(None))
    if search:
        stmt = stmt.where(
            func.lower(ProjectFile.name).like(f"%{_escape_like(search)}%", escape="\\")
        )
    if kind is not None:
        stmt = stmt.where(ProjectFile.kind == kind.value)
    if after is not None:  # sort bounds only, inside the org- and project-scoped query
        stmt = stmt.where(tuple_(ProjectFile.uploaded_at, ProjectFile.id) < tuple_(*after))
    stmt = stmt.order_by(ProjectFile.uploaded_at.desc(), ProjectFile.id.desc()).limit(limit + 1)

    rows = list((await db.execute(stmt)).scalars())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = encode_cursor([last.uploaded_at, last.id])
    return FilePage(items=await to_file_outs(db, ctx, rows), next_cursor=next_cursor)


async def get_file(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> FileOut:
    """Public interface (AC10): one visible file, else NotFoundError."""
    ctx.require(Perm.FILES_MANAGE)
    row = await load_visible_file(db, ctx, file_id)
    return (await to_file_outs(db, ctx, [row]))[0]


async def get_files(
    db: AsyncSession, ctx: TenantContext, file_ids: Sequence[UUID]
) -> list[FileOut]:
    """Public interface (AC10): the visible files among `file_ids`, in the given order. Ids that
    are unknown, removed, pending, in another organization or on a project `ctx` can't see are
    left out (no error). At most 500 ids."""
    ctx.require(Perm.FILES_MANAGE)
    wanted = list(dict.fromkeys(file_ids))
    if len(wanted) > MAX_GET_FILES:
        raise BusinessRuleError(f"At most {MAX_GET_FILES} files can be fetched at once.")
    if not wanted:
        return []
    rows = (
        (
            await db.execute(
                select(ProjectFile).where(
                    ProjectFile.organization_id == ctx.organization_id,
                    ProjectFile.id.in_(wanted),
                    ProjectFile.status == "ready",
                    ProjectFile.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    visible_projects: set[UUID] = set()
    for project_id in {row.project_id for row in rows}:
        try:
            await projects.require_visible_project(db, ctx, project_id)
        except NotFoundError:
            continue
        visible_projects.add(project_id)
    by_id = {row.id: row for row in rows if row.project_id in visible_projects}
    ordered = [by_id[file_id] for file_id in wanted if file_id in by_id]
    return await to_file_outs(db, ctx, ordered)


async def get_download_link(
    db: AsyncSession, ctx: TenantContext, file_id: UUID, *, inline: bool = False
) -> SignedLinkOut:
    """Public interface (AC5, AC10): a signed link valid for minutes, issued only after the
    visibility check. `inline` applies to PDFs and safe images only."""
    ctx.require(Perm.FILES_MANAGE)
    row = await load_visible_file(db, ctx, file_id)
    return sign_download(row, inline=inline)


async def get_storage_usage_bytes(db: AsyncSession, ctx: TenantContext) -> int:
    """AC13: total bytes of this organization's ready, not-removed files (pending uploads and
    removed files are not counted)."""
    ctx.require(Perm.FILES_MANAGE)
    total = (
        await db.execute(
            select(func.coalesce(func.sum(ProjectFile.size_bytes), 0)).where(
                ProjectFile.organization_id == ctx.organization_id,
                ProjectFile.status == "ready",
                ProjectFile.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    return int(total)


# --- Change -----------------------------------------------------------------------------------


async def rename_file(db: AsyncSession, ctx: TenantContext, file_id: UUID, name: str) -> FileOut:
    """AC6: changes only the display name; the stored object and its key stay."""
    ctx.require(Perm.FILES_MANAGE)
    row = await load_visible_file(db, ctx, file_id, for_update=True)
    row.name = _valid_name(name)
    await db.commit()
    return (await to_file_outs(db, ctx, [row]))[0]


async def remove_file(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> None:
    """AC6: soft delete; the row leaves every list and the stored object stays for recovery."""
    ctx.require(Perm.FILES_MANAGE)
    row = await load_visible_file(db, ctx, file_id, for_update=True)
    row.deleted_at = datetime.now(UTC)
    row.deleted_by_user_id = ctx.user_id
    await db.commit()
