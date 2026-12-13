"""estimates.lines service (S2-006): the estimate sheet (groups, lines, totals) and its edits.

Every edit follows one shape (`begin_sheet_edit` ... `finish_sheet_edit`): check `estimates.manage`
and `financials.view`, lock the estimate row (`SELECT ... FOR UPDATE`; Draft only; `base_version`
checked), change rows, then bump `lock_version`, recompute the totals with `pricing.price_estimate`
(`totals.refresh_totals`), write one `estimate.sheet_changed` audit row and commit once. A failure
anywhere (including `total_too_large`) rolls the whole request back. Lines and groups are looked
up by `organization_id` first, so another organization's id is a 404 before anything else.

All money is `Decimal` and goes through `app.modules.estimates.pricing` (half-up); nothing here
does its own rounding.
"""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.schemas import CostCodeRef
from app.modules.catalog.enums import CostType
from app.modules.estimates import totals as totals_service
from app.modules.estimates.enums import EstimateStatus, LineType
from app.modules.estimates.header import service as header
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.fields import (
    GROUP_VALUE_FIELDS,
    LINE_VALUE_FIELDS,
    default_taxable,
)
from app.modules.estimates.lines.models import (
    ALTERNATE_TO_MAX,
    DESCRIPTION_MAX,
    GROUP_NAME_MAX,
    MAX_GROUPS,
    MAX_LINES,
    UNIT_MAX,
    EstimateGroup,
    EstimateLine,
)
from app.modules.estimates.lines.schemas import (
    BaseVersionIn,
    BudgetSource,
    BudgetSourceLine,
    EstimateSheetOut,
    GroupCreate,
    GroupUpdate,
    LineCreate,
    LineUpdate,
    MoveLineIn,
    ProposalEstimateSnapshot,
    ProposalGroupOut,
    ProposalLineOut,
    ProposalTotalsOut,
    ReorderGroupsIn,
    SheetGroupOut,
    SheetLineOut,
)
from app.modules.estimates.pricing import (
    _MONEY_MAX,
    _PERCENT_MAX,
    _QUANTITY_MAX,
    PricingLine,
    PricingSettings,
    _check_decimal,
    price_estimate,
)
from app.modules.estimates.pricing_schemas import (
    EstimateTotalsOut,
    GroupTotalsOut,
    group_totals_out,
    totals_out,
)

GROUP_NOT_FOUND = "Group not found."
LINE_NOT_FOUND = "Line not found."
ESTIMATE_NOT_FOUND = "Estimate not found."
DEFAULT_GROUP_NAME = "General"

_PROPOSALS_VIEW = tuple(perm for perm in Perm if perm.value == "proposals.view")
_PROPOSAL_READ_PERMS: tuple[Perm, ...] = (Perm.FINANCIALS_VIEW, *_PROPOSALS_VIEW)
_SELECTABLE = frozenset({LineType.OPTIONAL.value, LineType.ALTERNATE.value})
_QUANTITY_FIELDS = frozenset({"quantity"})
_ZERO = Decimal("0.00")


class _FieldRuleError(BusinessRuleError):
    """A 422 that names the field it is about."""

    field = "body"

    def __init__(self, message: str | None = None) -> None:
        text = message or self.default_message
        super().__init__(
            text, details=[ErrorDetail(field=self.field, message=text, code=self.code)]
        )


class TooManyGroupsError(_FieldRuleError):
    code = "too_many_groups"
    field = "body.group_id"
    default_message = f"An estimate can have at most {MAX_GROUPS} groups."


class TooManyLinesError(_FieldRuleError):
    code = "too_many_lines"
    field = "body.description"
    default_message = f"An estimate can have at most {MAX_LINES:,} lines."


class InvalidGroupOrderError(_FieldRuleError):
    code = "invalid_group_order"
    field = "body.group_ids"
    default_message = "List every group of this estimate exactly once."


class InvalidSelectionError(_FieldRuleError):
    code = "invalid_selection"
    field = "include_line_ids"
    default_message = "Choose only optional or alternate lines of this estimate."


@dataclass(slots=True)
class SheetEdit:
    """A locked, Draft estimate being edited. Created by `begin_sheet_edit`."""

    estimate: Estimate
    old_grand_total: Decimal


@asynccontextmanager
async def _rollback_on_error(db: AsyncSession) -> AsyncIterator[None]:
    try:
        yield
    except Exception:
        await db.rollback()
        raise


def _require_write(ctx: TenantContext) -> None:
    ctx.require(Perm.ESTIMATES_MANAGE)
    ctx.require(Perm.FINANCIALS_VIEW)


def _text(field: str, value: Any) -> Any:
    """An audit-safe value: decimals as fixed-place strings, ids as strings."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return f"{value:.3f}" if field in _QUANTITY_FIELDS else f"{value:.2f}"
    return str(value)


# --- Locking and finishing an edit --------------------------------------------------------------


async def begin_sheet_edit(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, *, base_version: int | None
) -> SheetEdit:
    """Permission check, then lock the Draft estimate. 404 for an unseen or foreign estimate, 409
    `estimate_locked` unless Draft, 409 `estimate_stale` when `base_version` is out of date."""
    _require_write(ctx)
    estimate = await header.lock_estimate_for_update(
        db, ctx, estimate_id, base_version=base_version, require_draft=True
    )
    return SheetEdit(estimate=estimate, old_grand_total=estimate.grand_total)


async def finish_sheet_edit(
    db: AsyncSession,
    ctx: TenantContext,
    edit: SheetEdit,
    *,
    op: str,
    details: Mapping[str, object],
) -> EstimateSheetOut:
    """Bump `lock_version`, recompute and store the totals, audit, commit once, return the sheet."""
    estimate = edit.estimate
    estimate.lock_version += 1
    estimate.updated_by_user_id = ctx.user_id
    await db.flush()
    await totals_service.refresh_totals(
        db, organization_id=ctx.organization_id, estimate_id=estimate.id
    )
    await db.refresh(estimate)
    await audit.record(
        db,
        action="estimate.sheet_changed",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type="estimate",
        entity_id=estimate.id,
        metadata={
            "op": op,
            **details,
            "grand_total": [
                _text("grand_total", edit.old_grand_total),
                _text("grand_total", estimate.grand_total),
            ],
        },
    )
    estimate_id = estimate.id
    await db.commit()
    return await get_estimate_sheet(db, ctx, estimate_id)


async def _finish_unchanged(
    db: AsyncSession, ctx: TenantContext, edit: SheetEdit
) -> EstimateSheetOut:
    """Nothing changed: release the lock without bumping the version or writing an audit row."""
    estimate_id = edit.estimate.id
    await db.commit()
    return await get_estimate_sheet(db, ctx, estimate_id)


# --- Loading ------------------------------------------------------------------------------------


async def _estimate_id_of_group(db: AsyncSession, ctx: TenantContext, group_id: UUID) -> UUID:
    found = await db.scalar(
        select(EstimateGroup.estimate_id).where(
            EstimateGroup.organization_id == ctx.organization_id, EstimateGroup.id == group_id
        )
    )
    if found is None:
        raise NotFoundError(GROUP_NOT_FOUND)
    return found


async def _estimate_id_of_line(db: AsyncSession, ctx: TenantContext, line_id: UUID) -> UUID:
    found = await db.scalar(
        select(EstimateLine.estimate_id).where(
            EstimateLine.organization_id == ctx.organization_id, EstimateLine.id == line_id
        )
    )
    if found is None:
        raise NotFoundError(LINE_NOT_FOUND)
    return found


async def _group_in_estimate(db: AsyncSession, edit: SheetEdit, group_id: UUID) -> EstimateGroup:
    """The group, read again under the estimate lock (it may have been deleted meanwhile)."""
    row = (
        await db.execute(
            select(EstimateGroup)
            .where(
                EstimateGroup.organization_id == edit.estimate.organization_id,
                EstimateGroup.estimate_id == edit.estimate.id,
                EstimateGroup.id == group_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(GROUP_NOT_FOUND)
    return row


async def _line_in_estimate(db: AsyncSession, edit: SheetEdit, line_id: UUID) -> EstimateLine:
    row = (
        await db.execute(
            select(EstimateLine)
            .where(
                EstimateLine.organization_id == edit.estimate.organization_id,
                EstimateLine.estimate_id == edit.estimate.id,
                EstimateLine.id == line_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(LINE_NOT_FOUND)
    return row


async def _groups(db: AsyncSession, edit: SheetEdit) -> list[EstimateGroup]:
    stmt = (
        select(EstimateGroup)
        .where(
            EstimateGroup.organization_id == edit.estimate.organization_id,
            EstimateGroup.estimate_id == edit.estimate.id,
        )
        .order_by(EstimateGroup.position, EstimateGroup.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def _group_lines(db: AsyncSession, edit: SheetEdit, group_id: UUID) -> list[EstimateLine]:
    stmt = (
        select(EstimateLine)
        .where(
            EstimateLine.organization_id == edit.estimate.organization_id,
            EstimateLine.estimate_id == edit.estimate.id,
            EstimateLine.group_id == group_id,
        )
        .order_by(EstimateLine.position, EstimateLine.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def _count_groups(db: AsyncSession, edit: SheetEdit) -> int:
    stmt = (
        select(func.count())
        .select_from(EstimateGroup)
        .where(
            EstimateGroup.organization_id == edit.estimate.organization_id,
            EstimateGroup.estimate_id == edit.estimate.id,
        )
    )
    return int(await db.scalar(stmt) or 0)


async def _count_lines(db: AsyncSession, edit: SheetEdit) -> int:
    stmt = (
        select(func.count())
        .select_from(EstimateLine)
        .where(
            EstimateLine.organization_id == edit.estimate.organization_id,
            EstimateLine.estimate_id == edit.estimate.id,
        )
    )
    return int(await db.scalar(stmt) or 0)


async def _renumber(rows: Sequence[Any], db: AsyncSession) -> None:
    """Positions 0..n-1 in the given order."""
    for index, row in enumerate(rows):
        if row.position != index:
            row.position = index
    await db.flush()


# --- Cost codes ---------------------------------------------------------------------------------


async def validate_line_values(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    cost_code_id: UUID | None,
    previous_cost_code_id: UUID | None,
) -> None:
    """The cost code must be an active code of the organization (404 foreign, 422
    `cost_code_archived`), unless it is the code the line already has (an archived code stays on
    existing lines)."""
    if cost_code_id is None or cost_code_id == previous_cost_code_id:
        return
    await cost_codes.require_active_cost_codes(db, ctx, [cost_code_id])


# --- Groups -------------------------------------------------------------------------------------


async def _new_group(
    db: AsyncSession, edit: SheetEdit, *, name: str, cost_code_id: UUID | None
) -> EstimateGroup:
    if await _count_groups(db, edit) + 1 > MAX_GROUPS:
        raise TooManyGroupsError
    last = await db.scalar(
        select(func.max(EstimateGroup.position)).where(
            EstimateGroup.organization_id == edit.estimate.organization_id,
            EstimateGroup.estimate_id == edit.estimate.id,
        )
    )
    group = EstimateGroup(
        id=uuid7(),
        organization_id=edit.estimate.organization_id,
        estimate_id=edit.estimate.id,
        name=name,
        position=0 if last is None else last + 1,
        cost_code_id=cost_code_id,
    )
    db.add(group)
    await db.flush()
    return group


async def ensure_group(
    db: AsyncSession,
    ctx: TenantContext,
    edit: SheetEdit,
    *,
    group_id: UUID | None,
    new_group_name: str | None,
) -> UUID:
    """The id of a group of this estimate: `group_id` (404 when it isn't one of this estimate's),
    else a new group called `new_group_name`, else the group named "General" (created if
    missing)."""
    if group_id is not None:
        return (await _group_in_estimate(db, edit, group_id)).id
    if new_group_name is not None:
        _check_text("new_group_name", new_group_name, GROUP_NAME_MAX)
        return (await _new_group(db, edit, name=new_group_name, cost_code_id=None)).id
    for group in await _groups(db, edit):
        if group.name == DEFAULT_GROUP_NAME:
            return group.id
    return (await _new_group(db, edit, name=DEFAULT_GROUP_NAME, cost_code_id=None)).id


async def add_group(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, data: GroupCreate
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        name = data.name
        if data.cost_code_id is not None:
            refs = await cost_codes.require_active_cost_codes(db, ctx, [data.cost_code_id])
            if name is None:
                ref = refs[data.cost_code_id]
                name = f"{ref.code} {ref.name}"[:GROUP_NAME_MAX].strip()
        if name is None:  # the schema requires a name or a cost code
            raise ValueError("A group needs a name or a cost code")
        group = await _new_group(db, edit, name=name, cost_code_id=data.cost_code_id)
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="group.add",
            details={"group_id": str(group.id), "name": group.name},
        )


async def update_group(
    db: AsyncSession, ctx: TenantContext, group_id: UUID, data: GroupUpdate
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_group(db, ctx, group_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        group = await _group_in_estimate(db, edit, group_id)
        if group.name == data.name:
            return await _finish_unchanged(db, ctx, edit)
        old = group.name
        group.name = data.name
        await db.flush()
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="group.update",
            details={"group_id": str(group_id), "changes": {"name": [old, data.name]}},
        )


async def delete_group(
    db: AsyncSession, ctx: TenantContext, group_id: UUID, *, base_version: int | None
) -> EstimateSheetOut:
    """Delete the group and every line in it (a Draft's rows are really deleted)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_group(db, ctx, group_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=base_version)
        group = await _group_in_estimate(db, edit, group_id)
        name = group.name
        removed = len(await _group_lines(db, edit, group_id))
        await db.execute(
            delete(EstimateLine).where(
                EstimateLine.organization_id == ctx.organization_id,
                EstimateLine.estimate_id == edit.estimate.id,
                EstimateLine.group_id == group_id,
            )
        )
        await db.delete(group)
        await db.flush()
        await _renumber(await _groups(db, edit), db)
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="group.delete",
            details={"group_id": str(group_id), "name": name, "lines_removed": removed},
        )


async def reorder_groups(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, data: ReorderGroupsIn
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        groups = await _groups(db, edit)
        by_id = {g.id: g for g in groups}
        if len(data.group_ids) != len(set(data.group_ids)) or set(data.group_ids) != by_id.keys():
            raise InvalidGroupOrderError
        if [g.id for g in groups] == data.group_ids:
            return await _finish_unchanged(db, ctx, edit)
        await _renumber([by_id[i] for i in data.group_ids], db)
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="group.reorder",
            details={"group_ids": [str(i) for i in data.group_ids]},
        )


# --- Lines --------------------------------------------------------------------------------------


def _normalise(values: dict[str, Any]) -> None:
    """`is_included` only means something for optional lines; `alternate_to` only for alternates;
    an unset `is_taxable` follows the default for the line's cost type (hand-typed: taxable)."""
    line_type = values["line_type"]
    if line_type != LineType.OPTIONAL.value:
        values["is_included"] = False
    if line_type != LineType.ALTERNATE.value:
        values["alternate_to"] = None
    if values.get("is_taxable") is None:
        cost_type = values.get("cost_type")
        values["is_taxable"] = default_taxable(CostType(cost_type) if cost_type else None)


_VALUE_ERROR = "Some line values are not valid."


def _invalid(field: str, message: str) -> BusinessRuleError:
    return BusinessRuleError(
        _VALUE_ERROR,
        details=[ErrorDetail(field=field, message=message, code="invalid_value")],
    )


def _check_text(field: str, value: object, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise _invalid(field, f"Enter 1 to {limit} characters.")
    if has_forbidden_characters(value):
        raise _invalid(field, "Remove control characters from this text.")


def _check_line_values(values: Mapping[str, Any]) -> None:
    """Fail with a 422 on values the schemas would have refused (limits, precision, enums), so a
    bad caller value never reaches the database."""
    _check_text("description", values["description"], DESCRIPTION_MAX)
    _check_text("unit", values["unit"], UNIT_MAX)
    if values["alternate_to"] is not None:
        _check_text("alternate_to", values["alternate_to"], ALTERNATE_TO_MAX)
    if values["line_type"] not in {t.value for t in LineType}:
        raise _invalid("line_type", "Unknown line type.")
    if values["cost_type"] is not None and values["cost_type"] not in {t.value for t in CostType}:
        raise _invalid("cost_type", "Unknown cost type.")
    for name in ("is_included", "is_taxable"):
        if values[name] is not None and type(values[name]) is not bool:
            raise _invalid(name, "Must be true or false.")
    errors: list[ErrorDetail] = []
    _check_decimal(values["quantity"], "quantity", 3, _QUANTITY_MAX, errors)
    _check_decimal(values["unit_cost"], "unit_cost", 2, _MONEY_MAX, errors)
    if values["markup_pct"] is not None:
        _check_decimal(values["markup_pct"], "markup_pct", 2, _PERCENT_MAX, errors)
    if errors:
        raise BusinessRuleError(_VALUE_ERROR, details=errors)


def _line_values(raw: Mapping[str, Any]) -> dict[str, Any]:
    """A full set of `LINE_VALUE_FIELDS` from `raw` (unknown or missing keys are a programming
    error)."""
    unknown = set(raw) - set(LINE_VALUE_FIELDS)
    if unknown:
        raise ValueError(f"Unknown line fields: {sorted(unknown)}")
    values: dict[str, Any] = {
        "cost_code_id": None,
        "markup_pct": None,
        "line_type": LineType.STANDARD.value,
        "is_included": False,
        "is_taxable": None,
        "alternate_to": None,
        "cost_type": None,
        "catalog_item_id": None,
    }
    values.update(raw)
    missing = [f for f in ("description", "quantity", "unit", "unit_cost") if f not in values]
    if missing:
        raise ValueError(f"Missing line fields: {missing}")
    line_type = values["line_type"]
    values["line_type"] = line_type.value if isinstance(line_type, LineType) else str(line_type)
    cost_type = values["cost_type"]
    values["cost_type"] = cost_type.value if isinstance(cost_type, CostType) else cost_type
    _check_line_values(values)
    _normalise(values)
    return values


async def insert_lines(
    db: AsyncSession,
    ctx: TenantContext,
    edit: SheetEdit,
    group_id: UUID,
    rows: Sequence[Mapping[str, Any]],
) -> list[UUID]:
    """Append `rows` (dicts of `LINE_VALUE_FIELDS`) to the group in order. Cost codes must be
    active; the 1,000-line limit applies. Returns the new line ids."""
    group = await _group_in_estimate(db, edit, group_id)
    values_list = [_line_values(r) for r in rows]
    if await _count_lines(db, edit) + len(values_list) > MAX_LINES:
        raise TooManyLinesError
    code_ids = {v["cost_code_id"] for v in values_list if v["cost_code_id"] is not None}
    if code_ids:
        await cost_codes.require_active_cost_codes(db, ctx, code_ids)
    last = await db.scalar(
        select(func.max(EstimateLine.position)).where(
            EstimateLine.organization_id == edit.estimate.organization_id,
            EstimateLine.group_id == group.id,
        )
    )
    position = 0 if last is None else last + 1
    ids: list[UUID] = []
    for values in values_list:
        line = EstimateLine(
            id=uuid7(),
            organization_id=edit.estimate.organization_id,
            estimate_id=edit.estimate.id,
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
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, data: LineCreate
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        group_id = await ensure_group(db, ctx, edit, group_id=data.group_id, new_group_name=None)
        [line_id] = await insert_lines(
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
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="line.add",
            details={
                "line_id": str(line_id),
                "group_id": str(group_id),
                "description": data.description,
                "quantity": _text("quantity", data.quantity),
                "unit_cost": _text("unit_cost", data.unit_cost),
                "markup_pct": _text("markup_pct", data.markup_pct),
            },
        )


async def update_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, data: LineUpdate
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_line(db, ctx, line_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        line = await _line_in_estimate(db, edit, line_id)
        sent = data.model_fields_set - {"base_version"}
        old = {f: getattr(line, f) for f in LINE_VALUE_FIELDS}
        new = dict(old)
        for name in sent:
            value = getattr(data, name)
            new[name] = value.value if isinstance(value, LineType) else value
        _normalise(new)
        changes = {
            f: [_text(f, old[f]), _text(f, new[f])] for f in LINE_VALUE_FIELDS if new[f] != old[f]
        }
        if not changes:
            return await _finish_unchanged(db, ctx, edit)
        await validate_line_values(
            db,
            ctx,
            cost_code_id=new["cost_code_id"],
            previous_cost_code_id=old["cost_code_id"],
        )
        for f in changes:
            setattr(line, f, new[f])
        line.updated_by_user_id = ctx.user_id
        await db.flush()
        return await finish_sheet_edit(
            db,
            ctx,
            edit,
            op="line.update",
            details={"line_id": str(line_id), "group_id": str(line.group_id), "changes": changes},
        )


async def delete_line(
    db: AsyncSession, ctx: TenantContext, line_id: UUID, *, base_version: int | None
) -> EstimateSheetOut:
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_line(db, ctx, line_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=base_version)
        line = await _line_in_estimate(db, edit, line_id)
        group_id, description = line.group_id, line.description
        await db.delete(line)
        await db.flush()
        await _renumber(await _group_lines(db, edit, group_id), db)
        return await finish_sheet_edit(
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
) -> EstimateSheetOut:
    """A copy placed right after the source line (same group, same values)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_line(db, ctx, line_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        source = await _line_in_estimate(db, edit, line_id)
        await validate_line_values(
            db, ctx, cost_code_id=source.cost_code_id, previous_cost_code_id=None
        )
        if await _count_lines(db, edit) + 1 > MAX_LINES:
            raise TooManyLinesError
        copy = EstimateLine(
            id=uuid7(),
            organization_id=source.organization_id,
            estimate_id=source.estimate_id,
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
        await _renumber(ordered, db)
        return await finish_sheet_edit(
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
) -> EstimateSheetOut:
    """Move within the group or to another group of the same estimate; `position` is the 0-based
    slot in the target group (clamped to the end)."""
    async with _rollback_on_error(db):
        _require_write(ctx)
        estimate_id = await _estimate_id_of_line(db, ctx, line_id)
        edit = await begin_sheet_edit(db, ctx, estimate_id, base_version=data.base_version)
        line = await _line_in_estimate(db, edit, line_id)
        target = await _group_in_estimate(db, edit, data.group_id)
        source_group_id = line.group_id
        target_lines = [r for r in await _group_lines(db, edit, target.id) if r.id != line.id]
        slot = min(data.position, len(target_lines))
        if source_group_id == target.id and slot == line.position:
            return await _finish_unchanged(db, ctx, edit)
        line.group_id = target.id
        line.updated_by_user_id = ctx.user_id
        target_lines.insert(slot, line)
        await db.flush()
        await _renumber(target_lines, db)
        if source_group_id != target.id:
            await _renumber(await _group_lines(db, edit, source_group_id), db)
        return await finish_sheet_edit(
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


# --- Reading the sheet --------------------------------------------------------------------------


def build_sheet_body(
    groups: Sequence[EstimateGroup],
    lines: Sequence[EstimateLine],
    settings: PricingSettings,
    cost_code_refs: Mapping[UUID, CostCodeRef],
) -> tuple[list[SheetGroupOut], list[SheetLineOut], EstimateTotalsOut]:
    """The sheet's groups, lines and totals, all priced by `pricing.price_estimate`."""
    ordered_groups = sorted(groups, key=lambda g: (g.position, g.id))
    ordered = totals_service.ordered_lines(list(groups), list(lines))
    result = price_estimate([totals_service.pricing_line(r) for r in ordered], settings)
    priced = {r.key: r for r in result.lines}
    group_totals = {g.group_key: group_totals_out(g) for g in result.totals.groups}
    empty = GroupTotalsOut(cost=_ZERO, markup=_ZERO, price=_ZERO)
    group_out = [
        SheetGroupOut(
            id=g.id,
            name=g.name,
            position=g.position,
            cost_code_id=g.cost_code_id,
            totals=group_totals.get(str(g.id), empty),
        )
        for g in ordered_groups
    ]
    line_out: list[SheetLineOut] = []
    for row in ordered:
        p = priced[str(row.id)]
        line_out.append(
            SheetLineOut(
                id=row.id,
                group_id=row.group_id,
                position=row.position,
                description=row.description,
                cost_code=cost_code_refs.get(row.cost_code_id) if row.cost_code_id else None,
                quantity=row.quantity,
                unit=row.unit,
                unit_cost=row.unit_cost,
                markup_pct=row.markup_pct,
                markup_pct_applied=p.markup_pct_applied,
                is_custom_markup=row.markup_pct is not None,
                line_type=LineType(row.line_type),
                is_included=row.is_included,
                is_taxable=row.is_taxable,
                alternate_to=row.alternate_to,
                cost_type=CostType(row.cost_type) if row.cost_type else None,
                catalog_item_id=row.catalog_item_id,
                cost=p.cost,
                markup=p.markup,
                price=p.price,
                counted=p.counted,
            )
        )
    return group_out, line_out, totals_out(result.totals)


async def _load_visible(db: AsyncSession, ctx: TenantContext, estimate_id: UUID) -> Estimate:
    stmt = select(Estimate).where(
        Estimate.id == estimate_id,
        header.visible_estimates_clause(ctx),
        Estimate.deleted_at.is_(None),
    )
    row = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise NotFoundError(ESTIMATE_NOT_FOUND)
    return row


def _settings(estimate: Estimate) -> PricingSettings:
    return PricingSettings(
        global_markup_pct=estimate.global_markup_pct, tax_rate_pct=estimate.tax_rate_pct
    )


async def get_estimate_sheet(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID
) -> EstimateSheetOut:
    """The whole sheet: header, groups, lines and totals (internal: costs, markup, margin)."""
    ctx.require(Perm.FINANCIALS_VIEW)
    estimate = await _load_visible(db, ctx, estimate_id)
    out = (await header.to_estimate_out(db, ctx, [estimate]))[0]
    groups, lines = await totals_service.load_groups_and_lines(db, ctx.organization_id, estimate_id)
    refs = await cost_codes.get_cost_code_refs(
        db, ctx, {r.cost_code_id for r in lines if r.cost_code_id is not None}
    )
    group_out, line_out, totals = build_sheet_body(groups, lines, _settings(estimate), refs)
    return EstimateSheetOut(estimate=out, groups=group_out, lines=line_out, totals=totals)


# --- Interfaces for Sprint 3, 5 and 6 -----------------------------------------------------------


async def get_estimate_for_proposal(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    *,
    include_line_ids: Collection[UUID] | None = None,
) -> ProposalEstimateSnapshot:
    """The client-safe snapshot (no costs, markup, margin, cost codes or catalog fields; no
    per-unit price). `include_line_ids` prices the client's chosen optional and alternate lines
    as counted without saving anything; `None` uses the stored flags (optional counted when
    included, alternates never). Other ids: 422 `invalid_selection`."""
    ctx.require_any(*_PROPOSAL_READ_PERMS)
    estimate = await _load_visible(db, ctx, estimate_id)
    groups, lines = await totals_service.load_groups_and_lines(db, ctx.organization_id, estimate_id)
    chosen = set(include_line_ids) if include_line_ids is not None else None
    if chosen is not None and chosen - {r.id for r in lines if r.line_type in _SELECTABLE}:
        raise InvalidSelectionError
    pricing_lines: list[PricingLine] = []
    for row in lines:
        line = totals_service.pricing_line(row)
        if chosen is not None and row.line_type == LineType.OPTIONAL.value:
            line = replace(line, is_included=row.id in chosen)
        elif chosen is not None and row.line_type == LineType.ALTERNATE.value and row.id in chosen:
            line = replace(line, line_type=LineType.STANDARD)
        pricing_lines.append(line)
    result = price_estimate(pricing_lines, _settings(estimate))
    priced = {r.key: r for r in result.lines}
    group_price = {g.group_key: g.price for g in result.totals.groups}
    t = result.totals
    return ProposalEstimateSnapshot(
        estimate_id=estimate.id,
        name=estimate.name,
        version=estimate.version,
        status=EstimateStatus(estimate.status),
        line_count=len(lines),
        tax_rate_pct=estimate.tax_rate_pct,
        groups=[
            ProposalGroupOut(id=g.id, name=g.name, price=group_price.get(str(g.id), _ZERO))
            for g in groups
        ],
        lines=[
            ProposalLineOut(
                id=r.id,
                group_id=r.group_id,
                description=r.description,
                quantity=r.quantity,
                unit=r.unit,
                price=priced[str(r.id)].price,
                line_type=LineType(r.line_type),
                is_included=r.is_included,
                selected=priced[str(r.id)].counted,
                is_taxable=r.is_taxable,
                alternate_to=r.alternate_to,
            )
            for r in lines
        ],
        totals=ProposalTotalsOut(
            price_subtotal=t.price_subtotal,
            allowance_subtotal=t.allowance_subtotal,
            optional_total=t.optional_total,
            alternates_total=t.alternates_total,
            taxable_subtotal=t.taxable_subtotal,
            tax=t.tax,
            grand_total=t.grand_total,
        ),
    )


async def _build_budget_source(db: AsyncSession, estimate: Estimate) -> BudgetSource:
    groups, lines = await totals_service.load_groups_and_lines(
        db, estimate.organization_id, estimate.id
    )
    result = price_estimate([totals_service.pricing_line(r) for r in lines], _settings(estimate))
    priced = {r.key: r for r in result.lines}
    by_group = {g.id: g for g in groups}
    out: list[BudgetSourceLine] = []
    for row in lines:
        p = priced[str(row.id)]
        if not p.counted:
            continue
        group = by_group[row.group_id]
        out.append(
            BudgetSourceLine(
                line_id=row.id,
                group_id=group.id,
                group_name=group.name,
                group_position=group.position,
                position=row.position,
                cost_code_id=row.cost_code_id,
                description=row.description,
                line_type=LineType(row.line_type),
                is_allowance=row.line_type == LineType.ALLOWANCE.value,
                quantity=row.quantity,
                unit=row.unit,
                unit_cost=row.unit_cost,
                cost=p.cost,
                markup=p.markup,
                price=p.price,
            )
        )
    return BudgetSource(
        estimate_id=estimate.id,
        status=EstimateStatus(estimate.status),
        lead_id=estimate.lead_id,
        project_id=estimate.project_id,
        origin_lead_id=estimate.origin_lead_id,
        lines=out,
    )


async def get_budget_source_lines(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID
) -> BudgetSource:
    """The counted lines (optional only when included, no alternates) with cost, markup and
    price, for budgets and invoices. Needs `financials.view`."""
    ctx.require(Perm.FINANCIALS_VIEW)
    return await _build_budget_source(db, await _load_visible(db, ctx, estimate_id))


async def system_get_budget_source_lines(
    db: AsyncSession, *, organization_id: UUID, estimate_id: UUID
) -> BudgetSource:
    """`get_budget_source_lines` with no user (automatic conversion on acceptance).
    `organization_id` must come from a server-side record, never from request input; the
    estimate is looked up by organization and id only (no project-visibility filter); an
    archived or foreign estimate is `NotFoundError`."""
    row = (
        await db.execute(
            select(Estimate)
            .where(
                Estimate.organization_id == organization_id,
                Estimate.id == estimate_id,
                Estimate.deleted_at.is_(None),
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(ESTIMATE_NOT_FOUND)
    return await _build_budget_source(db, row)


async def copy_estimate_contents(
    db: AsyncSession,
    *,
    organization_id: UUID,
    source_estimate_id: UUID,
    target_estimate_id: UUID,
    actor_user_id: UUID | None,
) -> None:
    """Copy every group and line of one estimate into another (new ids, same positions and
    values, via `GROUP_VALUE_FIELDS` and `LINE_VALUE_FIELDS`), then refresh the target's totals.
    Both must belong to `organization_id`. Flushes; the caller commits. Used by new versions
    (S2-009) and templates (S2-010)."""
    wanted = {source_estimate_id, target_estimate_id}
    found = set(
        (
            await db.execute(
                select(Estimate.id).where(
                    Estimate.organization_id == organization_id, Estimate.id.in_(wanted)
                )
            )
        ).scalars()
    )
    if wanted - found:
        raise NotFoundError(ESTIMATE_NOT_FOUND)
    groups, lines = await totals_service.load_groups_and_lines(
        db, organization_id, source_estimate_id
    )
    new_ids: dict[UUID, UUID] = {}
    for g in groups:
        copy = EstimateGroup(
            id=uuid7(),
            organization_id=organization_id,
            estimate_id=target_estimate_id,
            position=g.position,
            **{f: getattr(g, f) for f in GROUP_VALUE_FIELDS},
        )
        new_ids[g.id] = copy.id
        db.add(copy)
    await db.flush()
    for row in lines:
        db.add(
            EstimateLine(
                id=uuid7(),
                organization_id=organization_id,
                estimate_id=target_estimate_id,
                group_id=new_ids[row.group_id],
                position=row.position,
                created_by_user_id=actor_user_id,
                updated_by_user_id=actor_user_id,
                **{f: getattr(row, f) for f in LINE_VALUE_FIELDS},
            )
        )
    await db.flush()
    await totals_service.refresh_totals(
        db, organization_id=organization_id, estimate_id=target_estimate_id
    )
