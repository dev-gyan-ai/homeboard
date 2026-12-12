"""Audit trail writer. Rows join the caller's transaction; this never commits.

Never pass passwords, tokens or token hashes in `metadata`.
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog


async def record(
    db: AsyncSession,
    *,
    action: str,
    actor_user_id: UUID | None = None,
    organization_id: UUID | None = None,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            action=action,
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            ip=ip,
            user_agent=user_agent[:300] if user_agent else None,
            metadata_=metadata or {},
        )
    )
