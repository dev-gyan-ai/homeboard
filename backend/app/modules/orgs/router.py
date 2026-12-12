from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.security import client_ip
from app.core.tenancy import CurrentPrincipal, CurrentTenant
from app.modules.orgs import service
from app.modules.orgs.schemas import (
    CreateOrganizationRequest,
    CurrentOrganizationOut,
    OrganizationOut,
)

router = APIRouter(prefix="/organizations", tags=["orgs"])

SettingsDep = Annotated[Settings, Depends(get_settings)]

_ORG_REQUIRED: dict[int | str, dict[str, object]] = {
    400: {"description": "The X-Organization-Id header is missing (organization_required)"}
}


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.post("", status_code=201)
async def create_organization(
    body: CreateOrganizationRequest,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> OrganizationOut:
    """Create an organization; the caller becomes its Owner."""
    return await service.create_organization(
        db,
        principal,
        name=body.name,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.get("/current", responses=_ORG_REQUIRED)
async def get_current_organization(ctx: CurrentTenant, db: DbSession) -> CurrentOrganizationOut:
    """The organization selected by the `X-Organization-Id` header, with the caller's role and
    permissions. Non-members get 404."""
    return await service.get_current_organization(db, ctx)


@router.post("/{organization_id}/activate", status_code=204, response_class=Response)
async def activate_organization(
    organization_id: UUID, principal: CurrentPrincipal, db: DbSession
) -> None:
    """Remember this organization as the caller's last-used one. Non-members get 404."""
    await service.activate_organization(db, principal, organization_id)
