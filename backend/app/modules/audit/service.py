"""Audit trail writer. Rows join the caller's transaction; this never commits.

Never pass passwords, tokens or token hashes in `metadata`.
"""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select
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


async def users_seen_in_organization(
    db: AsyncSession, organization_id: UUID, user_ids: Collection[UUID]
) -> set[UUID]:
    """The ids in `user_ids` that this organization's audit trail ties to it: the actor of one
    of its rows, or the member a `membership.removed` row took out. Used to keep former members'
    names resolvable without opening names of users the organization never had."""
    ids = set(user_ids)
    if not ids:
        return set()
    removed_user = AuditLog.metadata_["user_id"].astext
    rows = await db.execute(
        select(AuditLog.actor_user_id, removed_user).where(
            AuditLog.organization_id == organization_id,
            or_(
                AuditLog.actor_user_id.in_(ids),
                and_(
                    AuditLog.action == "membership.removed",
                    removed_user.in_([str(i) for i in ids]),
                ),
            ),
        )
    )
    wanted = {str(i): i for i in ids}
    seen: set[UUID] = set()
    for actor, removed in rows.all():
        if actor in ids:
            seen.add(actor)
        if removed in wanted:
            seen.add(wanted[removed])
    return seen
