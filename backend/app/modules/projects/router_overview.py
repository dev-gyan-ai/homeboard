"""Projects: overview route (S1-010). Full path, tag `projects`.

Thin: permission dependency, then `service_overview` (which checks again). Unknown, foreign,
archived or not-assigned projects are 404; Client and Sub users hold no project permission (403).
`response_model_exclude_unset=True` keeps `project.contract_value` (and a client's email and
company) absent for callers without the permission.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.permissions import Perm, require_any_permission
from app.core.tenancy import TenantContext
from app.modules.projects import service_overview
from app.modules.projects.schemas_overview import ProjectOverviewOut

router = APIRouter(tags=["projects"])

ViewTenant = Annotated[
    TenantContext, require_any_permission(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
]


@router.get("/projects/{project_id}/overview", response_model_exclude_unset=True)
async def get_project_overview(
    project_id: UUID, ctx: ViewTenant, db: DbSession
) -> ProjectOverviewOut:
    """The job dashboard: project facts, people, the project manager and the date counts (in the
    organization's time zone). `project.contract_value` is present only with `financials.view`."""
    return await service_overview.get_overview(db, ctx, project_id)
