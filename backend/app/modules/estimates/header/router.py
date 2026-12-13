"""Estimate header routes (full paths, no prefix). Reads need `financials.view`, writes
`estimates.manage`; the services check again. There is no route for re-pointing (Sprint 3 calls
the service inside its conversion)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.header import service
from app.modules.estimates.header.schemas import (
    MAX_VERSION_TOKEN,
    EstimateCreate,
    EstimateHeaderUpdate,
    EstimateOut,
    EstimateSummaryOut,
)

router = APIRouter(tags=["estimates"])

EstimateReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]
EstimateManager = Annotated[TenantContext, require_permission(Perm.ESTIMATES_MANAGE)]


@router.get("/leads/{lead_id}/estimates")
async def estimates_list_for_lead(
    lead_id: UUID, ctx: EstimateReader, db: DbSession
) -> list[EstimateSummaryOut]:
    """The lead's estimates (latest version each, archived hidden), newest first."""
    return await service.list_estimates_for_parent(db, ctx, lead_id=lead_id)


@router.get("/projects/{project_id}/estimates")
async def estimates_list_for_project(
    project_id: UUID, ctx: EstimateReader, db: DbSession
) -> list[EstimateSummaryOut]:
    """The project's estimates (latest version each, archived hidden), newest first. A project
    the caller can't see is 404."""
    return await service.list_estimates_for_parent(db, ctx, project_id=project_id)


@router.post("/estimates", status_code=201)
async def estimates_create(
    body: EstimateCreate, ctx: EstimateManager, db: DbSession
) -> EstimateOut:
    """Create a Draft version 1 on exactly one lead or project. A lead or project that isn't the
    caller's (or isn't visible to them) is 404; none or both is 422."""
    return await service.create_estimate(db, ctx, body)


@router.get("/estimates/{estimate_id}")
async def estimates_get(estimate_id: UUID, ctx: EstimateReader, db: DbSession) -> EstimateOut:
    """One estimate header with totals. Archived or not visible: 404."""
    return await service.get_estimate(db, ctx, estimate_id)


@router.patch("/estimates/{estimate_id}")
async def estimates_update_header(
    estimate_id: UUID, body: EstimateHeaderUpdate, ctx: EstimateManager, db: DbSession
) -> EstimateOut:
    """Edit name, global markup % or tax rate % of a Draft estimate. 409 `estimate_locked` when it
    isn't Draft, 409 `estimate_stale` when `base_version` is out of date."""
    return await service.update_estimate_header(db, ctx, estimate_id, body)


@router.delete("/estimates/{estimate_id}", status_code=204, response_class=Response)
async def estimates_archive(
    estimate_id: UUID,
    ctx: EstimateManager,
    db: DbSession,
    base_version: Annotated[int | None, Query(ge=1, le=MAX_VERSION_TOKEN)] = None,
) -> None:
    """Archive a Draft version 1 estimate (nothing is deleted). 409 for anything that was sent."""
    await service.archive_estimate(db, ctx, estimate_id, base_version=base_version)
