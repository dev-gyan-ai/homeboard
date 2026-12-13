"""Files: previews, thumbnails and the photo gallery (S1-013).

Uploaded images get a thumbnail (400 px) and a preview (2048 px) made by a queued job
(`files.generate_media`), never during the request. A failure to make them never hides the file:
the row just ends as `media_status='failed'` and the UI shows "No preview".

Every link is presigned per request after the visibility check (thumbnails 15 minutes, previews,
PDFs and downloads 5 minutes); nothing is public. The `*_for_audience` functions are for the
client and sub portals (M13/M14): they use the S1-012 sharing rule (`sharing.visible_to_audience`)
and never sign a thumbnail or preview for a row that fails it. Like S1-012's functions they do not
check portal membership: the caller must have checked that the client or sub belongs to the
project.
"""

import asyncio
import contextlib
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any, Literal, cast
from uuid import UUID

import structlog
from sqlalchemy import Date, Select, func, select, tuple_, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import get_settings
from app.core.email import EmailMessage
from app.core.errors import NotFoundError
from app.core.jobs import JobContext, JobQueue
from app.core.localtime import local_date
from app.core.pagination import (
    cursor_date,
    cursor_datetime,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.files import media_processing
from app.modules.files import service as files_service
from app.modules.files.models import ProjectFile
from app.modules.files.schemas import FileMediaOut
from app.modules.files.schemas_media import (
    FileViewOut,
    GenerateMediaPayload,
    PhotoOut,
    PhotoPage,
)
from app.modules.files.sharing import Audience, visible_to_audience
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects

log = structlog.get_logger(__name__)

MediaStatus = Literal["none", "pending", "ready", "failed"]

DEFAULT_PHOTO_LIMIT = 60
THUMB_TTL_SECONDS = 900
MAX_PROCESSING_BYTES = 40 * 1024 * 1024
MAX_ATTEMPTS = 3
JPEG = "image/jpeg"
PDF = "application/pdf"
# Originals a browser can show as they are when no derivative exists yet.
_BROWSER_IMAGES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})


def thumb_key(row: ProjectFile) -> str:
    return f"org/{row.organization_id}/project/{row.project_id}/files/{row.id}/thumb.jpg"


def preview_key(row: ProjectFile) -> str:
    return f"org/{row.organization_id}/project/{row.project_id}/files/{row.id}/preview.jpg"


class _NoEmailSender:
    """Media jobs send no email; this only fills `JobContext.sender`."""

    async def send(self, msg: EmailMessage) -> None:
        raise RuntimeError("media jobs do not send email")


# --- Upload hook and job ----------------------------------------------------------------------


async def after_upload_committed(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> None:
    """Called after a file became `ready` and was committed: queue the thumbnail job for
    images. A queue failure marks the media `failed` (the file stays usable)."""
    row = (
        await db.execute(
            select(ProjectFile).where(
                ProjectFile.id == file_id, ProjectFile.organization_id == ctx.organization_id
            )
        )
    ).scalar_one_or_none()
    if row is None or row.kind != "image":
        return
    row.media_status = "pending"
    await db.commit()
    queue = JobQueue(JobContext(db=db, sender=_NoEmailSender(), settings=get_settings()))
    try:
        await queue.enqueue(
            "files.generate_media",
            GenerateMediaPayload(organization_id=ctx.organization_id, file_id=file_id),
        )
    except Exception as exc:
        log.error("media_enqueue_failed", file_id=str(file_id), error=type(exc).__name__)
        await db.rollback()
        await _mark_failed(db, ctx.organization_id, file_id)


async def _mark_failed(db: AsyncSession, organization_id: UUID, file_id: UUID) -> None:
    await db.execute(
        update(ProjectFile)
        .where(
            ProjectFile.id == file_id,
            ProjectFile.organization_id == organization_id,
            ProjectFile.media_status != "ready",
        )
        .values(media_status="failed")
    )
    await db.commit()


async def process_media(db: AsyncSession, *, organization_id: UUID, file_id: UUID) -> None:
    """System function (no ctx; filters by both ids): make the thumbnail and preview of one
    image. Idempotent (a `ready` or removed file is skipped). A file that can't be decoded is
    marked `failed` at once; storage errors are re-raised so the queue retries, and the third
    attempt marks it `failed` instead."""
    row = (
        await db.execute(
            select(ProjectFile).where(
                ProjectFile.id == file_id,
                ProjectFile.organization_id == organization_id,
                ProjectFile.status == "ready",
                ProjectFile.deleted_at.is_(None),
                ProjectFile.kind == "image",
                ProjectFile.media_status != "ready",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return
    if row.media_attempts >= MAX_ATTEMPTS:  # earlier runs crashed or timed out: give up
        await _mark_failed(db, organization_id, file_id)
        return
    row.media_attempts = row.media_attempts + 1
    attempts = row.media_attempts
    size_bytes, storage_key, uploaded_at = row.size_bytes, row.storage_key, row.uploaded_at
    thumb, preview = thumb_key(row), preview_key(row)
    await db.commit()

    if size_bytes > MAX_PROCESSING_BYTES:
        await _mark_failed(db, organization_id, file_id)
        return

    path = None
    try:
        path = await storage.download_to_temp(storage_key, max_bytes=MAX_PROCESSING_BYTES)
        derived = await asyncio.to_thread(media_processing.make_derivatives, path)
        await storage.put_object(thumb, derived.thumb, content_type=JPEG)
        await storage.put_object(preview, derived.preview, content_type=JPEG)
        taken_on = derived.taken_on
        if taken_on is None and uploaded_at is not None:
            zone = await orgs.get_org_timezone_for_job(db, organization_id)
            taken_on = local_date(uploaded_at, zone)
        await db.execute(
            update(ProjectFile)
            .where(ProjectFile.id == file_id, ProjectFile.organization_id == organization_id)
            .values(thumb_key=thumb, preview_key=preview, photo_date=taken_on, media_status="ready")
        )
        await db.commit()
    except (media_processing.MediaDecodeError, storage.ObjectTooLargeError):
        await db.rollback()
        await _mark_failed(db, organization_id, file_id)
    except storage.StorageUnavailableError:
        await db.rollback()
        if attempts >= MAX_ATTEMPTS:
            await _mark_failed(db, organization_id, file_id)
            return
        raise
    except Exception:
        await db.rollback()
        if attempts >= MAX_ATTEMPTS:
            await _mark_failed(db, organization_id, file_id)
            return
        raise
    finally:
        if path is not None:
            with contextlib.suppress(OSError):
                path.unlink()


# --- Links ------------------------------------------------------------------------------------


def media_for(rows: Sequence[ProjectFile]) -> dict[UUID, FileMediaOut]:
    """Media facts per file id. Presigning is local computation, so a page costs no network
    calls. Callers pass only rows the requester may see."""
    out: dict[UUID, FileMediaOut] = {}
    for row in rows:
        url = None
        if row.media_status == "ready" and row.thumb_key:
            url = storage.presign_get(
                row.thumb_key,
                ttl_s=THUMB_TTL_SECONDS,
                download_name=None,
                inline=True,
                content_type=JPEG,
            )
        out[row.id] = FileMediaOut(
            status=cast(MediaStatus, row.media_status), thumbnail_url=url, photo_date=row.photo_date
        )
    return out


async def _view_out(db: AsyncSession, ctx: TenantContext, row: ProjectFile) -> FileViewOut:
    ttl = get_settings().file_link_ttl_seconds
    preview_url: str | None = None
    pdf_url: str | None = None
    if row.kind == "image":
        key, ctype = "", ""
        if row.media_status == "ready" and row.preview_key:
            key, ctype = row.preview_key, JPEG
        elif row.mime_type in _BROWSER_IMAGES:
            key, ctype = row.storage_key, row.mime_type
        if key:
            preview_url = storage.presign_get(
                key, ttl_s=ttl, download_name=None, inline=True, content_type=ctype
            )
    elif row.mime_type == PDF:
        pdf_url = storage.presign_get(
            row.storage_key,
            ttl_s=ttl,
            download_name=files_service.download_name(row),
            inline=True,
            content_type=PDF,
        )
    file_out = (await files_service.to_file_outs(db, ctx, [row]))[0]
    return FileViewOut(
        file=file_out,
        preview_url=preview_url,
        pdf_url=pdf_url,
        download_url=files_service.sign_download(row, inline=False).url,
    )


async def get_view_links(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> FileViewOut:
    """Links for the viewer of one file (builder side)."""
    ctx.require(Perm.FILES_MANAGE)
    row = await files_service.load_visible_file(db, ctx, file_id)
    return await _view_out(db, ctx, row)


async def get_view_links_for_audience(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    project_id: UUID,
    file_id: UUID,
    audience: Audience,
) -> FileViewOut:
    """Links for a file of `project_id` shared with `audience`; NotFoundError for anything else
    (the single S1-012 rule decides). Same caller duty as the other audience functions."""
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
        raise NotFoundError(files_service.FILE_NOT_FOUND)
    return await _view_out(db, ctx, row)


# --- Gallery ----------------------------------------------------------------------------------


def _decode_photo_cursor(cursor: str | None) -> tuple[date, datetime, UUID] | None:
    values = decode_cursor(cursor, arity=3)
    if values is None:
        return None
    return cursor_date(values[0]), cursor_datetime(values[1]), cursor_uuid(values[2])


async def _photo_page(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    project_id: UUID,
    audience: Audience | None,
    folder_id: UUID | None,
    cursor: str | None,
    limit: int,
) -> PhotoPage:
    after = _decode_photo_cursor(cursor)
    zone = await orgs.get_org_timezone(db, ctx)
    group_date = func.coalesce(
        ProjectFile.photo_date, sql_cast(func.timezone(zone.key, ProjectFile.uploaded_at), Date)
    ).label("group_date")
    stmt: Select[Any] = select(ProjectFile, group_date).where(  # type: ignore[assignment]
        ProjectFile.organization_id == ctx.organization_id,
        ProjectFile.project_id == project_id,
        ProjectFile.status == "ready",
        ProjectFile.deleted_at.is_(None),
        ProjectFile.kind == "image",
    )
    if audience is not None:
        stmt = stmt.where(visible_to_audience(audience))
    if folder_id is not None:
        stmt = stmt.where(ProjectFile.folder_id == folder_id)
    if after is not None:  # sort bounds only, inside the org- and project-scoped query
        stmt = stmt.where(
            tuple_(group_date, ProjectFile.uploaded_at, ProjectFile.id) < tuple_(*after)
        )
    stmt = stmt.order_by(
        group_date.desc(), ProjectFile.uploaded_at.desc(), ProjectFile.id.desc()
    ).limit(limit + 1)
    found = list((await db.execute(stmt)).all())
    next_cursor = None
    if len(found) > limit:
        found = found[:limit]
        last_row, last_day = found[-1][0], found[-1][1]
        next_cursor = encode_cursor([last_day, last_row.uploaded_at, last_row.id])
    outs = await files_service.to_file_outs(db, ctx, [item[0] for item in found])
    return PhotoPage(
        items=[
            PhotoOut(id=out.id, file=out, group_date=item[1])
            for out, item in zip(outs, found, strict=True)
        ],
        next_cursor=next_cursor,
    )


async def list_photos(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    *,
    folder_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PHOTO_LIMIT,
) -> PhotoPage:
    """The project's images grouped by day, newest first (builder side: every photo)."""
    ctx.require(Perm.FILES_MANAGE)
    project = await projects.require_visible_project(db, ctx, project_id)
    return await _photo_page(
        db,
        ctx,
        project_id=project.id,
        audience=None,
        folder_id=folder_id,
        cursor=cursor,
        limit=limit,
    )


async def list_photos_for_audience(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    project_id: UUID,
    audience: Audience,
    folder_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PHOTO_LIMIT,
) -> PhotoPage:
    """The photos of `project_id` shared with `audience` (S1-012 rule); thumbnails are signed
    only for these rows. The caller must already have checked that the client or sub may see
    the project."""
    return await _photo_page(
        db,
        ctx,
        project_id=project_id,
        audience=audience,
        folder_id=folder_id,
        cursor=cursor,
        limit=min(max(limit, 1), 100),
    )
