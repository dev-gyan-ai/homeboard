"""Files: media hooks (S1-011 creates this stub; S1-013 owns it afterwards and replaces the
bodies, keeping the signatures)."""

from collections.abc import Sequence
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.files.models import ProjectFile
from app.modules.files.schemas import FileMediaOut

MediaStatus = Literal["none", "pending", "ready", "failed"]


async def after_upload_committed(db: AsyncSession, ctx: TenantContext, file_id: UUID) -> None:
    """Called after a file became `ready` and was committed (S1-013 queues previews here)."""
    return None


def media_for(rows: Sequence[ProjectFile]) -> dict[UUID, FileMediaOut]:
    """Media facts per file id (S1-013 adds signed thumbnail links)."""
    return {
        row.id: FileMediaOut(
            status=cast(MediaStatus, row.media_status),
            thumbnail_url=None,
            photo_date=row.photo_date,
        )
        for row in rows
    }
