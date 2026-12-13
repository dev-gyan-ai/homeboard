"""Projects: people routes (S1-009). Full paths, tag `projects`.

Thin routes: permission dependency, then `service_people` (which checks again). Unknown, foreign,
archived or not-assigned projects are 404; a person or client not on the project is 404 on
removal. Responses use `response_model_exclude_unset=True`, so a client's `email` and `company`
are absent for callers without `contacts.manage` (Field, AC7). No route here is reachable by a
Client or Sub user (they hold no project permission: 403).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.permissions import Perm, require_any_permission, require_permission
from app.core.security import client_ip
from app.core.tenancy import TenantContext
from app.modules.projects import service_people
from app.modules.projects.schemas_people import AddClient, AddTeamMembers, ProjectPeopleOut

router = APIRouter(tags=["projects"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
ViewTenant = Annotated[
    TenantContext, require_any_permission(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
]
ManageTenant = Annotated[TenantContext, require_permission(Perm.PROJECTS_MANAGE)]


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.get("/projects/{project_id}/people", response_model_exclude_unset=True)
async def get_project_people(project_id: UUID, ctx: ViewTenant, db: DbSession) -> ProjectPeopleOut:
    """The project's team (name, current role, former-member flag) and clients. Field users see
    only a client's name and phone."""
    return await service_people.get_people(db, ctx, project_id)


@router.post("/projects/{project_id}/team", response_model_exclude_unset=True)
async def add_project_team_members(
    project_id: UUID,
    body: AddTeamMembers,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectPeopleOut:
    """Add teammates (people already on the team are skipped). Anyone who is not a current
    teammate of the organization is a 422 `not_a_team_member` and nothing is saved."""
    return await service_people.add_team_members(
        db,
        ctx,
        project_id,
        body.user_ids,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.delete("/projects/{project_id}/team/{user_id}", response_model_exclude_unset=True)
async def remove_project_team_member(
    project_id: UUID,
    user_id: UUID,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectPeopleOut:
    """Remove someone from the team (404 if not on it). Removing the last Owner or Project
    Manager is a 422 `last_project_manager`."""
    return await service_people.remove_team_member(
        db,
        ctx,
        project_id,
        user_id,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.post("/projects/{project_id}/clients", response_model_exclude_unset=True)
async def add_project_client(
    project_id: UUID,
    body: AddClient,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectPeopleOut:
    """Link a client contact (linking it again changes nothing). Another organization's contact
    is a 404; an archived one a 422 `contact_archived`; a sub or vendor a 422
    `contact_not_client`."""
    return await service_people.add_client(
        db,
        ctx,
        project_id,
        body.contact_id,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.delete("/projects/{project_id}/clients/{contact_id}", response_model_exclude_unset=True)
async def remove_project_client(
    project_id: UUID,
    contact_id: UUID,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectPeopleOut:
    """Unlink a client from the project (404 if not linked). The contact itself stays."""
    return await service_people.remove_client(
        db,
        ctx,
        project_id,
        contact_id,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )
