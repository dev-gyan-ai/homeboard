"""estimates.templates service (S2-010): save an estimate as a template, list, edit and archive
templates, start an estimate from a template, and the interface other modules use (seeding,
Sprint 3).

Reads need `financials.view`; writes need `estimates.manage` and `financials.view`. Every query
on a template table filters by `organization_id` first, so another organization's template,
group or line is a 404. A template has no status or version: it is editable until archived
(`deleted_at`). Every content edit locks the template row (`SELECT ... FOR UPDATE`), checks
`base_version` against the template's own `lock_version` (409 `template_stale`), changes rows,
bumps `lock_version`, recomputes `grand_total` and `line_count` with `pricing.price_estimate`,
writes one audit row and commits once. Groups and lines are really deleted when edited; the
template itself is only archived.

Money is `Decimal` and priced by `app.modules.estimates.pricing` (half-up); nothing here does
its own rounding. Starting an estimate copies rows with bulk inserts, so 300 lines take
milliseconds."""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, func, insert, literal, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    InvalidCursorError,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.seed_origin import SeedOrigin
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.estimates import totals as totals_service
from app.modules.estimates.enums import LineType
from app.modules.estimates.header import service as header
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.header.schemas import EstimateCreate, EstimateOut
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.lines.fields import GROUP_VALUE_FIELDS, LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import (
    GROUP_NAME_MAX,
    MAX_GROUPS,
    MAX_LINES,
    EstimateGroup,
    EstimateLine,
)
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    GroupCreate,
    GroupUpdate,
    LineCreate,
    LineUpdate,
    MoveLineIn,
    ReorderGroupsIn,
)
from app.modules.estimates.pricing import (
    _PERCENT_MAX,
    PricingSettings,
    _check_decimal,
    price_estimate,
)
from app.modules.estimates.templates.models import (
    SEED_KEY_MAX,
    TEMPLATE_DESCRIPTION_MAX,
    TEMPLATE_NAME_MAX,
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from app.modules.estimates.templates.schemas import (
    TemplateData,
    TemplateFromEstimateIn,
    TemplateOut,
    TemplatePage,
    TemplateSheetOut,
    TemplateUpdate,
)

TEMPLATE_NOT_FOUND = "Template not found."
GROUP_NOT_FOUND = "Group not found."
LINE_NOT_FOUND = "Line not found."
ESTIMATE_NOT_FOUND = "Estimate not found."
SEARCH_MAX = 100
NAME_INDEX = "uq_estimate_templates_org_name"
SEED_INDEX = "uq_estimate_templates_org_seed_key"
_CHUNK = 500
_PERCENT_FIELDS = ("global_markup_pct", "tax_rate_pct")
_VALUES_INVALID = "Some template values are not valid."


class TemplateStaleError(ConflictError):
    code = "template_stale"

    def __init__(self) -> None:
        super().__init__("This template changed, reload to continue")


class TemplateNameTakenError(BusinessRuleError):
    """422 naming the field, so a form can show it and seeding can detect it."""

    code = "template_name_taken"
    default_message = "A template with this name already exists."

    def __init__(self) -> None:
        super().__init__(
            self.default_message,
            details=[ErrorDetail(field="body.name", message=self.default_message, code=self.code)],
        )


class TemplateSeedKeyTakenError(ConflictError):
    code = "template_seed_key_taken"
    default_message = "A template with this seed key already exists."


@dataclass(slots=True)
class TemplateEdit:
    """A locked template being edited. Created by `begin_template_edit`."""

    template: EstimateTemplate
    old_grand_total: Decimal


@asynccontextmanager
async def _rollback_on_error(db: AsyncSession) -> AsyncIterator[None]:
    try:
        yield
    except Exception:
        await db.rollback()
        raise


@asynccontextmanager
async def _atomic(db: AsyncSession, *, commit: bool) -> AsyncIterator[None]:
    """`commit=True`: a failure rolls the transaction back. `commit=False` (the caller owns the
    transaction): a failure rolls back to a savepoint, so the caller's earlier work survives and
    it can go on, for example after a duplicate-name error while seeding."""
    if commit:
        async with _rollback_on_error(db):
            yield
    else:
        async with db.begin_nested():
            yield


def _require_read(ctx: TenantContext) -> None:
    ctx.require(Perm.FINANCIALS_VIEW)


def _require_write(ctx: TenantContext) -> None:
    ctx.require(Perm.ESTIMATES_MANAGE)
    ctx.require(Perm.FINANCIALS_VIEW)


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def _audit_value(value: Any) -> Any:
    if value is None:
        return None
    return _money(value) if isinstance(value, Decimal) else str(value)


def _invalid(field: str, message: str) -> BusinessRuleError:
    return BusinessRuleError(
        _VALUES_INVALID,
        details=[ErrorDetail(field=field, code="invalid_value", message=message)],
    )


# --- Output and loading -------------------------------------------------------------------------


def _out(ctx: TenantContext, row: EstimateTemplate) -> TemplateOut:
    archived = row.deleted_at is not None
    return TemplateOut(
        id=row.id,
        name=row.name,
        description=row.description,
        global_markup_pct=row.global_markup_pct,
        tax_rate_pct=row.tax_rate_pct,
        line_count=row.line_count,
        grand_total=row.grand_total,
        lock_version=row.lock_version,
        editable=ctx.has(Perm.ESTIMATES_MANAGE) and not archived,
        archived=archived,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _load(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, *, lock: bool = False
) -> EstimateTemplate:
    stmt = select(EstimateTemplate).where(
        EstimateTemplate.organization_id == ctx.organization_id,
        EstimateTemplate.id == template_id,
        EstimateTemplate.deleted_at.is_(None),
    )
    if lock:
        stmt = stmt.with_for_update()
    row = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise NotFoundError(TEMPLATE_NOT_FOUND)
    return row


async def _load_content(
    db: AsyncSession, organization_id: UUID, template_id: UUID
) -> tuple[list[EstimateTemplateGroup], list[EstimateTemplateLine]]:
    """Groups by position and lines in sheet order (group position, then line position)."""
    groups = list(
        (
            await db.execute(
                select(EstimateTemplateGroup)
                .where(
                    EstimateTemplateGroup.organization_id == organization_id,
                    EstimateTemplateGroup.template_id == template_id,
                )
                .order_by(EstimateTemplateGroup.position, EstimateTemplateGroup.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    lines = list(
        (
            await db.execute(
                select(EstimateTemplateLine)
                .where(
                    EstimateTemplateLine.organization_id == organization_id,
                    EstimateTemplateLine.template_id == template_id,
                )
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    # The sheet helpers only read attributes that template rows share with estimate rows.
    ordered = totals_service.ordered_lines(cast(Any, groups), cast(Any, lines))
    return groups, cast("list[EstimateTemplateLine]", ordered)


def _settings(template: EstimateTemplate) -> PricingSettings:
    return PricingSettings(
        global_markup_pct=template.global_markup_pct, tax_rate_pct=template.tax_rate_pct
    )


async def _refresh_template_totals(db: AsyncSession, template: EstimateTemplate) -> None:
    """Recompute and store `grand_total` and `line_count` from the template's lines (the engine's
    output, never an incremental update). `total_too_large` (422) propagates."""
    _, lines = await _load_content(db, template.organization_id, template.id)
    result = price_estimate(
        [totals_service.pricing_line(cast(Any, r)) for r in lines], _settings(template)
    )
    template.grand_total = result.totals.grand_total
    template.line_count = len(lines)
    await db.flush()


async def _sheet_of(
    db: AsyncSession, ctx: TenantContext, template: EstimateTemplate
) -> TemplateSheetOut:
    groups, lines = await _load_content(db, ctx.organization_id, template.id)
    refs = await cost_codes.get_cost_code_refs(
        db, ctx, {r.cost_code_id for r in lines if r.cost_code_id is not None}
    )
    group_out, line_out, totals = sheet.build_sheet_body(
        cast(Any, groups), cast(Any, lines), _settings(template), refs
    )
    return TemplateSheetOut(
        template=_out(ctx, template), groups=group_out, lines=line_out, totals=totals
    )


# --- Names --------------------------------------------------------------------------------------


def _check_name(name: object) -> str:
    if (
        not isinstance(name, str)
        or not name.strip()
        or len(name.strip()) > TEMPLATE_NAME_MAX
        or has_forbidden_characters(name)
    ):
        raise _invalid(
            "body.name", f"Enter 1 to {TEMPLATE_NAME_MAX} characters, without control characters."
        )
    return name.strip()


def _check_description(value: object) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or len(value.strip()) > TEMPLATE_DESCRIPTION_MAX
        or has_forbidden_characters(value, multiline=True)
    ):
        raise _invalid("body.description", f"Use at most {TEMPLATE_DESCRIPTION_MAX} characters.")
    return value.strip() or None


async def _name_taken(
    db: AsyncSession, organization_id: UUID, name: str, *, except_id: UUID | None = None
) -> bool:
    stmt = select(EstimateTemplate.id).where(
        EstimateTemplate.organization_id == organization_id,
        func.lower(EstimateTemplate.name) == func.lower(literal(name)),
        EstimateTemplate.deleted_at.is_(None),
    )
    if except_id is not None:
        stmt = stmt.where(EstimateTemplate.id != except_id)
    return (await db.scalar(stmt.limit(1))) is not None


async def is_template_name_available(db: AsyncSession, ctx: TenantContext, name: str) -> bool:
    """True when no active template of the organization has this name (case-insensitive)."""
    _require_read(ctx)
    return not await _name_taken(db, ctx.organization_id, name.strip())


async def _flush_unique(db: AsyncSession) -> None:
    """Flush inside a savepoint; the name and seed key unique indexes become clean errors, and
    the caller's transaction survives (the interface may run with `commit=False`)."""
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        text = str(exc.orig)
        if NAME_INDEX in text:
            raise TemplateNameTakenError from None
        if SEED_INDEX in text:
            raise TemplateSeedKeyTakenError from None
        raise


# --- Read ---------------------------------------------------------------------------------------


def _clean_query(q: str | None) -> str | None:
    if q is None:
        return None
    q = q.strip()
    if not q:
        return None
    if len(q) > SEARCH_MAX or has_forbidden_characters(q, bidi=True):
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
    return q


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_templates(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    q: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> TemplatePage:
    """Active templates by name (case-insensitive), keyset-paginated; `q` searches the name."""
    _require_read(ctx)
    search = _clean_query(q)
    limit = max(1, min(limit, MAX_LIMIT))
    name_l = func.lower(EstimateTemplate.name)
    conds = [
        EstimateTemplate.organization_id == ctx.organization_id,
        EstimateTemplate.deleted_at.is_(None),
    ]
    if search is not None:
        conds.append(name_l.like(func.lower(literal(_like_pattern(search))), escape="\\"))
    values = decode_cursor(cursor, arity=2)
    if values is not None:
        if not isinstance(values[0], str):
            raise InvalidCursorError
        bound = tuple_(values[0], cursor_uuid(values[1]))
        conds.append(tuple_(name_l, EstimateTemplate.id) > bound)
    stmt = (
        select(EstimateTemplate, name_l)
        .where(*conds)
        .order_by(name_l, EstimateTemplate.id)
        .limit(limit + 1)
    )
    rows = list((await db.execute(stmt)).all())
    page, more = rows[:limit], len(rows) > limit
    next_cursor = encode_cursor([page[-1][1], page[-1][0].id]) if more else None
    return TemplatePage(items=[_out(ctx, r[0]) for r in page], next_cursor=next_cursor)


async def get_template(db: AsyncSession, ctx: TenantContext, template_id: UUID) -> TemplateOut:
    _require_read(ctx)
    return _out(ctx, await _load(db, ctx, template_id))


async def get_template_sheet(
    db: AsyncSession, ctx: TenantContext, template_id: UUID
) -> TemplateSheetOut:
    """The template's header, groups, lines and totals, in the layout of the estimate sheet."""
    _require_read(ctx)
    return await _sheet_of(db, ctx, await _load(db, ctx, template_id))


async def find_templates_by_seed_keys(
    db: AsyncSession, ctx: TenantContext, keys: Collection[str]
) -> dict[str, UUID]:
    """Template ids by seed key, archived templates included (so seeding never re-creates a
    template the owner archived)."""
    _require_read(ctx)
    wanted = set(keys)
    if not wanted:
        return {}
    stmt = select(EstimateTemplate.seed_key, EstimateTemplate.id).where(
        EstimateTemplate.organization_id == ctx.organization_id,
        EstimateTemplate.seed_key.in_(wanted),
    )
    return {k: i for k, i in (await db.execute(stmt)).all() if k is not None}


# --- Create -------------------------------------------------------------------------------------


async def _insert_content(
    db: AsyncSession,
    *,
    organization_id: UUID,
    template_id: UUID,
    actor_user_id: UUID | None,
    groups: Sequence[tuple[Mapping[str, Any], Sequence[Mapping[str, Any]]]],
) -> None:
    """Bulk-insert groups (`GROUP_VALUE_FIELDS`) and their lines (`LINE_VALUE_FIELDS`) in the
    given order."""
    group_rows: list[dict[str, Any]] = []
    line_rows: list[dict[str, Any]] = []
    for position, (group_values, group_lines) in enumerate(groups):
        group_id = uuid7()
        group_rows.append(
            {
                "id": group_id,
                "organization_id": organization_id,
                "template_id": template_id,
                "position": position,
                **{f: group_values[f] for f in GROUP_VALUE_FIELDS},
            }
        )
        for line_position, values in enumerate(group_lines):
            line_rows.append(
                {
                    "id": uuid7(),
                    "organization_id": organization_id,
                    "template_id": template_id,
                    "group_id": group_id,
                    "position": line_position,
                    "created_by_user_id": actor_user_id,
                    "updated_by_user_id": actor_user_id,
                    **{f: values[f] for f in LINE_VALUE_FIELDS},
                }
            )
    for i in range(0, len(group_rows), _CHUNK):
        await db.execute(insert(EstimateTemplateGroup), group_rows[i : i + _CHUNK])
    for i in range(0, len(line_rows), _CHUNK):
        await db.execute(insert(EstimateTemplateLine), line_rows[i : i + _CHUNK])
    await db.flush()


async def _new_template(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    name: str,
    description: str | None,
    global_markup_pct: Decimal,
    tax_rate_pct: Decimal,
    seed_key: str | None,
    source_estimate_id: UUID | None,
) -> EstimateTemplate:
    if await _name_taken(db, ctx.organization_id, name):
        raise TemplateNameTakenError
    template = EstimateTemplate(
        id=uuid7(),
        organization_id=ctx.organization_id,
        name=name,
        description=description,
        global_markup_pct=global_markup_pct,
        tax_rate_pct=tax_rate_pct,
        seed_key=seed_key,
        source_estimate_id=source_estimate_id,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
    )
    db.add(template)
    await _flush_unique(db)
    return template


async def save_estimate_as_template(
    db: AsyncSession, ctx: TenantContext, data: TemplateFromEstimateIn
) -> TemplateOut:
    """Copy the estimate's percents, groups and lines into a new template (any status, Accepted
    included; an empty estimate is fine). Owner, status, version and client data never travel."""
    _require_write(ctx)
    async with _rollback_on_error(db):
        estimate = (
            await db.execute(
                select(Estimate)
                .where(
                    Estimate.id == data.estimate_id,
                    header.visible_estimates_clause(ctx),
                    Estimate.deleted_at.is_(None),
                )
                .with_for_update(read=True)  # a concurrent sheet edit cannot split the reads
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if estimate is None:
            raise NotFoundError(ESTIMATE_NOT_FOUND)
        template = await _new_template(
            db,
            ctx,
            name=_check_name(data.name),
            description=_check_description(data.description),
            global_markup_pct=estimate.global_markup_pct,
            tax_rate_pct=estimate.tax_rate_pct,
            seed_key=None,
            source_estimate_id=estimate.id,
        )
        groups, lines = await totals_service.load_groups_and_lines(
            db, ctx.organization_id, estimate.id
        )
        by_group: dict[UUID, list[Mapping[str, Any]]] = {g.id: [] for g in groups}
        for row in lines:
            by_group[row.group_id].append({f: getattr(row, f) for f in LINE_VALUE_FIELDS})
        await _insert_content(
            db,
            organization_id=ctx.organization_id,
            template_id=template.id,
            actor_user_id=ctx.user_id,
            groups=[
                ({f: getattr(g, f) for f in GROUP_VALUE_FIELDS}, by_group[g.id]) for g in groups
            ],
        )
        await _refresh_template_totals(db, template)
        await audit.record(
            db,
            action="estimate_template.created",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate_template",
            entity_id=template.id,
            metadata={
                "name": template.name,
                "source_estimate_id": str(estimate.id),
                "line_count": template.line_count,
                "grand_total": _money(template.grand_total),
            },
        )
        template_id = template.id
        await db.commit()
    return await get_template(db, ctx, template_id)


async def create_template_from_data(
    db: AsyncSession,
    ctx: TenantContext,
    data: TemplateData,
    *,
    seed_key: str | None = None,
    origin: SeedOrigin | None = None,
    commit: bool = True,
) -> TemplateOut:
    """Create a template from structured data (seeding, Sprint 3). A name already used by an
    active template raises `TemplateNameTakenError` (422 `template_name_taken`, field
    `body.name`) before any row is inserted; a taken `seed_key` raises
    `TemplateSeedKeyTakenError` (409). Cost codes must belong to the organization (404 otherwise;
    archived codes are allowed so seeding never fails on them). Invalid values are 422."""
    _require_write(ctx)
    async with _atomic(db, commit=commit):
        name = _check_name(data.name)
        description = _check_description(data.description)
        if seed_key is not None and (not seed_key.strip() or len(seed_key) > SEED_KEY_MAX):
            raise ValueError(f"seed_key must be 1 to {SEED_KEY_MAX} characters")
        if len(data.groups) > MAX_GROUPS:
            raise sheet.TooManyGroupsError
        if sum(len(g.lines) for g in data.groups) > MAX_LINES:
            raise sheet.TooManyLinesError
        for percent, field in (
            (data.global_markup_pct, "global_markup_pct"),
            (data.tax_rate_pct, "tax_rate_pct"),
        ):
            errors: list[ErrorDetail] = []
            _check_decimal(percent, field, 2, _PERCENT_MAX, errors)
            if errors:
                raise BusinessRuleError(_VALUES_INVALID, details=errors)
        groups: list[tuple[Mapping[str, Any], Sequence[Mapping[str, Any]]]] = []
        for group in data.groups:
            sheet._check_text("group.name", group.name, GROUP_NAME_MAX)
            line_values = [
                sheet._line_values({f: getattr(line, f) for f in LINE_VALUE_FIELDS})
                for line in group.lines
            ]
            groups.append(
                ({"name": group.name.strip(), "cost_code_id": group.cost_code_id}, line_values)
            )
        code_ids = {
            c
            for g, rows in groups
            for c in [g["cost_code_id"], *(r["cost_code_id"] for r in rows)]
            if c is not None
        }
        if code_ids:
            known = await cost_codes.get_cost_code_refs(db, ctx, code_ids)
            if code_ids - known.keys():
                raise NotFoundError("Cost code not found.")
        if seed_key is not None and await find_templates_by_seed_keys(db, ctx, [seed_key]):
            raise TemplateSeedKeyTakenError
        template = await _new_template(
            db,
            ctx,
            name=name,
            description=description,
            global_markup_pct=data.global_markup_pct,
            tax_rate_pct=data.tax_rate_pct,
            seed_key=seed_key,
            source_estimate_id=None,
        )
        await _insert_content(
            db,
            organization_id=ctx.organization_id,
            template_id=template.id,
            actor_user_id=ctx.user_id,
            groups=groups,
        )
        await _refresh_template_totals(db, template)
        metadata: dict[str, Any] = {
            "name": template.name,
            "seed_key": seed_key,
            "line_count": template.line_count,
            "grand_total": _money(template.grand_total),
        }
        if origin is not None:
            metadata.update(origin.audit_metadata())
        await audit.record(
            db,
            action="estimate_template.created",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate_template",
            entity_id=template.id,
            metadata=metadata,
        )
        template_id = template.id
        if commit:
            await db.commit()
        else:
            await db.flush()
    return await get_template(db, ctx, template_id)


# --- Header edit and archive --------------------------------------------------------------------


async def begin_template_edit(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, *, base_version: int | None
) -> TemplateEdit:
    """Permission check, then lock the active template. 404 for an unseen, archived or foreign
    template, 409 `template_stale` when `base_version` is out of date."""
    _require_write(ctx)
    template = await _load(db, ctx, template_id, lock=True)
    if base_version is not None and base_version != template.lock_version:
        raise TemplateStaleError
    return TemplateEdit(template=template, old_grand_total=template.grand_total)


async def finish_template_edit(
    db: AsyncSession,
    ctx: TenantContext,
    edit: TemplateEdit,
    *,
    op: str,
    details: Mapping[str, object],
) -> TemplateSheetOut:
    """Bump `lock_version`, recompute and store the totals, audit, commit once, return the sheet."""
    template = edit.template
    template.lock_version += 1
    template.updated_by_user_id = ctx.user_id
    await db.flush()
    await _refresh_template_totals(db, template)
    await db.refresh(template)
    await audit.record(
        db,
        action="estimate_template.sheet_changed",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type="estimate_template",
        entity_id=template.id,
        metadata={
            "op": op,
            **details,
            "grand_total": [_money(edit.old_grand_total), _money(template.grand_total)],
        },
    )
    template_id = template.id
    await db.commit()
    return await get_template_sheet(db, ctx, template_id)


async def _finish_unchanged(
    db: AsyncSession, ctx: TenantContext, edit: TemplateEdit
) -> TemplateSheetOut:
    """Nothing changed: release the lock without bumping the version or writing an audit row."""
    template_id = edit.template.id
    await db.commit()
    return await get_template_sheet(db, ctx, template_id)


async def update_template(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, data: TemplateUpdate
) -> TemplateSheetOut:
    """Rename, describe, or change the percents of a template; percent changes recompute the
    total. A name already used by another active template is 422 `template_name_taken`."""
    _require_write(ctx)
    async with _rollback_on_error(db):
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        template = edit.template
        sent = data.model_fields_set
        new_values: dict[str, Any] = {}
        if "name" in sent and data.name is not None:
            new_values["name"] = _check_name(data.name)
        if "description" in sent:
            new_values["description"] = _check_description(data.description)
        for field in _PERCENT_FIELDS:
            value = getattr(data, field)
            if field in sent and value is not None:
                new_values[field] = value
        changes = {
            f: [_audit_value(getattr(template, f)), _audit_value(v)]
            for f, v in new_values.items()
            if v != getattr(template, f)
        }
        if not changes:
            return await _finish_unchanged(db, ctx, edit)
        if "name" in changes and await _name_taken(
            db, ctx.organization_id, new_values["name"], except_id=template.id
        ):
            raise TemplateNameTakenError
        for field in changes:
            setattr(template, field, new_values[field])
        template.lock_version += 1
        template.updated_by_user_id = ctx.user_id
        await _flush_unique(db)
        if any(f in changes for f in _PERCENT_FIELDS):
            await _refresh_template_totals(db, template)
        await db.refresh(template)
        await audit.record(
            db,
            action="estimate_template.updated",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate_template",
            entity_id=template.id,
            metadata={
                "changes": changes,
                "grand_total": [_money(edit.old_grand_total), _money(template.grand_total)],
            },
        )
        template_id = template.id
        await db.commit()
    return await get_template_sheet(db, ctx, template_id)


async def archive_template(db: AsyncSession, ctx: TenantContext, template_id: UUID) -> None:
    """Archive (soft delete) the template; estimates started from it are unaffected."""
    _require_write(ctx)
    async with _rollback_on_error(db):
        template = await _load(db, ctx, template_id, lock=True)
        template.deleted_at = datetime.now(UTC)
        template.lock_version += 1
        template.updated_by_user_id = ctx.user_id
        await audit.record(
            db,
            action="estimate_template.archived",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate_template",
            entity_id=template.id,
            metadata={"name": template.name},
        )
        await db.commit()


# --- Start an estimate from a template ----------------------------------------------------------


async def start_estimate_from_template(
    db: AsyncSession,
    ctx: TenantContext,
    template_id: UUID,
    *,
    lead_id: UUID | None = None,
    project_id: UUID | None = None,
    name: str | None = None,
    commit: bool = True,
) -> EstimateOut:
    """A new v1 Draft estimate on one lead or project (404 for a foreign or unseen owner; 422
    unless exactly one is given) with the template's percents, groups and lines copied exactly.
    Cost codes: an archived code stays on the line (the sheet flags it); a code that no longer
    resolves in this organization becomes none; starting never fails because of codes. The
    template is unchanged. Archived or foreign template: 404. With `commit=False` a failure rolls
    back the caller's whole transaction (as `header.create_estimate` does)."""
    _require_write(ctx)
    async with _rollback_on_error(db):
        # Lock the template so the group and line reads below are one consistent snapshot.
        template = await _load(db, ctx, template_id, lock=True)
        try:
            create = EstimateCreate(
                name=name if name is not None else template.name,
                lead_id=lead_id,
                project_id=project_id,
            )
        except ValidationError:
            raise _invalid(
                "body.name", "Enter 1 to 120 characters, without control characters."
            ) from None
        created = await header.create_estimate(
            db, ctx, create, source_template_id=template.id, commit=False
        )
        estimate_id = created.id
        estimate = (
            await db.execute(
                select(Estimate)
                .where(Estimate.organization_id == ctx.organization_id, Estimate.id == estimate_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        estimate.global_markup_pct = template.global_markup_pct
        estimate.tax_rate_pct = template.tax_rate_pct
        groups, lines = await _load_content(db, ctx.organization_id, template.id)
        code_ids = {
            c for c in [*(g.cost_code_id for g in groups), *(r.cost_code_id for r in lines)] if c
        }
        known = await cost_codes.get_cost_code_refs(db, ctx, code_ids)

        def resolved(code_id: UUID | None) -> UUID | None:
            return code_id if code_id in known else None

        new_group_ids = {g.id: uuid7() for g in groups}
        group_rows = [
            {
                "id": new_group_ids[g.id],
                "organization_id": ctx.organization_id,
                "estimate_id": estimate_id,
                "position": g.position,
                "name": g.name,
                "cost_code_id": resolved(g.cost_code_id),
            }
            for g in groups
        ]
        line_rows = [
            {
                "id": uuid7(),
                "organization_id": ctx.organization_id,
                "estimate_id": estimate_id,
                "group_id": new_group_ids[r.group_id],
                "position": r.position,
                "created_by_user_id": ctx.user_id,
                "updated_by_user_id": ctx.user_id,
                **{f: getattr(r, f) for f in LINE_VALUE_FIELDS},
                "cost_code_id": resolved(r.cost_code_id),
            }
            for r in lines
        ]
        for i in range(0, len(group_rows), _CHUNK):
            await db.execute(insert(EstimateGroup), group_rows[i : i + _CHUNK])
        for i in range(0, len(line_rows), _CHUNK):
            await db.execute(insert(EstimateLine), line_rows[i : i + _CHUNK])
        await db.flush()
        await totals_service.refresh_totals(
            db, organization_id=ctx.organization_id, estimate_id=estimate_id
        )
        await db.refresh(estimate)
        await audit.record(
            db,
            action="estimate_template.started",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="estimate_template",
            entity_id=template.id,
            metadata={
                "template_id": str(template.id),
                "estimate_id": str(estimate_id),
                "line_count": len(line_rows),
                "grand_total": _money(estimate.grand_total),
            },
        )
        if commit:
            await db.commit()
        else:
            await db.flush()
    return await header.get_estimate(db, ctx, estimate_id)


# --- Template content: lookups ------------------------------------------------------------------


async def _template_id_of_group(db: AsyncSession, ctx: TenantContext, group_id: UUID) -> UUID:
    found = await db.scalar(
        select(EstimateTemplateGroup.template_id).where(
            EstimateTemplateGroup.organization_id == ctx.organization_id,
            EstimateTemplateGroup.id == group_id,
        )
    )
    if found is None:
        raise NotFoundError(GROUP_NOT_FOUND)
    return found


async def _template_id_of_line(db: AsyncSession, ctx: TenantContext, line_id: UUID) -> UUID:
    found = await db.scalar(
        select(EstimateTemplateLine.template_id).where(
            EstimateTemplateLine.organization_id == ctx.organization_id,
            EstimateTemplateLine.id == line_id,
        )
    )
    if found is None:
        raise NotFoundError(LINE_NOT_FOUND)
    return found


async def _group_in_template(
    db: AsyncSession, edit: TemplateEdit, group_id: UUID
) -> EstimateTemplateGroup:
    """The group, read again under the template lock (it may have been deleted meanwhile)."""
    row = (
        await db.execute(
            select(EstimateTemplateGroup)
            .where(
                EstimateTemplateGroup.organization_id == edit.template.organization_id,
                EstimateTemplateGroup.template_id == edit.template.id,
                EstimateTemplateGroup.id == group_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(GROUP_NOT_FOUND)
    return row


async def _line_in_template(
    db: AsyncSession, edit: TemplateEdit, line_id: UUID
) -> EstimateTemplateLine:
    row = (
        await db.execute(
            select(EstimateTemplateLine)
            .where(
                EstimateTemplateLine.organization_id == edit.template.organization_id,
                EstimateTemplateLine.template_id == edit.template.id,
                EstimateTemplateLine.id == line_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(LINE_NOT_FOUND)
    return row


async def _groups(db: AsyncSession, edit: TemplateEdit) -> list[EstimateTemplateGroup]:
    stmt = (
        select(EstimateTemplateGroup)
        .where(
            EstimateTemplateGroup.organization_id == edit.template.organization_id,
            EstimateTemplateGroup.template_id == edit.template.id,
        )
        .order_by(EstimateTemplateGroup.position, EstimateTemplateGroup.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def _group_lines(
    db: AsyncSession, edit: TemplateEdit, group_id: UUID
) -> list[EstimateTemplateLine]:
    stmt = (
        select(EstimateTemplateLine)
        .where(
            EstimateTemplateLine.organization_id == edit.template.organization_id,
            EstimateTemplateLine.template_id == edit.template.id,
            EstimateTemplateLine.group_id == group_id,
        )
        .order_by(EstimateTemplateLine.position, EstimateTemplateLine.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def _count_groups(db: AsyncSession, edit: TemplateEdit) -> int:
    stmt = (
        select(func.count())
        .select_from(EstimateTemplateGroup)
        .where(
            EstimateTemplateGroup.organization_id == edit.template.organization_id,
            EstimateTemplateGroup.template_id == edit.template.id,
        )
    )
    return int(await db.scalar(stmt) or 0)


async def _count_lines(db: AsyncSession, edit: TemplateEdit) -> int:
    stmt = (
        select(func.count())
        .select_from(EstimateTemplateLine)
        .where(
            EstimateTemplateLine.organization_id == edit.template.organization_id,
            EstimateTemplateLine.template_id == edit.template.id,
        )
    )
    return int(await db.scalar(stmt) or 0)


# --- Template content: groups -------------------------------------------------------------------


async def _new_group(
    db: AsyncSession, edit: TemplateEdit, *, name: str, cost_code_id: UUID | None
) -> EstimateTemplateGroup:
    if await _count_groups(db, edit) + 1 > MAX_GROUPS:
        raise sheet.TooManyGroupsError
    last = await db.scalar(
        select(func.max(EstimateTemplateGroup.position)).where(
            EstimateTemplateGroup.organization_id == edit.template.organization_id,
            EstimateTemplateGroup.template_id == edit.template.id,
        )
    )
    group = EstimateTemplateGroup(
        id=uuid7(),
        organization_id=edit.template.organization_id,
        template_id=edit.template.id,
        name=name,
        position=0 if last is None else last + 1,
        cost_code_id=cost_code_id,
    )
    db.add(group)
    await db.flush()
    return group


async def _ensure_group(db: AsyncSession, edit: TemplateEdit, group_id: UUID | None) -> UUID:
    """`group_id` (404 when it isn't one of this template's), else the group "General" (created
    when missing)."""
    if group_id is not None:
        return (await _group_in_template(db, edit, group_id)).id
    for group in await _groups(db, edit):
        if group.name == sheet.DEFAULT_GROUP_NAME:
            return group.id
    return (await _new_group(db, edit, name=sheet.DEFAULT_GROUP_NAME, cost_code_id=None)).id


async def add_group(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, data: GroupCreate
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        name = data.name
        if data.cost_code_id is not None:
            refs = await cost_codes.require_active_cost_codes(db, ctx, [data.cost_code_id])
            if name is None:
                ref = refs[data.cost_code_id]
                name = f"{ref.code} {ref.name}"[:GROUP_NAME_MAX].strip()
        if name is None:  # the schema requires a name or a cost code
            raise ValueError("A group needs a name or a cost code")
        group = await _new_group(db, edit, name=name, cost_code_id=data.cost_code_id)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="group.add",
            details={"group_id": str(group.id), "name": group.name},
        )


async def update_group(
    db: AsyncSession, ctx: TenantContext, group_id: UUID, data: GroupUpdate
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_group(db, ctx, group_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        group = await _group_in_template(db, edit, group_id)
        if group.name == data.name:
            return await _finish_unchanged(db, ctx, edit)
        old = group.name
        group.name = data.name
        await db.flush()
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="group.update",
            details={"group_id": str(group_id), "changes": {"name": [old, data.name]}},
        )


async def delete_group(
    db: AsyncSession, ctx: TenantContext, group_id: UUID, *, base_version: int | None
) -> TemplateSheetOut:
    """Delete the group and every line in it (template rows are really deleted)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_group(db, ctx, group_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=base_version)
        group = await _group_in_template(db, edit, group_id)
        name = group.name
        removed = len(await _group_lines(db, edit, group_id))
        await db.execute(
            delete(EstimateTemplateLine).where(
                EstimateTemplateLine.organization_id == ctx.organization_id,
                EstimateTemplateLine.template_id == edit.template.id,
                EstimateTemplateLine.group_id == group_id,
            )
        )
        await db.delete(group)
        await db.flush()
        await sheet._renumber(await _groups(db, edit), db)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="group.delete",
            details={"group_id": str(group_id), "name": name, "lines_removed": removed},
        )


async def reorder_groups(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, data: ReorderGroupsIn
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        groups = await _groups(db, edit)
        by_id = {g.id: g for g in groups}
        if len(data.group_ids) != len(set(data.group_ids)) or set(data.group_ids) != by_id.keys():
            raise sheet.InvalidGroupOrderError
        if [g.id for g in groups] == data.group_ids:
            return await _finish_unchanged(db, ctx, edit)
        await sheet._renumber([by_id[i] for i in data.group_ids], db)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="group.reorder",
            details={"group_ids": [str(i) for i in data.group_ids]},
        )


# --- Template content: lines --------------------------------------------------------------------


async def _insert_lines(
    db: AsyncSession,
    ctx: TenantContext,
    edit: TemplateEdit,
    group_id: UUID,
    rows: Sequence[Mapping[str, Any]],
) -> list[UUID]:
    """Append `rows` (dicts of `LINE_VALUE_FIELDS`) to the group. Cost codes must be active; the
    1,000-line limit applies."""
    group = await _group_in_template(db, edit, group_id)
    values_list = [sheet._line_values(r) for r in rows]
    if await _count_lines(db, edit) + len(values_list) > MAX_LINES:
        raise sheet.TooManyLinesError
    code_ids = {v["cost_code_id"] for v in values_list if v["cost_code_id"] is not None}
    if code_ids:
        await cost_codes.require_active_cost_codes(db, ctx, code_ids)
    last = await db.scalar(
        select(func.max(EstimateTemplateLine.position)).where(
            EstimateTemplateLine.organization_id == edit.template.organization_id,
            EstimateTemplateLine.group_id == group.id,
        )
    )
    position = 0 if last is None else last + 1
    ids: list[UUID] = []
    for values in values_list:
        line = EstimateTemplateLine(
            id=uuid7(),
            organization_id=edit.template.organization_id,
            template_id=edit.template.id,
            group_id=group.id,
            position=position,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
            **values,
        )
        db.add(line)
        ids.append(line.id)
        position += 1
    await db.flush()
    return ids


async def add_line(
    db: AsyncSession, ctx: TenantContext, template_id: UUID, data: LineCreate
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        group_id = await _ensure_group(db, edit, data.group_id)
        [line_id] = await _insert_lines(
            db,
            ctx,
            edit,
            group_id,
            [
                {
                    "description": data.description,
                    "cost_code_id": data.cost_code_id,
                    "quantity": data.quantity,
                    "unit": data.unit,
                    "unit_cost": data.unit_cost,
                    "markup_pct": data.markup_pct,
                    "line_type": data.line_type,
                    "is_included": data.is_included,
                    "is_taxable": data.is_taxable,
                    "alternate_to": data.alternate_to,
                }
            ],
        )
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="line.add",
            details={
                "line_id": str(line_id),
                "group_id": str(group_id),
                "description": data.description,
                "quantity": sheet._text("quantity", data.quantity),
                "unit_cost": sheet._text("unit_cost", data.unit_cost),
                "markup_pct": sheet._text("markup_pct", data.markup_pct),
            },
        )


async def update_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, data: LineUpdate
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_line(db, ctx, line_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        line = await _line_in_template(db, edit, line_id)
        sent = data.model_fields_set - {"base_version"}
        old = {f: getattr(line, f) for f in LINE_VALUE_FIELDS}
        new = dict(old)
        for name in sent:
            value = getattr(data, name)
            new[name] = value.value if isinstance(value, LineType) else value
        sheet._normalise(new)
        changes = {
            f: [sheet._text(f, old[f]), sheet._text(f, new[f])]
            for f in LINE_VALUE_FIELDS
            if new[f] != old[f]
        }
        if not changes:
            return await _finish_unchanged(db, ctx, edit)
        await sheet.validate_line_values(
            db,
            ctx,
            cost_code_id=new["cost_code_id"],
            previous_cost_code_id=old["cost_code_id"],
        )
        for f in changes:
            setattr(line, f, new[f])
        line.updated_by_user_id = ctx.user_id
        await db.flush()
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="line.update",
            details={"line_id": str(line_id), "group_id": str(line.group_id), "changes": changes},
        )


async def delete_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, *, base_version: int | None
) -> TemplateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_line(db, ctx, line_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=base_version)
        line = await _line_in_template(db, edit, line_id)
        group_id, description = line.group_id, line.description
        await db.delete(line)
        await db.flush()
        await sheet._renumber(await _group_lines(db, edit, group_id), db)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="line.delete",
            details={
                "line_id": str(line_id),
                "group_id": str(group_id),
                "description": description,
            },
        )


async def duplicate_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, data: BaseVersionIn
) -> TemplateSheetOut:
    """A copy placed right after the source line (same group, same values)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_line(db, ctx, line_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        source = await _line_in_template(db, edit, line_id)
        await sheet.validate_line_values(
            db, ctx, cost_code_id=source.cost_code_id, previous_cost_code_id=None
        )
        if await _count_lines(db, edit) + 1 > MAX_LINES:
            raise sheet.TooManyLinesError
        copy = EstimateTemplateLine(
            id=uuid7(),
            organization_id=source.organization_id,
            template_id=source.template_id,
            group_id=source.group_id,
            position=source.position + 1,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
            **{f: getattr(source, f) for f in LINE_VALUE_FIELDS},
        )
        db.add(copy)
        await db.flush()
        ordered = [r for r in await _group_lines(db, edit, source.group_id) if r.id != copy.id]
        ordered.insert([r.id for r in ordered].index(source.id) + 1, copy)
        await sheet._renumber(ordered, db)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="line.duplicate",
            details={
                "line_id": str(copy.id),
                "source_line_id": str(line_id),
                "group_id": str(source.group_id),
            },
        )


async def move_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, data: MoveLineIn
) -> TemplateSheetOut:
    """Move within the group or to another group of the same template; `position` is the 0-based
    slot in the target group (clamped to the end)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        template_id = await _template_id_of_line(db, ctx, line_id)
        edit = await begin_template_edit(db, ctx, template_id, base_version=data.base_version)
        line = await _line_in_template(db, edit, line_id)
        target = await _group_in_template(db, edit, data.group_id)
        source_group_id = line.group_id
        target_lines = [r for r in await _group_lines(db, edit, target.id) if r.id != line.id]
        slot = min(data.position, len(target_lines))
        if source_group_id == target.id and slot == line.position:
            return await _finish_unchanged(db, ctx, edit)
        line.group_id = target.id
        line.updated_by_user_id = ctx.user_id
        target_lines.insert(slot, line)
        await db.flush()
        await sheet._renumber(target_lines, db)
        if source_group_id != target.id:
            await sheet._renumber(await _group_lines(db, edit, source_group_id), db)
        return await finish_template_edit(
            db,
            ctx,
            edit,
            op="line.move",
            details={
                "line_id": str(line_id),
                "from_group_id": str(source_group_id),
                "group_id": str(target.id),
                "position": slot,
            },
        )
