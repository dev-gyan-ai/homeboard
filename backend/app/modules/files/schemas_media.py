"""Files media schemas (S1-013): viewer links and the photo gallery."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel

from app.core.pagination import CursorPage
from app.modules.files.schemas import FileOut


class FileViewOut(BaseModel):
    """Short-lived links for the viewer. `preview_url` is set for images that can be shown (the
    2048 px derivative, or the original when it is a browser-safe type); `pdf_url` for PDFs."""

    file: FileOut
    preview_url: str | None
    pdf_url: str | None
    download_url: str


class PhotoOut(BaseModel):
    id: UUID  # the file id (same as `file.id`)
    file: FileOut
    group_date: date  # the day the gallery groups this photo under


class PhotoPage(CursorPage[PhotoOut]):
    pass


class GenerateMediaPayload(BaseModel):
    """Job payload: ids only."""

    organization_id: UUID
    file_id: UUID
