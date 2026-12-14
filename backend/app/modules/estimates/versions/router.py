"""Version and status routes (S2-009; full paths, no prefix). Transitions need
`estimates.manage` (the service also needs `financials.view`); the history reads need
`financials.view`, so Field, Client and Sub never see status or history."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from app.core.db import DbSession
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.estimates.header import service as header
from app.modules.estimates.header.schemas import EstimateOut
from app.modules.estimates.versions import service
from app.modules.estimates.versions.schemas import (
    EstimateStatusChangeOut,
    EstimateVersionOut,
    TransitionIn,
)

router = APIRouter(tags=["estimates"])

VersionReader = Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)]
VersionManager = Annotated[TenantContext, require_permission(Perm.ESTIMATES_MANAGE)]


@router.post("/estimates/{estimate_id}/mark-sent")
async def versions_mark_sent(
    estimate_id: UUID, body: TransitionIn, ctx: VersionManager, db: DbSession
) -> EstimateOut:
    """Draft to Sent ("Mark as sent"); an estimate that is already Sent is returned unchanged.
    409 `invalid_transition` from any other status, 409 `estimate_stale` on an old version."""
    return await service.mark_sent(db, ctx, estimate_id, base_version=body.base_version)


@router.post("/estimates/{estimate_id}/mark-accepted")
async def versions_mark_accepted(
    estimate_id: UUID, body: TransitionIn, ctx: VersionManager, db: DbSession
) -> EstimateOut:
    """Sent to Accepted ("Mark as accepted"). Accepted is final. 409 from any other status."""
    return await service.mark_accepted(db, ctx, estimate_id, base_version=body.base_version)


@router.post("/estimates/{estimate_id}/reopen")
async def versions_reopen(
    estimate_id: UUID, body: TransitionIn, ctx: VersionManager, db: DbSession
) -> EstimateOut:
    """Sent back to Draft. An estimate that is already Draft is returned unchanged; an Accepted or
    Superseded one (or one with a newer version) is 409 `invalid_transition`."""
    result = await service.reopen_as_draft(db, ctx, estimate_id, base_version=body.base_version)
    if result.outcome not in (
        service.TransitionOutcome.REOPENED,
        service.TransitionOutcome.ALREADY_DRAFT,
    ):
        raise service.reopen_refusal(result)
    return await header.get_estimate(db, ctx, estimate_id)


@router.post("/estimates/{estimate_id}/new-version", status_code=201)
async def versions_new_version(
    estimate_id: UUID, body: TransitionIn, ctx: VersionManager, db: DbSession
) -> EstimateOut:
    """Copy a Sent estimate into a new Draft (next version) and mark it Superseded. Returns the
    new Draft. 409 from a Draft, Accepted or Superseded estimate, or when another request won."""
    return await service.create_new_version(db, ctx, estimate_id, base_version=body.base_version)


@router.get("/estimates/{estimate_id}/versions")
async def versions_list(
    estimate_id: UUID, ctx: VersionReader, db: DbSession
) -> list[EstimateVersionOut]:
    """Every version of the estimate (oldest first) with grand total and signed change from the
    previous version."""
    return await service.list_versions(db, ctx, estimate_id)


@router.get("/estimates/{estimate_id}/status-history")
async def versions_status_history(
    estimate_id: UUID, ctx: VersionReader, db: DbSession
) -> list[EstimateStatusChangeOut]:
    """Status changes and version creations of the estimate's chain, newest first."""
    return await service.list_status_history(db, ctx, estimate_id)
