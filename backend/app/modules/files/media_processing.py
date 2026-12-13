"""Image derivatives (S1-013): a 400 px thumbnail, a 2048 px preview and the date taken.

Pure CPU work on a local file, run in a worker thread by the job. EXIF is stripped from the
derivatives (GPS never leaves the original), the orientation tag is applied so photos are upright,
and the "taken" date is the camera's wall-clock date (no time zone conversion).
"""

import io
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps, UnidentifiedImageError

THUMB_SIZE = 400
PREVIEW_SIZE = 2048
JPEG_QUALITY = 80
MAX_IMAGE_PIXELS = 120_000_000

_EXIF_IFD = 0x8769
_DATE_TIME_ORIGINAL = 36867
_DATE_TIME = 306
_REGISTER_LOCK = threading.Lock()
_registered = False


class MediaDecodeError(Exception):
    """The file can't be decoded as an image (corrupt, unsupported or too large in pixels)."""


@dataclass(frozen=True)
class Derivatives:
    thumb: bytes
    preview: bytes
    taken_on: date | None


def _register_heif() -> None:
    global _registered
    with _REGISTER_LOCK:
        if not _registered:
            pillow_heif.register_heif_opener()
            _registered = True


def parse_exif_date(raw: object) -> date | None:
    """`"2024:05:17 14:03:22"` -> the date; anything else (unset clock, garbage) -> None."""
    if isinstance(raw, bytes):
        raw = raw.decode("ascii", errors="ignore")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw.strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S").date()
    except ValueError:
        return None


def _taken_on(image: Image.Image) -> date | None:
    try:
        exif = image.getexif()
        original = exif.get_ifd(_EXIF_IFD).get(_DATE_TIME_ORIGINAL)
        return parse_exif_date(original) or parse_exif_date(exif.get(_DATE_TIME))
    except (OSError, ValueError, SyntaxError, KeyError, TypeError):
        return None


def _flatten(image: Image.Image) -> Image.Image:
    """RGB for JPEG output; transparent areas become white."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue()


def make_derivatives(path: Path) -> Derivatives:
    """Thumbnail, preview and date taken of the image at `path`. Raises `MediaDecodeError` for
    anything Pillow can't decode."""
    _register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(path) as opened:
            if opened.width * opened.height > MAX_IMAGE_PIXELS:
                raise MediaDecodeError("TooManyPixels")
            taken_on = _taken_on(opened)
            opened.draft("RGB", (PREVIEW_SIZE, PREVIEW_SIZE))  # JPEG: decode at reduced size
            upright = ImageOps.exif_transpose(opened)
            rgb = _flatten(upright)
        rgb.thumbnail((PREVIEW_SIZE, PREVIEW_SIZE), Image.Resampling.LANCZOS)
        preview = _jpeg(rgb)
        rgb.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.Resampling.LANCZOS)
        thumb = _jpeg(rgb)
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        MemoryError,
    ) as exc:
        raise MediaDecodeError(type(exc).__name__) from None
    return Derivatives(thumb=thumb, preview=preview, taken_on=taken_on)
