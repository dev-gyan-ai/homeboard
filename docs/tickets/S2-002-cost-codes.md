# S2-002: Cost codes: hierarchical list, create, edit and archive

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001 |
| Branch | `ticket/S2-002-cost-codes` |

---

## User story
As an **office manager**, I want **to maintain the company's cost codes as a tree (for example 03 Concrete > 03-100 Footings)**, so that **every estimate line, and later every budget line and cost, is classified the same way**.

## Context
MVP spec M4: cost codes are hierarchical and seeded per business type (the seed packs are S2-011 and S2-012). Cost codes are the spine of the money loop: estimate lines now, budget and job costs in Sprint 5. Financial classification data is internal and never shown to clients or subs. Read access is `financials.view` (Owner, Project Manager, Office); write access is `catalog.manage` (Owner, Office).

## Acceptance criteria
- [ ] AC1: Given a user with `catalog.manage`, when they create a cost code with a code (for example `03-100`), a name (required) and optionally a parent, then it is saved and appears under its parent in the tree on the Cost codes screen. Siblings sort by code text, case-insensitive, with numbers compared as numbers (`03-100` before `03-1000`, `2` before `10`).
- [ ] AC2: Hierarchy: the tree supports at least 3 levels (division > code > sub-code). A code cannot be its own parent or a descendant's child (rejected with a clear message); the parent must belong to the same organization.
- [ ] AC3: Uniqueness and validation: the code is required, trimmed, up to 20 characters, and unique within the organization ignoring case (422 naming the field, archived codes included; the same code may exist in another organization). The name is required, up to 120 characters.
- [ ] AC4: Edit: code, name and parent can be changed; moving a code moves its children with it. Changing a code that is already used on estimate lines is allowed and the lines show the new code (they reference the cost code, not a copy of its text).
- [ ] AC5: Archive: a cost code can be archived (soft delete, never hard-deleted) unless it has active children (rejected: "Archive or move its sub-codes first"). Archived codes disappear from pickers and the default tree but still display on existing estimate lines and can be shown with an "Include archived" toggle and restored. The code text of an archived entry cannot be reused by a new code until that entry is restored or renamed (AC3).
- [ ] AC6: Permissions: Owner and Office (`catalog.manage`) can create, edit, archive and restore. Project Manager can view the tree and use it in pickers but gets 403 on changes. Field gets 403 on everything; Client and Sub get 403.
- [ ] AC7: Tenancy: another organization cannot list, read, edit or archive these codes (404); a parent from another organization is rejected and never saved. The new table is registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC8: Service interface: other modules can list the active tree, fetch one cost code by id (visible to the current organization) and check that several ids exist and are active, through a catalog service interface, never through the table (used by S2-004, S2-006, S2-011, S2-012).
- [ ] AC9: Audit: creating, renaming, moving, archiving and restoring a cost code writes an entry to the audit log with actor and old and new values (it is financial classification data).
- [ ] AC10: Mobile (view only is the field-relevant need): at 375 px the tree is a single indented column with 44 px rows, expanding and collapsing with a tap, and the create/edit form is a single column.
- [ ] AC11: Edge cases: an organization with no cost codes shows an empty state "No cost codes yet" with an "Add cost code" action for users who can change them (the "Load starter set" action arrives in S2-012); a search box filters by code or name and keeps matching rows' parents visible; a tree of 500 codes loads without paging problems.

## Out of scope
- Seed packs and applying them (S2-011, S2-012).
- CSV import of cost codes (Phase 4), drag-and-drop reordering, per-code budgets.
- Catalog items (S2-004).

## Dependencies
- **Depends on:** S2-001.
- **Blocks:** S2-004, S2-005 (indirectly via pickers), S2-006, S2-012.
- **Can be built in parallel with:** S2-003 (calculation engine), S2-005 (estimate record and attachment), S2-011 (seed pack content). It owns only the `catalog` module's cost-code files and the Cost codes screens.

---

## Technical approach
*(cto-architect)*

Ownership: `docs/architecture/sprint2-estimates-layout.md`. This ticket owns `backend/app/modules/catalog/cost_codes/*`, `tests/tenancy/sections/catalog_cost_codes.py`, `backend/tests/catalog/cost_codes/`, and `frontend/src/features/catalog/cost-codes/*`.

**Data / migrations:** one add-only migration `…_cost_codes`.

`cost_codes`
| Column | Type / rule |
|---|---|
| `id` | UUID PK (uuid7) |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `parent_id` | UUID NULL FK `cost_codes.id` |
| `code` | `varchar(20) NOT NULL` (trimmed; CHECK `code <> ''`) |
| `name` | `varchar(120) NOT NULL` (CHECK `name <> ''`) |
| `sort_key` | `varchar(240) NOT NULL`: natural-sort key computed in Python on every write (below) |
| `seed_key` | `varchar(80) NULL` (stable key from a starter pack, S2-012) |
| `created_by_user_id`, `updated_by_user_id` | UUID NULL FK `users.id` |
| `created_at`, `updated_at`, `deleted_at` | timestamps; `deleted_at` = archived |

Indexes: `uq_cost_codes_org_code` unique `(organization_id, lower(code))` (archived rows included, AC3); `uq_cost_codes_org_seed_key` unique `(organization_id, seed_key) WHERE seed_key IS NOT NULL`; `ix_cost_codes_org_parent (organization_id, parent_id)`. No DB depth limit; service enforces **max 5 levels** (AC2 needs 3).

`sorting.py`: `natural_sort_key(code: str) -> str`: lower-case, each run of digits left-padded to 10 digits (`"03-100" -> "0000000003-0000000100"`, so `03-100 < 03-1000`, `2 < 10`). Used for siblings (`ORDER BY sort_key, id`) and by S2-004's "sort by cost code". Plain column, no ICU collation needed.

**Backend** (`catalog/cost_codes/`, tag `catalog`, all paths under `/catalog/cost-codes`):

*Schemas*
- `CostCodeCreate{code: str 1..20 (strip), name: str 1..120 (strip), parent_id: UUID | None}`; `CostCodeUpdate{code?, name?, parent_id?}` (`parent_id` explicitly `null` = move to root; uses `model_fields_set`).
- `CostCodeOut{id, code, name, parent_id, depth: int, archived: bool, has_active_children: bool, created_at, updated_at}`.
- `CostCodeRef{id, code, name, parent_id: UUID | None, archived: bool}` (the cross-module read shape; `parent_id` lets Sprint 5's budget report roll codes up to their division, including codes archived since).
- `CostCodeSeedRow{key: str, code, name, parent_key: str | None}`; `CostCodeImportResult{ids_by_key: dict[str, UUID], created: int, skipped: list[SkippedSeedRow{kind="cost_code", key, reason: Literal["exists","archived","parent_unavailable"]}]}`.

*Service* (read functions call `ctx.has_any(FINANCIALS_VIEW, CATALOG_MANAGE)` else `PermissionDeniedError`; writes `ctx.require(CATALOG_MANAGE)`):
```python
async def list_cost_codes(db, ctx, *, include_archived: bool = False) -> list[CostCodeOut]   # whole tree, pre-order (parents before children, siblings by sort_key)
async def get_cost_code(db, ctx, cost_code_id: UUID) -> CostCodeOut                          # incl. archived; foreign -> NotFoundError
async def create_cost_code(db, ctx, data: CostCodeCreate) -> CostCodeOut
async def update_cost_code(db, ctx, cost_code_id: UUID, data: CostCodeUpdate) -> CostCodeOut
async def archive_cost_code(db, ctx, cost_code_id: UUID) -> None
async def restore_cost_code(db, ctx, cost_code_id: UUID) -> CostCodeOut
# interface for S2-004, S2-006, S2-007, S2-010, S2-012 and Sprint 5 (AC8)
async def require_active_cost_codes(db, ctx, ids: Collection[UUID]) -> dict[UUID, CostCodeRef]   # any missing/foreign -> NotFoundError; any archived -> BusinessRuleError code "cost_code_archived"
async def get_cost_code_refs(db, ctx, ids: Collection[UUID]) -> dict[UUID, CostCodeRef]           # ALWAYS includes archived codes (with parent_id); foreign ids absent
async def search_cost_code_ids(db, ctx, q: str, *, limit: int = 500) -> list[UUID]                # code or name ILIKE, active only
async def descendant_ids(db, ctx, cost_code_id: UUID, *, include_self: bool = True) -> set[UUID]   # recursive CTE, org-scoped
async def import_cost_codes(db, ctx, rows: Sequence[CostCodeSeedRow], *, origin: SeedOrigin, commit: bool = False) -> CostCodeImportResult   # S2-012
```
- **Create/move (AC1, AC2):** parent loaded `WHERE organization_id = ctx.org AND id = :parent_id FOR UPDATE` (missing/foreign → 404 `NotFoundError`; archived parent → 422 `parent_archived`, field `body.parent_id`). Cycle check on move: walk the parent chain of the new parent (loaded in one recursive CTE); hitting the code itself → 422 `invalid_parent` "A cost code can't be moved under itself or one of its sub-codes". Depth (new depth + height of the moved subtree) > 5 → 422 `too_deep` "Cost codes can be at most 5 levels deep". Moving a code moves its subtree automatically (children keep `parent_id`).
- **Uniqueness (AC3):** pre-check `lower(code)` in the org (incl. archived) and also catch `IntegrityError` on `uq_cost_codes_org_code`; both give 422 `code_taken`, field `body.code`, "Cost code 03-100 is already used (it may be archived)".
- **Archive (AC5):** lock the row `FOR UPDATE`; active children exist → 409 `ConflictError` code `has_active_children` "Archive or move its sub-codes first". Archiving does not touch items or lines. **Restore:** parent archived → 409 `parent_archived` "Restore its parent first"; code text collides with a newer code → impossible by the unique index (archived rows keep their code).
- **Edit (AC4):** lines and items reference `cost_code_id`, so a rename shows everywhere at once.
- **Audit (AC9)** via `audit.service.record` in the same transaction: `cost_code.created {code, name, parent_id}`, `cost_code.updated {changes: {field: [old, new]}}` (rename and move), `cost_code.archived`, `cost_code.restored`; `entity_type="cost_code"`. No row is written when nothing changed.
- **`import_cost_codes`:** one SELECT of existing codes for the org; per row in parent-first order: match by `seed_key` or `lower(code)` → skipped (`exists`, or `archived` if the match is archived; never restored or renamed); parent key unresolved or archived → skipped `parent_unavailable`; else insert with `seed_key=row.key`. One `cost_code.created` audit row per created code with `origin.audit_metadata()`. Never commits unless `commit=True`.

*Endpoints* (route function names prefixed `cost_codes_`):
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/catalog/cost-codes` | `include_archived: bool = false` | 200 `list[CostCodeOut]` | `require_any_permission(FINANCIALS_VIEW, CATALOG_MANAGE)` |
| `POST /api/v1/catalog/cost-codes` | `CostCodeCreate` | 201 `CostCodeOut` | `CATALOG_MANAGE` |
| `GET /api/v1/catalog/cost-codes/{id}` | | 200 `CostCodeOut` | read |
| `PATCH /api/v1/catalog/cost-codes/{id}` | `CostCodeUpdate` | 200 `CostCodeOut` | `CATALOG_MANAGE` |
| `DELETE /api/v1/catalog/cost-codes/{id}` | | 204 (archive) | `CATALOG_MANAGE` |
| `POST /api/v1/catalog/cost-codes/{id}/restore` | | 200 `CostCodeOut` | `CATALOG_MANAGE` |

No pagination: the tree is bounded (hundreds); 500 codes is one ~60 KB response.

**Frontend** (`features/catalog/cost-codes/`):
- `queries.ts`: `costCodesQuery({includeArchived})` key `["org", orgId, "catalog", "cost-codes", {includeArchived}]`, `staleTime` 60 s; mutations invalidate `["org", orgId, "catalog"]`.
- `tree.ts` (pure): `buildTree(flat)`, `filterTree(nodes, q)` (case-insensitive match on code or name, keeps ancestors of matches, auto-expands them).
- `CostCodesPage.tsx` (replaces the S2-001 placeholder, keeps `CatalogSubNav`): search box, "Include archived" switch, "Add cost code" (only with `catalog.manage`), tree. Empty state (AC11): `EmptyState` "No cost codes yet" + "Add cost code" for `catalog.manage`, plus `<LoadStarterSetSlot context="cost_codes" />`.
- `CostCodeTree.tsx`: one indented column (indent `pl-4` per depth, capped visually at 5), rows `min-h-11` with a chevron button (`aria-expanded`) to expand/collapse, code + name, "Archived" badge; row actions menu (Edit, Add sub-code, Archive / Restore) for `catalog.manage`. Renders 500 rows without virtualization (plain list; acceptable at this size).
- `CostCodeFormDialog.tsx` (RHF + Zod; full-screen Sheet below `md`): code, name, parent (`CostCodePicker`, excluding the code itself and its descendants); server `details` mapped to fields.
- **`CostCodePicker.tsx` (reused by S2-004, S2-006, S2-010 and Sprint 5):** props `{value: string | null; onChange(id: string | null): void; label: string; allowEmpty?: boolean; excludeIds?: ReadonlySet<string>; topLevelOnly?: boolean}`. A button showing `code name` that opens a Sheet (full screen below `md`) with a sticky search input and the filtered active tree as 44 px rows; selecting closes it. Shows an "Archived" note when the current value is archived (value is kept).
- Calls: the six endpoints above.

**Security and tenancy:** org only from `TenantContext`; every query filters `organization_id`; the parent is loaded within the org (foreign parent → 404, nothing saved). Reads need `financials.view` or `catalog.manage` (Field, Client, Sub 403); writes `catalog.manage` (PM 403). Cost codes are internal and never exposed to portals.

**Tests to write (mapped to ACs)** (`backend/tests/catalog/cost_codes/`):
| AC | Tests |
|---|---|
| AC1 | `test_cost_codes_api.py::test_create_root_and_child`, `::test_sibling_natural_sort` (`03-100` < `03-1000`; `2` < `10`; case-insensitive); `test_sorting.py` unit tests for `natural_sort_key` |
| AC2 | `::test_three_levels`, `::test_self_parent_422`, `::test_descendant_parent_422`, `::test_depth_limit_422`, `::test_foreign_parent_404_nothing_saved` |
| AC3 | `::test_code_unique_case_insensitive_including_archived`, `::test_same_code_other_org_ok`, `::test_code_trim_and_length`, `::test_name_required_and_120` |
| AC4 | `::test_move_carries_children`, `::test_rename_visible_through_refs` (`get_cost_code_refs` returns the new code) |
| AC5 | `::test_archive_with_active_children_409`, `::test_archive_hides_from_default_list_and_restore`, `::test_restore_under_archived_parent_409`, `::test_archived_code_blocks_reuse` |
| AC6 | `test_cost_codes_permissions.py`: Owner/Office all ops; PM reads 200, writes 403; Field/Client/Sub 403 on all six routes; service-level PM ctx write raises |
| AC7 | section `catalog_cost_codes.py`: resource `cost_code` (table `cost_codes`; api list `GET /api/v1/catalog/cost-codes`, get, update `PATCH` `{"name": "Changed"}`, delete; `actions=(ApiAction("POST /api/v1/catalog/cost-codes/{id}/restore"),)`; service ops get/list/update/delete); `ScopedRoute("POST /api/v1/catalog/cost-codes", proof="tests/catalog/cost_codes/test_cost_codes_api.py::test_foreign_parent_404_nothing_saved")` |
| AC8 | `test_cost_codes_interface.py`: `require_active_cost_codes` (all ok; one foreign → 404; one archived → 422), `get_cost_code_refs` includes archived (with `parent_id`) and omits foreign, `search_cost_code_ids`, `descendant_ids`, `import_cost_codes` (creates tree, second run all skipped, archived match skipped with reason, `commit=False` rolls back, audit rows carry `source=starter_pack`) |
| AC9 | `test_cost_codes_audit.py`: create, rename, move, archive, restore each write one row with actor and old/new values; no-op update writes none |
| AC10 | FE `CostCodeTree.test.tsx` (rows `min-h-11`, expand/collapse with `aria-expanded`); manual 375 px check |
| AC11 | FE `tree.test.ts` (search keeps ancestors); `CostCodesPage.test.tsx` (empty state with and without `catalog.manage`, starter slot rendered); backend `::test_list_500_codes` (single call, pre-order, under 1 s) |

**Risks / open questions:**
- Max depth 5 is our choice (AC2 asks for at least 3); easy to raise later.
- Archived code text can't be reused (AC3), so an Owner who wants to "replace" a code must rename the archived one first; the error message says so.

**Work split and order:**
1. backend-dev: migration, model, `sorting.py`, schemas, service (incl. interface and import), router, section file, tests.
2. frontend-dev: `make gen-api`; queries, tree utils, page, tree, form dialog, `CostCodePicker`, tests.

**Parallel build:** with S2-003, S2-005, S2-011. Blocks S2-004, S2-006, S2-012.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
