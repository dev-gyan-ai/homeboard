# Review: S2-004, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:\Code\hb-wt\S2-004` (uncommitted, based on main `506205c`) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest -q tests/catalog/items` (project `hb-s2004`) → 77 passed. This ran on the real Alembic chain from main (`e5f1a2b3c4d6` → `a2b4c6d8e0f1` → `8a2efd825f33` → `bcf141f8ace9`, a single head), so the stub described in Build notes deviation 3 is no longer needed. Full suites not rerun, as the orchestrator asked (developers reported backend 2243 passed and frontend 925 passed). |

## Scope reviewed
Backend: `catalog/items/{models,schemas,service,router}.py`, migration `20261216_bcf141f8ace9_catalog_items.py`, tenancy section `tests/tenancy/sections/catalog_items.py`, `tests/catalog/items/*`. Frontend: `features/catalog/items/*`, route `routes/_builder/catalog/items.tsx` (already gated by `RequirePermission anyOf CATALOG_AREA`), and the regenerated `schema.d.ts`.

## What was verified
- **Tenancy.** Every query filters on `ctx.organization_id`. The list also pins `CostCode.organization_id`. `_load` is org-scoped, so a foreign item returns 404 on get, patch, delete and restore (`test_other_org_item_404`). A foreign or unknown cost code goes through `require_active_cost_codes` and returns 404 with nothing saved (`test_foreign_cost_code_404_nothing_saved`, also the scoped-route proof). A foreign `cost_code_id` filter returns 404 through `descendant_ids`. The tenancy section registers list, get, update and delete plus the restore action for both the API and the service.
- **Permissions.** The router uses `require_any_permission(FINANCIALS_VIEW, CATALOG_MANAGE)` for reads and `require_permission(CATALOG_MANAGE)` for writes. The service checks again in every function, including `get_item_snapshots`, `get_item_refs` and `import_items`. Tests cover Owner and Office for everything, PM reads 200 and writes 403, Field, Client and Sub get 403 on all six endpoints, and the service-level re-check.
- **Money.** The table uses `NUMERIC(14,2)` and `NUMERIC(5,2)`, with CHECKs (>= 0, 0..999.99). Requests use `MoneyInput` and `PercentInput`, which accept strings only and never round. Responses use `Money` and `Percent` (2-decimal strings). Audit values are `f"{d:.2f}"` strings. No floats anywhere. The frontend keeps strings and never parses them (`formatMoney` and `formatPercent` for display only), and the form sends `inputMode="decimal"` strings.
- **Duplicate rule.** The pre-check compares case-insensitively on active rows, and an `IntegrityError` on `uq_catalog_items_active_name` maps to 422 `duplicate_item` on `body.name`. The rule applies on create, on a rename or a cost-code move, and on restore.
- **Audit.** `created`, `updated {changes}`, `archived` and `restored` are recorded with the actor. A no-op edit writes no row. Nothing is hard-deleted.
- **List.** Keyset paging uses `(lower(name), id)` or `(cost_codes.sort_key COLLATE "C", lower(name), id)`. The tuple comparison matches the ORDER BY in both directions. The cursor's arity is checked and its values parsed strictly. `include_descendants` uses `descendant_ids`, and `total_count` uses the same filters.
- **Migration.** Add-only, `down_revision = 8a2efd825f33`, and the indexes match the design. Downgrade drops everything cleanly.
- **`import_items`.** It takes a per-org `pg_advisory_xact_lock`. Unknown, archived or foreign codes are skipped as `cost_code_unavailable` (tested). `SkippedItemRow{kind="catalog_item"}` is a reasonable deviation (S2-002's `SkippedSeedRow` has a fixed kind), and S2-012 must handle both row kinds. A second run is idempotent, `commit=False` rolls back, and the audit `source` and `pack_*` metadata are tested.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/catalog/items/service.py:554` (`_flush_or_duplicate`, lines 150-157) | `import_items` calls `_flush_or_duplicate`, which runs `db.rollback()` on any `IntegrityError`. With `commit=False` (how S2-012 will call it), this rolls back the caller's whole transaction, including cost codes imported earlier in the same request. The advisory lock serializes imports but not a concurrent manual `create_item`. If a user creates "Stud" under the same code between the import's SELECT and its INSERT, the starter-set load fails with a confusing `duplicate_item` 422 and imports nothing. Atomicity is preserved, so this is not blocking. Suggest wrapping each insert in `db.begin_nested()` (savepoint) and turning a unique violation into a `name_taken` skip, or using `INSERT ... ON CONFLICT DO NOTHING`. |
| A2 | `backend/app/modules/catalog/items/schemas.py` (`ItemSeedRow.unit_cost`, `default_markup_pct`) | These are plain `Decimal` with no scale or range check. A pack value with 3 decimals would be silently rounded by NUMERIC, and a negative value or a markup over 999.99 would be a CHECK violation, which surfaces as a 500 and rolls everything back. Pack content is static and its keys are tested in S2-011, but validate here too (or reuse the `pricing._check_decimal` rules) so bad pack data fails loudly in tests rather than at runtime. |
| A3 | `backend/tests/catalog/items/test_items_api.py:201` | The docstring of `test_edit_does_not_touch_lines` says "checked by row snapshot", but the test only checks that another item's price is unchanged. This is acceptable while S2-006 is unmerged (the design allows it). S2-007 should add the real assertion that `estimate_lines` unit costs are unchanged after an item price edit, and the docstring should be corrected. |
| A4 | `frontend/src/features/catalog/items/ItemsPage.tsx:62` (`code` in `searchSchema`) | `code` is not checked to be a UUID, so a hand-edited URL (`?code=abc`) gets a 422 and shows the generic error state instead of being ignored like the other bad URL values. Use `z.string().uuid().optional().catch(undefined)`. |
| A5 | `backend/app/modules/catalog/items/service.py:224-230` | Note only, not a defect: the search joins `cost_codes` and matches the code or name directly (archived codes included, no 50-result cap), where the design said `search_cost_code_ids` (active codes only, capped). This is arguably more correct for a list that can include archived items. Record it as a deviation in the Build notes. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_create_item`, `test_required_fields_and_lengths`; FE `ItemFormDialog.test.tsx` |
| AC2 | yes | `test_unit_cost_rules` (parametrized, field `body.unit_cost`), `test_unit_cost_accepted_forms` (`"1000"` → `"1000.00"`), `test_markup_rules`, `test_markup_accepted_and_clearable` |
| AC3 | yes | `test_items_list.py`: type, division with descendants, name and code search, both sorts, natural code order, cursor pages complete, archived toggle, crafted cursors |
| AC4 | yes (partial for lines) | `test_edit_persists`, `test_price_change_audited` (old and new strings, actor); the line part is deferred to S2-007 (A3) |
| AC5 | yes | `test_archive_restore_soft`, `test_snapshots_and_refs` (snapshots omit archived items, refs include them) |
| AC6 | yes | `test_duplicate_active_name_same_code_422`, `test_same_name_other_code_ok`, `test_restore_duplicate_422` |
| AC7 | yes | `test_archived_cost_code_rejected` (create and edit), `test_archiving_code_keeps_items` |
| AC8 | yes | `test_items_permissions.py` (API and service); FE: PM sees no write actions; route gated by `RequirePermission` |
| AC9 | yes | tenancy section `catalog_item` (API and service ops plus restore), scoped-route proof, `test_other_org_item_404` |
| AC10 | yes | `test_items_interface.py`: search, get, snapshots, refs, import (idempotent, skips, foreign or archived code, `commit=False`, permission) |
| AC11 | yes (jsdom) | `ItemsPage.test.tsx` (cards below md, `aria-expanded` filter toggle, `min-h-11`), `ItemFormDialog.test.tsx` (`inputmode="decimal"`); no manual 375 px browser check was done |
| AC12 | yes | `ItemsPage.test.tsx` (empty state with Add item and starter slot, "No items match" with Clear filters), fixed cost type list in `ItemFormDialog.test.tsx` |
