"""Contacts services: `ctx: TenantContext` first, `ctx.require(...)` before anything else.

Endpoint-facing functions need `contacts.manage`. The interface functions other modules call
(`get_contact_summaries`, `search_contact_ids`, `assert_contacts_linkable`,
`create_linked_contact`, `get_or_create_by_email`) need only `app.access`; the calling module
enforces its own permission (leads, projects). Client and Sub contexts have no `app.access`, so
they can never call them. Every query filters on `ctx.organization_id`.
The no-user system functions for the public lead form (S1-006), `system_get_or_create_by_email`
and `system_contact_in_organization`, take a server-resolved `organization_id` instead.

Validation errors from the interface functions (`BusinessRuleError`, 422) carry
`details[].field` paths **without** the `body.` prefix and named after the contact's own fields
(`name`, `email`, `phone`, `type`; `q` for search text). Calling modules whose request fields
have other names or a `body.` prefix (leads, the public lead form) must re-map them before the
error reaches their own API response. Every text value is rejected (422 `invalid_characters`)
if it holds control characters or lone surrogates, so none reaches Postgres as a 500.
"""

import re
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import ColumnElement, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    ErrorDetail,
    NotFoundError,
)
from app.core.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.contacts.models import Contact
from app.modules.contacts.schemas import (
    INVALID_CHARACTERS,
    INVALID_CHARACTERS_MESSAGE,
    ContactCreate,
    ContactOut,
    ContactPage,
    ContactSummary,
    ContactType,
    ContactUpdate,
)
from app.modules.orgs import service as orgs

MAX_SUMMARY_IDS = 500
MAX_SEARCH_LENGTH = 100
MAX_DUPLICATES = 5
_PHONE_LIKE = re.compile(r"[0-9+().\-\s xX#]+")
_ASCII_DIGITS = "0123456789"


class PossibleDuplicateError(ConflictError):
    """Another active contact in the organization has this email (AC5)."""

    code = "possible_duplicate"
    default_message = "A contact with this email already exists."

    def __init__(self, duplicates: list[ContactSummary]):
        super().__init__()
        self.duplicates = duplicates


class ContactArchivedError(BusinessRuleError):
    code = "contact_archived"
    default_message = "This contact is archived. Restore or choose another contact."


# --- helpers --------------------------------------------------------------------------------


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _display_name(row: Contact) -> str:
    return (row.name or "").strip() or (row.company or "").strip()


def _summary(row: Contact) -> ContactSummary:
    return ContactSummary(
        id=row.id,
        type=row.type,
        name=row.name,
        company=row.company,
        display_name=_display_name(row),
        email=row.email,
        phone=row.phone,
        archived=row.deleted_at is not None,
    )


def _out(row: Contact) -> ContactOut:
    return ContactOut(
        id=row.id,
        type=row.type,
        name=row.name,
        company=row.company,
        display_name=_display_name(row),
        email=row.email,
        phone=row.phone,
        trade=row.trade,
        address=row.address,
        notes=row.notes,
        archived=row.deleted_at is not None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _finish(db: AsyncSession, commit: bool) -> None:
    if commit:
        await db.commit()
    else:
        await db.flush()


async def _load(
    db: AsyncSession, ctx: TenantContext, contact_id: UUID, *, active_only: bool
) -> Contact:
    stmt = select(Contact).where(
        Contact.id == contact_id, Contact.organization_id == ctx.organization_id
    )
    if active_only:
        stmt = stmt.where(Contact.deleted_at.is_(None))
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Contact not found.")
    return row


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_clause(q: str) -> ColumnElement[bool]:
    """Case-insensitive partial match on the generated `search_text`. A query that looks like a
    phone number (digits and phone punctuation only) also matches its digits-only form, so
    "555-1234" finds "(555) 123-4"-style stored numbers."""
    needle = q.strip().lower()
    clauses = [Contact.search_text.like(f"%{_like_escape(needle)}%", escape="\\")]
    if _PHONE_LIKE.fullmatch(needle):
        digits = "".join(c for c in needle if c in _ASCII_DIGITS)
        if digits and digits != needle:
            clauses.append(Contact.search_text.like(f"%{_like_escape(digits)}%", escape="\\"))
    return or_(*clauses)


def _clean_query(q: str | None) -> str | None:
    """Trimmed search text, or None when blank. 422 (field `q`) when too long or when it holds
    control characters or lone surrogates (NUL would otherwise fail in Postgres as a 500)."""
    if q is None:
        return None
    cleaned = q.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_SEARCH_LENGTH:
        raise BusinessRuleError(
            f"Search text can be at most {MAX_SEARCH_LENGTH} characters.",
            details=[ErrorDetail(field="q", message="Too long.", code="string_too_long")],
        )
    if has_forbidden_characters(cleaned):
        raise BusinessRuleError(
            INVALID_CHARACTERS_MESSAGE,
            details=[
                ErrorDetail(field="q", message=INVALID_CHARACTERS_MESSAGE, code=INVALID_CHARACTERS)
            ],
        )
    return cleaned


def _validated_new(
    *, type: ContactType, name: str | None, email: str | None, phone: str | None
) -> ContactCreate:
    """Run the same field rules as the API for interface callers (including control-character
    rejection); failures are 422s. `details[].field` is the contact field name with no `body.`
    prefix (`name`, `email`, `phone`, `type`); callers re-map it to their own request fields."""
    try:
        return ContactCreate(type=type, name=name, email=email, phone=phone)
    except ValidationError as exc:
        raise BusinessRuleError(
            "The contact details are not valid.",
            details=[
                ErrorDetail(
                    field=".".join(str(p) for p in err["loc"]) or None,
                    message=str(err["msg"]),
                    code=str(err["type"]),
                )
                for err in exc.errors()
            ],
        ) from None


async def _active_by_email(
    db: AsyncSession, organization_id: UUID, email: str, *, limit: int
) -> list[Contact]:
    stmt = (
        select(Contact)
        .where(
            Contact.organization_id == organization_id,
            Contact.email == email,
            Contact.deleted_at.is_(None),
        )
        .order_by(Contact.created_at, Contact.id)
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars())


async def _insert(
    db: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID | None,
    type: ContactType,
    name: str | None,
    company: str | None,
    email: str | None,
    phone: str | None,
    trade: str | None = None,
    address: str | None = None,
    notes: str | None = None,
) -> Contact:
    row = Contact(
        organization_id=organization_id,
        type=type,
        name=name,
        company=company,
        email=normalize_email(email) if email else None,
        phone=phone,
        trade=None if type == "client" else trade,
        address=address,
        notes=notes,
        created_by_user_id=user_id,
        updated_by_user_id=user_id,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)  # generated columns and server defaults
    return row


async def _get_or_create(
    db: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID | None,
    email: str,
    name: str,
    phone: str | None,
    type: ContactType,
    commit: bool,
) -> tuple[ContactSummary, bool]:
    data = _validated_new(type=type, name=name, email=email, phone=phone)
    if data.email is None:
        raise BusinessRuleError(
            "An email address is required.",
            details=[ErrorDetail(field="email", message="Required.", code="missing")],
        )
    normalized = normalize_email(str(data.email))
    # Serialize concurrent get-or-create calls for the same (organization, email), so two public
    # form submissions can't both create a contact. Released when the transaction ends.
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"contacts:{organization_id}:{normalized}"},
    )
    existing = await _active_by_email(db, organization_id, normalized, limit=1)
    if existing:
        await _finish(db, commit)  # releases the lock; nothing was changed
        return _summary(existing[0]), False
    row = await _insert(
        db,
        organization_id=organization_id,
        user_id=user_id,
        type=type,
        name=data.name,
        company=None,
        email=normalized,
        phone=data.phone,
    )
    summary = _summary(row)
    await _finish(db, commit)
    return summary, True


# --- endpoint-facing ------------------------------------------------------------------------


async def list_contacts(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    q: str | None,
    type: ContactType | None,
    cursor: str | None,
    limit: int = DEFAULT_LIMIT,
) -> ContactPage:
    ctx.require(Perm.CONTACTS_MANAGE)
    limit = max(1, min(limit, MAX_LIMIT))
    bound = decode_cursor(cursor, arity=2)
    stmt = select(Contact).where(
        Contact.organization_id == ctx.organization_id, Contact.deleted_at.is_(None)
    )
    needle = _clean_query(q)
    if needle is not None:
        stmt = stmt.where(_search_clause(needle))
    if type is not None:
        stmt = stmt.where(Contact.type == type)
    if bound is not None:
        sort_name, raw_id = bound
        try:
            if not isinstance(sort_name, str) or not isinstance(raw_id, str):
                raise ValueError
            after_id = UUID(raw_id)
        except ValueError:
            raise InvalidCursorError from None
        # Sort bounds only; the query is already scoped to the caller's organization.
        stmt = stmt.where(tuple_(Contact.sort_name, Contact.id) > tuple_(sort_name, after_id))
    stmt = stmt.order_by(Contact.sort_name, Contact.id).limit(limit + 1)
    rows = list((await db.execute(stmt)).scalars())
    page, more = rows[:limit], len(rows) > limit
    next_cursor = encode_cursor([page[-1].sort_name, page[-1].id]) if more else None
    return ContactPage(items=[_out(r) for r in page], next_cursor=next_cursor)


async def get_contact(db: AsyncSession, ctx: TenantContext, contact_id: UUID) -> ContactOut:
    """Archived contacts are still readable."""
    ctx.require(Perm.CONTACTS_MANAGE)
    return _out(await _load(db, ctx, contact_id, active_only=False))


async def create_contact(
    db: AsyncSession, ctx: TenantContext, data: ContactCreate, *, commit: bool = True
) -> ContactOut:
    """Raises `PossibleDuplicateError` when an active contact has this email, unless
    `data.confirm_duplicate` is set. Duplicates are allowed by design (no unique constraint)."""
    ctx.require(Perm.CONTACTS_MANAGE)
    email = normalize_email(str(data.email)) if data.email else None
    if email and not data.confirm_duplicate:
        found = await _active_by_email(db, ctx.organization_id, email, limit=MAX_DUPLICATES)
        if found:
            raise PossibleDuplicateError([_summary(r) for r in found])
    row = await _insert(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        type=data.type,
        name=data.name,
        company=data.company,
        email=email,
        phone=data.phone,
        trade=data.trade,
        address=data.address,
        notes=data.notes,
    )
    out = _out(row)
    await _finish(db, commit)
    return out


async def update_contact(
    db: AsyncSession, ctx: TenantContext, contact_id: UUID, data: ContactUpdate
) -> ContactOut:
    """PATCH semantics. An archived contact is not found."""
    ctx.require(Perm.CONTACTS_MANAGE)
    row = await _load(db, ctx, contact_id, active_only=True)
    changes: dict[str, Any] = {k: getattr(data, k) for k in data.model_fields_set}
    if "email" in changes and changes["email"] is not None:
        changes["email"] = normalize_email(str(changes["email"]))
    merged_name = changes.get("name", row.name)
    merged_company = changes.get("company", row.company)
    if not (merged_name or "").strip() and not (merged_company or "").strip():
        raise BusinessRuleError(
            "Enter a name or a company.",
            details=[
                ErrorDetail(
                    field="body.name",
                    message="Enter a name or a company.",
                    code="name_or_company_required",
                )
            ],
        )
    for key, value in changes.items():
        setattr(row, key, value)
    if row.type == "client":
        row.trade = None
    row.updated_by_user_id = ctx.user_id
    row.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(row)
    out = _out(row)
    await db.commit()
    return out


async def archive_contact(db: AsyncSession, ctx: TenantContext, contact_id: UUID) -> None:
    """Soft delete: the row stays so references keep showing the name. Archived: not found."""
    ctx.require(Perm.CONTACTS_MANAGE)
    row = await _load(db, ctx, contact_id, active_only=True)
    row.deleted_at = datetime.now(UTC)
    row.updated_by_user_id = ctx.user_id
    await db.commit()


# --- interface for other modules (all need only app.access) ---------------------------------


async def get_contact_summaries(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, ContactSummary]:
    """Summaries for ids the caller already holds. Includes archived contacts; ids of other
    organizations are simply absent. At most 500 ids. The calling module enforces its own
    permission (any builder role with app access may read, including Field)."""
    ctx.require(Perm.APP_ACCESS)
    unique = set(ids)
    if len(unique) > MAX_SUMMARY_IDS:
        raise BusinessRuleError(f"At most {MAX_SUMMARY_IDS} contacts can be read at once.")
    if not unique:
        return {}
    stmt = select(Contact).where(
        Contact.organization_id == ctx.organization_id, Contact.id.in_(unique)
    )
    return {r.id: _summary(r) for r in (await db.execute(stmt)).scalars()}


async def search_contact_ids(
    db: AsyncSession, ctx: TenantContext, q: str, *, limit: int = MAX_SUMMARY_IDS
) -> list[UUID]:
    """Ids of contacts matching `q` (same matching as the list), archived ones included, for
    lead search. Blank `q` gives an empty list."""
    ctx.require(Perm.APP_ACCESS)
    needle = _clean_query(q)
    if needle is None:
        return []
    stmt = (
        select(Contact.id)
        .where(Contact.organization_id == ctx.organization_id, _search_clause(needle))
        .order_by(Contact.sort_name, Contact.id)
        .limit(max(1, min(limit, MAX_SUMMARY_IDS)))
    )
    return list((await db.execute(stmt)).scalars())


async def assert_contacts_linkable(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> None:
    """`NotFoundError` if any id is not a contact of the caller's organization;
    `ContactArchivedError` (422 `contact_archived`) if any is archived."""
    ctx.require(Perm.APP_ACCESS)
    unique = set(ids)
    if not unique:
        return
    if len(unique) > MAX_SUMMARY_IDS:
        raise BusinessRuleError(f"At most {MAX_SUMMARY_IDS} contacts can be linked at once.")
    stmt = select(Contact.id, Contact.deleted_at).where(
        Contact.organization_id == ctx.organization_id, Contact.id.in_(unique)
    )
    found = {row.id: row.deleted_at for row in (await db.execute(stmt)).all()}
    if len(found) != len(unique):
        raise NotFoundError("Contact not found.")
    if any(deleted is not None for deleted in found.values()):
        raise ContactArchivedError


async def create_linked_contact(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    type: ContactType,
    name: str,
    email: str | None,
    phone: str | None,
    commit: bool = True,
) -> ContactSummary:
    """Create a contact on behalf of another module (e.g. a new lead's contact). No duplicate
    check. The calling module enforces its own permission."""
    ctx.require(Perm.APP_ACCESS)
    data = _validated_new(type=type, name=name, email=email, phone=phone)
    row = await _insert(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        type=data.type,
        name=data.name,
        company=None,
        email=str(data.email) if data.email else None,
        phone=data.phone,
    )
    summary = _summary(row)
    await _finish(db, commit)
    return summary


async def get_or_create_by_email(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    email: str,
    name: str,
    phone: str | None,
    type: ContactType = "client",
    commit: bool = True,
) -> tuple[ContactSummary, bool]:
    """Match the oldest non-archived contact with this (normalized) email; otherwise create one
    of `type`. An existing contact is never modified. Returns `(contact, created)`. Concurrent
    calls for the same email are serialized with a transaction-scoped advisory lock. The calling
    module enforces its own permission."""
    ctx.require(Perm.APP_ACCESS)
    return await _get_or_create(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        email=email,
        name=name,
        phone=phone,
        type=type,
        commit=commit,
    )


async def system_contact_in_organization(
    db: AsyncSession, *, organization_id: UUID, contact_id: UUID
) -> bool:
    """No-user check for system paths (S1-006 public lead form, through
    `leads.service.system_create_inbound_lead`): True only when `contact_id` is a non-archived
    contact of `organization_id`. `organization_id` MUST be resolved on the server. Reveals
    nothing beyond that yes/no."""
    found = await db.scalar(
        select(Contact.id).where(
            Contact.organization_id == organization_id,
            Contact.id == contact_id,
            Contact.deleted_at.is_(None),
        )
    )
    return found is not None


async def system_get_or_create_by_email(
    db: AsyncSession,
    *,
    organization_id: UUID,
    email: str,
    name: str,
    phone: str | None,
    commit: bool = True,
) -> tuple[ContactSummary, bool]:
    """No-user variant for the public lead form (S1-006). `organization_id` MUST be resolved on
    the server (never taken from request input). Creates a `client` contact with
    `created_by_user_id` NULL; never updates an existing contact.

    Raises `NotFoundError` when the organization does not exist or is soft-deleted, and
    `BusinessRuleError` (422) for invalid input, with `details[].field` as `name` / `email` /
    `phone` (no `body.` prefix; the public form re-maps them to its own fields)."""
    if not await orgs.system_organization_is_active(db, organization_id):
        raise NotFoundError("Organization not found.")
    return await _get_or_create(
        db,
        organization_id=organization_id,
        user_id=None,
        email=email,
        name=name,
        phone=phone,
        type="client",
        commit=commit,
    )
