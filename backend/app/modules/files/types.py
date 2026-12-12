"""The upload allowlist (S1-011 AC3): extension -> canonical type, kind and the declared browser
types accepted for it. No SVG, HTML, scripts or executables; anything not listed is rejected.

The stored and served type is always the canonical one from this table, never the browser's.
"""

import unicodedata
from dataclasses import dataclass
from enum import StrEnum

MAX_FILE_BYTES = 100 * 1024 * 1024  # 104857600
MAX_FILE_MB = MAX_FILE_BYTES // (1024 * 1024)
MAX_BATCH_FILES = 20
MAX_NAME_LENGTH = 255


class FileKind(StrEnum):
    DOCUMENT = "document"
    IMAGE = "image"
    OTHER = "other"


@dataclass(frozen=True)
class FileType:
    mime: str
    kind: FileKind
    # Declared browser types accepted besides empty and application/octet-stream. An entry
    # ending in "/*" matches a whole family (e.g. "image/*").
    declared: tuple[str, ...]


_OFFICE = (
    "application/msword",
    "application/vnd.ms-*",
    "application/vnd.openxmlformats-officedocument.*",
)
_IMAGE = ("image/*",)


def _doc(mime: str, *extra: str) -> FileType:
    return FileType(mime, FileKind.DOCUMENT, (mime, *extra))


ALLOWED: dict[str, FileType] = {
    # documents
    "pdf": _doc("application/pdf", "application/x-pdf"),
    "doc": _doc("application/msword", *_OFFICE),
    "docx": _doc(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", *_OFFICE
    ),
    "xls": _doc("application/vnd.ms-excel", *_OFFICE),
    "xlsx": _doc("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", *_OFFICE),
    "ppt": _doc("application/vnd.ms-powerpoint", *_OFFICE),
    "pptx": _doc(
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", *_OFFICE
    ),
    # Windows reports .csv as application/vnd.ms-excel
    "csv": _doc("text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"),
    "txt": _doc("text/plain"),
    # images
    "jpg": FileType("image/jpeg", FileKind.IMAGE, _IMAGE),
    "jpeg": FileType("image/jpeg", FileKind.IMAGE, _IMAGE),
    "png": FileType("image/png", FileKind.IMAGE, _IMAGE),
    "gif": FileType("image/gif", FileKind.IMAGE, _IMAGE),
    "webp": FileType("image/webp", FileKind.IMAGE, _IMAGE),
    "heic": FileType("image/heic", FileKind.IMAGE, _IMAGE),
    "heif": FileType("image/heif", FileKind.IMAGE, _IMAGE),
    "tif": FileType("image/tiff", FileKind.IMAGE, _IMAGE),
    "tiff": FileType("image/tiff", FileKind.IMAGE, _IMAGE),
    # other
    "dwg": FileType(
        "image/vnd.dwg",
        FileKind.OTHER,
        (
            "image/vnd.dwg",
            "image/x-dwg",
            "application/acad",
            "application/x-acad",
            "application/autocad_dwg",
            "application/dwg",
            "application/x-dwg",
            "application/x-autocad",
            "drawing/dwg",
        ),
    ),
    "zip": FileType(
        "application/zip",
        FileKind.OTHER,
        ("application/zip", "application/x-zip-compressed", "application/x-zip", "multipart/x-zip"),
    ),
}

# Declared types that are always refused, even under an accepted family.
_NEVER_DECLARED = frozenset({"image/svg+xml", "text/html", "application/xhtml+xml"})


def extension_of(name: str) -> str | None:
    """The lower-case text after the last dot, or None if there is none."""
    stem, dot, ext = name.rpartition(".")
    if not dot or not ext or not stem.strip():
        return None
    return ext.lower()


def normalize_declared(declared: str | None) -> str:
    """`"Image/JPEG; charset=x"` -> `"image/jpeg"`; None -> `""`."""
    return (declared or "").split(";", 1)[0].strip().lower()


def declared_type_ok(file_type: FileType, declared: str | None) -> bool:
    value = normalize_declared(declared)
    if value in ("", "application/octet-stream"):
        return True
    if value in _NEVER_DECLARED:
        return False
    for accepted in file_type.declared:
        if accepted.endswith("*"):
            if value.startswith(accepted[:-1]) and len(value) > len(accepted) - 1:
                return True
        elif value == accepted:
            return True
    return False


# Invisible characters that can disguise a name (e.g. "invoice<U+202E>fdp.exe" shows as
# "invoiceexe.pdf"): bidirectional overrides/isolates and marks.
_BIDI_CONTROLS = frozenset(
    chr(c) for c in (0x200E, 0x200F, 0x061C, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
)


# Zero-width characters that would let a name look empty or hide padding (S1-011 review A5):
# zero-width space, zero-width no-break space / BOM and word joiner are never meaningful in a
# file name, so they are always dropped.
_ZERO_WIDTH_DROPPED = frozenset("​⁠﻿")
# Zero-width non-joiner and joiner shape Persian, Indic and emoji text, so they are kept between
# other characters, but dropped at either end, where they only pad the name.
_JOINERS = "‌‍"


def _trim(text: str) -> str:
    """Strip whitespace and joiners from both ends until neither is left there."""
    while True:
        trimmed = text.strip().strip(_JOINERS)
        if trimmed == text:
            return text
        text = trimmed


def clean_name(raw: str) -> str:
    """NFC-normalize, drop control, surrogate, bidi-control and zero-width characters, replace
    `/` and `\\` with `_`, trim (whitespace and joiners). The result may be empty (the caller
    rejects it) or longer than allowed."""
    text = unicodedata.normalize("NFC", raw)
    kept = []
    for ch in text:
        category = unicodedata.category(ch)
        if category in ("Cc", "Cs") or ch in _BIDI_CONTROLS or ch in _ZERO_WIDTH_DROPPED:
            continue
        kept.append("_" if ch in "/\\" else ch)
    return _trim("".join(kept))
