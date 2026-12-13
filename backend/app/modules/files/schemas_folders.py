"""Folder and sharing schemas (S1-012). Names are cleaned and length-checked in the service
(same rules as file names), so the schema only caps the raw size."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool

# Raw cap only; the cleaned name must be 1 to 80 characters (checked in the service).
FolderNameIn = Annotated[str, Field(max_length=400)]


class FolderOut(BaseModel):
    id: UUID
    parent_id: UUID | None
    name: str
    depth: int
    is_default: bool
    visible_to_client: bool
    visible_to_subs: bool
    file_count: int
    child_count: int


class FolderCreate(BaseModel):
    name: FolderNameIn
    parent_id: UUID | None = None


class FolderUpdate(BaseModel):
    name: FolderNameIn | None = None
    visible_to_client: StrictBool | None = None
    visible_to_subs: StrictBool | None = None


class ShareImpactOut(BaseModel):
    file_count: int
    shared_file_count: int


class MoveFileIn(BaseModel):
    folder_id: UUID | None


class FileSharingUpdate(BaseModel):
    visible_to_client: StrictBool | None = None
    visible_to_subs: StrictBool | None = None
