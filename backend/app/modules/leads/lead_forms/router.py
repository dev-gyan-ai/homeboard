"""Builder-side lead form settings routes (S1-007).

Included by `app.modules.leads.router` before the `/leads...` routes; uses `/lead-forms/...`
paths. The public hosted form lives in `public_router.py` (S1-006). Every route requires
`leads.manage` (the services check again)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.security import client_ip
from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms import service
from app.modules.leads.lead_forms.schemas import LeadFormOut, LeadFormUpdate

router = APIRouter(prefix="/lead-forms", tags=["leads"])

LeadsManager = Annotated[TenantContext, require_permission(Perm.LEADS_MANAGE)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.get("")
async def list_lead_forms(
    ctx: LeadsManager, db: DbSession, settings: SettingsDep
) -> list[LeadFormOut]:
    """The organization's website lead form (always one item; created on first call)."""
    return await service.list_lead_forms(db, ctx, base_url=settings.app_base_url)


@router.get("/{lead_form_id}")
async def get_lead_form(
    lead_form_id: UUID, ctx: LeadsManager, db: DbSession, settings: SettingsDep
) -> LeadFormOut:
    return await service.get_lead_form(db, ctx, lead_form_id, base_url=settings.app_base_url)


@router.patch("/{lead_form_id}")
async def update_lead_form(
    lead_form_id: UUID,
    body: LeadFormUpdate,
    request: Request,
    ctx: LeadsManager,
    db: DbSession,
    settings: SettingsDep,
) -> LeadFormOut:
    """Turn the public form on or off. Audited."""
    return await service.update_lead_form(
        db,
        ctx,
        lead_form_id,
        body,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
        base_url=settings.app_base_url,
    )


@router.post("/{lead_form_id}/rotate-key")
async def rotate_lead_form_key(
    lead_form_id: UUID, request: Request, ctx: LeadsManager, db: DbSession, settings: SettingsDep
) -> LeadFormOut:
    """Create a new link: the old address and any pasted snippet stop working. Audited."""
    return await service.rotate_lead_form_key(
        db,
        ctx,
        lead_form_id,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
        base_url=settings.app_base_url,
    )
