"""S2-005 estimates (header): `estimates`, its routes and the estimates service interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.estimates.header import service as estimates
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import EstimateCreate, EstimateHeaderUpdate
from app.modules.projects import service as projects
from app.modules.projects.schemas import ProjectCreate
from tests.estimates.header.kit import insert_estimate, make_lead
from tests.tenancy.spec import ApiOps, RecordRef, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_lead_estimate(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    lead_id = await make_lead(session, org.ctx, f"Isolation lead {uuid4().hex[:6]}")
    out = await estimates.create_estimate(session, org.ctx, EstimateCreate(lead_id=lead_id))
    return RecordRef(out.id, {"lead_id": lead_id})


async def create_project_estimate(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    project = await projects.create_project(
        session, org.ctx, ProjectCreate(name=f"Isolation project {uuid4().hex[:6]}")
    )
    row = await insert_estimate(session, org.organization_id, project_id=project.id)
    return RecordRef(row.id, {"project_id": project.id})


async def _get(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await estimates.get_estimate(db, ctx, estimate_id)


async def _update(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await estimates.update_estimate_header(
        db, ctx, estimate_id, EstimateHeaderUpdate(name="Changed")
    )


async def _archive(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    await estimates.archive_estimate(db, ctx, estimate_id)


async def _owner_of(db: AsyncSession, estimate_id: UUID) -> UUID | None:
    return await db.scalar(select(Estimate.lead_id).where(Estimate.id == estimate_id))


async def _attach(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    """Re-point the lead of `estimate_id` to a fresh project of the caller's organization:
    another organization's estimate has a lead the caller can't see, so it's not found."""
    lead_id = await _owner_of(db, estimate_id)
    if lead_id is None:
        raise NotFoundError("Lead not found.")
    project = await projects.create_project(db, ctx, ProjectCreate(name="Convert target"))
    return await estimates.attach_lead_estimates_to_project(
        db, ctx, lead_id=lead_id, project_id=project.id
    )


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate",
        table="estimates",
        create=create_lead_estimate,
        service=ServiceOps(get=_get, update=_update, delete=_archive, actions=(_attach,)),
        api=ApiOps(
            list="GET /api/v1/leads/{lead_id}/estimates",
            get="GET /api/v1/estimates/{estimate_id}",
            update=("PATCH /api/v1/estimates/{estimate_id}", lambda: {"name": "Changed"}),
            delete="DELETE /api/v1/estimates/{estimate_id}",
        ),
    ),
    TenantResource(
        name="estimate_by_project",
        table="estimates",
        create=create_project_estimate,
        service=ServiceOps(get=_get, update=_update, delete=_archive),
        api=ApiOps(list="GET /api/v1/projects/{project_id}/estimates"),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/estimates",
        "tests/estimates/header/test_estimates_api.py::test_create_on_foreign_lead_or_project_404",
    ),
]
