"""Lead activity log and follow-ups (S1-005).

Every function requires `leads.manage` and reaches the lead only through S1-003's interface
(`get_lead_brief`, `get_lead_briefs`, `list_status_history`), so a foreign or archived lead is
`NotFoundError`. People come from `orgs.service` (names, team membership) and "today" from
`orgs.service.org_today` (the organization's time zone). Date-dependent functions take an optional
`now` for tests; routers never pass it.

Rows are never hard-deleted: activities are soft-deleted (tombstoned), follow-ups change status.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError, PermissionDeniedError
from app.core.permissions import Perm, Role
from app.core.tenancy import TenantContext
from app.modules.leads import service as leads
from app.modules.leads.activity.models import (
    MANUAL_KINDS,
    ActivityKindValue,
    FollowUpStatus,
    LeadActivity,
    LeadFollowUp,
)
from app.modules.leads.activity.schemas import (
    ActivityCreate,
    ActivityOut,
    ActivityUpdate,
    FollowUpBucket,
    FollowUpCounts,
    FollowUpOut,
    FollowUpScope,
    FollowUpSet,
    LeadFollowUpState,
    TimelineEntry,
)
from app.modules.leads.options import LeadOrigin, LeadStatus
from app.modules.leads.schemas import LeadBrief, PersonRef
from app.modules.orgs import service as orgs

ACTIVITY_NOT_FOUND = "Activity not found."
FOLLOW_UP_NOT_FOUND = "Follow-up not found."
FORMER_TEAMMATE = "Former teammate"
TIMELINE_MAX = 500
UPCOMING_DAYS = 7
CLOSED_STATUSES = frozenset({LeadStatus.WON, LeadStatus.LOST})
# Advisory-lock key space for "set follow-up on lead X" (first int of the two-int form).
_FOLLOW_UP_LOCK_SPACE = 5_100_501


class LeadClosedError(BusinessRuleError):
    def __init__(self) -> None:
        super().__init__(
            "Closed leads can't get a follow-up.",
            details=[
                ErrorDetail(message="Closed leads can't get a follow-up.", code="lead_closed")
            ],
        )


class DueInPastError(BusinessRuleError):
    def __init__(self) -> None:
        super().__init__(
            "Request validation failed.",
            details=[
                ErrorDetail(
                    field="body.due_on",
                    message="Pick today or a later date.",
                    code="due_in_past",
                )
            ],
        )


class InvalidAssigneeError(BusinessRuleError):
    def __init__(self) -> None:
        super().__init__(
            "Request validation failed.",
            details=[
                ErrorDetail(
                    field="body.assignee_user_id",
                    message="Choose someone from your team.",
                    code="invalid_assignee",
                )
            ],
        )


class FollowUpClosedError(BusinessRuleError):
    def __init__(self) -> None:
        super().__init__(
            "This follow-up is already closed.",
            details=[
                ErrorDetail(message="This follow-up is already closed.", code="follow_up_closed")
            ],
        )


def _now() -> datetime:
    return datetime.now(UTC)


async def _people(
    db: AsyncSession, ctx: TenantContext, user_ids: Iterable[UUID | None]
) -> dict[UUID, PersonRef]:
    wanted = {uid for uid in user_ids if uid is not None}
    names = await orgs.get_display_names(db, ctx, wanted) if wanted else {}
    return {uid: PersonRef(id=uid, display_name=names.get(uid, FORMER_TEAMMATE)) for uid in wanted}


def _can_edit(ctx: TenantContext, activity: LeadActivity) -> bool:
    return activity.kind in MANUAL_KINDS and (
        activity.author_user_id == ctx.user_id or ctx.role == Role.OWNER
    )


def _activity_out(
    ctx: TenantContext, activity: LeadActivity, people: dict[UUID, PersonRef]
) -> ActivityOut:
    return ActivityOut.model_validate(
        {
            "id": activity.id,
            "lead_id": activity.lead_id,
            "kind": activity.kind,
            "body": activity.body,
            "occurred_at": activity.occurred_at,
            "author": people[activity.author_user_id],
            "edited_at": activity.edited_at,
            "can_edit": _can_edit(ctx, activity),
        }
    )


async def _load_activity(
    db: AsyncSession, ctx: TenantContext, activity_id: UUID, *, lock: bool = False
) -> LeadActivity:
    """A live (not removed) activity of ctx's org whose lead the caller can see; else 404."""
    stmt = select(LeadActivity).where(
        LeadActivity.id == activity_id,
        LeadActivity.organization_id == ctx.organization_id,
        LeadActivity.deleted_at.is_(None),
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    activity = (await db.execute(stmt)).scalar_one_or_none()
    if activity is None:
        raise NotFoundError(ACTIVITY_NOT_FOUND)
    await leads.get_lead_brief(db, ctx, activity.lead_id)  # archived lead: 404
    return activity


def _check_may_change(ctx: TenantContext, activity: LeadActivity) -> None:
    if activity.kind not in MANUAL_KINDS:
        raise PermissionDeniedError("System entries can't be changed.")
    if activity.author_user_id != ctx.user_id and ctx.role != Role.OWNER:
        raise PermissionDeniedError("Only the author or an Owner can change this entry.")


# --- Timeline and activities ------------------------------------------------------------------


async def list_timeline(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> list[TimelineEntry]:
    """Manual entries, completed follow-ups, removal tombstones and the lead's status history
    (creation first), newest first, at most `TIMELINE_MAX` entries."""
    ctx.require(Perm.LEADS_MANAGE)
    history = await leads.list_status_history(db, ctx, lead_id)  # 404 for foreign/archived
    activities = list(
        (
            await db.execute(
                select(LeadActivity)
                .where(
                    LeadActivity.organization_id == ctx.organization_id,
                    LeadActivity.lead_id == lead_id,
                )
                .order_by(LeadActivity.occurred_at.desc(), LeadActivity.id.desc())
                .limit(TIMELINE_MAX)
            )
        ).scalars()
    )
    people = await _people(
        db,
        ctx,
        [a.author_user_id for a in activities] + [a.deleted_by_user_id for a in activities],
    )
    entries: list[TimelineEntry] = []
    for a in activities:
        if a.deleted_at is not None:
            entries.append(
                TimelineEntry.model_validate(
                    {
                        "id": a.id,
                        "type": "removed",
                        "body": None,
                        "occurred_at": a.deleted_at,
                        "author": people.get(a.deleted_by_user_id)
                        if a.deleted_by_user_id
                        else None,
                        "origin": LeadOrigin.USER,
                        "from_status": None,
                        "to_status": None,
                        "lost_reason": None,
                        "removed_kind": a.kind if a.kind in MANUAL_KINDS else None,
                        "edited_at": None,
                        "can_edit": False,
                    }
                )
            )
            continue
        entries.append(
            TimelineEntry.model_validate(
                {
                    "id": a.id,
                    "type": a.kind,
                    "body": a.body,
                    "occurred_at": a.occurred_at,
                    "author": people[a.author_user_id],
                    "origin": LeadOrigin.USER,
                    "from_status": None,
                    "to_status": None,
                    "lost_reason": None,
                    "removed_kind": None,
                    "edited_at": a.edited_at,
                    "can_edit": _can_edit(ctx, a),
                }
            )
        )
    for h in history:
        entries.append(
            TimelineEntry(
                id=h.id,
                type="created" if h.from_status is None else "status_change",
                body=None,
                occurred_at=h.changed_at,
                author=h.changed_by,
                origin=h.origin,
                from_status=h.from_status,
                to_status=h.to_status,
                lost_reason=h.lost_reason,
                removed_kind=None,
                edited_at=None,
                can_edit=False,
            )
        )
    entries.sort(key=lambda e: (e.occurred_at, e.type != "created", e.id), reverse=True)
    return entries[:TIMELINE_MAX]


async def add_activity(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, data: ActivityCreate
) -> ActivityOut:
    """Log a note, call or email (AC1). Allowed on Won and Lost leads too (AC7)."""
    ctx.require(Perm.LEADS_MANAGE)
    brief = await leads.get_lead_brief(db, ctx, lead_id)
    try:
        activity = LeadActivity(
            organization_id=ctx.organization_id,
            lead_id=brief.id,
            kind=data.kind,
            body=data.body,
            occurred_at=data.occurred_at or _now(),
            author_user_id=ctx.user_id,
        )
        db.add(activity)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return _activity_out(ctx, activity, await _people(db, ctx, [ctx.user_id]))


async def get_activity(db: AsyncSession, ctx: TenantContext, activity_id: UUID) -> ActivityOut:
    ctx.require(Perm.LEADS_MANAGE)
    activity = await _load_activity(db, ctx, activity_id)
    return _activity_out(ctx, activity, await _people(db, ctx, [activity.author_user_id]))


async def update_activity(
    db: AsyncSession, ctx: TenantContext, activity_id: UUID, data: ActivityUpdate
) -> ActivityOut:
    """Edit a manual entry: its author or an Owner (AC3). Missing or foreign: 404 before 403."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        activity = await _load_activity(db, ctx, activity_id, lock=True)
        _check_may_change(ctx, activity)
        sent = data.model_fields_set
        if "kind" in sent and data.kind is not None:
            activity.kind = data.kind
        if "body" in sent and data.body is not None:
            activity.body = data.body
        if "occurred_at" in sent and data.occurred_at is not None:
            activity.occurred_at = data.occurred_at
        activity.edited_at = _now()
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return _activity_out(ctx, activity, await _people(db, ctx, [activity.author_user_id]))


async def remove_activity(db: AsyncSession, ctx: TenantContext, activity_id: UUID) -> None:
    """Soft-delete a manual entry (AC3): records who and when; the timeline shows a tombstone."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        activity = await _load_activity(db, ctx, activity_id, lock=True)
        _check_may_change(ctx, activity)
        activity.deleted_at = _now()
        activity.deleted_by_user_id = ctx.user_id
        await db.commit()
    except Exception:
        await db.rollback()
        raise


# --- Follow-ups -------------------------------------------------------------------------------


def _bucket(due_on: date, today: date) -> FollowUpBucket:
    if due_on < today:
        return "overdue"
    if due_on == today:
        return "today"
    if due_on <= today + timedelta(days=UPCOMING_DAYS):
        return "upcoming"
    return "later"


def _follow_up_out(
    row: LeadFollowUp, brief: LeadBrief, people: dict[UUID, PersonRef], today: date
) -> FollowUpOut:
    return FollowUpOut.model_validate(
        {
            "id": row.id,
            "lead_id": row.lead_id,
            "lead_title": brief.title,
            "lead_status": brief.status,
            "due_on": row.due_on,
            "note": row.note,
            "assignee": people.get(row.assignee_user_id)
            or PersonRef(id=row.assignee_user_id, display_name=FORMER_TEAMMATE),
            "bucket": _bucket(row.due_on, today),
            "status": row.status,
        }
    )


async def _open_follow_up(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, *, lock: bool = False
) -> LeadFollowUp | None:
    stmt = select(LeadFollowUp).where(
        LeadFollowUp.organization_id == ctx.organization_id,
        LeadFollowUp.lead_id == lead_id,
        LeadFollowUp.status == FollowUpStatus.OPEN.value,
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _load_follow_up(
    db: AsyncSession, ctx: TenantContext, follow_up_id: UUID, *, lock: bool = False
) -> tuple[LeadFollowUp, LeadBrief]:
    """A follow-up of ctx's org on a lead the caller can see (not archived); else 404."""
    stmt = select(LeadFollowUp).where(
        LeadFollowUp.id == follow_up_id, LeadFollowUp.organization_id == ctx.organization_id
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError(FOLLOW_UP_NOT_FOUND)
    return row, await leads.get_lead_brief(db, ctx, row.lead_id)


async def get_lead_follow_up(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, *, now: datetime | None = None
) -> LeadFollowUpState:
    """The lead's open follow-up (or None) and the organization's today."""
    ctx.require(Perm.LEADS_MANAGE)
    brief = await leads.get_lead_brief(db, ctx, lead_id)
    today = await orgs.org_today(db, ctx, now=now)
    row = await _open_follow_up(db, ctx, brief.id)
    if row is None:
        return LeadFollowUpState(follow_up=None, org_today=today)
    people = await _people(db, ctx, [row.assignee_user_id])
    return LeadFollowUpState(follow_up=_follow_up_out(row, brief, people, today), org_today=today)


async def _default_assignee(db: AsyncSession, ctx: TenantContext, brief: LeadBrief) -> UUID:
    sp = brief.salesperson_user_id
    if sp is not None and await orgs.get_team_member(db, ctx, sp) is not None:
        return sp
    return ctx.user_id


async def set_follow_up(
    db: AsyncSession,
    ctx: TenantContext,
    lead_id: UUID,
    data: FollowUpSet,
    *,
    now: datetime | None = None,
) -> FollowUpOut:
    """Set the lead's follow-up (AC4), replacing any open one (marked `replaced`). Won/Lost leads:
    422 `lead_closed` (AC7). A date before the organization's today: 422 `due_in_past`. The
    assignee defaults to the lead's salesperson (if still on the team), else the caller, and must
    be a current teammate (422 `invalid_assignee`). Concurrent sets on one lead are
    serialized (advisory lock per lead), so exactly one row stays open."""
    ctx.require(Perm.LEADS_MANAGE)
    brief = await leads.get_lead_brief(db, ctx, lead_id)
    if brief.status in CLOSED_STATUSES:
        raise LeadClosedError
    today = await orgs.org_today(db, ctx, now=now)
    if data.due_on < today:
        raise DueInPastError
    if data.assignee_user_id is not None:
        if await orgs.get_team_member(db, ctx, data.assignee_user_id) is None:
            raise InvalidAssigneeError
        assignee = data.assignee_user_id
    else:
        assignee = await _default_assignee(db, ctx, brief)

    try:
        # One writer per lead at a time (transaction-scoped; released at commit or rollback).
        # Two concurrent sets would otherwise both see "no open row" and race to insert; the
        # partial unique index `uq_lead_follow_ups_open` stays as the backstop.
        await db.execute(
            select(func.pg_advisory_xact_lock(_FOLLOW_UP_LOCK_SPACE, func.hashtext(str(brief.id))))
        )
        current = await _open_follow_up(db, ctx, brief.id, lock=True)
        if current is not None:
            current.status = FollowUpStatus.REPLACED.value
            current.closed_at = _now()
            current.closed_by_user_id = ctx.user_id
            await db.flush()
        row = LeadFollowUp(
            organization_id=ctx.organization_id,
            lead_id=brief.id,
            due_on=data.due_on,
            note=data.note,
            assignee_user_id=assignee,
            status=FollowUpStatus.OPEN.value,
            created_by_user_id=ctx.user_id,
        )
        db.add(row)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    people = await _people(db, ctx, [assignee])
    return _follow_up_out(row, brief, people, today)


async def get_follow_up(
    db: AsyncSession, ctx: TenantContext, follow_up_id: UUID, *, now: datetime | None = None
) -> FollowUpOut:
    """One follow-up (any status). Foreign, or on an archived lead: 404."""
    ctx.require(Perm.LEADS_MANAGE)
    row, brief = await _load_follow_up(db, ctx, follow_up_id)
    today = await orgs.org_today(db, ctx, now=now)
    people = await _people(db, ctx, [row.assignee_user_id])
    return _follow_up_out(row, brief, people, today)


async def complete_follow_up(db: AsyncSession, ctx: TenantContext, follow_up_id: UUID) -> None:
    """Mark an open follow-up done and add a `follow_up_completed` timeline entry (AC4). Allowed
    on Won and Lost leads (closing old reminders). Not open: 422 `follow_up_closed`."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        row, _ = await _load_follow_up(db, ctx, follow_up_id, lock=True)
        if row.status != FollowUpStatus.OPEN.value:
            raise FollowUpClosedError
        moment = _now()
        row.status = FollowUpStatus.DONE.value
        row.closed_at = moment
        row.closed_by_user_id = ctx.user_id
        body = f"Follow-up done (due {row.due_on.isoformat()})"
        if row.note:
            body = f"{body}: {row.note}"
        db.add(
            LeadActivity(
                organization_id=ctx.organization_id,
                lead_id=row.lead_id,
                kind=ActivityKindValue.FOLLOW_UP_COMPLETED.value,
                body=body,
                occurred_at=moment,
                author_user_id=ctx.user_id,
            )
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def clear_follow_up(db: AsyncSession, ctx: TenantContext, follow_up_id: UUID) -> None:
    """Clear an open follow-up (status `cleared`; no timeline entry). Not open: 422."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        row, _ = await _load_follow_up(db, ctx, follow_up_id, lock=True)
        if row.status != FollowUpStatus.OPEN.value:
            raise FollowUpClosedError
        row.status = FollowUpStatus.CLEARED.value
        row.closed_at = _now()
        row.closed_by_user_id = ctx.user_id
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def _open_due_rows(
    db: AsyncSession, ctx: TenantContext, *, scope: FollowUpScope, through: date
) -> tuple[list[LeadFollowUp], dict[UUID, LeadBrief]]:
    """Open follow-ups due on or before `through` (scope `mine`: assigned to the caller), on
    non-archived, non-spam leads only, sorted by due date then creation."""
    stmt = select(LeadFollowUp).where(
        LeadFollowUp.organization_id == ctx.organization_id,
        LeadFollowUp.status == FollowUpStatus.OPEN.value,
        LeadFollowUp.due_on <= through,
    )
    if scope == "mine":
        stmt = stmt.where(LeadFollowUp.assignee_user_id == ctx.user_id)
    stmt = stmt.order_by(LeadFollowUp.due_on, LeadFollowUp.created_at, LeadFollowUp.id)
    rows: Sequence[LeadFollowUp] = list((await db.execute(stmt)).scalars())
    briefs = await leads.get_lead_briefs(db, ctx, {row.lead_id for row in rows})
    return [row for row in rows if row.lead_id in briefs], briefs


async def list_follow_ups_due(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    scope: FollowUpScope = "mine",
    now: datetime | None = None,
) -> list[FollowUpOut]:
    """Open follow-ups that are overdue, due today or due in the next 7 days (AC5), in the
    organization's time zone, sorted by date. `mine` = assigned to the caller; `all` = everyone."""
    ctx.require(Perm.LEADS_MANAGE)
    today = await orgs.org_today(db, ctx, now=now)
    rows, briefs = await _open_due_rows(
        db, ctx, scope=scope, through=today + timedelta(days=UPCOMING_DAYS)
    )
    people = await _people(db, ctx, (row.assignee_user_id for row in rows))
    return [_follow_up_out(row, briefs[row.lead_id], people, today) for row in rows]


async def count_follow_ups_due(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    scope: FollowUpScope = "mine",
    now: datetime | None = None,
) -> FollowUpCounts:
    """Interface for other modules (AC10, S1-014 dashboard): how many open follow-ups on
    non-archived leads are overdue and due today, in the organization's time zone."""
    ctx.require(Perm.LEADS_MANAGE)
    today = await orgs.org_today(db, ctx, now=now)
    rows, _ = await _open_due_rows(db, ctx, scope=scope, through=today)
    overdue = sum(1 for row in rows if row.due_on < today)
    return FollowUpCounts(overdue=overdue, due_today=len(rows) - overdue)
