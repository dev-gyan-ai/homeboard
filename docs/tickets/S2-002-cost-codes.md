# S2-002: Cost codes: hierarchical list, create, edit and archive

| Field | Value |
|---|---|
| Status | done |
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

**Backend (backend-dev, 2026-12-13)**
- Migration `backend/migrations/versions/20261215_8a2efd825f33_cost_codes.py` (add-only; `down_revision = e5f1a2b3c4d6`, the head at branch time. The orchestrator re-points it at merge). Model, schemas, service, router, `sorting.py` under `backend/app/modules/catalog/cost_codes/`; section `backend/tests/tenancy/sections/catalog_cost_codes.py`; tests in `backend/tests/catalog/cost_codes/`. `frontend/src/api/schema.d.ts` regenerated (`npm run gen:api`).
- Endpoints exactly as designed (names `cost_codes_list/create/get/update/archive/restore`). Errors: `code_taken`, `invalid_parent`, `too_deep`, `parent_archived` (422 on create/move, 409 on restore), `has_active_children` (409), `cost_code_archived` (422, interface). Field errors use `details[].field = body.code | body.parent_id`.
- Archiving an already archived code, and restoring an active one, are harmless no-ops (no audit row).
- Interface: `require_active_cost_codes`, `get_cost_code_refs`, `search_cost_code_ids`, `descendant_ids` (includes archived descendants, so roll-ups of old costs still work; unknown id -> NotFoundError), `import_cost_codes` (accepts rows in any order; existing active matches are put in `ids_by_key` so later steps can attach items to them).

**Deviations**
1. **Concurrency uses a per-organization advisory lock** (`pg_advisory_xact_lock`) taken by every write, then the organization's whole code set is loaded; this replaces the per-row `FOR UPDATE` in the design. Row locks on a target and a parent taken in opposite orders deadlock for two opposite moves; the advisory lock serializes them and the second one gets `invalid_parent`. Tested with real commits (`test_cost_codes_concurrency.py`).
2. **`natural_sort_key` pads digit runs to 20 characters, not 10.** With 10, runs longer than 10 digits would compare wrongly; 20 is the longest possible code. Worst-case key is 210 characters, inside `varchar(240)`.
3. Validation, depth and cycle checks run on the in-memory tree (bounded, hundreds of rows) instead of recursive CTEs; `descendant_ids` still uses a recursive CTE. All edits validate fully before changing the row.


**Frontend (frontend-dev, 2026-12-13)**
- `frontend/src/features/catalog/cost-codes/`: `queries.ts` (list query, key `["org", orgId, "catalog", "cost-codes", {includeArchived}]`, staleTime 60 s; create/update/archive/restore mutations invalidate `["org", orgId, "catalog"]`), `tree.ts` (pure `buildTree`, `filterTree`, `visibleRows`, `selfAndDescendantIds`), `CostCodeTree.tsx`, `CostCodeFormDialog.tsx` (RHF + Zod; side sheet, full width below `md`), `CostCodePicker.tsx` (props exactly as in the layout doc), `messages.ts` (error code to plain wording), `CostCodesPage.tsx`.
- Server error codes `code_taken`, `invalid_parent`, `too_deep`, `parent_archived` map to field messages (never raw server text); `has_active_children` and a blocked restore show "Archive or move its sub-codes first." / "Restore its parent first.".
- Deviations: `LoadStarterSetSlot` is S2-012's file and its stub type takes no props, so the empty state renders `<LoadStarterSetSlot />` without `context="cost_codes"`; S2-012 should add the optional prop (or default it). Removed the `/catalog/cost-codes` placeholder case from `features/estimates/s2Placeholders.test.tsx` (the placeholder no longer exists). Not checked in a real browser at 375 px (rows are `min-h-11`, no fixed widths, text wraps).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (2026-12-13, Docker):** `ruff check .` and `ruff format .` clean; `mypy app` clean (171 files); `alembic upgrade head` / `downgrade -1` / `upgrade head` OK and `alembic check` reports no drift; full `pytest`: **2154 passed** (45 of them new in `backend/tests/catalog/cost_codes/`, plus the `cost_code` tenancy resource); `npm run gen:api` regenerated `frontend/src/api/schema.d.ts`.

| AC | Tests (`backend/tests/catalog/cost_codes/`) |
|---|---|
| AC1 | `test_cost_codes_api.py::test_create_root_and_child`, `::test_sibling_natural_sort`; `test_sorting.py` |
| AC2 | `::test_three_levels`, `::test_self_parent_422`, `::test_descendant_parent_422`, `::test_depth_limit_422`, `::test_foreign_parent_404_nothing_saved`; `test_cost_codes_concurrency.py::test_opposite_moves_never_make_a_cycle` |
| AC3 | `::test_code_unique_case_insensitive_including_archived`, `::test_same_code_other_org_ok`, `::test_code_trim_and_length`, `::test_name_required_and_120`, `::test_bad_ids_are_4xx`; `test_cost_codes_concurrency.py::test_same_code_created_concurrently_once` |
| AC4 | `::test_move_carries_children`, `::test_rename_visible_through_refs` |
| AC5 | `::test_archive_with_active_children_409`, `::test_archive_hides_from_default_list_and_restore`, `::test_restore_under_archived_parent_409`, `::test_archived_code_blocks_reuse` |
| AC6 | `test_cost_codes_permissions.py` (owner and office all ops, PM read-only, field/client/sub 403 on all routes, service-level checks) |
| AC7 | `tests/tenancy/sections/catalog_cost_codes.py` (`cost_code` resource: get, list, update, delete, restore; scoped create route proven by `test_foreign_parent_404_nothing_saved`) |
| AC8 | `test_cost_codes_interface.py` (require_active, refs, search, descendants, import incl. idempotence, archived skip, rollback, audit source) |
| AC9 | `test_cost_codes_audit.py` |
| AC11 (backend) | `::test_list_500_codes` (one call, pre-order, under 1 s), `::test_no_cost_codes_is_an_empty_list` |
| AC10, AC11 (UI) | frontend developer |

**Frontend (2026-12-13, Docker):** `npm run lint` clean, `npm run typecheck` clean, `npm test` 87 files, 888 tests passed (19 new in `features/catalog/cost-codes/`).

| AC | Tests |
|---|---|
| AC1 (create, tree) | `CostCodesPage.test.tsx` "creates a cost code and sends the trimmed values with the parent"; "validates required fields before calling the API"; `tree.test.ts` "nests children under their parent" |
| AC2, AC3 (messages) | "shows plain wording when the code is already taken"; "excludes the code and its descendants from the parent picker when editing" |
| AC5, AC6 (archive, restore, permissions UI) | "archives after confirmation, and explains when sub-codes block it"; "asks for archived codes with the toggle and marks them" (restore); "hides every change action for a project manager"; "shows the tree read-only for a project manager" |
| AC10 | "Cost code tree rows": `min-h-11` rows, `size-11` chevron, `aria-expanded` expand and collapse |
| AC11 (UI) | "shows the empty state with an Add action"; `tree.test.ts` search keeps ancestors; "search filters rows and keeps the parent visible"; list error with retry |
| Picker | "CostCodePicker": search, pick, closes, value sent |

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): CHANGES REQUESTED.** See [`docs/reviews/S2-002-review-1.md`](../reviews/S2-002-review-1.md). 1 blocking and 8 advisory findings.
- B1: when every cost code is archived, the page shows the empty state without the "Include archived" switch, so archived codes can't be shown or restored from the UI (AC5).
- The backend checks out: tenancy, permissions, the per-org advisory-lock deviation (accepted), tree integrity, natural sort, the migration and validation. 45 targeted backend tests pass.

**Round 2 (2026-12-13): APPROVE.** See [`docs/reviews/S2-002-review-2.md`](../reviews/S2-002-review-2.md). B1 is fixed and verified (the switch stays visible above the empty state; there is a test for it). A1, A4 and A5 are addressed with no regressions. Two new advisories: A9 (focus is lost while the archived list loads) and A10 (the docstring should say the import rolls back on a code clash). 47 backend and 21 frontend targeted tests pass.
