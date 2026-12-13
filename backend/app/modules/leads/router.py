"""Leads routes. No router prefix: routes declare full paths (`/leads/...`).

S1-003 owns this file: it includes the sub-routers (`activity`, `lead_forms`) first, then
declares the `/leads...` routes. Every route requires `leads.manage` (the services check again).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.security import client_ip
from app.core.tenancy import TenantContext
from app.modules.leads import service
from app.modules.leads.activity.router import router as activity_router
from app.modules.leads.lead_forms.router import router as lead_forms_router
from app.modules.leads.options import LeadSource, LeadStatus, ProjectType
from app.modules.leads.schemas import (
    SEARCH_MAX,
    LeadCreate,
    LeadFilters,
    LeadOut,
    LeadPage,
    LeadStatusChangeIn,
    LeadUpdate,
    SortField,
    SortOrder,
)

router = APIRouter(tags=["leads"])
router.include_router(activity_router)
router.include_router(lead_forms_router)

LeadsManager = Annotated[TenantContext, require_permission(Perm.LEADS_MANAGE)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

# No control characters in the search text (a NUL would otherwise reach Postgres as a 500).
_SEARCH_PATTERN = r"^[^\x00-\x1f\x7f]*$"


@router.get("/leads")
async def list_leads(
    ctx: LeadsManager,
    db: DbSession,
    status: Annotated[list[LeadStatus] | None, Query()] = None,
    source: LeadSource | None = None,
    salesperson_id: UUID | None = None,
    project_type: ProjectType | None = None,
    q: Annotated[str | None, Query(max_length=SEARCH_MAX, pattern=_SEARCH_PATTERN)] = None,
    sort: SortField = "created_at",
    order: SortOrder = "desc",
    possible_spam: bool = False,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> LeadPage:
    """Leads matching the filters (`status` repeatable), searched by title, address, contact
    name, company, email or phone. Totals cover every matching lead, not just this page.

    Known limit: the contact side of `q` considers at most the first 500 matching contacts (by
    name); leads linked only to further matches are left out. Title and address matches are
    always complete.

    Possible spam (a tripped honeypot on the public form) is left out of the list and its totals
    unless `possible_spam=true`, which returns only those leads."""
    filters = LeadFilters(
        statuses=tuple(status or ()),
        source=source,
        salesperson_user_id=salesperson_id,
        project_type=project_type,
        q=q,
        sort=sort,
        order=order,
        possible_spam=possible_spam,
    )
    return await service.list_leads(db, ctx, filters, cursor=cursor, limit=limit)


@router.post("/leads", status_code=201)
async def create_lead(body: LeadCreate, ctx: LeadsManager, db: DbSession) -> LeadOut:
    """Create a lead (status New). Contacts are existing ones or created inline; exactly one is
    primary. A contact from another organization is 404; an archived contact or a salesperson
    who isn't on the team is 422."""
    return await service.create_lead(db, ctx, body)


@router.get("/leads/{lead_id}")
async def get_lead(lead_id: UUID, ctx: LeadsManager, db: DbSession) -> LeadOut:
    """One lead. Archived or another organization's: 404."""
    return await service.get_lead(db, ctx, lead_id)


@router.patch("/leads/{lead_id}")
async def update_lead(lead_id: UUID, body: LeadUpdate, ctx: LeadsManager, db: DbSession) -> LeadOut:
    """Edit a lead. Only sent fields change; `contacts`, when sent, replaces the whole set."""
    return await service.update_lead(db, ctx, lead_id, body)


@router.post("/leads/{lead_id}/status")
async def change_lead_status(
    lead_id: UUID, body: LeadStatusChangeIn, ctx: LeadsManager, db: DbSession
) -> LeadOut:
    """Move the lead to any status. `lost_reason` is kept only for Lost."""
    return await service.change_status(db, ctx, lead_id, body)


@router.post("/leads/{lead_id}/acknowledge", status_code=204, response_class=Response)
async def acknowledge_lead(lead_id: UUID, ctx: LeadsManager, db: DbSession) -> None:
    """Mark the lead as seen (clears `is_unseen`)."""
    await service.acknowledge_lead(db, ctx, lead_id)


@router.delete("/leads/{lead_id}", status_code=204, response_class=Response)
async def archive_lead(lead_id: UUID, ctx: LeadsManager, db: DbSession) -> None:
    """Archive the lead: it leaves every list; nothing is deleted."""
    await service.archive_lead(db, ctx, lead_id)


@router.post("/leads/{lead_id}/not-spam")
async def mark_lead_not_spam(
    lead_id: UUID, request: Request, ctx: LeadsManager, db: DbSession, settings: SettingsDep
) -> LeadOut:
    """Owner/PM: a possible-spam lead is real. Clears the flag, creates or links its contact from
    the saved details and returns it to New. 422 if it isn't flagged. Audited."""
    agent = request.headers.get("user-agent")
    return await service.mark_not_spam(
        db,
        ctx,
        lead_id,
        ip=client_ip(request, settings),
        user_agent=agent[:300] if agent else None,
    )
