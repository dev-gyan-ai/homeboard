# S2-004: Catalog items: create, edit, search and archive

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001, S2-002 |
| Branch | `ticket/S2-004-catalog-items` |

---

## User story
As an **office manager**, I want **a catalog of the things we buy and do, with cost type, unit, unit cost and default markup**, so that **estimators price the same item the same way every time**.

## Context
MVP spec M4: catalog item = name, cost code, cost type (Labor, Material, Subcontractor, Equipment, Other), unit, unit cost, default markup %. Items are used by the estimate builder (S2-007) and seeded per business type (S2-011, S2-012). Catalog prices are internal cost data and never visible to clients or subs. Read: `financials.view`; write: `catalog.manage` (Owner, Office).

## Acceptance criteria
- [ ] AC1: Given a user with `catalog.manage`, when they create an item with name (required, up to 160 characters), cost code (an active code from S2-002), cost type (one of Labor, Material, Subcontractor, Equipment, Other), unit (text such as `sq ft`, `ea`, `hr`, `LF`, up to 20 characters, required), unit cost and optional default markup %, then it is saved and appears in the Items list.
- [ ] AC2: Money and percent: unit cost has at most 2 decimal places, is not negative, at most 12 digits before the decimal point, stored as `NUMERIC(14,2)` and returned as a string with 2 decimals (`"1000"` comes back `"1000.00"`); default markup % has at most 2 decimals between 0.00 and 999.99 and may be empty (meaning "use the estimate's markup"); values with 3 decimals or numbers instead of strings are rejected with 422 naming the field.
- [ ] AC3: List: it shows name, cost code, cost type, unit, unit cost and markup, paginated; it can filter by cost type and by cost code (including all items under a division) and search by name or cost code text; sort by name or cost code. Archived items are hidden by default with an "Include archived" toggle.
- [ ] AC4: Edit and price changes: editing an item (including unit cost) persists, and **does not change existing estimate lines**, because lines keep their own copy of the price (S2-007). Each unit cost or markup change writes an audit-log entry with old and new values and actor.
- [ ] AC5: Archive and restore: an item can be archived (soft delete) and restored; archived items vanish from pickers but remain readable on existing estimate lines. Nothing is hard-deleted.
- [ ] AC6: Duplicate warning: creating an item with the same name and cost code as an existing active item in the organization is rejected with 422 ("An item with this name already exists under this cost code").
- [ ] AC7: Cost code rules: an item cannot reference an archived cost code on create or edit; archiving a cost code does not archive its items, and they still show with the archived code's label.
- [ ] AC8: Permissions: Owner and Office can create, edit, archive and restore. Project Manager can list, search and read items (needed for pickers) but gets 403 on changes. Field, Client and Sub get 403 on every catalog endpoint, and the Items screen is hidden from them.
- [ ] AC9: Tenancy: another organization cannot list, read, edit or archive these items (404); a cost code from another organization is rejected and never saved. The new table is registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC10: Service interface: other modules can search active items (by text, cost code, cost type), fetch one item by id, and read an item's current name, cost code, cost type, unit, unit cost and default markup, through a catalog service interface (used by S2-007, S2-011 and S2-012).
- [ ] AC11: Mobile: at 375 px the list becomes cards with 44 px tap targets, filters sit in a collapsible panel, and the create/edit form is a single column with a numeric keypad on money fields.
- [ ] AC12: Empty states: with no items the list shows "No catalog items yet" and an "Add item" action; a search or filter with no match shows "No items match" and a "Clear filters" action. Cost type is chosen from a fixed list, never free text.

## Out of scope
- Starter items per business type (S2-011, S2-012), CSV import (Phase 4), vendor price books, price history screens (audit log only), bundles or assemblies of items.
- Pictures or attachments on items.

## Dependencies
- **Depends on:** S2-001, S2-002 (cost code service interface).
- **Blocks:** S2-007, S2-012.
- **Can be built in parallel with:** S2-003, S2-005, S2-006, S2-008, S2-009, S2-010, S2-011, S2-013 (architect: S2-003 added; not S2-007 or S2-012, which need this ticket). It owns only the catalog module's item files and the Items screens.

---

## Technical approach
*(cto-architect)*

Ownership: `docs/architecture/sprint2-estimates-layout.md`. Owns `backend/app/modules/catalog/items/*`, `tests/tenancy/sections/catalog_items.py`, `backend/tests/catalog/items/`, `frontend/src/features/catalog/items/*`.

**Data / migrations:** one add-only migration `…_catalog_items`.

`catalog_items`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `cost_code_id` | UUID NOT NULL FK `cost_codes.id` |
| `name` | `varchar(160) NOT NULL`, CHECK `name <> ''` |
| `cost_type` | `varchar(20) NOT NULL`, CHECK in (`labor`,`material`,`subcontractor`,`equipment`,`other`) |
| `unit` | `varchar(20) NOT NULL`, CHECK `unit <> ''` |
| `unit_cost` | `NUMERIC(14,2) NOT NULL`, CHECK `>= 0` |
| `default_markup_pct` | `NUMERIC(5,2) NULL`, CHECK `BETWEEN 0 AND 999.99` (NULL = use the estimate's markup) |
| `seed_key` | `varchar(80) NULL` |
| `search_text` | generated STORED `lower(name)` |
| `created_by_user_id`, `updated_by_user_id`, `created_at`, `updated_at`, `deleted_at` | as usual; `deleted_at` = archived |

Indexes: `uq_catalog_items_active_name` unique `(organization_id, cost_code_id, lower(name)) WHERE deleted_at IS NULL` (AC6); `uq_catalog_items_org_seed_key (organization_id, seed_key) WHERE seed_key IS NOT NULL`; `ix (organization_id, cost_code_id)`; `ix (organization_id, cost_type)`; GIN `(search_text gin_trgm_ops)`.

**Backend** (`catalog/items/`, tag `catalog`, paths `/catalog/items…`, function names prefixed `items_`). Same module as cost codes, so this sub-package may join `CostCode` (for code text, `sort_key`, archived flag) and call `cost_codes.service`.

*Schemas*
- `CatalogItemCreate{name: str 1..160 strip, cost_code_id: UUID, cost_type: CostType, unit: str 1..20 strip, unit_cost: MoneyInput, default_markup_pct: PercentInput | None}`; `CatalogItemUpdate` all optional (`default_markup_pct` explicit null clears it).
- `CatalogItemOut{id, name, cost_code: CostCodeRef, cost_type, unit, unit_cost: Money, default_markup_pct: Percent | None, archived: bool, created_at, updated_at}`.
- `ItemFilters{q?: str 1..100, cost_type?: CostType, cost_code_id?: UUID, include_descendants: bool = True, include_archived: bool = False, sort: Literal["name","cost_code"] = "name", order: Literal["asc","desc"] = "asc"}`.
- `class CatalogItemPage(CursorPage[CatalogItemOut])` + `total_count: int`.
- `CatalogItemSnapshot{id, name, cost_code_id, cost_type, unit, unit_cost: Decimal, default_markup_pct: Decimal | None}` (copy source for S2-007 lines); `CatalogItemRef{id, name, unit_cost: Decimal, archived: bool}`.
- `ItemSeedRow{key, name, cost_code_key, cost_type, unit, unit_cost: Decimal, default_markup_pct: Decimal | None}`; `ItemImportResult{ids_by_key: dict[str, UUID], created: int, skipped: list[SkippedSeedRow]}` (`SkippedSeedRow` from S2-002's schemas, reasons `exists`, `archived`, `cost_code_unavailable`, `name_taken`).

*Service* (reads: `ctx.has_any(FINANCIALS_VIEW, CATALOG_MANAGE)`; writes: `ctx.require(CATALOG_MANAGE)`):
```python
async def search_items(db, ctx, f: ItemFilters, *, cursor: str | None = None, limit: int = 50) -> CatalogItemPage
async def get_item(db, ctx, item_id: UUID) -> CatalogItemOut                  # incl. archived
async def create_item(db, ctx, data: CatalogItemCreate) -> CatalogItemOut
async def update_item(db, ctx, item_id: UUID, data: CatalogItemUpdate) -> CatalogItemOut
async def archive_item(db, ctx, item_id: UUID) -> None
async def restore_item(db, ctx, item_id: UUID) -> CatalogItemOut
# interface (AC10) for S2-007, S2-012, Sprint 5
async def get_item_snapshots(db, ctx, ids: Collection[UUID]) -> dict[UUID, CatalogItemSnapshot]   # active only; foreign/archived ids absent
async def get_item_refs(db, ctx, ids: Collection[UUID]) -> dict[UUID, CatalogItemRef]             # incl. archived; foreign absent
async def import_items(db, ctx, rows: Sequence[ItemSeedRow], *, cost_code_ids_by_key: Mapping[str, UUID], origin: SeedOrigin, commit: bool = False) -> ItemImportResult
```
- **Create/update (AC1, AC2, AC7):** cost code checked with `cost_codes.service.require_active_cost_codes` (foreign → 404, archived → 422 `cost_code_archived` field `body.cost_code_id`); on update the check runs only when `cost_code_id` changes. Money/percent via `MoneyInput`/`PercentInput` (string only, ≤ 2 places, no rounding). Duplicate (AC6): pre-check plus `IntegrityError` on `uq_catalog_items_active_name` → 422 `duplicate_item`, field `body.name`, "An item with this name already exists under this cost code". Restore runs the same duplicate check.
- **Audit (AC4):** `catalog_item.created`, `catalog_item.updated {changes: {field: [old, new]}}` (any changed field; `unit_cost` and `default_markup_pct` always appear with string values when they change), `catalog_item.archived`, `catalog_item.restored`. No line is touched (lines are snapshots, S2-007).
- **List (AC3):** `organization_id`, `deleted_at IS NULL` unless `include_archived`; `cost_type`; `cost_code_id` → `cost_code_id IN descendant_ids(...)` when `include_descendants`; `q` → `search_text ILIKE %q%` OR `cost_code_id IN search_cost_code_ids(q)`. Sort `name`: `(lower(name), id)`; sort `cost_code`: join `cost_codes` → `(cost_codes.sort_key, lower(items.name), items.id)`. Keyset cursor via `encode_cursor`/`decode_cursor` (arity 2 or 3). `total_count` from the same filters.
- **`import_items`:** one SELECT for existing seed keys and active `(cost_code_id, lower(name))` pairs; match by `seed_key` → skipped `exists`/`archived`; name clash under the same code → skipped `name_taken`; cost code key not in `cost_code_ids_by_key` → skipped `cost_code_unavailable`; else bulk insert with `seed_key`, plus one `catalog_item.created` audit row each with `origin.audit_metadata()`.

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/catalog/items` | query `q`, `cost_type`, `cost_code_id`, `include_descendants`, `include_archived`, `sort`, `order`, `cursor`, `limit` | 200 `CatalogItemPage` | `require_any_permission(FINANCIALS_VIEW, CATALOG_MANAGE)` |
| `POST /api/v1/catalog/items` | `CatalogItemCreate` | 201 `CatalogItemOut` | `CATALOG_MANAGE` |
| `GET /api/v1/catalog/items/{id}` | | 200 `CatalogItemOut` | read |
| `PATCH /api/v1/catalog/items/{id}` | `CatalogItemUpdate` | 200 | `CATALOG_MANAGE` |
| `DELETE /api/v1/catalog/items/{id}` | | 204 archive | `CATALOG_MANAGE` |
| `POST /api/v1/catalog/items/{id}/restore` | | 200 | `CATALOG_MANAGE` |

**Frontend** (`features/catalog/items/`):
- `queries.ts`: `itemsInfiniteQuery(filters)` key `["org", orgId, "catalog", "items", filters]` (S1 `cursorPageParams`/`flattenPages`, `LoadMoreButton`); mutations invalidate `["org", orgId, "catalog", "items"]`.
- `ItemsPage.tsx` (replaces placeholder; keeps `CatalogSubNav`): filters in the URL (Zod-parsed inside the page): search (debounced 250 ms), cost type native `<select>` (fixed list labels in `costTypes.ts`), cost code (`CostCodePicker` from S2-002, `allowEmpty`), "Include archived" switch, sort select. Below `md` the filter panel collapses behind a "Filters" button (`aria-expanded`). Table at `md+` (TanStack Table: name, cost code, cost type, unit, unit cost via `formatMoney`, markup via `formatPercent` or "Estimate default"); cards below `md` (`min-h-11` tap targets). "Add item" only with `catalog.manage`.
- `ItemFormDialog.tsx` (RHF + Zod; full-screen Sheet below `md`, single column): name, `CostCodePicker`, cost type `<select>`, unit (text with a `<datalist>` of `sq ft, LF, ea, hr, CY, day`), `MoneyInput` unit cost, `PercentInput` default markup (empty allowed). Server `details` mapped to fields.
- `ItemRowActions.tsx`: Edit, Archive (confirm), Restore.
- Empty states (AC12): no items → "No catalog items yet" + "Add item" + `<LoadStarterSetSlot context="items" />`; no match → "No items match" + "Clear filters".
- `costTypes.ts`: `COST_TYPE_LABELS: Record<components["schemas"]["CostType"], string>` (also used by S2-007).

**Security and tenancy:** org from `TenantContext`; cost code validated through the cost-code service within the org (foreign → 404, never saved). Reads need `financials.view` or `catalog.manage`; writes `catalog.manage` (PM 403 on writes; Field/Client/Sub 403 everywhere). Prices never leave the builder app.

**Tests to write (mapped to ACs)** (`backend/tests/catalog/items/`):
| AC | Tests |
|---|---|
| AC1 | `test_items_api.py::test_create_item`, `::test_required_fields_and_lengths` |
| AC2 | `::test_unit_cost_rules` (`"1000"` → `"1000.00"`; `"1.005"`, `"-1"`, JSON `12.5`, 13 integer digits → 422 `body.unit_cost`), `::test_markup_rules` (`"999.99"` ok, `"1000"`, `"1.234"`, JSON number → 422; empty → null) |
| AC3 | `test_items_list.py`: each filter, division filter includes descendants, search by name and by cost code text, both sorts (cost code natural order), cursor pages complete, archived toggle |
| AC4 | `::test_price_change_audited` (old/new strings, actor); `::test_edit_does_not_touch_lines` (service-level: no write to `estimate_lines`; asserted by row snapshot once S2-006 is merged, otherwise by checking the update statement targets only `catalog_items`) |
| AC5 | `::test_archive_restore_soft`; `get_item_refs` still returns archived; `get_item_snapshots` omits it |
| AC6 | `::test_duplicate_active_name_same_code_422`, `::test_same_name_other_code_ok`, `::test_restore_duplicate_422` |
| AC7 | `::test_archived_cost_code_rejected`, `::test_archiving_code_keeps_items` (item still shows archived code ref) |
| AC8 | `test_items_permissions.py`: Owner/Office all; PM read 200, writes 403; Field/Client/Sub 403 on all six |
| AC9 | section `catalog_items.py`: resource `catalog_item` (api list/get/update/delete + `ApiAction(".../restore")`; service ops); `ScopedRoute("POST /api/v1/catalog/items", proof="tests/catalog/items/test_items_api.py::test_foreign_cost_code_404_nothing_saved")` |
| AC10 | `test_items_interface.py`: `search_items`, `get_item`, `get_item_snapshots`, `get_item_refs`, `import_items` (idempotent second run, `commit=False` rollback, audit source) |
| AC11, AC12 | FE `ItemsPage.test.tsx` (cards below md, filter toggle, empty and no-match states, starter slot), `ItemFormDialog.test.tsx` (string values, `inputMode="decimal"`, server field errors); manual 375 px check |

**Risks / open questions:** none beyond the shared ones; the cost-type taxable default lives in S2-006.

**Work split and order:** 1) backend-dev: migration, model, schemas, service, router, section, tests. 2) frontend-dev: `make gen-api`; queries, page, form, actions, labels, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (done).** Files: `backend/app/modules/catalog/items/{models,schemas,service,router}.py`, migration `backend/migrations/versions/20261216_bcf141f8ace9_catalog_items.py` (down_revision `8a2efd825f33`, add-only, downgrade tested), `backend/tests/tenancy/sections/catalog_items.py`, `backend/tests/catalog/items/{conftest,test_items_api,test_items_list,test_items_permissions,test_items_interface}.py`, regenerated `frontend/src/api/schema.d.ts`.
- Endpoints exactly as designed (`/api/v1/catalog/items`, tag `catalog`, functions `items_*`); list returns `CatalogItemPage{items,next_cursor,total_count}`.
- List search matches `search_text` (lower name) or the cost code's code/name; sorts use the cost code `sort_key` (COLLATE "C") joined from `cost_codes`; cursors arity 2 (name) or 3 (cost_code), parsed with `decode_cursor`/`cursor_uuid`; crafted cursors, NUL and overlong `q` give 422.
- Updates lock the row (`SELECT ... FOR UPDATE`); no-op edits write no audit row. Duplicate name: pre-check plus `IntegrityError` on `uq_catalog_items_active_name` mapped to 422 `duplicate_item` (field `body.name`); restore re-checks.
- Deviation 1: the design says `ItemImportResult.skipped` uses S2-002's `SkippedSeedRow`, but that class is fixed to `kind="cost_code"` and cost-code reasons. Items define their own `SkippedItemRow{kind="catalog_item", key, reason in exists|archived|cost_code_unavailable|name_taken}` in `items/schemas.py`. S2-012 must handle both row kinds.
- Deviation 2: `import_items` also skips (`cost_code_unavailable`) a cost code id that is archived or not in the organization, and takes a per-organization advisory lock so concurrent imports can't race.
- Deviation 3 (note for the orchestrator): the S2-002 migration `8a2efd825f33` has `down_revision = "a2b4c6d8e0f1"`, which does not exist on this branch (it comes from S2-005). To run tests locally I used a temporary no-op stub revision `a2b4c6d8e0f1` (child of `e5f1a2b3c4d6`) and deleted it before handoff. On this branch alone the Alembic chain is therefore broken (same as S2-002's own base); it resolves once S2-005 and S2-002 are merged in the right order. The Alembic head must be re-checked at merge (this migration's parent is `8a2efd825f33`).
- Money/percent: `MoneyInput`/`PercentInput` (strings only, no rounding), `NUMERIC(14,2)` / `NUMERIC(5,2)`; responses serialize with 2 decimals. Prices are never exposed outside builder-permission endpoints.

**Frontend (done).** Files in `frontend/src/features/catalog/items/`: `ItemsPage.tsx`, `ItemFormDialog.tsx`, `ItemRowActions.tsx`, `queries.ts`, `messages.ts`, `costTypes.ts` (`COST_TYPE_LABELS`, reusable by S2-007), `testData.ts`, tests. Also removed the `/catalog/items` row from `features/estimates/s2Placeholders.test.tsx` (the placeholder it checked is gone, as S2-002 did for cost codes).
- Filters live in the URL (`q`, `type`, `code`, `archived`, `sort`), parsed with Zod (bad values ignored); search debounced 250 ms; the cost code filter uses `CostCodePicker` with `allowEmpty` (a division includes its sub-codes through the API default). Below `md`: cards and a "Filters" button (`aria-expanded`) that collapses type, cost code, sort and "Include archived"; search stays visible. From `md`: table.
- Form is a Sheet (full width below `md`), `MoneyInput` and `PercentInput` keep strings; empty markup sends `null`; edit sends only changed fields. Server errors map to fields with plain wording (`duplicate_item` on name, `cost_code_archived` and 404 on cost code); a restore conflict shows a toast.
- Deviation: the table uses the shadcn `Table` components, not TanStack Table (sorting is server-side, no column state needed). Empty state renders `<LoadStarterSetSlot />` without props. 375 px not checked in a browser (jsdom only).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Backend, in Docker (project `hb-s2004`), with the temporary migration stub described above:
- `ruff check --extend-select RUF100 .`: clean. `ruff format --check .`: clean. `mypy app`: no issues (171 files).
- `pytest` (full suite): 2243 passed. Items + tenancy subset: 315 passed.
- `alembic upgrade head`, `downgrade -1`, `upgrade head`, `alembic check`: no drift (run on a scratch copy of the migrations with the stub).
- AC to test map: AC1 `test_items_api.py::test_create_item`, `::test_required_fields_and_lengths`; AC2 `::test_unit_cost_rules`, `::test_unit_cost_accepted_forms`, `::test_markup_rules`, `::test_markup_accepted_and_clearable`; AC3 `test_items_list.py` (filters, division, search, sorts, `test_cursor_pages_complete`, archived toggle, crafted cursors, bad query); AC4 `::test_price_change_audited`, `::test_edit_persists`, `::test_edit_does_not_touch_lines` (S2-006 not merged: asserts only the item's own row changes); AC5 `::test_archive_restore_soft` plus `test_items_interface.py::test_snapshots_and_refs`; AC6 `::test_duplicate_active_name_same_code_422`, `::test_same_name_other_code_ok`, `::test_restore_duplicate_422`; AC7 `::test_archived_cost_code_rejected`, `::test_archiving_code_keeps_items`; AC8 `test_items_permissions.py`; AC9 tenancy section `catalog_items.py` (resource `catalog_item`, scoped route proof `test_foreign_cost_code_404_nothing_saved`) and `::test_other_org_item_404`; AC10 `test_items_interface.py`.
- Frontend, in Docker: `npm run lint` clean, `npm run typecheck` clean, `npm test` 925 passed (92 files). AC11: `ItemsPage.test.tsx` (cards below md and collapsible filters, table with formatted money), `ItemFormDialog.test.tsx` (`inputmode="decimal"`). AC12: `ItemsPage.test.tsx` (empty state with Add item, "No items match" with Clear filters, PM sees no write actions), `ItemFormDialog.test.tsx` (fixed cost type list, string values, duplicate and archived-code field errors, changed-fields-only edit); also type filter, search, archived toggle with restore, archive confirm, error retry, load more.

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): APPROVE.** No blocking findings, 5 advisory. The items tests (77) pass on main's real Alembic chain (no stub needed). Advisory: A1 `import_items` rolls back the caller's transaction on a unique-violation race (use a savepoint or ON CONFLICT and skip as `name_taken`); A2 validate `ItemSeedRow` money and percent; A3 S2-007 should add the real "lines unchanged" assertion; A4 check that the `code` URL param is a UUID; A5 record the search-join deviation. See [S2-004-review-1.md](../reviews/S2-004-review-1.md).
