"""Shared helpers for the S1-005 activity and follow-up tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.contacts.models import Contact
from app.modules.leads.activity.models import LeadActivity, LeadFollowUp
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from app.modules.orgs.models import Membership, Organization, RolePermission
from tests.factories import make_org, make_user, tenant_context
from tests.leads.leadkit import lead

ACTIVITIES = "/api/v1/lead-activities"
FOLLOW_UPS = "/api/v1/lead-follow-ups"


def timeline_url(lead_id: UUID) -> str:
    return f"/api/v1/leads/{lead_id}/timeline"


def activities_url(lead_id: UUID) -> str:
    return f"/api/v1/leads/{lead_id}/activities"


def follow_up_url(lead_id: UUID) -> str:
    return f"/api/v1/leads/{lead_id}/follow-up"


async def set_timezone(db: AsyncSession, org_id: UUID, zone: str | None) -> None:
    """Store the organization's zone directly (None: no zone stored, so the default applies)."""
    if zone is None:
        await db.execute(
            text("UPDATE organizations SET settings = settings - 'timezone' WHERE id = :id"),
            {"id": org_id},
        )
    else:
        await db.execute(
            text(
                "UPDATE organizations SET settings = "
                "jsonb_set(coalesce(settings, '{}'::jsonb), '{timezone}', "
                "to_jsonb(CAST(:z AS text)))"
                " WHERE id = :id"
            ),
            {"id": org_id, "z": zone},
        )
    await db.commit()


async def set_changed_at(db: AsyncSession, change_id: UUID, at: datetime) -> None:
    """Move a status-history row in time (inside one test transaction `now()` never changes)."""
    await db.execute(
        text("UPDATE lead_status_changes SET changed_at = :at WHERE id = :id"),
        {"id": change_id, "at": at},
    )
    await db.commit()


@dataclass
class CommittedOrg:
    org_id: UUID
    owner_id: UUID
    lead_id: UUID


@asynccontextmanager
async def committed_org(engine: AsyncEngine, settings: Settings) -> AsyncIterator[CommittedOrg]:
    """An organization with one lead, committed for real (for tests with several sessions),
    deleted afterwards."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        owner = await make_user(db, settings)
        org = await make_org(db, owner)
        ctx = await tenant_context(db, owner.id, org.id)
        created = await lead(db, ctx, title="Committed")
    try:
        yield CommittedOrg(org_id=org.id, owner_id=owner.id, lead_id=created.id)
    finally:
        async with AsyncSession(engine) as db:
            for model in (
                LeadActivity,
                LeadFollowUp,
                LeadStatusChange,
                LeadContact,
                Lead,
                Contact,
                AuditLog,
                RolePermission,
            ):
                await db.execute(delete(model).where(model.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()
