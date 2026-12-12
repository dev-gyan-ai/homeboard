"""Files: folder hooks (S1-011 creates this stub; S1-012 owns it afterwards and replaces the body,
keeping the signature)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext


async def resolve_target_folder(
    db: AsyncSession, ctx: TenantContext, *, project_id: UUID, folder_id: UUID | None
) -> UUID | None:
    """The folder new uploads go into. No folders exist before S1-012: `None` stays `None`, and
    any id is not found."""
    if folder_id is None:
        return None
    raise NotFoundError("Folder not found.")
