"""Projects routes. No router prefix: routes declare full paths (`/projects/...`).

Sub-routers (one file per ticket area) are included here, so their tickets never edit this file.
Route function names must be unique within the module (operation ids are `projects_<name>`).

S1-008 core routes are thin: permission dependency, then the service (which checks again).
Unknown, foreign, archived or not-assigned projects are 404. Routes returning `ProjectOut` use
`response_model_exclude_unset=True`, so `contract_value` is absent for callers without
`financials.view` (AC9).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_any_permission, require_permission
from app.core.security import client_ip
from app.core.tenancy import TenantContext
from app.modules.projects import router_overview, router_people, service
from app.modules.projects.models import ProjectStatus
from app.modules.projects.schemas import (
    SEARCH_MAX,
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectStatusChange,
    ProjectUpdate,
)

router = APIRouter(tags=["projects"])
router.include_router(router_people.router)  # S1-009
router.include_router(router_overview.router)  # S1-010

SettingsDep = Annotated[Settings, Depends(get_settings)]
ViewTenant = Annotated[
    TenantContext, require_any_permission(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
]
ManageTenant = Annotated[TenantContext, require_permission(Perm.PROJECTS_MANAGE)]


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.get("/projects", response_model_exclude_unset=True)
async def list_projects(
    ctx: ViewTenant,
    db: DbSession,
    status: Annotated[list[ProjectStatus] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=SEARCH_MAX)] = None,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> ProjectPage:
    """Projects the caller may see, newest first. `status` is repeatable (default: every status
    except `closed`); `q` searches name, number and address."""
    return await service.list_projects(db, ctx, statuses=status, q=q, cursor=cursor, limit=limit)


@router.post("/projects", status_code=201, response_model_exclude_unset=True)
async def create_project(
    body: ProjectCreate,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectOut:
    """Create a project (status Pre-construction). A blank `number` gets the next `P-0001`; a
    typed number already used in the organization is a 422 on `body.number` (`number_taken`)."""
    return await service.create_project(
        db, ctx, body, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )


@router.get("/projects/{id}", response_model_exclude_unset=True)
async def get_project(id: UUID, ctx: ViewTenant, db: DbSession) -> ProjectOut:
    """One project the caller may see (Closed included); otherwise 404."""
    return await service.get_project(db, ctx, id)


@router.patch("/projects/{id}", response_model_exclude_unset=True)
async def update_project(
    id: UUID,
    body: ProjectUpdate,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectOut:
    """Change the fields sent (PATCH). Contract value changes are audited."""
    return await service.update_project(
        db, ctx, id, body, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )


@router.post("/projects/{id}/status", response_model_exclude_unset=True)
async def change_project_status(
    id: UUID,
    body: ProjectStatusChange,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> ProjectOut:
    """Set the status (who and when are recorded and audited)."""
    return await service.change_status(
        db, ctx, id, body.status, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )


@router.delete("/projects/{id}", status_code=204, response_class=Response)
async def archive_project(
    id: UUID,
    request: Request,
    ctx: ManageTenant,
    db: DbSession,
    settings: SettingsDep,
) -> None:
    """Archive (soft delete): the project disappears from lists and reads; nothing is deleted."""
    await service.archive_project(
        db, ctx, id, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )
