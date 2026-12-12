"""Lead activity and follow-up routes (S1-005).

Included by `app.modules.leads.router` before the `/leads...` routes. Sub-resources use their own
top-level paths (`/lead-activities/{id}`, `/lead-follow-ups/{id}`). Every route requires
`leads.manage` (the services check again). "Today" is always the organization's, computed on the
server; no route takes a date to compare against.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.leads.activity import service
from app.modules.leads.activity.schemas import (
    ActivityCreate,
    ActivityOut,
    ActivityUpdate,
    FollowUpOut,
    FollowUpScope,
    FollowUpSet,
    LeadFollowUpState,
    TimelineEntry,
)

router = APIRouter(tags=["leads"])

LeadsManager = Annotated[TenantContext, require_permission(Perm.LEADS_MANAGE)]


@router.get("/leads/{lead_id}/timeline")
async def list_lead_timeline(
    lead_id: UUID, ctx: LeadsManager, db: DbSession
) -> list[TimelineEntry]:
    """The lead's timeline, newest first: notes, calls, emails, completed follow-ups, removal
    tombstones, creation and status changes (at most 500 entries)."""
    return await service.list_timeline(db, ctx, lead_id)


@router.post("/leads/{lead_id}/activities", status_code=201)
async def add_lead_activity(
    lead_id: UUID, body: ActivityCreate, ctx: LeadsManager, db: DbSession
) -> ActivityOut:
    """Log a note, call or email (1-2000 characters). `occurred_at` defaults to now."""
    return await service.add_activity(db, ctx, lead_id, body)


@router.get("/lead-activities/{activity_id}")
async def get_lead_activity(activity_id: UUID, ctx: LeadsManager, db: DbSession) -> ActivityOut:
    """One live activity. Removed, foreign, or on an archived lead: 404."""
    return await service.get_activity(db, ctx, activity_id)


@router.patch("/lead-activities/{activity_id}")
async def update_lead_activity(
    activity_id: UUID, body: ActivityUpdate, ctx: LeadsManager, db: DbSession
) -> ActivityOut:
    """Edit a manual entry. Only its author or an Owner (403 otherwise); system entries: 403."""
    return await service.update_activity(db, ctx, activity_id, body)


@router.delete("/lead-activities/{activity_id}", status_code=204, response_class=Response)
async def remove_lead_activity(activity_id: UUID, ctx: LeadsManager, db: DbSession) -> None:
    """Remove a manual entry (soft delete; the timeline keeps a tombstone). Author or Owner."""
    await service.remove_activity(db, ctx, activity_id)


@router.get("/leads/{lead_id}/follow-up")
async def get_lead_follow_up(lead_id: UUID, ctx: LeadsManager, db: DbSession) -> LeadFollowUpState:
    """The lead's open follow-up (or null) and the organization's today."""
    return await service.get_lead_follow_up(db, ctx, lead_id)


@router.put("/leads/{lead_id}/follow-up")
async def set_lead_follow_up(
    lead_id: UUID, body: FollowUpSet, ctx: LeadsManager, db: DbSession
) -> FollowUpOut:
    """Set the follow-up, replacing any open one. 422 `due_in_past`, `lead_closed` (Won/Lost) or
    `invalid_assignee`."""
    return await service.set_follow_up(db, ctx, lead_id, body)


@router.get("/lead-follow-ups")
async def list_follow_ups_due(
    ctx: LeadsManager, db: DbSession, scope: FollowUpScope = "mine"
) -> list[FollowUpOut]:
    """Open follow-ups overdue, due today or in the next 7 days, sorted by date (each with its
    `bucket`). `mine`: assigned to the caller; `all`: everyone's."""
    return await service.list_follow_ups_due(db, ctx, scope=scope)


@router.get("/lead-follow-ups/{follow_up_id}")
async def get_follow_up(follow_up_id: UUID, ctx: LeadsManager, db: DbSession) -> FollowUpOut:
    """One follow-up (any status)."""
    return await service.get_follow_up(db, ctx, follow_up_id)


@router.post("/lead-follow-ups/{follow_up_id}/complete", status_code=204, response_class=Response)
async def complete_follow_up(follow_up_id: UUID, ctx: LeadsManager, db: DbSession) -> None:
    """Mark an open follow-up done; the timeline gets a "Follow-up done" entry."""
    await service.complete_follow_up(db, ctx, follow_up_id)


@router.delete("/lead-follow-ups/{follow_up_id}", status_code=204, response_class=Response)
async def clear_follow_up(follow_up_id: UUID, ctx: LeadsManager, db: DbSession) -> None:
    """Clear an open follow-up (no timeline entry)."""
    await service.clear_follow_up(db, ctx, follow_up_id)
