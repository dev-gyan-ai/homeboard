"""Cost code services (S2-002): `ctx: TenantContext` first, permission check before anything else.

Reads need `financials.view` or `catalog.manage`; writes need `catalog.manage`. Every query
filters on `ctx.organization_id`. Cost codes are internal: never shown to clients or subs.

Concurrency: every structural write (create, move, archive, restore, import) first takes a
transaction-scoped advisory lock per organization, then loads the organization's whole code set
(bounded: hundreds). That serializes writers, so two concurrent moves can't create a cycle and
checks like "has active children" can't race. Readers never block.

Validation errors carry `details[].field` as `body.<field>` for the endpoint request fields.
"""

import re
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    ErrorDetail,
    NotFoundError,
)
from app.core.permissions import Perm
from app.core.seed_origin import SeedOrigin
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.cost_codes.schemas import (
    CostCodeCreate,
    CostCodeImportResult,
    CostCodeOut,
    CostCodeRef,
    CostCodeSeedRow,
    CostCodeUpdate,
    SkippedSeedRow,
)
from app.modules.catalog.cost_codes.sorting import natural_sort_key

MAX_DEPTH = 5
MAX_SEARCH_LENGTH = 100
MAX_SEARCH_RESULTS = 500
ENTITY = "cost_code"
UNIQUE_INDEX = "uq_cost_codes_org_code"


class InvalidParentError(BusinessRuleError):
    code = "invalid_parent"
    default_message = "A cost code can't be moved under itself or one of its sub-codes."


class TooDeepError(BusinessRuleError):
    code = "too_deep"
    default_message = f"Cost codes can be at most {MAX_DEPTH} levels deep."


class ParentArchivedError(BusinessRuleError):
    code = "parent_archived"
    default_message = "The parent cost code is archived. Restore it or choose another parent."


class CodeTakenError(BusinessRuleError):
    code = "code_taken"
    default_message = "This cost code is already used (it may be archived)."


class CostCodeArchivedError(BusinessRuleError):
    code = "cost_code_archived"
    default_message = "This cost code is archived. Restore it or choose another."


class HasActiveChildrenError(ConflictError):
    code = "has_active_children"
    default_message = "Archive or move its sub-codes first."


class RestoreParentArchivedError(ConflictError):
    code = "parent_archived"
    default_message = "Restore its parent first."


def _field_error(error: BusinessRuleError, field: str) -> BusinessRuleError:
    error.details = [ErrorDetail(field=field, message=error.message, code=error.code)]
    return error


def _code_taken(code: str) -> BusinessRuleError:
    return _field_error(
        CodeTakenError(
            f"Cost code {code} is already used (it may be archived: rename or restore it)."
        ),
        "body.code",
    )


def _require_read(ctx: TenantContext) -> None:
    ctx.require_any(Perm.FINANCIALS_VIEW, Perm.CATALOG_MANAGE)


# --- in-memory tree of one organization ------------------------------------------------------


class _Tree:
    """All cost codes of one organization (archived included), indexed for tree questions."""

    def __init__(self, rows: Sequence[CostCode]):
        self.by_id: dict[UUID, CostCode] = {r.id: r for r in rows}
        self.children: dict[UUID | None, list[CostCode]] = {}
        for row in sorted(rows, key=lambda r: (r.sort_key, r.id)):
            self.children.setdefault(row.parent_id, []).append(row)
        self.by_code: dict[str, CostCode] = {r.code.lower(): r for r in rows}

    def depth(self, row: CostCode) -> int:
        depth = 1
        seen = {row.id}
        node = row
        while node.parent_id is not None and node.parent_id in self.by_id:
            node = self.by_id[node.parent_id]
            if node.id in seen:  # defensive: a corrupt cycle must not hang a request
                break
            seen.add(node.id)
            depth += 1
        return depth

    def height(self, row: CostCode) -> int:
        """Levels in the subtree rooted at `row` (a leaf is 1)."""
        kids = self.children.get(row.id, [])
        return 1 + max((self.height(k) for k in kids), default=0)

    def has_active_children(self, row: CostCode) -> bool:
        return any(k.deleted_at is None for k in self.children.get(row.id, []))

    def is_in_subtree(self, ancestor_id: UUID, node: CostCode) -> bool:
        """True when `node` is `ancestor_id` or lies below it."""
        seen: set[UUID] = set()
        current: CostCode | None = node
        while current is not None and current.id not in seen:
            if current.id == ancestor_id:
                return True
            seen.add(current.id)
            current = self.by_id.get(current.parent_id) if current.parent_id else None
        return False

    def preorder(self, *, include_archived: bool) -> list[CostCode]:
        out: list[CostCode] = []
        stack = list(reversed(self.children.get(None, [])))
        while stack:
            row = stack.pop()
            if row.deleted_at is not None and not include_archived:
                continue
            out.append(row)
            stack.extend(reversed(self.children.get(row.id, [])))
        return out


async def _lock_organization(db: AsyncSession, ctx_org: UUID) -> None:
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"cost_codes:{ctx_org}"},
    )


async def _load_tree(db: AsyncSession, organization_id: UUID) -> _Tree:
    stmt = (
        select(CostCode)
        .where(CostCode.organization_id == organization_id)
        .execution_options(populate_existing=True)  # fresh values after taking the lock
    )
    return _Tree((await db.execute(stmt)).scalars().all())


async def _locked_tree(db: AsyncSession, ctx: TenantContext) -> _Tree:
    await _lock_organization(db, ctx.organization_id)
    return await _load_tree(db, ctx.organization_id)


def _out(tree: _Tree, row: CostCode) -> CostCodeOut:
    return CostCodeOut(
        id=row.id,
        code=row.code,
        name=row.name,
        parent_id=row.parent_id,
        depth=tree.depth(row),
        archived=row.deleted_at is not None,
        has_active_children=tree.has_active_children(row),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _ref(row: CostCode) -> CostCodeRef:
    return CostCodeRef(
        id=row.id,
        code=row.code,
        name=row.name,
        parent_id=row.parent_id,
        archived=row.deleted_at is not None,
    )


def _sid(value: UUID | None) -> str | None:
    return str(value) if value else None


async def _flush_or_code_taken(db: AsyncSession, code: str) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if UNIQUE_INDEX in str(exc.orig):
            raise _code_taken(code) from None
        raise


def _resolve_parent(tree: _Tree, parent_id: UUID) -> CostCode:
    parent = tree.by_id.get(parent_id)
    if parent is None:  # missing or another organization's: never revealed
        raise NotFoundError("Parent cost code not found.")
    if parent.deleted_at is not None:
        raise _field_error(ParentArchivedError(), "body.parent_id")
    return parent


# --- reads -----------------------------------------------------------------------------------


async def list_cost_codes(
    db: AsyncSession, ctx: TenantContext, *, include_archived: bool = False
) -> list[CostCodeOut]:
    """The whole tree in pre-order (parents before children, siblings by natural code order)."""
    _require_read(ctx)
    tree = await _load_tree(db, ctx.organization_id)
    return [_out(tree, row) for row in tree.preorder(include_archived=include_archived)]


async def get_cost_code(db: AsyncSession, ctx: TenantContext, cost_code_id: UUID) -> CostCodeOut:
    """One cost code, archived included; another organization's id is not found."""
    _require_read(ctx)
    tree = await _load_tree(db, ctx.organization_id)
    row = tree.by_id.get(cost_code_id)
    if row is None:
        raise NotFoundError("Cost code not found.")
    return _out(tree, row)


# --- writes ----------------------------------------------------------------------------------


async def create_cost_code(
    db: AsyncSession, ctx: TenantContext, data: CostCodeCreate
) -> CostCodeOut:
    ctx.require(Perm.CATALOG_MANAGE)
    tree = await _locked_tree(db, ctx)
    depth = 1
    if data.parent_id is not None:
        parent = _resolve_parent(tree, data.parent_id)
        depth = tree.depth(parent) + 1
        if depth > MAX_DEPTH:
            raise _field_error(TooDeepError(), "body.parent_id")
    if data.code.lower() in tree.by_code:
        raise _code_taken(data.code)
    row = CostCode(
        organization_id=ctx.organization_id,
        parent_id=data.parent_id,
        code=data.code,
        name=data.name,
        sort_key=natural_sort_key(data.code),
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
    )
    db.add(row)
    await _flush_or_code_taken(db, data.code)
    await audit.record(
        db,
        action="cost_code.created",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"code": row.code, "name": row.name, "parent_id": _sid(row.parent_id)},
    )
    await db.commit()
    tree = await _load_tree(db, ctx.organization_id)
    return _out(tree, tree.by_id[row.id])


async def update_cost_code(
    db: AsyncSession, ctx: TenantContext, cost_code_id: UUID, data: CostCodeUpdate
) -> CostCodeOut:
    ctx.require(Perm.CATALOG_MANAGE)
    tree = await _locked_tree(db, ctx)
    row = tree.by_id.get(cost_code_id)
    if row is None:
        raise NotFoundError("Cost code not found.")
    sent = data.model_fields_set
    changes: dict[str, list[str | None]] = {}

    # Validate everything first, then apply, so a rejected request leaves nothing half-changed.
    if "parent_id" in sent and data.parent_id != row.parent_id:
        new_depth = 1
        if data.parent_id is not None:
            parent = _resolve_parent(tree, data.parent_id)
            if tree.is_in_subtree(row.id, parent):
                raise _field_error(InvalidParentError(), "body.parent_id")
            new_depth = tree.depth(parent) + 1
        if new_depth + tree.height(row) - 1 > MAX_DEPTH:
            raise _field_error(TooDeepError(), "body.parent_id")
        changes["parent_id"] = [_sid(row.parent_id), _sid(data.parent_id)]
    if data.code is not None and data.code != row.code:
        clash = tree.by_code.get(data.code.lower())
        if clash is not None and clash.id != row.id:
            raise _code_taken(data.code)
        changes["code"] = [row.code, data.code]
    if data.name is not None and data.name != row.name:
        changes["name"] = [row.name, data.name]

    if "parent_id" in changes:
        row.parent_id = data.parent_id
    if "code" in changes and data.code is not None:
        row.code = data.code
        row.sort_key = natural_sort_key(data.code)
    if "name" in changes and data.name is not None:
        row.name = data.name

    if not changes:
        return _out(tree, row)
    row.updated_by_user_id = ctx.user_id
    await _flush_or_code_taken(db, row.code)
    await audit.record(
        db,
        action="cost_code.updated",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"changes": changes},
    )
    await db.commit()
    tree = await _load_tree(db, ctx.organization_id)
    return _out(tree, tree.by_id[cost_code_id])


async def archive_cost_code(db: AsyncSession, ctx: TenantContext, cost_code_id: UUID) -> None:
    """Soft delete. Refused while the code has active sub-codes. Archiving twice is a no-op."""
    ctx.require(Perm.CATALOG_MANAGE)
    tree = await _locked_tree(db, ctx)
    row = tree.by_id.get(cost_code_id)
    if row is None:
        raise NotFoundError("Cost code not found.")
    if row.deleted_at is not None:
        return
    if tree.has_active_children(row):
        raise HasActiveChildrenError()
    row.deleted_at = datetime.now(UTC)
    row.updated_by_user_id = ctx.user_id
    await audit.record(
        db,
        action="cost_code.archived",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"code": row.code, "name": row.name},
    )
    await db.commit()


async def restore_cost_code(
    db: AsyncSession, ctx: TenantContext, cost_code_id: UUID
) -> CostCodeOut:
    ctx.require(Perm.CATALOG_MANAGE)
    tree = await _locked_tree(db, ctx)
    row = tree.by_id.get(cost_code_id)
    if row is None:
        raise NotFoundError("Cost code not found.")
    if row.deleted_at is None:
        return _out(tree, row)
    parent = tree.by_id.get(row.parent_id) if row.parent_id else None
    if parent is not None and parent.deleted_at is not None:
        raise RestoreParentArchivedError()
    row.deleted_at = None
    row.updated_by_user_id = ctx.user_id
    await audit.record(
        db,
        action="cost_code.restored",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=row.id,
        metadata={"code": row.code, "name": row.name},
    )
    await db.commit()
    tree = await _load_tree(db, ctx.organization_id)
    return _out(tree, tree.by_id[cost_code_id])


# --- interface for other modules (S2-004, S2-006, S2-007, S2-010, S2-012, Sprint 5) -------------


async def require_active_cost_codes(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, CostCodeRef]:
    """Every id must be an active cost code of the organization. Missing or foreign ids raise
    NotFoundError (404); an archived one raises `cost_code_archived` (422)."""
    refs = await get_cost_code_refs(db, ctx, ids)
    if set(ids) - refs.keys():
        raise NotFoundError("Cost code not found.")
    if any(ref.archived for ref in refs.values()):
        raise CostCodeArchivedError()
    return refs


async def get_cost_code_refs(
    db: AsyncSession, ctx: TenantContext, ids: Collection[UUID]
) -> dict[UUID, CostCodeRef]:
    """Refs for the given ids, archived codes included (they keep showing on existing lines).
    Ids of other organizations are simply absent."""
    _require_read(ctx)
    wanted = set(ids)
    if not wanted:
        return {}
    stmt = select(CostCode).where(
        CostCode.organization_id == ctx.organization_id, CostCode.id.in_(wanted)
    )
    return {r.id: _ref(r) for r in (await db.execute(stmt)).scalars()}


def _like_escape(value: str) -> str:
    return re.sub(r"([\\%_])", r"\\\1", value)


async def search_cost_code_ids(
    db: AsyncSession, ctx: TenantContext, q: str, *, limit: int = MAX_SEARCH_RESULTS
) -> list[UUID]:
    """Ids of active codes whose code or name contains `q` (case-insensitive), in tree order."""
    _require_read(ctx)
    q = q.strip()
    if has_forbidden_characters(q):
        raise _field_error(BusinessRuleError("Remove unsupported characters."), "q")
    if not q:
        return []
    if len(q) > MAX_SEARCH_LENGTH:
        raise _field_error(BusinessRuleError("Search text is too long."), "q")
    pattern = f"%{_like_escape(q)}%"
    stmt = (
        select(CostCode.id)
        .where(
            CostCode.organization_id == ctx.organization_id,
            CostCode.deleted_at.is_(None),
            CostCode.code.ilike(pattern, escape="\\") | CostCode.name.ilike(pattern, escape="\\"),
        )
        .order_by(CostCode.sort_key, CostCode.id)
        .limit(max(1, min(limit, MAX_SEARCH_RESULTS)))
    )
    return list((await db.execute(stmt)).scalars())


async def descendant_ids(
    db: AsyncSession, ctx: TenantContext, cost_code_id: UUID, *, include_self: bool = True
) -> set[UUID]:
    """Ids of every code below `cost_code_id` (archived ones included, so roll-ups of old costs
    still work), within the organization. Unknown or foreign id: NotFoundError."""
    _require_read(ctx)
    exists = await db.scalar(
        select(CostCode.id).where(
            CostCode.organization_id == ctx.organization_id, CostCode.id == cost_code_id
        )
    )
    if exists is None:
        raise NotFoundError("Cost code not found.")
    result = await db.execute(
        text(
            """
            WITH RECURSIVE sub AS (
                SELECT id FROM cost_codes
                WHERE id = :root AND organization_id = :org
              UNION
                SELECT c.id FROM cost_codes c JOIN sub ON c.parent_id = sub.id
                WHERE c.organization_id = :org
            )
            SELECT id FROM sub
            """
        ),
        {"root": cost_code_id, "org": ctx.organization_id},
    )
    ids = {row[0] for row in result}
    if not include_self:
        ids.discard(cost_code_id)
    return ids


async def import_cost_codes(
    db: AsyncSession,
    ctx: TenantContext,
    rows: Sequence[CostCodeSeedRow],
    *,
    origin: SeedOrigin,
    commit: bool = False,
) -> CostCodeImportResult:
    """Create the starter-pack cost codes that don't exist yet (S2-012). Matches existing codes
    by `seed_key` or by code text; matches are skipped, never restored or renamed. `ids_by_key`
    maps each row key to the id of its (new or existing active) code so later steps can attach
    items. Commits only when `commit=True`."""
    ctx.require(Perm.CATALOG_MANAGE)
    tree = await _locked_tree(db, ctx)
    by_seed = {r.seed_key: r for r in tree.by_id.values() if r.seed_key}
    by_code = dict(tree.by_code)
    batch_keys = {r.key for r in rows}
    ids_by_key: dict[str, UUID] = {}
    skipped: list[SkippedSeedRow] = []
    created = 0
    depth_of: dict[UUID, int] = {}

    def _depth(row: CostCode) -> int:
        if row.id not in depth_of:
            depth_of[row.id] = tree.depth(row)
        return depth_of[row.id]

    pending = list(rows)
    while pending:
        deferred: list[CostCodeSeedRow] = []
        progressed = False
        for item in pending:
            if item.parent_key is not None and (
                item.parent_key in batch_keys
                and item.parent_key not in ids_by_key
                and item.parent_key not in {s.key for s in skipped}
            ):
                deferred.append(item)  # its parent comes later in this batch
                continue
            progressed = True
            match = by_seed.get(item.key) or by_code.get(item.code.lower())
            if match is not None:
                if match.deleted_at is not None:
                    skipped.append(SkippedSeedRow(key=item.key, reason="archived"))
                else:
                    ids_by_key[item.key] = match.id
                    skipped.append(SkippedSeedRow(key=item.key, reason="exists"))
                continue
            parent_id: UUID | None = None
            depth = 1
            if item.parent_key is not None:
                parent_id = ids_by_key.get(item.parent_key)
                parent = tree.by_id.get(parent_id) if parent_id else None
                if parent is None or parent.deleted_at is not None:
                    skipped.append(SkippedSeedRow(key=item.key, reason="parent_unavailable"))
                    continue
                depth = _depth(parent) + 1
                if depth > MAX_DEPTH:
                    skipped.append(SkippedSeedRow(key=item.key, reason="parent_unavailable"))
                    continue
            new = CostCode(
                organization_id=ctx.organization_id,
                parent_id=parent_id,
                code=item.code,
                name=item.name,
                sort_key=natural_sort_key(item.code),
                seed_key=item.key,
                created_by_user_id=ctx.user_id,
                updated_by_user_id=ctx.user_id,
            )
            db.add(new)
            await _flush_or_code_taken(db, item.code)
            tree.by_id[new.id] = new
            tree.children.setdefault(parent_id, []).append(new)
            by_code[item.code.lower()] = new
            by_seed[item.key] = new
            ids_by_key[item.key] = new.id
            depth_of[new.id] = depth
            created += 1
            meta: dict[str, Any] = {
                "code": new.code,
                "name": new.name,
                "parent_id": _sid(parent_id),
                **origin.audit_metadata(),
            }
            await audit.record(
                db,
                action="cost_code.created",
                actor_user_id=ctx.user_id,
                organization_id=ctx.organization_id,
                entity_type=ENTITY,
                entity_id=new.id,
                metadata=meta,
            )
        if not progressed:  # a parent cycle or a parent that never resolves
            skipped.extend(
                SkippedSeedRow(key=item.key, reason="parent_unavailable") for item in deferred
            )
            break
        pending = deferred
    if commit:
        await db.commit()
    return CostCodeImportResult(ids_by_key=ids_by_key, created=created, skipped=skipped)
