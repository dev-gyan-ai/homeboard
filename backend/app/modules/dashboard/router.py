"""Dashboard routes (S1-014). No router prefix: routes declare full paths (`/dashboard/...`).

One endpoint per card so each card loads and fails independently."""

from typing import Annotated

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.permissions import Perm, require_any_permission, require_permission
from app.core.tenancy import TenantContext
from app.modules.dashboard import service
from app.modules.dashboard.schemas import (
    ActiveJobsOut,
    FollowUpsDueOut,
    GettingStartedOut,
    LeadsSummaryOut,
)

router = APIRouter(tags=["dashboard"])

LeadsTenant = Annotated[TenantContext, require_permission(Perm.LEADS_MANAGE)]
ProjectsTenant = Annotated[
    TenantContext, require_any_permission(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
]
AppTenant = Annotated[TenantContext, require_permission(Perm.APP_ACCESS)]


@router.get("/dashboard/leads-summary")
async def leads_summary(ctx: LeadsTenant, db: DbSession) -> LeadsSummaryOut:
    """New and open lead counts and the open leads' estimated value. Needs `leads.manage`."""
    return await service.leads_summary(db, ctx)


@router.get("/dashboard/follow-ups")
async def follow_ups_due(ctx: LeadsTenant, db: DbSession) -> FollowUpsDueOut:
    """The caller's overdue and due-today follow-ups (first five). Needs `leads.manage`."""
    return await service.follow_ups_due(db, ctx)


@router.get("/dashboard/active-jobs", response_model_exclude_unset=True)
async def active_jobs(ctx: ProjectsTenant, db: DbSession) -> ActiveJobsOut:
    """In-progress projects the caller may see (up to 10). `contract_value` is absent without
    `financials.view`."""
    return await service.active_jobs(db, ctx)


@router.get("/dashboard/getting-started")
async def getting_started(ctx: AppTenant, db: DbSession) -> GettingStartedOut:
    """Whether to show the getting-started prompt (a brand-new organization)."""
    return await service.getting_started(db, ctx)
