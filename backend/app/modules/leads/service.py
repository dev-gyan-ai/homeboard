"""Leads services: `ctx: TenantContext` first, `ctx.require(...)` before anything else.

Every function with a context requires `leads.manage` (Owner and Project Manager by default),
including the interface functions other modules call (S1-004 board, S1-005 activity). Every
query filters `organization_id = ctx.organization_id`; archived (`deleted_at`) or foreign leads
are `NotFoundError`. Contacts are reached only through `contacts.service` and people only through
`orgs.service` (layering).

`system_create_inbound_lead` is the one documented no-user function (S1-006 public form).
"""

from collections.abc import Collection, Iterable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy import (
    ColumnElement,
    Date,
    delete,
    func,
    literal,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError
from app.core.money import MONEY_SQL
from app.core.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    cursor_date,
    cursor_datetime,
    cursor_decimal,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactSummary
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from app.modules.leads.options import OPEN_STATUSES, LeadOrigin, LeadSource, LeadStatus, ProjectType
from app.modules.leads.schemas import (
    ADDRESS_MAX,
    NOTES_MAX,
    TITLE_MAX,
    LeadBrief,
    LeadContactIn,
    LeadContactOut,
    LeadCreate,
    LeadFilters,
    LeadListItem,
    LeadOut,
    LeadPage,
    LeadStatusChangeIn,
    LeadStatusChangeOut,
    LeadUpdate,
    PersonRef,
)
from app.modules.orgs import service as orgs

LEAD_NOT_FOUND = "Lead not found."
FORMER_TEAMMATE = "Former teammate"
UNTITLED = "New lead"
SEARCH_MAX = 100

_NULL_VALUE_SENTINEL = Decimal("-1")
_NULL_DATE_SENTINEL = date(1, 1, 1)

_log = structlog.get_logger("app.leads")


class InvalidSalespersonError(BusinessRuleError):
    """The salesperson must be a current teammate in the caller's organization."""

    def __init__(self) -> None:
        super().__init__(
            "Request validation failed.",
            details=[
                ErrorDetail(
                    field="body.salesperson_user_id",
                    message="Choose a salesperson from your team.",
                    code="invalid_salesperson",
                )
            ],
        )


def _now() -> datetime:
    return datetime.now(UTC)


def _scoped(ctx: TenantContext) -> list[ColumnElement[bool]]:
    return [Lead.organization_id == ctx.organization_id, Lead.deleted_at.is_(None)]


async def _load(db: AsyncSession, ctx: TenantContext, lead_id: UUID, *, lock: bool = False) -> Lead:
    stmt = select(Lead).where(Lead.id == lead_id, *_scoped(ctx))
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    lead = (await db.execute(stmt)).scalar_one_or_none()
    if lead is None:
        raise NotFoundError(LEAD_NOT_FOUND)
    return lead


async def _check_salesperson(db: AsyncSession, ctx: TenantContext, user_id: UUID) -> None:
    if await orgs.get_team_member(db, ctx, user_id) is None:
        raise InvalidSalespersonError


async def _people(
    db: AsyncSession, ctx: TenantContext, user_ids: Iterable[UUID | None]
) -> dict[UUID, PersonRef]:
    wanted = {uid for uid in user_ids if uid is not None}
    names = await orgs.get_display_names(db, ctx, wanted) if wanted else {}
    return {uid: PersonRef(id=uid, display_name=names.get(uid, FORMER_TEAMMATE)) for uid in wanted}


def _contact_out(summary: ContactSummary, *, is_primary: bool) -> LeadContactOut:
    return LeadContactOut(
        contact_id=summary.id,
        display_name=summary.display_name,
        type=summary.type,
        email=summary.email,
        phone=summary.phone,
        is_primary=is_primary,
        archived=summary.archived,
    )


async def _links(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> list[LeadContact]:
    stmt = (
        select(LeadContact)
        .where(LeadContact.organization_id == ctx.organization_id, LeadContact.lead_id == lead_id)
        .order_by(LeadContact.position, LeadContact.id)
    )
    return list((await db.execute(stmt)).scalars())


async def _lead_out(db: AsyncSession, ctx: TenantContext, lead: Lead) -> LeadOut:
    links = await _links(db, ctx, lead.id)
    summaries = await contacts.get_contact_summaries(db, ctx, [link.contact_id for link in links])
    people = await _people(
        db, ctx, (lead.salesperson_user_id, lead.created_by_user_id, lead.updated_by_user_id)
    )
    return LeadOut(
        id=lead.id,
        title=lead.title,
        status=LeadStatus(lead.status),
        source=LeadSource(lead.source) if lead.source else None,
        project_type=ProjectType(lead.project_type) if lead.project_type else None,
        address=lead.address,
        estimated_value=lead.estimated_value,
        confidence=lead.confidence,
        projected_sale_date=lead.projected_sale_date,
        salesperson=people.get(lead.salesperson_user_id) if lead.salesperson_user_id else None,
        notes=lead.notes,
        lost_reason=lead.lost_reason,
        origin=LeadOrigin(lead.origin),
        is_unseen=lead.acknowledged_at is None,
        possible_spam=lead.possible_spam,
        contacts=[
            _contact_out(summaries[link.contact_id], is_primary=link.is_primary)
            for link in links
            if link.contact_id in summaries
        ],
        created_at=lead.created_at,
        created_by=people.get(lead.created_by_user_id) if lead.created_by_user_id else None,
        updated_at=lead.updated_at,
        updated_by=people.get(lead.updated_by_user_id) if lead.updated_by_user_id else None,
    )


async def _resolve_contacts(
    db: AsyncSession,
    ctx: TenantContext,
    items: Sequence[LeadContactIn],
    *,
    already_linked: Collection[UUID] = (),
) -> list[tuple[UUID, bool, str]]:
    """Validate existing contacts (foreign: NotFoundError; archived and not already linked:
    `contact_archived`), then create the inline ones without committing. Returns
    `(contact_id, is_primary, display_name)` in request order."""
    existing = [item.contact_id for item in items if item.contact_id is not None]
    await contacts.assert_contacts_linkable(
        db, ctx, [cid for cid in existing if cid not in set(already_linked)]
    )
    summaries = await contacts.get_contact_summaries(db, ctx, existing)
    if len(summaries) != len(set(existing)):  # defensive: linkable ids are always summarized
        raise NotFoundError("Contact not found.")
    resolved: list[tuple[UUID, bool, str]] = []
    for index, item in enumerate(items):
        if item.contact_id is not None:
            summary = summaries[item.contact_id]
        elif item.new_contact is not None:  # LeadContactIn guarantees exactly one of the two
            try:
                summary = await contacts.create_linked_contact(
                    db,
                    ctx,
                    type="client",
                    name=item.new_contact.name,
                    email=str(item.new_contact.email) if item.new_contact.email else None,
                    phone=item.new_contact.phone,
                    commit=False,
                )
            except BusinessRuleError as exc:
                raise _in_request(exc, f"body.contacts.{index}.new_contact") from None
        else:  # pragma: no cover - rejected by LeadContactIn
            raise NotFoundError("Contact not found.")
        resolved.append((summary.id, item.is_primary, summary.display_name))
    return resolved


def _in_request(exc: BusinessRuleError, prefix: str) -> BusinessRuleError:
    """The contacts interface reports field paths of its own input (`name`, `email`); point
    them at the lead request (`body.contacts.<i>.new_contact.email`) for the SPA's forms."""
    details = [
        ErrorDetail(
            field=f"{prefix}.{d.field}" if d.field else prefix, message=d.message, code=d.code
        )
        for d in exc.details or []
    ] or [ErrorDetail(field=prefix, message=exc.message, code=exc.code)]
    return BusinessRuleError("Request validation failed.", details=details)


def _default_title(resolved: Sequence[tuple[UUID, bool, str]]) -> str:
    primary = next((name for _, is_primary, name in resolved if is_primary), "")
    return (primary.strip() or UNTITLED)[:TITLE_MAX]


def _add_links(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, resolved: Sequence[tuple[UUID, bool, str]]
) -> None:
    for position, (contact_id, is_primary, _) in enumerate(resolved):
        db.add(
            LeadContact(
                organization_id=ctx.organization_id,
                lead_id=lead_id,
                contact_id=contact_id,
                is_primary=is_primary,
                position=position,
            )
        )


# --- Endpoint and interface functions ---------------------------------------------------------


async def get_lead(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> LeadOut:
    """One lead with its contacts and people. Archived or foreign: NotFoundError."""
    ctx.require(Perm.LEADS_MANAGE)
    return await _lead_out(db, ctx, await _load(db, ctx, lead_id))


async def create_lead(db: AsyncSession, ctx: TenantContext, data: LeadCreate) -> LeadOut:
    """Create a lead in status New with its contacts (existing or created inline), a creation
    history row and `acknowledged_at` set, in one commit. A foreign contact is NotFoundError; an
    archived one or a salesperson outside the team is a 422. Nothing is saved on any error."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        if data.salesperson_user_id is not None:
            await _check_salesperson(db, ctx, data.salesperson_user_id)
        resolved = await _resolve_contacts(db, ctx, data.contacts)
        now = _now()
        lead = Lead(
            organization_id=ctx.organization_id,
            title=data.title or _default_title(resolved),
            status=LeadStatus.NEW.value,
            source=data.source.value if data.source else None,
            project_type=data.project_type.value if data.project_type else None,
            address=data.address,
            estimated_value=data.estimated_value,
            confidence=data.confidence,
            projected_sale_date=data.projected_sale_date,
            salesperson_user_id=data.salesperson_user_id,
            notes=data.notes,
            origin=LeadOrigin.USER.value,
            acknowledged_at=now,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
        )
        db.add(lead)
        await db.flush()
        _add_links(db, ctx, lead.id, resolved)
        db.add(
            LeadStatusChange(
                organization_id=ctx.organization_id,
                lead_id=lead.id,
                from_status=None,
                to_status=LeadStatus.NEW.value,
                changed_by_user_id=ctx.user_id,
                origin=LeadOrigin.USER.value,
            )
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return await _lead_out(db, ctx, lead)


_SIMPLE_FIELDS = (
    "address",
    "estimated_value",
    "confidence",
    "projected_sale_date",
    "salesperson_user_id",
    "notes",
)


async def update_lead(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, data: LeadUpdate
) -> LeadOut:
    """PATCH a lead. Only sent fields change; `contacts` replaces the set (contacts already on the
    lead stay allowed even if archived since). A null `title` resets it to the primary contact's
    name. Status is changed with `change_status`. Records `updated_by`."""
    ctx.require(Perm.LEADS_MANAGE)
    sent = data.model_fields_set
    try:
        lead = await _load(db, ctx, lead_id, lock=True)  # serializes contact-set replacement
        if (
            "salesperson_user_id" in sent
            and data.salesperson_user_id is not None
            and data.salesperson_user_id != lead.salesperson_user_id
        ):
            await _check_salesperson(db, ctx, data.salesperson_user_id)

        resolved: list[tuple[UUID, bool, str]] | None = None
        if "contacts" in sent and data.contacts is not None:
            current = {link.contact_id for link in await _links(db, ctx, lead.id)}
            resolved = await _resolve_contacts(db, ctx, data.contacts, already_linked=current)
            await db.execute(
                delete(LeadContact).where(
                    LeadContact.organization_id == ctx.organization_id,
                    LeadContact.lead_id == lead.id,
                )
            )
            _add_links(db, ctx, lead.id, resolved)

        for name in _SIMPLE_FIELDS:
            if name in sent:
                setattr(lead, name, getattr(data, name))
        if "source" in sent:
            lead.source = data.source.value if data.source else None
        if "project_type" in sent:
            lead.project_type = data.project_type.value if data.project_type else None
        if "title" in sent:
            if data.title is not None:
                lead.title = data.title
            else:
                if resolved is None:
                    links = await _links(db, ctx, lead.id)
                    summaries = await contacts.get_contact_summaries(
                        db, ctx, [link.contact_id for link in links]
                    )
                    resolved = [
                        (link.contact_id, link.is_primary, summaries[link.contact_id].display_name)
                        for link in links
                        if link.contact_id in summaries
                    ]
                lead.title = _default_title(resolved)
        lead.updated_by_user_id = ctx.user_id
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return await _lead_out(db, ctx, lead)


async def change_status(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID, data: LeadStatusChangeIn
) -> LeadOut:
    """Move a lead to any status (AC5). The row is locked, so concurrent moves serialize and each
    history row records the true previous status. The same status is a no-op (no history row).
    `lost_reason` is kept only for Lost and cleared when the lead leaves Lost (history keeps it).
    Won creates nothing in this sprint."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        lead = await _load(db, ctx, lead_id, lock=True)
        if lead.status != data.status.value:
            previous = lead.status
            reason = data.lost_reason if data.status is LeadStatus.LOST else None
            lead.status = data.status.value
            lead.lost_reason = reason
            if lead.acknowledged_at is None:
                lead.acknowledged_at = _now()
            lead.updated_by_user_id = ctx.user_id
            db.add(
                LeadStatusChange(
                    organization_id=ctx.organization_id,
                    lead_id=lead.id,
                    from_status=previous,
                    to_status=data.status.value,
                    lost_reason=reason,
                    changed_by_user_id=ctx.user_id,
                    origin=LeadOrigin.USER.value,
                )
            )
        await db.commit()  # also releases the row lock on the no-op path
    except Exception:
        await db.rollback()
        raise
    return await _lead_out(db, ctx, lead)


async def archive_lead(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> None:
    """Archive (soft delete): the lead leaves every list and read; the row stays."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        lead = await _load(db, ctx, lead_id, lock=True)
        lead.deleted_at = _now()
        lead.updated_by_user_id = ctx.user_id
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def acknowledge_lead(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> None:
    """Mark a lead as seen (sets `acknowledged_at` if NULL). Not an edit: `updated_*` unchanged."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        changed = await db.scalar(
            update(Lead)
            .where(Lead.id == lead_id, *_scoped(ctx), Lead.acknowledged_at.is_(None))
            .values(acknowledged_at=func.now(), updated_at=Lead.updated_at)
            .returning(Lead.id)
            .execution_options(synchronize_session=False)
        )
        if changed is None:
            await _load(db, ctx, lead_id)  # NotFoundError unless it exists and was already seen
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def list_status_history(
    db: AsyncSession, ctx: TenantContext, lead_id: UUID
) -> list[LeadStatusChangeOut]:
    """The lead's status changes, oldest first, starting with its creation (AC7; for S1-005)."""
    ctx.require(Perm.LEADS_MANAGE)
    await _load(db, ctx, lead_id)
    rows = list(
        (
            await db.execute(
                select(LeadStatusChange)
                .where(
                    LeadStatusChange.organization_id == ctx.organization_id,
                    LeadStatusChange.lead_id == lead_id,
                )
                .order_by(LeadStatusChange.changed_at, LeadStatusChange.id)
            )
        ).scalars()
    )
    people = await _people(db, ctx, (row.changed_by_user_id for row in rows))
    return [
        LeadStatusChangeOut(
            id=row.id,
            from_status=LeadStatus(row.from_status) if row.from_status else None,
            to_status=LeadStatus(row.to_status),
            lost_reason=row.lost_reason,
            changed_by=people.get(row.changed_by_user_id) if row.changed_by_user_id else None,
            origin=LeadOrigin(row.origin),
            changed_at=row.changed_at,
        )
        for row in rows
    ]


def _brief(lead: Lead) -> LeadBrief:
    return LeadBrief(
        id=lead.id,
        title=lead.title,
        status=LeadStatus(lead.status),
        salesperson_user_id=lead.salesperson_user_id,
    )


async def get_lead_brief(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> LeadBrief:
    """Id, title, status and salesperson (for S1-005). Archived or foreign: NotFoundError."""
    ctx.require(Perm.LEADS_MANAGE)
    return _brief(await _load(db, ctx, lead_id))


async def get_lead_briefs(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, LeadBrief]:
    """Briefs for the non-archived leads among `ids` in ctx's org; others are simply absent.
    Possible-spam leads are absent too: this bulk read feeds lists and counts (follow-ups due, the
    home dashboard), which must not include them. By-id reads (`get_lead`, `get_lead_brief`) still
    reach a flagged lead so an Owner or PM can review it."""
    ctx.require(Perm.LEADS_MANAGE)
    wanted = set(ids)
    if not wanted:
        return {}
    stmt = select(Lead).where(Lead.id.in_(wanted), Lead.possible_spam.is_(False), *_scoped(ctx))
    rows = (await db.execute(stmt)).scalars()
    return {lead.id: _brief(lead) for lead in rows}


# --- List -------------------------------------------------------------------------------------


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _filter_conditions(
    db: AsyncSession, ctx: TenantContext, f: LeadFilters
) -> list[ColumnElement[bool]]:
    conds = _scoped(ctx)
    conds.append(Lead.possible_spam.is_(f.possible_spam))
    if f.statuses:
        conds.append(Lead.status.in_(sorted({LeadStatus(s).value for s in f.statuses})))
    if f.source is not None:
        conds.append(Lead.source == LeadSource(f.source).value)
    if f.project_type is not None:
        conds.append(Lead.project_type == ProjectType(f.project_type).value)
    if f.salesperson_user_id is not None:
        conds.append(Lead.salesperson_user_id == f.salesperson_user_id)
    q = (f.q or "").strip()[:SEARCH_MAX]
    if q:
        match: ColumnElement[bool] = Lead.search_text.like(
            f"%{_escape_like(q.lower())}%", escape="\\"
        )
        # Known limit (S1-003 review A1): `search_contact_ids` returns at most
        # `contacts.MAX_SUMMARY_IDS` (500) ids and the contacts interface offers no subquery, so
        # when more than 500 contacts match `q`, leads reachable only through the other matches
        # drop out of the results and the totals (title/address matches are unaffected). Fine at
        # MVP scale; logged so it is visible if it ever happens.
        contact_ids = await contacts.search_contact_ids(db, ctx, q)
        if len(contact_ids) >= contacts.MAX_SUMMARY_IDS:
            _log.warning(
                "lead_search_contact_cap_reached",
                organization_id=str(ctx.organization_id),
                cap=contacts.MAX_SUMMARY_IDS,
            )
        if contact_ids:
            match = or_(
                match,
                Lead.id.in_(
                    select(LeadContact.lead_id).where(
                        LeadContact.organization_id == ctx.organization_id,
                        LeadContact.contact_id.in_(contact_ids),
                    )
                ),
            )
        conds.append(match)
    return conds


def _sort_expr(sort: str) -> ColumnElement[Any]:
    if sort == "estimated_value":
        return func.coalesce(Lead.estimated_value, literal(_NULL_VALUE_SENTINEL, MONEY_SQL))
    if sort == "projected_sale_date":
        return func.coalesce(Lead.projected_sale_date, literal(_NULL_DATE_SENTINEL, Date))
    return Lead.created_at.expression


def _sort_value(sort: str, lead: Lead) -> str:
    if sort == "estimated_value":
        value = lead.estimated_value if lead.estimated_value is not None else _NULL_VALUE_SENTINEL
        return str(value)
    if sort == "projected_sale_date":
        return (lead.projected_sale_date or _NULL_DATE_SENTINEL).isoformat()
    return lead.created_at.isoformat()


def _parse_cursor(sort: str, cursor: str | None) -> tuple[Any, UUID] | None:
    """Turn a client cursor back into `(bound, last_id)` for the keyset WHERE clause.

    Only the exact formats `_sort_value` writes are accepted (the shared strict parsers in
    `app.core.pagination`): a NUMERIC(14,2) string or the null sentinel "-1", a date, or a UTC
    timestamp. Anything else is `InvalidCursorError` (422 `invalid_cursor`)."""
    values = decode_cursor(cursor, arity=2)
    if values is None:
        return None
    raw, raw_id = values
    last_id = cursor_uuid(raw_id)
    if sort == "estimated_value":
        value = _NULL_VALUE_SENTINEL if raw == str(_NULL_VALUE_SENTINEL) else cursor_decimal(raw)
        return literal(value, MONEY_SQL), last_id
    if sort == "projected_sale_date":
        return literal(cursor_date(raw), Date), last_id
    return literal(cursor_datetime(raw), Lead.created_at.type), last_id


async def list_leads(
    db: AsyncSession,
    ctx: TenantContext,
    f: LeadFilters,
    *,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> LeadPage:
    """Filtered, sorted, keyset-paginated leads (archived excluded). Nullable sort columns use a
    sentinel, so leads without a value come last on desc and first on asc. The totals cover every
    matching lead (all pages): count, estimated value, and estimated value of open leads."""
    ctx.require(Perm.LEADS_MANAGE)
    limit = max(1, min(limit, MAX_LIMIT))
    conds = await _filter_conditions(db, ctx, f)
    sort_expr = _sort_expr(f.sort)
    after = _parse_cursor(f.sort, cursor)

    stmt = select(Lead).where(*conds)
    if after is not None:
        bound, last_id = after
        key, last = tuple_(sort_expr, Lead.id), tuple_(bound, literal(last_id))
        stmt = stmt.where(key < last if f.order == "desc" else key > last)
    if f.order == "desc":
        stmt = stmt.order_by(sort_expr.desc(), Lead.id.desc())
    else:
        stmt = stmt.order_by(sort_expr.asc(), Lead.id.asc())
    rows = list((await db.execute(stmt.limit(limit + 1))).scalars())
    page, more = rows[:limit], len(rows) > limit
    next_cursor = encode_cursor([_sort_value(f.sort, page[-1]), page[-1].id]) if more else None

    open_values = sorted(s.value for s in OPEN_STATUSES)
    totals = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Lead.estimated_value), literal(Decimal(0), MONEY_SQL)),
                func.coalesce(
                    func.sum(Lead.estimated_value).filter(Lead.status.in_(open_values)),
                    literal(Decimal(0), MONEY_SQL),
                ),
            ).where(*conds)
        )
    ).one()

    items = await _list_items(db, ctx, page)
    return LeadPage(
        items=items,
        next_cursor=next_cursor,
        total_count=int(totals[0]),
        estimated_value_total=Decimal(totals[1]),
        open_estimated_value_total=Decimal(totals[2]),
    )


async def _list_items(db: AsyncSession, ctx: TenantContext, page: list[Lead]) -> list[LeadListItem]:
    if not page:
        return []
    primaries = {
        link.lead_id: link
        for link in (
            await db.execute(
                select(LeadContact).where(
                    LeadContact.organization_id == ctx.organization_id,
                    LeadContact.lead_id.in_([lead.id for lead in page]),
                    LeadContact.is_primary.is_(True),
                )
            )
        ).scalars()
    }
    summaries = await contacts.get_contact_summaries(
        db, ctx, [link.contact_id for link in primaries.values()]
    )
    people = await _people(db, ctx, (lead.salesperson_user_id for lead in page))
    items = []
    for lead in page:
        link = primaries.get(lead.id)
        summary = summaries.get(link.contact_id) if link else None
        items.append(
            LeadListItem(
                id=lead.id,
                title=lead.title,
                status=LeadStatus(lead.status),
                source=LeadSource(lead.source) if lead.source else None,
                project_type=ProjectType(lead.project_type) if lead.project_type else None,
                address=lead.address,
                estimated_value=lead.estimated_value,
                confidence=lead.confidence,
                projected_sale_date=lead.projected_sale_date,
                salesperson=people.get(lead.salesperson_user_id)
                if lead.salesperson_user_id
                else None,
                primary_contact=_contact_out(summary, is_primary=True) if summary else None,
                is_unseen=lead.acknowledged_at is None,
                possible_spam=lead.possible_spam,
                created_at=lead.created_at,
            )
        )
    return items


# --- Not spam ---------------------------------------------------------------------------------

NOT_POSSIBLE_SPAM = "This lead isn't marked as possible spam."
_SUBMISSION_PREFIXES = {"Name: ": "name", "Email: ": "email", "Phone: ": "phone"}


def _submission_details(lead: Lead) -> dict[str, str]:
    """Name, email and phone the visitor typed, read from the header block of the notes written
    by the public form (`compose_notes`, which stops at the first blank line)."""
    found: dict[str, str] = {}
    for line in (lead.notes or "").split("\n"):
        if not line.strip():
            break
        for prefix, key in _SUBMISSION_PREFIXES.items():
            if line.startswith(prefix) and key not in found:
                found[key] = line[len(prefix) :].strip()
    return found


async def mark_not_spam(
    db: AsyncSession,
    ctx: TenantContext,
    lead_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> LeadOut:
    """Owner/PM decision that a possible-spam lead is real: clears the flag, creates or links the
    contact from the details the visitor typed (the oldest active contact with that email is
    reused, never modified), returns the lead to the first stage (New) and audits it, in one
    transaction. The row is locked, so concurrent calls serialize and the second gets a 422, as
    does a lead that isn't flagged."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        lead = await _load(db, ctx, lead_id, lock=True)
        if not lead.possible_spam:
            raise BusinessRuleError(
                NOT_POSSIBLE_SPAM,
                details=[
                    ErrorDetail(
                        field="lead_id", message=NOT_POSSIBLE_SPAM, code="not_possible_spam"
                    )
                ],
            )
        details = _submission_details(lead)
        email = details.get("email")
        if not email:
            raise BusinessRuleError(
                "This lead has no email address to create a contact from.",
                details=[
                    ErrorDetail(
                        field="notes",
                        message="No email address was saved with this lead.",
                        code="missing_email",
                    )
                ],
            )
        contact, created = await contacts.get_or_create_by_email(
            db,
            ctx,
            email=email,
            name=details.get("name") or lead.title,
            phone=details.get("phone") or None,
            commit=False,
        )
        # Contacts an Owner/PM already added to the flagged lead are kept as they are: the visitor's
        # contact is linked only if it isn't there yet, and is primary only if no one else is.
        links = await _links(db, ctx, lead.id)
        if all(link.contact_id != contact.id for link in links):
            db.add(
                LeadContact(
                    organization_id=ctx.organization_id,
                    lead_id=lead.id,
                    contact_id=contact.id,
                    is_primary=not any(link.is_primary for link in links),
                    position=max((link.position for link in links), default=-1) + 1,
                )
            )
        if lead.status != LeadStatus.NEW.value:
            db.add(
                LeadStatusChange(
                    organization_id=ctx.organization_id,
                    lead_id=lead.id,
                    from_status=lead.status,
                    to_status=LeadStatus.NEW.value,
                    changed_by_user_id=ctx.user_id,
                    origin=LeadOrigin.USER.value,
                )
            )
            lead.status = LeadStatus.NEW.value
            lead.lost_reason = None
        lead.possible_spam = False
        lead.updated_by_user_id = ctx.user_id
        await audit.record(
            db,
            action="lead.marked_not_spam",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="lead",
            entity_id=lead.id,
            ip=ip,
            user_agent=user_agent,
            metadata={"contact_id": str(contact.id), "contact_created": created},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return await _lead_out(db, ctx, lead)


# --- System function (no user) ----------------------------------------------------------------


async def system_create_inbound_lead(
    db: AsyncSession,
    *,
    organization_id: UUID,
    contact_id: UUID | None,
    title: str,
    address: str | None,
    project_type: ProjectType | None,
    notes: str | None,
    possible_spam: bool = False,
    commit: bool = True,
) -> UUID:
    """S1-006 only (public lead form; no user, no TenantContext). `organization_id` MUST come
    from a server-resolved record (the form row), never from request input, and `contact_id` from
    `contacts.service.system_get_or_create_by_email` for that same organization. Inserts the lead
    (New, source Website form, origin public_form, unseen, no author), its one primary contact
    link and a creation history row. With `possible_spam=True` (a tripped honeypot) the lead is
    flagged, so it stays out of the pipeline lists and totals, and `contact_id` is None: no
    contact record is created for a likely bot, whose details stay in `notes`. With
    `commit=False` the caller commits.

    Defensive check (review A3, S1-003 review A6): the contact must be an active contact of
    `organization_id` (`contacts.service.system_contact_in_organization`, a no-user read; no
    TenantContext is built here), otherwise `NotFoundError` and nothing is written, so a caller
    bug can't create a cross-tenant link."""
    if contact_id is None and not possible_spam:
        raise ValueError("contact_id is required unless the lead is possible spam")
    if contact_id is not None and not await contacts.system_contact_in_organization(
        db, organization_id=organization_id, contact_id=contact_id
    ):
        raise NotFoundError("Contact not found.")
    lead = Lead(
        organization_id=organization_id,
        title=title[:TITLE_MAX],
        status=LeadStatus.NEW.value,
        source=LeadSource.WEBSITE_FORM.value,
        project_type=ProjectType(project_type).value if project_type else None,
        address=address[:ADDRESS_MAX] if address else None,
        notes=notes[:NOTES_MAX] if notes else None,
        origin=LeadOrigin.PUBLIC_FORM.value,
        acknowledged_at=None,
        possible_spam=possible_spam,
        created_by_user_id=None,
        updated_by_user_id=None,
    )
    db.add(lead)
    await db.flush()
    if contact_id is not None:
        db.add(
            LeadContact(
                organization_id=organization_id,
                lead_id=lead.id,
                contact_id=contact_id,
                is_primary=True,
                position=0,
            )
        )
    db.add(
        LeadStatusChange(
            organization_id=organization_id,
            lead_id=lead.id,
            from_status=None,
            to_status=LeadStatus.NEW.value,
            changed_by_user_id=None,
            origin=LeadOrigin.PUBLIC_FORM.value,
        )
    )
    await db.flush()
    if commit:
        await db.commit()
    return lead.id


# --- Cross-module read helpers for estimates (S2-001) -------------------------------------------


def _optional_perms(*values: str) -> tuple[Perm, ...]:
    """The `Perm` members whose value exists, so a permission a later sprint adds (for example
    `proposals.view`) is picked up with no change here."""
    return tuple(perm for perm in Perm if perm.value in values)


_REF_READ_PERMS: tuple[Perm, ...] = (
    Perm.LEADS_MANAGE,
    Perm.FINANCIALS_VIEW,
    *_optional_perms("proposals.view"),
)


class LeadRef(BaseModel):
    """A lead's name and state for another module's list (estimates). Archived leads are
    named too, with `archived` set."""

    id: UUID
    title: str
    status: LeadStatus
    archived: bool


def _ref(lead: Lead) -> LeadRef:
    return LeadRef(
        id=lead.id,
        title=lead.title,
        status=LeadStatus(lead.status),
        archived=lead.deleted_at is not None,
    )


async def get_lead_refs(
    db: AsyncSession, ctx: TenantContext, lead_ids: Collection[UUID]
) -> dict[UUID, LeadRef]:
    """Refs for the leads among `lead_ids` in ctx's organization, archived ones included and
    flagged; other organizations' ids are simply absent. Needs `leads.manage`, `financials.view`
    (or `proposals.view` once it exists), so Office can name leads without managing them."""
    ctx.require_any(*_REF_READ_PERMS)
    wanted = set(lead_ids)
    if not wanted:
        return {}
    stmt = select(Lead).where(Lead.id.in_(wanted), Lead.organization_id == ctx.organization_id)
    return {lead.id: _ref(lead) for lead in (await db.execute(stmt)).scalars()}


async def require_active_lead(db: AsyncSession, ctx: TenantContext, lead_id: UUID) -> LeadRef:
    """The lead's ref; `NotFoundError` when it is missing, archived or in another organization."""
    ctx.require_any(*_REF_READ_PERMS)
    return _ref(await _load(db, ctx, lead_id))


async def search_lead_ids(
    db: AsyncSession, ctx: TenantContext, q: str, *, limit: int = 500
) -> list[UUID]:
    """Ids of the leads (archived included) whose searchable text contains `q`."""
    ctx.require_any(*_REF_READ_PERMS)
    cleaned = q.strip()
    if not cleaned:
        return []
    if len(cleaned) > SEARCH_MAX or has_forbidden_characters(cleaned, bidi=True):
        raise BusinessRuleError(
            "Search text is not valid.",
            details=[
                ErrorDetail(
                    field="query.q",
                    code="search_invalid",
                    message=f"Use at most {SEARCH_MAX} characters, without control characters.",
                )
            ],
        )
    stmt = (
        select(Lead.id)
        .where(
            Lead.organization_id == ctx.organization_id,
            Lead.search_text.ilike(f"%{_escape_like(cleaned)}%", escape="\\"),
        )
        .order_by(Lead.created_at.desc(), Lead.id.desc())
        .limit(max(1, min(limit, 500)))
    )
    return list((await db.scalars(stmt)).all())


async def system_lead_in_org(db: AsyncSession, *, organization_id: UUID, lead_id: UUID) -> bool:
    """Whether `lead_id` belongs to `organization_id` (archived leads count). No user context
    (system use); returns only a boolean."""
    found = await db.scalar(
        select(Lead.id).where(Lead.id == lead_id, Lead.organization_id == organization_id)
    )
    return found is not None
