# S2-007: Add estimate lines from the cost catalog

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | S |
| Dependencies | S2-001, S2-004, S2-006 |
| Branch | `ticket/S2-007-add-lines-from-catalog` |

---

## User story
As a **project manager**, I want **to search the catalog and add items to an estimate in a couple of taps**, so that **I price from our standard costs instead of retyping them**.

## Context
Catalog items (S2-004) carry cost code, cost type, unit, unit cost and default markup. The estimate editor (S2-006) has an empty slot for a catalog picker. This ticket fills it. A line created from an item **copies** the item's values at that moment (snapshot) and keeps a reference to the item, so later catalog price changes never silently change an estimate. This supports the "build a kitchen estimate in under 15 minutes" demo.

## Acceptance criteria
- [ ] AC1: Given a Draft estimate and a user with `estimates.manage`, when they open "Add from catalog", then they can search active items by name or cost code, filter by cost type, and select one or several; confirming adds one line per item to the chosen group (or a new group) with quantity `1` (editable before adding), copying description (item name), cost code, unit, unit cost and default markup % (empty stays empty, inheriting the estimate's global markup).
- [ ] AC2: Snapshot: after a line is created, changing or archiving the catalog item does not change the line's description, unit, unit cost or markup; the line still shows which item it came from (item name, with a note if the item was archived).
- [ ] AC3: Optional "price changed" hint: when a line's source item now has a different unit cost than the line, the line shows a small "Catalog price is now X" hint (2 decimals) and an "Update to catalog price" action for Owner and Project Manager; using it updates only that line, recomputes totals and writes an audit-log entry. No automatic updates ever happen.
- [ ] AC4: Cost type is shown as a small label on each line (from the item) and is kept on the line for later reporting; lines typed by hand have no cost type.
- [ ] AC5: Quantity at add time follows S2-001 rules (up to 3 decimals, not negative); adding 20 items at once creates 20 lines in the order chosen, in one save, and all-or-nothing (if one fails validation none are added).
- [ ] AC6: Permissions: Owner and Project Manager can add from the catalog; Office can open the editor read-only and cannot add; Field, Client and Sub get 403. The picker reads items through the catalog service, so a user who can edit estimates but lacks catalog read access cannot occur (both need `financials.view`).
- [ ] AC7: Tenancy: an item from another organization cannot be added (404, nothing saved); the picker never lists another organization's items. The new add-from-catalog route has a scoped-route isolation proof test.
- [ ] AC8: Mobile: at 375 px the picker is a full-screen sheet with a sticky search field, items as 44 px rows with a checkbox, a sticky "Add N items" button, and no horizontal scroll.
- [ ] AC9: Edge cases: an empty catalog shows "Your catalog is empty" with a link to the Items screen (or to the starter-set action for Owner/Office once S2-012 is merged); no search match shows "No items match"; adding to a non-Draft estimate is rejected (409).

## Out of scope
- Creating catalog items from inside the picker, bulk price updates across estimates, assemblies or bundles, vendor price lookups.

## Dependencies
- **Depends on:** S2-001, S2-004 (catalog service interface), S2-006 (lines and the picker slot).
- **Blocks:** S2-014.
- **Can be built in parallel with:** S2-008, S2-009, S2-010, S2-011, S2-012, S2-013. Architect confirmed: the line columns it needs (`catalog_item_id`, `cost_type`) are created by S2-006, and this ticket only adds its own sub-router, service and two slot files, so no file is shared with the other parallel tickets.

---

## Technical approach
*(cto-architect)*

Ownership: `docs/architecture/sprint2-estimates-layout.md`. Owns `backend/app/modules/estimates/catalog_lines/*`, `tests/tenancy/sections/estimates_catalog_lines.py`, `backend/tests/estimates/catalog_lines/`, `frontend/src/features/estimates/catalog-picker/*`, `editor/slots/CatalogPickerSlot.tsx`, `editor/slots/LineCatalogInfoSlot.tsx`.

**Data / migrations:** none (columns exist from S2-006).

**Backend** (`estimates/catalog_lines/`, tag `estimates`, function names prefixed `catalog_lines_`). Uses S2-006's same-module helpers (`begin_sheet_edit`, `ensure_group`, `insert_lines`, `finish_sheet_edit`, `default_taxable`) and S2-004's `catalog.items.service` (never the items table).

*Schemas*
- `CatalogLineItemIn{catalog_item_id: UUID, quantity: QuantityInput = "1"}`.
- `AddFromCatalogIn{group_id: UUID | None, new_group_name: str 1..120 | None, items: list[CatalogLineItemIn] (1..50, unique ids not required: the same item twice gives two lines), base_version: int | None}`; exactly one of `group_id`/`new_group_name`, or neither (→ "General").
- `LineCatalogSourceOut{line_id, catalog_item_id, item_name, item_archived: bool, catalog_unit_cost: Money, price_differs: bool}`.

*Service*
```python
async def add_lines_from_catalog(db, ctx, estimate_id: UUID, data: AddFromCatalogIn) -> EstimateSheetOut
async def list_catalog_sources(db, ctx, estimate_id: UUID) -> list[LineCatalogSourceOut]       # FINANCIALS_VIEW
async def apply_catalog_price(db, ctx, line_id: UUID, data: BaseVersionIn) -> EstimateSheetOut
```
- **Add (AC1, AC4, AC5):** `begin_sheet_edit` (403/404/409 rules from S2-006) → `catalog.items.service.get_item_snapshots(db, ctx, ids)`; any id missing (foreign, unknown or archived) → `NotFoundError` 404 naming `body.items[i].catalog_item_id`, nothing saved (all-or-nothing, one transaction). Each line copies `description = item.name`, `cost_code_id`, `unit`, `unit_cost`, `markup_pct = item.default_markup_pct` (NULL stays NULL → inherits global), `cost_type`, `catalog_item_id`, `quantity` from the request, `line_type = standard`, `is_taxable = default_taxable(cost_type)`. The item's cost code is re-checked with `require_active_cost_codes` (an active item under an archived code → 422 `cost_code_archived`, nothing added). Lines are appended in request order via `insert_lines`; one `finish_sheet_edit(op="line.add_from_catalog", details={"items": [...ids], "count": n})`.
- **Sources (AC2, AC3):** lines with `catalog_item_id` on this estimate (visibility via `visible_estimates_clause`), `catalog.items.service.get_item_refs` (includes archived; foreign absent → no entry). `price_differs = ref.unit_cost != line.unit_cost` (Decimal compare on the server).
- **Apply catalog price (AC3):** line loaded in org → `begin_sheet_edit` → item ref must exist and be **active** (archived → 409 `item_archived` "This catalog item is archived"); set `unit_cost = ref.unit_cost` only (description, markup untouched); `finish_sheet_edit(op="line.apply_catalog_price", details={"line_id", "unit_cost": [old, new]})` (audit with the new grand total).

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `POST /api/v1/estimates/{id}/lines/from-catalog` | `AddFromCatalogIn` | 200 `EstimateSheetOut`; 404; 409; 422 | `ESTIMATES_MANAGE` |
| `GET /api/v1/estimates/{id}/catalog-sources` | | 200 `list[LineCatalogSourceOut]` | `FINANCIALS_VIEW` |
| `POST /api/v1/estimate-lines/{id}/apply-catalog-price` | `BaseVersionIn` | 200 `EstimateSheetOut` | `ESTIMATES_MANAGE` |

The picker lists items with S2-004's `GET /api/v1/catalog/items` (active only), which needs `financials.view`, the same as estimate read (AC6).

**Frontend**
- `features/estimates/catalog-picker/CatalogPickerSheet.tsx` (generic, reusable by S5-010 change orders): props (the reuse contract for S5-010, also in the layout doc) `{open: boolean; onOpenChange(open): void; groups: ReadonlyArray<{id: string; name: string}>; allowNewGroup?: boolean (default true); confirmLabel?: (count: number) => string; onConfirm(selection: {groupId: string | null; newGroupName: string | null; items: ReadonlyArray<{catalogItemId: string; quantity: string}>}): Promise<void>}`. With `groups=[]` and `allowNewGroup=false` the group picker is hidden (change orders). If `onConfirm` rejects, the sheet stays open and shows the error. The sheet never computes prices. Full-screen shadcn `Sheet` below `md` (side sheet at `md+`): sticky search input (debounced 250 ms) + cost type `<select>`; `useInfiniteQuery` over `GET /catalog/items` (key `["org", orgId, "catalog", "items", {q, costType, active: true}]`); rows `min-h-11` with a `checkbox`, name, code, unit, `formatMoney(unit_cost)`; selected items show a `QuantityInput` (default `"1"`). Sticky footer: group `<select>` (existing groups or "New group…" with a name input) and "Add N items" (disabled while saving). Empty catalog → "Your catalog is empty" with a link to `/catalog/items` and `<LoadStarterSetSlot context="catalog_picker" />`; no match → "No items match".
- `editor/slots/CatalogPickerSlot.tsx` (`{estimateId; groups; editable}`): renders an "Add from catalog" button only when `editable`; calls `POST …/lines/from-catalog` through S2-006's exported `enqueueSheetMutation(estimateId, (baseVersion) => …)`, so it joins the editor's serialised queue and cache update without editing S2-006 files.
- `editor/slots/LineCatalogInfoSlot.tsx` (`{estimateId; line; editable}`): uses `catalogSourcesQuery(estimateId)` (key `["org", orgId, "estimates", estimateId, "catalog-sources"]`, invalidated with the sheet). If the line has a source: a small "From catalog: <item name>" (+ "(archived)") and the cost-type label (`COST_TYPE_LABELS` from S2-004); if `price_differs`: "Catalog price is now $X" and, when `editable`, an "Update to catalog price" button. Lines typed by hand show nothing.

**Security and tenancy:** items are read only through the catalog service scoped to `ctx.organization_id` (foreign item → 404, nothing saved, AC7); estimate and line ids go through S2-006's `begin_sheet_edit`. Write needs `estimates.manage` + `financials.view`; Office 403; Field/Client/Sub 403. Every change is audited with the new grand total.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/catalog_lines/`):
| AC | Tests |
|---|---|
| AC1 | `test_from_catalog.py::test_adds_lines_copying_item_values` (description, cost code, unit, unit cost, markup incl. NULL inheriting), `::test_new_group_and_existing_group` |
| AC2 | `::test_snapshot_survives_item_edit_and_archive` (edit item price/name, archive it: line unchanged; sources show item name + archived) |
| AC3 | `::test_price_hint_and_apply` (hint `price_differs`, apply updates only unit cost, totals recomputed, audit row); `::test_apply_on_archived_item_409`; `::test_no_automatic_update` |
| AC4 | `::test_cost_type_copied_and_taxable_default` (material → taxable; labor/subcontractor → not) |
| AC5 | `::test_twenty_items_in_order_one_save`; `::test_one_invalid_none_added` (bad quantity or foreign item → nothing added, lock_version unchanged) |
| AC6 | `test_permissions.py`: Owner/PM 200; Office 403 on add/apply, 200 on sources; Field/Client/Sub 403 |
| AC7 | section `estimates_catalog_lines.py`: `ScopedRoute("POST /api/v1/estimates/{id}/lines/from-catalog", proof="tests/estimates/catalog_lines/test_from_catalog.py::test_foreign_item_or_estimate_404_nothing_saved")`; `ScopedRoute("GET /api/v1/estimates/{id}/catalog-sources", proof="…::test_sources_foreign_estimate_404")`; `ApiAction("POST /api/v1/estimate-lines/{id}/apply-catalog-price", lambda: {})` registered on a resource `estimate_line_catalog` (table `estimate_lines`, create = a catalog line via the service) |
| AC8 | FE `CatalogPickerSheet.test.tsx` (full-screen below md, sticky search and footer, 44 px rows, "Add 3 items" count, quantity strings; `groups=[]` + `allowNewGroup=false` hides the group picker; rejected `onConfirm` keeps the sheet open) |
| AC9 | FE empty and no-match states; backend `::test_add_to_sent_409` |

**Risks / open questions:**
- Relies on S2-006 exporting `enqueueSheetMutation` (specified in S2-006). The same helper is used by the "Update to catalog price" button.

**Work split and order:** 1) backend-dev: schemas, service, router, section, tests. 2) frontend-dev: `make gen-api`; picker sheet, two slots, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (S2-007, done).** No migration. Files: `backend/app/modules/estimates/catalog_lines/{schemas,service,router}.py`, `backend/tests/tenancy/sections/estimates_catalog_lines.py`, `backend/tests/estimates/catalog_lines/{conftest,kit,test_from_catalog,test_price_hint,test_permissions}.py`, regenerated `frontend/src/api/schema.d.ts`.
- `POST /api/v1/estimates/{estimate_id}/lines/from-catalog` (`estimates.manage`), `GET /api/v1/estimates/{estimate_id}/catalog-sources` (`financials.view`), `POST /api/v1/estimate-lines/{line_id}/apply-catalog-price` (`estimates.manage`). Operation ids: `catalog_lines_add`, `catalog_lines_sources`, `catalog_lines_apply_price`.
- Add: `begin_sheet_edit` -> `catalog.items.service.get_item_snapshots` (unknown, foreign or archived id -> 404 with `details[0].field = body.items[i].catalog_item_id`) -> `ensure_group` -> `insert_lines` (cost code re-checked there: archived -> 422 `cost_code_archived`) -> `finish_sheet_edit(op="line.add_from_catalog", details: group_id, items, line_ids, count)`. All in one transaction; a failure rolls everything back (including a new group).
- Apply price: only `unit_cost` changes; archived item -> 409 `item_archived`; line without a catalog item -> 422 `no_catalog_item`; item price equal to line price -> 200, no version bump, no audit row. Audit op `line.apply_catalog_price` with `unit_cost: [old, new]`.
- Deviation: the ticket's path parameter name `{id}` is `{estimate_id}` / `{line_id}` to match S2-006's routes. The section registers resource `estimate_line_catalog` (table `estimate_lines`) with the apply action and a service `get` (sources).
- Uses S2-006 same-module private helpers (`_rollback_on_error`, `_require_write`, `_load_visible`, `_estimate_id_of_line`, `_line_in_estimate`, `_finish_unchanged`) from `lines.service`; no S2-006 file was edited.
- Review round 1 fixes: removed the always-true `or True` assertion (totals now really compared); the foreign-group case now uses a real group created on the other org's estimate and asserts 404 with nothing saved.
- `quantity` defaults to `"1.000"` when omitted; `new_group_name` uses S2-006's `GroupName` (1..120, single line, no control characters).

**Frontend (S2-007, done).** Files: `frontend/src/features/estimates/catalog-picker/{CatalogPickerSheet.tsx,sources.ts,errors.ts}` (+ `CatalogPickerSheet.test.tsx`), `editor/slots/{CatalogPickerSlot,LineCatalogInfoSlot}.tsx` (+ `CatalogSlots.test.tsx`). No S2-006 file edited.
- `CatalogPickerSheet` follows the layout-doc contract (`groups`, `allowNewGroup`, `confirmLabel`, `onConfirm`) plus one optional prop, `errorMessage(err)`, so the caller maps its own errors to plain wording. It reuses S2-004's `itemsInfiniteQuery` (active items only, debounced 250 ms search, cost type select, Load more). Quantities are strings validated with `quantityInputError`; the Add button is disabled for an invalid quantity or more than 50 items. Never computes prices.
- `CatalogPickerSlot` posts through `useEnqueueSheetMutation` (queue, `base_version`, cache update). `LineCatalogInfoSlot` reads `catalogSourcesQuery` (key under the estimate detail key, refreshed with every sheet change) only with `financials.view`; the update button needs `editable` and a non-archived item.
- Deviation: `<LoadStarterSetSlot />` is rendered without the `context` prop because S2-001's stub takes no props (S2-012 owns it). Group `<select>` offers existing groups plus "New group…"; a blank new-group name means the server's "General".
- Review A3 fix: when any selected item has an invalid quantity (even if hidden by a search) the footer shows why "Add" is disabled, and a "Clear selection" button appears whenever something is selected (test added).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Backend (docker, project hb-s2007): `ruff check --extend-select RUF100 .`, `ruff format --check .`, `mypy app`, `mypy --explicit-package-bases -p tests.tenancy` all clean. `pytest tests/estimates/catalog_lines tests/tenancy`: 24 catalog-lines tests pass. Full backend suite: 2554 passed (42 min). `npm run gen:api` run (schema.d.ts +350 lines).

| AC | Tests (backend/tests/estimates/catalog_lines/) |
|---|---|
| AC1 | `test_from_catalog.py::test_adds_lines_copying_item_values`, `::test_new_group_and_existing_group` |
| AC2 | `::test_snapshot_survives_item_edit_and_archive` |
| AC3 | `test_price_hint.py::test_price_hint_and_apply` (hint, apply, totals, audit, no automatic update), `::test_apply_on_archived_item_409`, `::test_apply_on_hand_typed_line_422`, `::test_apply_stale_base_version_409` |
| AC4 | `test_from_catalog.py::test_cost_type_copied_and_taxable_default` |
| AC5 | `::test_twenty_items_in_order_one_save`, `::test_one_invalid_none_added`, `::test_over_fifty_items_and_empty_422`, `::test_archived_cost_code_422_nothing_added`, `::test_stale_base_version_409` |
| AC6 | `test_permissions.py` (Owner/PM 200; Office 403 on writes, 200 on sources; Field/Client/Sub 403; 401) |
| AC7 | `test_from_catalog.py::test_foreign_item_or_estimate_404_nothing_saved`, `test_permissions.py::test_sources_foreign_estimate_404`, `::test_apply_foreign_line_404`; tenancy section `estimates_catalog_lines.py` (ScopedRoute x2, resource `estimate_line_catalog`) |
| AC9 | `test_from_catalog.py::test_add_to_sent_409` (empty and no-match states are frontend) |

Frontend (docker, project hb-s2007): `npm run lint`, `typecheck`, `format:check` clean. New tests: 20 (`CatalogPickerSheet.test.tsx` 10, `CatalogSlots.test.tsx` 10). Full `npm test`: 986 passed, 1 unrelated flaky failure under load (`ProjectPeopleSection.test.tsx`), which passes when rerun alone.

| AC | Tests |
|---|---|
| AC1 | `CatalogPickerSheet.test.tsx`: search and cost type filter via API; selection order and quantity strings; new group name; `CatalogSlots.test.tsx`: add posts with `base_version` and refreshes the sheet |
| AC2 | `CatalogSlots.test.tsx`: shows "From catalog: <name>" and "(archived)" |
| AC3 | `CatalogSlots.test.tsx`: hint "Catalog price is now $21.50", update posts once with `base_version` and clears the hint, 409 archived gives plain toast, no update button when read-only or archived, no hint for equal price |
| AC4 | `CatalogSlots.test.tsx`: cost type label on catalog lines, nothing on hand-typed lines |
| AC5 | `CatalogPickerSheet.test.tsx`: invalid quantity disables Add; rejected `onConfirm` keeps the sheet open with the error; `CatalogSlots.test.tsx`: 404 item gone shows plain wording |
| AC6 | `CatalogSlots.test.tsx`: button hidden when read-only; no sources request or catalog info without `financials.view` |
| AC8 | `CatalogPickerSheet.test.tsx`: full-width sheet (`w-full`), sticky search and footer, `min-h-11` rows, "Add N items" count, `groups=[]` + `allowNewGroup=false` hides the group picker. Not checked in a real browser at 375 px |
| AC9 | `CatalogPickerSheet.test.tsx`: "Your catalog is empty" with link to `/catalog/items`; "No items match" |

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): APPROVE.** No blocking findings, 5 advisories. Full report: [docs/reviews/S2-007-review-1.md](../reviews/S2-007-review-1.md). The sheet write protocol, all-or-nothing rollback, tenancy (foreign item, estimate or line gives 404), permissions, Decimal money and quantity validation are all verified; 294 backend tests (catalog_lines plus tenancy) and 20 frontend tests pass, and typecheck and lint are clean. Advisories: A1 dead `or True` assertion in `test_price_hint.py:58`; A2 the "foreign group" case sends `uuid4()` rather than a real group from another org; A3 picker selections hidden by a search can block "Add" with no visible reason; A4 `LoadStarterSetSlot` has no context yet (S2-012); A5 no 375 px real-browser check (cover in the S2-014 E2E).
