"""Leads activity (S1-005): the activity log and follow-ups.

Adapters call the real activity service. An activity's or follow-up's own routes address it by
id; the list routes are per lead (timeline) or per organization (follow-ups due).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.contacts import service as contacts
from app.modules.leads import service as leads
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.schemas import ActivityCreate, ActivityUpdate, FollowUpSet
from app.modules.leads.schemas import LeadContactIn, LeadCreate, LeadFilters
from app.modules.orgs import service as orgs
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _new_lead(org: OrgHandle, session: AsyncSession, title: str) -> UUID:
    contact = await contacts.create_linked_contact(
        session, org.ctx, type="client", name=f"{title} contact", email=None, phone=None
    )
    out = await leads.create_lead(
        session,
        org.ctx,
        LeadCreate(title=title, contacts=[LeadContactIn(contact_id=contact.id, is_primary=True)]),
    )
    return out.id


# --- lead_activity ----------------------------------------------------------------------------


async def _create_activity(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    lead_id = await _new_lead(org, session, "Isolation lead with note")
    out = await activity.add_activity(
        session, org.ctx, lead_id, ActivityCreate(kind="note", body="Isolation note")
    )
    return RecordRef(id=out.id, path_params={"lead_id": lead_id})


async def _list_activities(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    """Every manual entry the service shows: the timeline of each listed lead."""
    rows: list[Any] = []
    page = await leads.list_leads(session, ctx, LeadFilters())
    for item in page.items:
        timeline = await activity.list_timeline(session, ctx, item.id)
        rows.extend(e for e in timeline if e.type in ("note", "call", "email"))
    return rows


async def _get_activity(ctx: TenantContext, session: AsyncSession, activity_id: UUID) -> Any:
    return await activity.get_activity(session, ctx, activity_id)


async def _update_activity(ctx: TenantContext, session: AsyncSession, activity_id: UUID) -> Any:
    return await activity.update_activity(
        session, ctx, activity_id, ActivityUpdate(body="isolation edit")
    )


async def _remove_activity(ctx: TenantContext, session: AsyncSession, activity_id: UUID) -> Any:
    await activity.remove_activity(session, ctx, activity_id)


# --- lead_follow_up ---------------------------------------------------------------------------


async def _create_follow_up(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    lead_id = await _new_lead(org, session, "Isolation lead with follow-up")
    today = await orgs.org_today(session, org.ctx)
    out = await activity.set_follow_up(
        session, org.ctx, lead_id, FollowUpSet(due_on=today, note="Call back")
    )
    return RecordRef(id=out.id, path_params={"lead_id": lead_id})


async def _list_follow_ups(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    return await activity.list_follow_ups_due(session, ctx, scope="all")


async def _get_follow_up(ctx: TenantContext, session: AsyncSession, follow_up_id: UUID) -> Any:
    return await activity.get_follow_up(session, ctx, follow_up_id)


async def _replace_follow_up(ctx: TenantContext, session: AsyncSession, follow_up_id: UUID) -> Any:
    """Update = set a new follow-up on the same lead (the open one is replaced)."""
    current = await activity.get_follow_up(session, ctx, follow_up_id)
    tomorrow = await orgs.org_today(session, ctx) + timedelta(days=1)
    return await activity.set_follow_up(session, ctx, current.lead_id, FollowUpSet(due_on=tomorrow))


async def _clear_follow_up(ctx: TenantContext, session: AsyncSession, follow_up_id: UUID) -> Any:
    await activity.clear_follow_up(session, ctx, follow_up_id)


async def _complete_follow_up(ctx: TenantContext, session: AsyncSession, follow_up_id: UUID) -> Any:
    await activity.complete_follow_up(session, ctx, follow_up_id)


async def _lead_follow_up_state(
    ctx: TenantContext, session: AsyncSession, follow_up_id: UUID
) -> Any:
    current = await activity.get_follow_up(session, ctx, follow_up_id)
    return await activity.get_lead_follow_up(session, ctx, current.lead_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="lead_activity",
        table="lead_activities",
        create=_create_activity,
        service=ServiceOps(
            list=_list_activities,
            get=_get_activity,
            update=_update_activity,
            delete=_remove_activity,
        ),
        api=ApiOps(
            list="GET /api/v1/leads/{lead_id}/timeline",
            get="GET /api/v1/lead-activities/{activity_id}",
            update=("PATCH /api/v1/lead-activities/{activity_id}", lambda: {"body": "isolation"}),
            delete="DELETE /api/v1/lead-activities/{activity_id}",
        ),
    ),
    TenantResource(
        name="lead_follow_up",
        table="lead_follow_ups",
        create=_create_follow_up,
        service=ServiceOps(
            list=_list_follow_ups,
            get=_get_follow_up,
            update=_replace_follow_up,
            delete=_clear_follow_up,
            actions=(_complete_follow_up, _lead_follow_up_state),
        ),
        api=ApiOps(
            list="GET /api/v1/lead-follow-ups",
            get="GET /api/v1/lead-follow-ups/{follow_up_id}",
            delete="DELETE /api/v1/lead-follow-ups/{follow_up_id}",
            actions=(
                ApiAction("POST /api/v1/lead-follow-ups/{follow_up_id}/complete"),
                ApiAction("GET /api/v1/leads/{lead_id}/follow-up"),
            ),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/leads/{lead_id}/activities",
        proof="tests/leads/activity/test_activities.py::test_activity_on_foreign_lead_404",
    ),
    ScopedRoute(
        "PUT /api/v1/leads/{lead_id}/follow-up",
        proof="tests/leads/activity/test_follow_ups.py::test_follow_up_on_foreign_lead_404",
    ),
]
