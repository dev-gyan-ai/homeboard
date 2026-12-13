"""Helpers for the media tests (S1-013): real images generated in memory."""

import io
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import pillow_heif
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.modules.files.models import ProjectFile
from app.modules.files.service import storage_key
from app.modules.files.types import ALLOWED
from tests.files.helpers import FilesOrg

_EXIF_IFD = 0x8769
_ORIENTATION = 0x0112

CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "heic": "image/heic",
}
_FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "heic": "HEIF"}


def image_bytes(
    ext: str = "jpg",
    size: tuple[int, int] = (640, 480),
    *,
    taken: str | None = None,
    modified: str | None = None,
    orientation: int | None = None,
) -> bytes:
    """A small real image. `taken` is the EXIF DateTimeOriginal ("2024:05:17 14:03:22"),
    `modified` the EXIF DateTime, `orientation` the EXIF orientation tag (JPEG only)."""
    pillow_heif.register_heif_opener()
    image = Image.new("RGB", size, (200, 120, 40))
    exif = Image.Exif()
    if taken:
        exif[_EXIF_IFD] = {36867: taken}
    if modified:
        exif[306] = modified
    if orientation:
        exif[_ORIENTATION] = orientation
    out = io.BytesIO()
    kwargs: dict[str, Any] = {"exif": exif} if ext == "jpg" and len(exif) else {}
    image.save(out, format=_FORMATS[ext], **kwargs)
    return out.getvalue()


async def fetch(url: str) -> httpx.Response:
    async with httpx.AsyncClient(timeout=30) as browser:
        return await browser.get(url)


async def fetch_image(url: str) -> Image.Image:
    response = await fetch(url)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    image = Image.open(io.BytesIO(response.content))
    image.load()
    return image


async def add_photos(
    db: AsyncSession,
    org: FilesOrg,
    count: int,
    *,
    start: datetime,
    folder_id: UUID | None = None,
    step: timedelta = timedelta(minutes=7),
    photo_date: date | None = None,
    name: str = "p",
) -> list[ProjectFile]:
    """`count` ready image rows (no stored objects), uploaded `step` apart from `start`."""
    rows: list[ProjectFile] = []
    for index in range(count):
        file_id = uuid7()
        rows.append(
            ProjectFile(
                id=file_id,
                organization_id=org.organization_id,
                project_id=org.project_id,
                folder_id=folder_id,
                name=f"{name}{index}.jpg",
                extension="jpg",
                mime_type=ALLOWED["jpg"].mime,
                kind="image",
                size_bytes=1000,
                storage_key=storage_key(org.organization_id, org.project_id, file_id),
                status="ready",
                uploaded_by_user_id=org.owner_id,
                uploaded_at=start + step * index,
                photo_date=photo_date,
            )
        )
    db.add_all(rows)
    await db.commit()
    return rows


def ids(items: Sequence[dict[str, Any]]) -> list[str]:
    return [item["id"] for item in items]


NOW = datetime(2026, 6, 15, 18, 0, tzinfo=UTC)
