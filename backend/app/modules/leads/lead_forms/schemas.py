"""Builder-side lead form settings schemas (S1-007).

`public_url` and `embed_snippet` are built on the server so there is one source of truth for the
text the builder copies. The URL holds only the public key."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class LeadFormOut(BaseModel):
    id: UUID
    enabled: bool
    public_url: str
    embed_snippet: str
    key_rotated_at: datetime | None
    updated_at: datetime


class LeadFormUpdate(BaseModel):
    enabled: bool
