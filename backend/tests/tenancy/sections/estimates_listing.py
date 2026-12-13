"""S2-013 estimates listing: the organization-wide list `GET /api/v1/estimates`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.estimates.listing import service as listing
from app.modules.estimates.listing.schemas import EstimateListFilters
from app.modules.projects import service as projects
from app.modules.projects.schemas import ProjectCreate
from tests.estimates.header.kit import insert_estimate
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_listed_estimate(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    project = await projects.create_project(
        session, org.ctx, ProjectCreate(name=f"Listing project {uuid4().hex[:6]}")
    )
    row = await insert_estimate(session, org.organization_id, project_id=project.id)
    return RecordRef(row.id, {"project_id": project.id})


async def _list(ctx: TenantContext, db: AsyncSession) -> Any:
    return await listing.list_org_estimates(db, ctx, EstimateListFilters(), limit=100)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate_org_list",
        table="estimates",
        create=create_listed_estimate,
        service=ServiceOps(list=_list),
        api=ApiOps(list="GET /api/v1/estimates"),
    ),
]
GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = []
