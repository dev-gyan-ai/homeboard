"""S2-009 estimate status workflow and version history: `estimate_status_changes`, the transition
routes and the version and history reads.

Each transition action gets its own resource so the sample estimate is created in the status
that action needs (Draft for mark-sent, Sent for the others); every case starts from a fresh
world, so the positive control on A's own record always runs from that starting status."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.estimates.header import service as header
from app.modules.estimates.versions import service as versions
from app.modules.leads import service as leads
from app.modules.leads.schemas import LeadFilters
from tests.estimates.versions.kit import draft_with_lines, sent_estimate, status_rows
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_draft(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    return RecordRef(await draft_with_lines(session, org.ctx, unit_costs=("10.00",)))


async def create_sent(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> RecordRef:
    return RecordRef(await sent_estimate(session, org.ctx, unit_costs=("10.00",)))


async def create_status_change(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    estimate_id = await sent_estimate(session, org.ctx, unit_costs=("10.00",))
    change = (await status_rows(session, estimate_id))[0]
    return RecordRef(change.id, {"estimate_id": estimate_id})


async def _list_status_changes(ctx: TenantContext, db: AsyncSession) -> Sequence[Any]:
    """Every status change the service shows: the history of each estimate of each lead."""
    rows: list[Any] = []
    for lead in (await leads.list_leads(db, ctx, LeadFilters())).items:
        for summary in await header.list_estimates_for_parent(db, ctx, lead_id=lead.id):
            rows.extend(await versions.list_status_history(db, ctx, summary.id))
    return rows


async def _mark_sent(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await versions.mark_sent(db, ctx, estimate_id)


async def _mark_accepted(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await versions.mark_accepted(db, ctx, estimate_id)


async def _reopen(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await versions.reopen_as_draft(db, ctx, estimate_id)


async def _new_version(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await versions.create_new_version(db, ctx, estimate_id)


async def _versions(ctx: TenantContext, db: AsyncSession, estimate_id: UUID) -> Any:
    return await versions.list_versions(db, ctx, estimate_id)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="estimate_status_change",
        table="estimate_status_changes",
        create=create_status_change,
        service=ServiceOps(list=_list_status_changes),
        api=ApiOps(list="GET /api/v1/estimates/{estimate_id}/status-history"),
    ),
    TenantResource(
        name="estimate_mark_sent",
        table="estimates",
        create=create_draft,
        service=ServiceOps(actions=(_mark_sent,)),
        api=ApiOps(
            actions=(ApiAction("POST /api/v1/estimates/{estimate_id}/mark-sent", lambda: {}),)
        ),
    ),
    TenantResource(
        name="estimate_mark_accepted",
        table="estimates",
        create=create_sent,
        service=ServiceOps(actions=(_mark_accepted,)),
        api=ApiOps(
            actions=(ApiAction("POST /api/v1/estimates/{estimate_id}/mark-accepted", lambda: {}),)
        ),
    ),
    TenantResource(
        name="estimate_reopen",
        table="estimates",
        create=create_sent,
        service=ServiceOps(actions=(_reopen,)),
        api=ApiOps(actions=(ApiAction("POST /api/v1/estimates/{estimate_id}/reopen", lambda: {}),)),
    ),
    TenantResource(
        name="estimate_new_version",
        table="estimates",
        create=create_sent,
        service=ServiceOps(actions=(_new_version,)),
        api=ApiOps(
            actions=(ApiAction("POST /api/v1/estimates/{estimate_id}/new-version", lambda: {}),)
        ),
    ),
    TenantResource(
        name="estimate_versions",
        table="estimates",
        create=create_sent,
        service=ServiceOps(get=_versions),
        api=ApiOps(get="GET /api/v1/estimates/{estimate_id}/versions"),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = []
