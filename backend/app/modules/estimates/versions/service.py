"""estimates.versions service: the status workflow (Draft, Sent, Accepted, Superseded), new
versions and the version and status history of one estimate chain.

Every entry point (user or system) runs the same `_transition`, so the rules live in one place:

| action        | from (latest row, not archived) | effect                                     |
|---------------|----------------------------------|--------------------------------------------|
| mark_sent     | draft                            | sent                                       |
| mark_accepted | sent                             | accepted (stray draft/sent rows superseded)|
| reopen        | sent                             | draft                                      |
| new_version   | sent                             | source superseded, new Draft vN+1 copied   |

Anything else is 409 `invalid_transition`, except the tolerant cases Sprint 3's proposal flow
needs (see `TransitionOutcome`). Each change locks the row (`SELECT ... FOR UPDATE`), bumps
`lock_version`, appends an `estimate_status_changes` row and an `audit_log` row, and commits once.
Accepted is final; versions and status rows are never deleted.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.estimates.enums import EstimateStatus
from app.modules.estimates.header import service as header
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import EstimateOut, PersonRef
from app.modules.estimates.lines import service as lines
from app.modules.estimates.versions.models import (
    ACTOR_SYSTEM,
    ACTOR_USER,
    EstimateStatusChange,
)
from app.modules.estimates.versions.schemas import (
    EstimateStatusChangeOut,
    EstimateVersionOut,
)
from app.modules.orgs import service as orgs

MAX_VERSION = 999
# The unique indexes that back the one-latest, one-version-number and one-accepted rules; a clash
# on one of them is a lost race (409). Any other integrity error is a bug and propagates. With
# commit=False the caller must roll back its session after any error.
_CHAIN_INDEXES = (
    "uq_estimates_chain_version",
    "uq_estimates_chain_latest",
    "uq_estimates_chain_accepted",
)


class InvalidTransitionError(ConflictError):
    code = "invalid_transition"


class TransitionOutcome(StrEnum):
    DONE = "done"
    ALREADY_IN_STATE = "already_in_state"
    REOPENED = "reopened"
    ALREADY_DRAFT = "already_draft"
    NOT_SENT = "not_sent"
    NEWER_VERSION_EXISTS = "newer_version_exists"
    SUPERSEDED = "superseded"
    ALREADY_ACCEPTED = "already_accepted"


@dataclass(frozen=True)
class TransitionResult:
    outcome: TransitionOutcome
    estimate_id: UUID
    status: EstimateStatus


class _Action(StrEnum):
    MARK_SENT = "mark_sent"
    MARK_ACCEPTED = "mark_accepted"
    REOPEN = "reopen"
    NEW_VERSION = "new_version"


_PHRASE = {
    _Action.MARK_SENT: "marked as sent",
    _Action.MARK_ACCEPTED: "marked as accepted",
    _Action.REOPEN: "reopened as a draft",
    _Action.NEW_VERSION: "revised as a new version",
}


@dataclass(frozen=True)
class _Actor:
    kind: str
    organization_id: UUID
    user_id: UUID | None


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid(status: str, action: _Action) -> InvalidTransitionError:
    return InvalidTransitionError(f"A {status} estimate can't be {_PHRASE[action]}")


def _require_write(ctx: TenantContext) -> None:
    ctx.require(Perm.ESTIMATES_MANAGE)
    ctx.require(Perm.FINANCIALS_VIEW)


def _fixed(value: Decimal) -> str:
    return f"{value:.2f}"


def _result(outcome: TransitionOutcome, row: Estimate) -> TransitionResult:
    return TransitionResult(outcome, row.id, EstimateStatus(row.status))


# --- The one transition function ----------------------------------------------------------------


async def _change_status(
    db: AsyncSession, row: Estimate, to: EstimateStatus, actor: _Actor, now: datetime
) -> str:
    """Move one locked row to `to`: status columns, `lock_version`, a status-change row."""
    old = row.status
    row.status = to.value
    row.status_changed_at = now
    row.status_changed_by_user_id = actor.user_id
    row.lock_version += 1
    if actor.user_id is not None:
        row.updated_by_user_id = actor.user_id
    if to is EstimateStatus.SENT:
        row.sent_at = now
    elif to is EstimateStatus.ACCEPTED:
        row.accepted_at = now
    elif to is EstimateStatus.SUPERSEDED:
        row.superseded_at = now
    elif to is EstimateStatus.DRAFT:
        row.sent_at = None
    db.add(
        EstimateStatusChange(
            organization_id=actor.organization_id,
            estimate_id=row.id,
            from_status=old,
            to_status=to.value,
            actor_kind=actor.kind,
            changed_by_user_id=actor.user_id,
            changed_at=now,
        )
    )
    return old


async def _audit_status(
    db: AsyncSession, row: Estimate, old: str, actor: _Actor, **extra: object
) -> None:
    await audit.record(
        db,
        action="estimate.status_changed",
        actor_user_id=actor.user_id,
        organization_id=actor.organization_id,
        entity_type="estimate",
        entity_id=row.id,
        metadata={
            "from": old,
            "to": row.status,
            "version": row.version,
            "actor_kind": actor.kind,
            **extra,
        },
    )


async def _supersede_stray_rows(
    db: AsyncSession, row: Estimate, actor: _Actor, now: datetime
) -> list[str]:
    """Defensive: any other Draft or Sent row of the chain becomes Superseded when `row` is
    accepted. Normally there is none (only the latest row can be Draft or Sent)."""
    stmt = (
        select(Estimate)
        .where(
            Estimate.organization_id == actor.organization_id,
            Estimate.chain_id == row.chain_id,
            Estimate.id != row.id,
            Estimate.status.in_([EstimateStatus.DRAFT.value, EstimateStatus.SENT.value]),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    ids: list[str] = []
    for other in (await db.execute(stmt)).scalars():
        old = await _change_status(db, other, EstimateStatus.SUPERSEDED, actor, now)
        other.is_latest = False
        await _audit_status(db, other, old, actor, superseded_by=str(row.id))
        ids.append(str(other.id))
    return ids


async def _new_version(
    db: AsyncSession, src: Estimate, actor: _Actor, now: datetime
) -> TransitionResult:
    if src.version >= MAX_VERSION:
        raise InvalidTransitionError(f"An estimate can have at most {MAX_VERSION} versions")
    old = await _change_status(db, src, EstimateStatus.SUPERSEDED, actor, now)
    src.is_latest = False
    await db.flush()  # free the "one latest row per chain" slot before the new row takes it
    new = Estimate(
        id=uuid7(),
        organization_id=src.organization_id,
        chain_id=src.chain_id,
        version=src.version + 1,
        is_latest=True,
        name=src.name,
        lead_id=src.lead_id,
        project_id=src.project_id,
        origin_lead_id=src.origin_lead_id,
        status=EstimateStatus.DRAFT.value,
        global_markup_pct=src.global_markup_pct,
        tax_rate_pct=src.tax_rate_pct,
        source_template_id=src.source_template_id,
        status_changed_at=now,
        status_changed_by_user_id=actor.user_id,
        created_by_user_id=actor.user_id,
        updated_by_user_id=actor.user_id,
    )
    db.add(new)
    await db.flush()
    db.add(
        EstimateStatusChange(
            organization_id=actor.organization_id,
            estimate_id=new.id,
            from_status=None,
            to_status=EstimateStatus.DRAFT.value,
            actor_kind=actor.kind,
            changed_by_user_id=actor.user_id,
            changed_at=_now(),
        )
    )
    await lines.copy_estimate_contents(
        db,
        organization_id=actor.organization_id,
        source_estimate_id=src.id,
        target_estimate_id=new.id,
        actor_user_id=actor.user_id,
    )
    await db.refresh(new)
    await _audit_status(db, src, old, actor, superseded_by=str(new.id))
    await audit.record(
        db,
        action="estimate.version_created",
        actor_user_id=actor.user_id,
        organization_id=actor.organization_id,
        entity_type="estimate",
        entity_id=new.id,
        metadata={
            "from_estimate_id": str(src.id),
            "chain_id": str(src.chain_id),
            "version": new.version,
            "grand_total": _fixed(new.grand_total),
            "actor_kind": actor.kind,
        },
    )
    return _result(TransitionOutcome.DONE, new)


async def _transition(
    db: AsyncSession, row: Estimate, action: _Action, actor: _Actor, *, tolerant: bool
) -> TransitionResult:
    """Apply `action` to the locked `row` (see the table in the module docstring)."""
    status = EstimateStatus(row.status)
    now = _now()
    if action is _Action.REOPEN:  # never raises: the proposal flow withdraws sent proposals
        if status is EstimateStatus.DRAFT:
            return _result(TransitionOutcome.ALREADY_DRAFT, row)
        if status is not EstimateStatus.SENT:
            return _result(TransitionOutcome.NOT_SENT, row)
        if not row.is_latest:
            return _result(TransitionOutcome.NEWER_VERSION_EXISTS, row)
        old = await _change_status(db, row, EstimateStatus.DRAFT, actor, now)
        await _audit_status(db, row, old, actor)
        return _result(TransitionOutcome.REOPENED, row)
    if action is _Action.MARK_SENT:
        if status is EstimateStatus.SENT:
            return _result(TransitionOutcome.ALREADY_IN_STATE, row)
        if status is not EstimateStatus.DRAFT or not row.is_latest:
            raise _invalid(row.status, action)
        old = await _change_status(db, row, EstimateStatus.SENT, actor, now)
        await _audit_status(db, row, old, actor)
        return _result(TransitionOutcome.DONE, row)
    if action is _Action.MARK_ACCEPTED:
        if tolerant and status is EstimateStatus.ACCEPTED:
            return _result(TransitionOutcome.ALREADY_ACCEPTED, row)
        if tolerant and status is EstimateStatus.SUPERSEDED:
            return _result(TransitionOutcome.SUPERSEDED, row)
        if status is not EstimateStatus.SENT or not row.is_latest:
            raise _invalid(row.status, action)
        old = await _change_status(db, row, EstimateStatus.ACCEPTED, actor, now)
        superseded = await _supersede_stray_rows(db, row, actor, now)
        await _audit_status(db, row, old, actor, superseded_ids=superseded)
        return _result(TransitionOutcome.DONE, row)
    if status is not EstimateStatus.SENT or not row.is_latest:  # new version
        raise _invalid(row.status, action)
    return await _new_version(db, row, actor, now)


# --- Entry points -------------------------------------------------------------------------------


async def _finish(db: AsyncSession, commit: bool) -> None:
    if commit:
        await db.commit()
    else:
        await db.flush()


async def _run(
    db: AsyncSession,
    lock: Callable[[], Awaitable[Estimate]],
    action: _Action,
    actor: _Actor,
    *,
    tolerant: bool,
    commit: bool,
) -> TransitionResult:
    """Lock, transition, commit (or flush when the caller owns the transaction). A unique-index
    clash from a race that slipped past the row lock is the same 409 as any invalid transition."""
    try:
        row = await lock()
        result = await _transition(db, row, action, actor, tolerant=tolerant)
        await _finish(db, commit)
    except IntegrityError as exc:
        if commit:
            await db.rollback()
        if not any(name in str(exc.orig) for name in _CHAIN_INDEXES):
            raise
        raise InvalidTransitionError(
            "This estimate was just changed by someone else, reload to continue"
        ) from None
    except Exception:
        if commit:
            await db.rollback()
        raise
    return result


async def _user_run(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    action: _Action,
    *,
    base_version: int | None,
    commit: bool,
) -> TransitionResult:
    _require_write(ctx)
    actor = _Actor(ACTOR_USER, ctx.organization_id, ctx.user_id)
    return await _run(
        db,
        lambda: header.lock_estimate_for_update(
            db, ctx, estimate_id, base_version=base_version, require_draft=False
        ),
        action,
        actor,
        tolerant=False,
        commit=commit,
    )


async def _lock_system(db: AsyncSession, organization_id: UUID, estimate_id: UUID) -> Estimate:
    stmt = (
        select(Estimate)
        .where(
            Estimate.organization_id == organization_id,
            Estimate.id == estimate_id,
            Estimate.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError(header.ESTIMATE_NOT_FOUND)
    return row


async def _system_run(
    db: AsyncSession,
    organization_id: UUID,
    estimate_id: UUID,
    action: _Action,
    actor_user_id: UUID | None,
    commit: bool,
) -> TransitionResult:
    return await _run(
        db,
        lambda: _lock_system(db, organization_id, estimate_id),
        action,
        _Actor(ACTOR_SYSTEM, organization_id, actor_user_id),
        tolerant=True,
        commit=commit,
    )


async def mark_sent(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    base_version: int | None = None,
    commit: bool = True,
) -> EstimateOut:
    """Draft to Sent. Already Sent is a no-op (nothing written)."""
    await _user_run(
        db, ctx, estimate_id, _Action.MARK_SENT, base_version=base_version, commit=commit
    )
    return await header.get_estimate(db, ctx, estimate_id)


async def mark_accepted(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    base_version: int | None = None,
    commit: bool = True,
) -> EstimateOut:
    """Sent to Accepted. Accepted is final: it can't be reopened, revised or archived."""
    await _user_run(
        db, ctx, estimate_id, _Action.MARK_ACCEPTED, base_version=base_version, commit=commit
    )
    return await header.get_estimate(db, ctx, estimate_id)


async def reopen_as_draft(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    base_version: int | None = None,
    commit: bool = True,
) -> TransitionResult:
    """Sent back to Draft. Never raises for "not Sent" or "a newer version exists": the outcome
    says what happened (`reopened`, `already_draft`, `not_sent`, `newer_version_exists`)."""
    return await _user_run(
        db, ctx, estimate_id, _Action.REOPEN, base_version=base_version, commit=commit
    )


def reopen_refusal(result: TransitionResult) -> InvalidTransitionError:
    """The 409 for a reopen outcome that changed nothing (`not_sent`, `newer_version_exists`)."""
    if result.outcome is TransitionOutcome.NEWER_VERSION_EXISTS:
        return InvalidTransitionError("A newer version of this estimate exists")
    return _invalid(result.status.value, _Action.REOPEN)


async def create_new_version(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    base_version: int | None = None,
    commit: bool = True,
) -> EstimateOut:
    """Copy a Sent estimate into a new Draft (next version number) and mark the source
    Superseded, in one transaction. Returns the new Draft."""
    result = await _user_run(
        db, ctx, estimate_id, _Action.NEW_VERSION, base_version=base_version, commit=commit
    )
    return await header.get_estimate(db, ctx, result.estimate_id)


async def system_mark_sent(
    db: AsyncSession,
    *,
    organization_id: UUID,
    estimate_id: UUID,
    actor_user_id: UUID | None = None,
    commit: bool = True,
) -> TransitionResult:
    """`mark_sent` with no user context (proposal sending). `organization_id` comes from a
    server-side record, never from request input. Already Sent: `already_in_state`."""
    return await _system_run(
        db, organization_id, estimate_id, _Action.MARK_SENT, actor_user_id, commit
    )


async def system_mark_accepted(
    db: AsyncSession,
    *,
    organization_id: UUID,
    estimate_id: UUID,
    actor_user_id: UUID | None = None,
    commit: bool = True,
) -> TransitionResult:
    """`mark_accepted` with no user context (proposal signed). A Superseded estimate returns
    `superseded` and an Accepted one `already_accepted` (nothing changed); a Draft is a 409."""
    return await _system_run(
        db, organization_id, estimate_id, _Action.MARK_ACCEPTED, actor_user_id, commit
    )


async def system_reopen_as_draft(
    db: AsyncSession,
    *,
    organization_id: UUID,
    estimate_id: UUID,
    actor_user_id: UUID | None = None,
    commit: bool = False,
) -> TransitionResult:
    """`reopen_as_draft` with no user context (a client declines a proposal). Tolerant like the
    user variant; `commit=False` by default so the caller commits with its own record."""
    return await _system_run(
        db, organization_id, estimate_id, _Action.REOPEN, actor_user_id, commit
    )


# --- History ------------------------------------------------------------------------------------


async def list_versions(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID
) -> list[EstimateVersionOut]:
    """Every version of the estimate's chain, oldest first, with the grand total stored on each
    row and its signed difference from the previous version (`None` for the first)."""
    ctx.require(Perm.FINANCIALS_VIEW)
    current = await header._load(db, ctx, estimate_id)
    rows = list(
        (
            await db.execute(
                select(Estimate)
                .where(
                    Estimate.organization_id == ctx.organization_id,
                    Estimate.chain_id == current.chain_id,
                    Estimate.deleted_at.is_(None),
                )
                .order_by(Estimate.version)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    names = await _names(db, ctx, {r.created_by_user_id for r in rows})
    out: list[EstimateVersionOut] = []
    previous: Decimal | None = None
    for r in rows:
        out.append(
            EstimateVersionOut(
                id=r.id,
                version=r.version,
                status=EstimateStatus(r.status),
                is_latest=r.is_latest,
                grand_total=r.grand_total,
                delta_from_previous=None if previous is None else r.grand_total - previous,
                created_at=r.created_at,
                created_by=_person(names, r.created_by_user_id),
                sent_at=r.sent_at,
                accepted_at=r.accepted_at,
            )
        )
        previous = r.grand_total
    return out


async def list_status_history(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID
) -> list[EstimateStatusChangeOut]:
    """Every status change and version creation in the estimate's chain, newest first."""
    ctx.require(Perm.FINANCIALS_VIEW)
    current = await header._load(db, ctx, estimate_id)
    stmt = (
        select(EstimateStatusChange, Estimate.version)
        .join(Estimate, Estimate.id == EstimateStatusChange.estimate_id)
        .where(
            EstimateStatusChange.organization_id == ctx.organization_id,
            Estimate.organization_id == ctx.organization_id,
            Estimate.chain_id == current.chain_id,
        )
        .order_by(EstimateStatusChange.changed_at.desc(), EstimateStatusChange.id.desc())
    )
    found = list((await db.execute(stmt)).all())
    names = await _names(db, ctx, {c.changed_by_user_id for c, _ in found})
    return [
        EstimateStatusChangeOut(
            id=c.id,
            estimate_id=c.estimate_id,
            version=version,
            from_status=EstimateStatus(c.from_status) if c.from_status else None,
            to_status=EstimateStatus(c.to_status),
            actor_kind=c.actor_kind,
            changed_by=_person(names, c.changed_by_user_id),
            changed_at=c.changed_at,
        )
        for c, version in found
    ]


async def _names(
    db: AsyncSession, ctx: TenantContext, user_ids: set[UUID | None]
) -> dict[UUID, str]:
    wanted = {u for u in user_ids if u is not None}
    return await orgs.get_display_names(db, ctx, wanted) if wanted else {}


def _person(names: dict[UUID, str], user_id: UUID | None) -> PersonRef | None:
    if user_id is None:
        return None
    return PersonRef(id=user_id, display_name=names.get(user_id, header.FORMER_TEAMMATE))


__all__ = [
    "InvalidTransitionError",
    "TransitionOutcome",
    "TransitionResult",
    "create_new_version",
    "list_status_history",
    "list_versions",
    "mark_accepted",
    "mark_sent",
    "reopen_as_draft",
    "reopen_refusal",
    "system_mark_accepted",
    "system_mark_sent",
    "system_reopen_as_draft",
]
