"""S1-013 AC2: the date a photo shows, and upright derivatives."""

import io
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.modules.files import media_processing, service_media
from app.modules.files.models import ProjectFile
from tests.files.helpers import FilesOrg, make_ready_file
from tests.files.media_helpers import image_bytes
from tests.leads.activity.kit import set_timezone


def _write(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "in.bin"
    path.write_bytes(data)
    return path


def _size(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


def test_exif_date_taken_is_used(tmp_path: Path) -> None:
    derived = media_processing.make_derivatives(
        _write(tmp_path, image_bytes(taken="2024:05:17 14:03:22", modified="2025:01:01 00:00:00"))
    )
    assert derived.taken_on == date(2024, 5, 17)


def test_exif_date_time_is_the_fallback(tmp_path: Path) -> None:
    derived = media_processing.make_derivatives(
        _write(tmp_path, image_bytes(modified="2023:11:02 23:59:59"))
    )
    assert derived.taken_on == date(2023, 11, 2)


@pytest.mark.parametrize("raw", ["0000:00:00 00:00:00", "garbage", "", "2024-05-17"])
def test_unset_or_broken_exif_date_is_none(raw: str) -> None:
    assert media_processing.parse_exif_date(raw) is None


def test_no_exif_has_no_taken_date(tmp_path: Path) -> None:
    assert media_processing.make_derivatives(_write(tmp_path, image_bytes("png"))).taken_on is None


def test_orientation_6_gives_a_portrait_derivative(tmp_path: Path) -> None:
    """A 200x100 image tagged "rotate 90" is shown upright: 100 wide, 200 tall."""
    derived = media_processing.make_derivatives(
        _write(tmp_path, image_bytes(size=(200, 100), orientation=6))
    )
    assert _size(derived.thumb) == (100, 200)
    assert _size(derived.preview) == (100, 200)


def test_sizes_and_exif_stripped(tmp_path: Path) -> None:
    derived = media_processing.make_derivatives(
        _write(tmp_path, image_bytes(size=(3000, 1500), taken="2024:05:17 14:03:22"))
    )
    assert _size(derived.thumb) == (400, 200)
    assert _size(derived.preview) == (2048, 1024)
    assert len(Image.open(io.BytesIO(derived.preview)).getexif()) == 0


def test_garbage_is_a_decode_error(tmp_path: Path) -> None:
    with pytest.raises(media_processing.MediaDecodeError):
        media_processing.make_derivatives(_write(tmp_path, b"not an image at all"))


async def _process(db: AsyncSession, org: FilesOrg, uploaded_at: datetime) -> ProjectFile:
    row = await make_ready_file(
        db, org.ctx, org.project_id, name="site.jpg", uploaded_at=uploaded_at
    )
    await storage.put_object(row.storage_key, image_bytes(), content_type="image/jpeg")
    await service_media.process_media(db, organization_id=org.organization_id, file_id=row.id)
    await db.rollback()
    return (await db.execute(select(ProjectFile).where(ProjectFile.id == row.id))).scalar_one()


async def test_no_exif_uses_the_org_local_upload_date(
    db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """Uploaded 02:00 UTC on Jan 1: still Dec 31 in Los Angeles, already Jan 1 in Berlin."""
    when = datetime(2024, 1, 1, 2, 0, tzinfo=UTC)
    await set_timezone(db_session, org_a.organization_id, "America/Los_Angeles")
    await db_session.commit()
    row = await _process(db_session, org_a, when)
    assert row.photo_date == date(2023, 12, 31)
    assert row.media_status == "ready"

    await set_timezone(db_session, org_a.organization_id, "Europe/Berlin")
    await db_session.commit()
    row = await _process(db_session, org_a, when)
    assert row.photo_date == date(2024, 1, 1)


def test_pixel_limit_is_hard_between_one_and_two_times(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pillow only errors above 2x its limit; ours rejects anything over 1x (B1). The decode must
    not even start."""
    monkeypatch.setattr(media_processing, "MAX_IMAGE_PIXELS", 100)  # the 12x12 image is 1.44x
    path = _write(tmp_path, image_bytes(size=(12, 12)))
    monkeypatch.setattr(Image.Image, "draft", lambda *a, **k: pytest.fail("decode started"))
    with Image.open(path) as probe:
        assert 100 < probe.width * probe.height <= 200
    with pytest.raises(media_processing.MediaDecodeError):
        media_processing.make_derivatives(path)
