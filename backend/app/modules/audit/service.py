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
    """Add one audit row to the caller's transaction.

    Invariant (relied on by `users_seen_in_organization`, which makes names readable): a row with
    an `organization_id` names as `actor_user_id` only the member acting in that organization
    (for `org.created`, the creator, who becomes its Owner), never a user id taken from a request
    payload or picked "on behalf of" someone. Only `orgs.service.remove_member` writes
    `membership.removed`, with `metadata.user_id` from a membership of that same organization.
    Breaking either rule lets an organization resolve the name of a user it never had."""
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
    names resolvable without opening names of users the organization never had.

    Trusts the invariant in `record`: org-scoped rows name only the acting member (or the org's
    creator) as actor, and only `orgs.service.remove_member` writes `membership.removed`. A row
    whose actor or removed user comes from a payload would leak that user's name to this org."""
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
