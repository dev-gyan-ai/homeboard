# Review: S2-007, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S2-007-add-lines-from-catalog`, uncommitted changes on top of 0bf1b84 (S2-006) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose -p hb-s2007 run --rm api pytest tests/estimates/catalog_lines tests/tenancy` -> 294 passed (exit 0); `docker compose -p hb-s2007 run --rm web` vitest on `catalog-picker` + `CatalogSlots.test.tsx` -> 20 passed; `npm run typecheck` and `npm run lint` clean |

Scope reviewed: `backend/app/modules/estimates/catalog_lines/{schemas,service,router}.py`, `backend/tests/estimates/catalog_lines/*`, `backend/tests/tenancy/sections/estimates_catalog_lines.py`, `frontend/src/features/estimates/catalog-picker/*`, `editor/slots/{CatalogPickerSlot,LineCatalogInfoSlot}.tsx`, `CatalogSlots.test.tsx`, regenerated `schema.d.ts`. Also read the S2-006 helpers used (`begin_sheet_edit`, `ensure_group`, `insert_lines`, `finish_sheet_edit`, `_finish_unchanged`, `_load_visible`) and S2-004's `get_item_snapshots` / `get_item_refs`.

What was verified:
- **Write protocol:** add and apply both go through `begin_sheet_edit` (permission, `SELECT ... FOR UPDATE`, Draft-only 409 `estimate_locked`, `base_version` 409 `estimate_stale`) and `finish_sheet_edit` (one `lock_version` bump, `refresh_totals`, one audit row with grand total old/new, one commit). Everything runs inside `_rollback_on_error`, so a 404 item, a 422 archived cost code or a line-limit error rolls back the new group as well (tested). Apply with an unchanged price uses `_finish_unchanged` (no bump, no audit).
- **Tenancy:** items are read only through `catalog.items.service` (`organization_id == ctx.organization_id`); foreign, unknown and archived ids are absent and give 404 naming `body.items[i].catalog_item_id` before any write. Estimate and line ids are org-scoped (`lock_estimate_for_update`, `_estimate_id_of_line`, `_line_in_estimate`, `_load_visible` with `visible_estimates_clause`). Group id is checked against this estimate under the lock. Scoped-route proofs and the `estimate_line_catalog` resource are registered.
- **Layering:** no import of catalog models in the service; same-module S2-006 helpers only.
- **Money:** `unit_cost` copied as `Decimal` from NUMERIC(14,2); `price_differs` is a server-side `Decimal` compare; audit strings via `f"{d:.2f}"` on Decimal; quantities use `QuantityInput` (string only, <=3 decimals, no sign/exponent/non-ASCII digits). Frontend never computes money; `formatMoney` on server strings only. Item limits (name 160, unit 20) fit the line limits (description 300, unit 20).
- **Permissions:** add/apply need `estimates.manage` (router) plus `financials.view` (service `_require_write`); sources need `financials.view`. Office: 200 sources, 403 writes; Field/Client/Sub 403; anonymous 401 (tested). Catalog cost is only fetched/shown with `financials.view` (FE test asserts no request without it).
- **Validation:** 1..50 items, quantity strings, NUL in group name, group_id + new_group_name together -> 422 (tested).
- **Frontend:** generated client only, no `any`, no float math, 44 px rows/buttons/selects (`min-h-11`/`h-11`), full-width sheet below `md`, sticky header and footer; sources query key sits under the estimate detail key, so `enqueueSheetMutation` refreshes it after every sheet change.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/tests/estimates/catalog_lines/test_price_hint.py:58` | `assert unchanged["totals"] == hand["totals"] or True` is always true. Remove it or assert something real (e.g., the sheet's `grand_total` is unchanged after the catalog price edit, which is the "no automatic update" claim for totals). |
| A2 | `backend/tests/estimates/catalog_lines/test_from_catalog.py:288` | Comment says "B's group id in A's estimate" but the test sends `uuid4()`. Use a real group of org B (or of another estimate in org A) so the foreign-group path is actually proven. The service path is correct (`_group_in_estimate` filters by org and estimate). |
| A3 | `frontend/src/features/estimates/catalog-picker/CatalogPickerSheet.tsx:114` | Selections persist across search/filter changes but are only rendered when the item is in the current result list. An invalid quantity on a now-hidden item disables "Add N items" with no visible reason, and the user can't deselect it without clearing the search. Consider a "N selected" summary (or keep selected items pinned at the top) with their quantity inputs. |
| A4 | `frontend/src/features/estimates/catalog-picker/CatalogPickerSheet.tsx:184` | `<LoadStarterSetSlot />` is rendered without `context="catalog_picker"` (S2-001 stub takes no props). Flag for S2-012 so the starter-set action for Owner/Office (AC9) is wired once that ticket lands. |
| A5 | Ticket AC8 | Layout at 375 px is asserted through classes only (`w-full`, `sticky`, `min-h-11`); no real-browser check for horizontal scroll. Cover in the S2-014 demo E2E at a 375 px viewport. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_from_catalog.py::test_adds_lines_copying_item_values` (incl. NULL markup inheriting global), `::test_new_group_and_existing_group`; FE search/filter/selection/group tests |
| AC2 | yes | `::test_snapshot_survives_item_edit_and_archive`; FE "From catalog: <name> (archived)" |
| AC3 | yes | `test_price_hint.py::test_price_hint_and_apply` (hint, only unit cost changes, totals, audit, version bump), `::test_apply_on_archived_item_409`, `::test_apply_stale_base_version_409`; FE hint/update/no-update-when-read-only. See A1 for one dead assertion |
| AC4 | yes | `::test_cost_type_copied_and_taxable_default`; FE label on catalog lines, none on hand-typed |
| AC5 | yes | `::test_twenty_items_in_order_one_save` (order, lock_version 1 -> 2, one audit row), `::test_one_invalid_none_added`, `::test_over_fifty_items_and_empty_422`, `::test_archived_cost_code_422_nothing_added` |
| AC6 | yes | `test_permissions.py` (Owner/PM 200; Office 200 sources, 403 writes; Field/Client/Sub 403; 401); FE button hidden when read-only, no sources request without `financials.view` |
| AC7 | yes | `::test_foreign_item_or_estimate_404_nothing_saved`, `test_permissions.py::test_sources_foreign_estimate_404`, `::test_apply_foreign_line_404`; tenancy section (2 ScopedRoutes, resource `estimate_line_catalog`). See A2 |
| AC8 | partly | FE class-level assertions; no 375 px browser check (A5) |
| AC9 | yes | `::test_add_to_sent_409`; FE empty catalog (link to `/catalog/items`) and "No items match". Starter-set action pending S2-012 (A4) |
