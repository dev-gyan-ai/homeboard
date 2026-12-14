"""estimates.header service: create, read, edit header, archive, list per owner, and the
lead-to-project re-point other modules call.

Reads need `financials.view`; writes need `estimates.manage` and `financials.view`
(`_require_write`). Every query on `estimates` goes through `visible_estimates_clause`
(organization + project visibility); another organization's or an unseen project's estimate is
a 404. Estimates are never hard-deleted.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.estimates import totals
from app.modules.estimates.enums import EstimateStatus, OwnerType
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import (
    EstimateCreate,
    EstimateHeaderUpdate,
    EstimateOut,
    EstimateOwnerOut,
    EstimateSummaryOut,
    PersonRef,
)
from app.modules.leads import service as leads
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects

ESTIMATE_NOT_FOUND = "Estimate not found."
FORMER_TEAMMATE = "Former teammate"
UNKNOWN_OWNER = "Unavailable"
LIST_CAP = 200

_PERCENT_FIELDS = ("global_markup_pct", "tax_rate_pct")


class EstimateLockedError(ConflictError):
    code = "estimate_locked"


class EstimateStaleError(ConflictError):
    code = "estimate_stale"

    def __init__(self) -> None:
        super().__init__("This estimate changed, reload to continue")


class EstimateNotArchivableError(ConflictError):
    code = "estimate_not_archivable"


def _locked(status: str) -> EstimateLockedError:
    return EstimateLockedError(f"This estimate is {status} and can't be changed")


def _now() -> datetime:
    return datetime.now(UTC)


def _require_write(ctx: TenantContext) -> None:
    ctx.require(Perm.ESTIMATES_MANAGE)
    ctx.require(Perm.FINANCIALS_VIEW)


def _owner_required() -> BusinessRuleError:
    return BusinessRuleError(
        "Request validation failed.",
        details=[
            ErrorDetail(
                field="body.lead_id",
                code="owner_required",
                message="Choose either a lead or a project for this estimate.",
            )
        ],
    )


# --- Visibility and loading ---------------------------------------------------------------------


def visible_estimates_clause(ctx: TenantContext) -> ColumnElement[bool]:
    """SQL predicate on `Estimate`: in the caller's organization, and either on a lead or on a
    project the caller may see (archived projects included: their estimates stay readable)."""
    return (Estimate.organization_id == ctx.organization_id) & or_(
        Estimate.lead_id.is_not(None),
        Estimate.project_id.in_(projects.visible_project_ids_select(ctx, include_archived=True)),
    )


async def _load(db: AsyncSession, ctx: TenantContext, estimate_id: UUID) -> Estimate:
    stmt = select(Estimate).where(
        Estimate.id == estimate_id,
        visible_estimates_clause(ctx),
        Estimate.deleted_at.is_(None),
    )
    row = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise NotFoundError(ESTIMATE_NOT_FOUND)
    return row


async def lock_estimate_for_update(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    base_version: int | None,
    require_draft: bool,
) -> Estimate:
    """`SELECT ... FOR UPDATE` the visible, non-archived estimate. Missing: `NotFoundError`.
    `require_draft` and not Draft: 409 `estimate_locked`. `base_version` given and different from
    `lock_version`: 409 `estimate_stale`. Callers end with `lock_version += 1` and one commit."""
    stmt = (
        select(Estimate)
        .where(
            Estimate.id == estimate_id,
            visible_estimates_clause(ctx),
            Estimate.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError(ESTIMATE_NOT_FOUND)
    if require_draft and row.status != EstimateStatus.DRAFT.value:
        raise _locked(row.status)
    if base_version is not None and base_version != row.lock_version:
        raise EstimateStaleError
    return row


# --- Output -------------------------------------------------------------------------------------


async def to_estimate_out(
    db: AsyncSession, ctx: TenantContext, rows: Sequence[Estimate]
) -> list[EstimateOut]:
    """Full responses for `rows` with one owner-name lookup per owner type and one name lookup."""
    lead_refs = await leads.get_lead_refs(
        db, ctx, {r.lead_id for r in rows if r.lead_id is not None}
    )
    project_refs = await projects.get_project_refs(
        db, ctx, {r.project_id for r in rows if r.project_id is not None}
    )
    user_ids = {u for r in rows for u in (r.created_by_user_id, r.updated_by_user_id) if u}
    names = await orgs.get_display_names(db, ctx, user_ids) if user_ids else {}

    def person(user_id: UUID | None) -> PersonRef | None:
        if user_id is None:
            return None
        return PersonRef(id=user_id, display_name=names.get(user_id, FORMER_TEAMMATE))

    can_manage = ctx.has(Perm.ESTIMATES_MANAGE)
    out: list[EstimateOut] = []
    for r in rows:
        owner: EstimateOwnerOut
        if r.lead_id is not None:
            lead = lead_refs.get(r.lead_id)
            owner = EstimateOwnerOut(
                type=OwnerType.LEAD,
                id=r.lead_id,
                name=lead.title if lead else UNKNOWN_OWNER,
                archived=lead.archived if lead else False,
            )
        elif r.project_id is not None:  # the DB check: exactly one owner
            project = project_refs.get(r.project_id)
            owner = EstimateOwnerOut(
                type=OwnerType.PROJECT,
                id=r.project_id,
                name=project.name if project else UNKNOWN_OWNER,
                archived=project.archived if project else False,
            )
        else:
            raise ValueError("Estimate has no owner")
        archived = r.deleted_at is not None
        out.append(
            EstimateOut(
                id=r.id,
                chain_id=r.chain_id,
                version=r.version,
                is_latest=r.is_latest,
                name=r.name,
                owner=owner,
                origin_lead_id=r.origin_lead_id,
                status=EstimateStatus(r.status),
                global_markup_pct=r.global_markup_pct,
                tax_rate_pct=r.tax_rate_pct,
                cost_total=r.cost_total,
                markup_total=r.markup_total,
                price_subtotal=r.price_subtotal,
                tax_total=r.tax_total,
                grand_total=r.grand_total,
                line_count=r.line_count,
                lock_version=r.lock_version,
                editable=(r.status == EstimateStatus.DRAFT.value and not archived and can_manage),
                source_template_id=r.source_template_id,
                sent_at=r.sent_at,
                accepted_at=r.accepted_at,
                superseded_at=r.superseded_at,
                created_at=r.created_at,
                created_by=person(r.created_by_user_id),
                updated_at=r.updated_at,
                updated_by=person(r.updated_by_user_id),
            )
        )
    return out


def _summary(row: Estimate) -> EstimateSummaryOut:
    return EstimateSummaryOut(
        id=row.id,
        chain_id=row.chain_id,
        name=row.name,
        version=row.version,
        status=EstimateStatus(row.status),
        grand_total=row.grand_total,
        line_count=row.line_count,
        updated_at=row.updated_at,
    )


async def _out_one(db: AsyncSession, ctx: TenantContext, estimate_id: UUID) -> EstimateOut:
    return (await to_estimate_out(db, ctx, [await _load(db, ctx, estimate_id)]))[0]


# --- Create -------------------------------------------------------------------------------------


async def create_estimate(
    db: AsyncSession,
    ctx: TenantContext,
    data: EstimateCreate,
    *,
    source_template_id: UUID | None = None,
    commit: bool = True,
) -> EstimateOut:
    """A new estimate: version 1, Draft, on one lead or one project the caller can see (a foreign,
    archived or unseen owner is a 404 and nothing is saved). This is the single place where a new
    estimate's percent defaults are set (`0.00` / `0.00`); Sprint 6 reads org defaults here."""
    _require_write(ctx)
    if (data.lead_id is None) == (data.project_id is None):
        raise _owner_required()
    try:
        if data.lead_id is not None:
            await leads.require_active_lead(db, ctx, data.lead_id)
        elif data.project_id is not None:
            await projects.require_visible_project(db, ctx, data.project_id)
        row = Estimate(
            organization_id=ctx.organization_id,
            name=data.name,
            lead_id=data.lead_id,
            project_id=data.project_id,
            status=EstimateStatus.DRAFT.value,
            version=1,
            is_latest=True,
            global_markup_pct=Decimal("0.00"),
            tax_rate_pct=Decimal("0.00"),
            source_template_id=source_template_id,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
        )
        row.chain_id = row.id = uuid7()
        db.add(row)
        await db.flush()
        await audit.record(
            db,
            action="estimate.created",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate",
            entity_id=row.id,
            metadata={
                "name": row.name,
                "owner_type": (OwnerType.LEAD if data.lead_id else OwnerType.PROJECT).value,
                "owner_id": str(data.lead_id or data.project_id),
                "source_template_id": str(source_template_id) if source_template_id else None,
            },
        )
        if commit:
            await db.commit()
        else:
            await db.flush()
    except Exception:
        await db.rollback()
        raise
    return await _out_one(db, ctx, row.id)


# --- Read ---------------------------------------------------------------------------------------


async def get_estimate(db: AsyncSession, ctx: TenantContext, estimate_id: UUID) -> EstimateOut:
    ctx.require(Perm.FINANCIALS_VIEW)
    return await _out_one(db, ctx, estimate_id)


async def _require_parent(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID | None, project_id: UUID | None
) -> None:
    """The lead (any state) or visible project must exist for the caller, else 404."""
    if (lead_id is None) == (project_id is None):
        raise ValueError("Give exactly one of lead_id and project_id")
    if lead_id is not None and lead_id not in await leads.get_lead_refs(db, ctx, [lead_id]):
        raise NotFoundError("Lead not found.")
    if project_id is not None and project_id not in await projects.get_project_refs(
        db, ctx, [project_id]
    ):
        raise NotFoundError("Project not found.")


def _owner_filter(lead_id: UUID | None, project_id: UUID | None) -> ColumnElement[bool]:
    return Estimate.lead_id == lead_id if lead_id is not None else Estimate.project_id == project_id


async def list_estimates_for_parent(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    lead_id: UUID | None = None,
    project_id: UUID | None = None,
) -> list[EstimateSummaryOut]:
    """The latest version of each non-archived estimate of the lead or project, newest first
    (at most 200). Exactly one of the two ids."""
    ctx.require(Perm.FINANCIALS_VIEW)
    await _require_parent(db, ctx, lead_id, project_id)
    stmt = (
        select(Estimate)
        .where(
            visible_estimates_clause(ctx),
            _owner_filter(lead_id, project_id),
            Estimate.is_latest.is_(True),
            Estimate.deleted_at.is_(None),
        )
        .order_by(Estimate.updated_at.desc(), Estimate.id.desc())
        .limit(LIST_CAP)
    )
    return [_summary(r) for r in (await db.execute(stmt)).scalars()]


async def get_accepted_estimates(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    lead_id: UUID | None = None,
    project_id: UUID | None = None,
) -> list[EstimateOut]:
    """The Accepted, non-archived estimates of the lead or project (one per estimate chain at
    most); empty when none is accepted."""
    ctx.require(Perm.FINANCIALS_VIEW)
    await _require_parent(db, ctx, lead_id, project_id)
    stmt = (
        select(Estimate)
        .where(
            visible_estimates_clause(ctx),
            _owner_filter(lead_id, project_id),
            Estimate.status == EstimateStatus.ACCEPTED.value,
            Estimate.deleted_at.is_(None),
        )
        .order_by(Estimate.updated_at.desc(), Estimate.id.desc())
        .limit(LIST_CAP)
    )
    rows = list((await db.execute(stmt)).scalars())
    return await to_estimate_out(db, ctx, rows)


# --- Header edit and archive --------------------------------------------------------------------


def _text(value: Any) -> str:
    return f"{value:.2f}" if isinstance(value, Decimal) else str(value)


async def update_estimate_header(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, data: EstimateHeaderUpdate
) -> EstimateOut:
    """Edit name, global markup % and tax rate % of a Draft estimate (409 otherwise). Percent
    changes recompute the totals; every change is audited with old and new values."""
    _require_write(ctx)
    try:
        row = await lock_estimate_for_update(
            db, ctx, estimate_id, base_version=data.base_version, require_draft=True
        )
        changes: dict[str, list[str]] = {}
        for field in ("name", *_PERCENT_FIELDS):
            new = getattr(data, field)
            old = getattr(row, field)
            if new is not None and new != old:
                changes[field] = [_text(old), _text(new)]
                setattr(row, field, new)
        if changes:
            old_total = row.grand_total
            row.updated_by_user_id = ctx.user_id
            row.lock_version += 1
            await db.flush()
            if any(f in changes for f in _PERCENT_FIELDS):
                await totals.refresh_totals(
                    db, organization_id=ctx.organization_id, estimate_id=row.id
                )
                await db.refresh(row)
            await audit.record(
                db,
                action="estimate.updated",
                actor_user_id=ctx.user_id,
                organization_id=ctx.organization_id,
                entity_type="estimate",
                entity_id=row.id,
                metadata={
                    "changes": changes,
                    "grand_total": [_text(old_total), _text(row.grand_total)],
                },
            )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return await _out_one(db, ctx, estimate_id)


async def archive_estimate(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, *, base_version: int | None = None
) -> None:
    """Archive (soft delete) a Draft v1 estimate. Anything that was ever sent (Sent, Accepted,
    Superseded, or a Draft v2+) is a 409 `estimate_not_archivable`."""
    _require_write(ctx)
    try:
        row = await lock_estimate_for_update(
            db, ctx, estimate_id, base_version=base_version, require_draft=False
        )
        chain_rows = await db.scalar(
            select(func.count())
            .select_from(Estimate)
            .where(
                Estimate.organization_id == ctx.organization_id, Estimate.chain_id == row.chain_id
            )
        )
        if row.status != EstimateStatus.DRAFT.value or chain_rows != 1:
            if row.status == EstimateStatus.DRAFT.value:
                raise EstimateNotArchivableError(
                    "Earlier versions of this estimate were sent, so it can't be archived"
                )
            raise EstimateNotArchivableError(
                f"This estimate is {row.status}, so it can't be archived"
            )
        now = _now()
        row.deleted_at = now
        row.updated_by_user_id = ctx.user_id
        row.lock_version += 1
        await audit.record(
            db,
            action="estimate.archived",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate",
            entity_id=row.id,
            metadata={"name": row.name},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


# --- Re-point a lead's estimates to a project ---------------------------------------------------


async def _attach(
    db: AsyncSession,
    *,
    organization_id: UUID,
    lead_id: UUID,
    project_id: UUID,
    actor_user_id: UUID | None,
    commit: bool,
) -> list[UUID]:
    """Move every row (all versions, archived included) of the lead's estimates to the project in
    place: ids, versions, lines and status are untouched, nothing is copied. A second call finds
    nothing and returns `[]`."""
    try:
        stmt = (
            select(Estimate)
            .where(Estimate.organization_id == organization_id, Estimate.lead_id == lead_id)
            .order_by(Estimate.chain_id, Estimate.version)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        rows = list((await db.execute(stmt)).scalars())
        for row in rows:
            row.project_id = project_id
            row.lead_id = None
            row.origin_lead_id = lead_id
        await db.flush()
        # A version committed while we waited on the row locks above is not in `rows` (READ
        # COMMITTED only re-checks rows of the first snapshot): sweep the chains by chain_id.
        stragglers = (
            await db.execute(
                select(Estimate)
                .where(
                    Estimate.organization_id == organization_id,
                    Estimate.chain_id.in_({r.chain_id for r in rows}),
                    Estimate.lead_id == lead_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars()
        for row in stragglers:
            row.project_id = project_id
            row.lead_id = None
            row.origin_lead_id = lead_id
            rows.append(row)
        await db.flush()
        for chain_id in dict.fromkeys(r.chain_id for r in rows):
            await audit.record(
                db,
                action="estimate.repointed",
                actor_user_id=actor_user_id,
                organization_id=organization_id,
                entity_type="estimate",
                entity_id=chain_id,
                metadata={"from_lead_id": str(lead_id), "to_project_id": str(project_id)},
            )
        if commit:
            await db.commit()
        else:
            await db.flush()
    except Exception:
        await db.rollback()
        raise
    return [r.id for r in rows]


async def attach_lead_estimates_to_project(
    db: AsyncSession, ctx: TenantContext, *, lead_id: UUID, project_id: UUID, commit: bool = True
) -> list[UUID]:
    """Move all versions of all estimates of `lead_id` to `project_id` (both in the caller's
    organization; the project visible to the caller). Returns the moved row ids."""
    _require_write(ctx)
    if lead_id not in await leads.get_lead_refs(db, ctx, [lead_id]):
        raise NotFoundError("Lead not found.")
    await projects.require_visible_project(db, ctx, project_id)
    return await _attach(
        db,
        organization_id=ctx.organization_id,
        lead_id=lead_id,
        project_id=project_id,
        actor_user_id=ctx.user_id,
        commit=commit,
    )


async def system_attach_lead_estimates_to_project(
    db: AsyncSession,
    *,
    organization_id: UUID,
    lead_id: UUID,
    project_id: UUID,
    actor_user_id: UUID | None = None,
    commit: bool = True,
) -> list[UUID]:
    """`attach_lead_estimates_to_project` with no user (automatic conversion). `organization_id`
    comes from a server-side record, never from request input; both the lead and the project must
    belong to it, else `NotFoundError`."""
    if not await leads.system_lead_in_org(db, organization_id=organization_id, lead_id=lead_id):
        raise NotFoundError("Lead not found.")
    if not await projects.system_project_in_org(
        db, organization_id=organization_id, project_id=project_id
    ):
        raise NotFoundError("Project not found.")
    return await _attach(
        db,
        organization_id=organization_id,
        lead_id=lead_id,
        project_id=project_id,
        actor_user_id=actor_user_id,
        commit=commit,
    )
