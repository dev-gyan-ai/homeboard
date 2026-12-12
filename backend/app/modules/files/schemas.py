"""Files request and response schemas (S1-011). Fixed here so S1-012 and S1-013 never change
them; their own schemas go in `schemas_folders.py` / `schemas_media.py`."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.pagination import CursorPage
from app.modules.files.types import MAX_NAME_LENGTH, FileKind

# Sizes are checked against the 100 MB limit in the service, so the error names the file. The
# schema only refuses non-integers (strict: no floats, strings or booleans) and absurd values.
SizeBytes = Annotated[int, Field(strict=True, ge=1, le=2**53)]
FileName = Annotated[str, Field(min_length=1, max_length=MAX_NAME_LENGTH)]


class UserRef(BaseModel):
    id: UUID
    name: str


class FileMediaOut(BaseModel):
    status: Literal["none", "pending", "ready", "failed"]
    thumbnail_url: str | None
    photo_date: date | None


class FileOut(BaseModel):
    id: UUID
    project_id: UUID
    folder_id: UUID | None
    name: str
    extension: str
    kind: FileKind
    mime_type: str
    size_bytes: int
    uploaded_by: UserRef
    uploaded_at: datetime
    visible_to_client: bool
    visible_to_subs: bool
    media: FileMediaOut


class FilePage(CursorPage[FileOut]):
    pass


class UploadIntentIn(BaseModel):
    name: FileName
    size_bytes: SizeBytes
    # The browser's File.type; may be empty. Checked against the extension's family only.
    declared_type: Annotated[str | None, Field(max_length=100)] = None


class CreateUploadsIn(BaseModel):
    folder_id: UUID | None = None
    # At most 20 per batch, checked in the service (a message the UI can show); 200 is only a
    # hard cap on the request size.
    files: Annotated[list[UploadIntentIn], Field(min_length=1, max_length=200)]


class PresignedUploadOut(BaseModel):
    url: str
    method: Literal["PUT"]
    # Send exactly these headers with the raw file as the body. The length is signed too: the
    # browser sets Content-Length itself, and a body of another size is refused by storage.
    headers: dict[str, str]
    expires_at: datetime


class UploadTicketOut(BaseModel):
    file_id: UUID
    name: str
    upload: PresignedUploadOut


class CreateUploadsOut(BaseModel):
    uploads: list[UploadTicketOut]


class RenameFileIn(BaseModel):
    name: FileName


class SignedLinkOut(BaseModel):
    url: str
    expires_at: datetime
