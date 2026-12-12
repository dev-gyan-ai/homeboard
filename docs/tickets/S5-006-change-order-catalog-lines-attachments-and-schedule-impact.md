# S5-006: Change orders: catalog lines, attachments and schedule impact

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10 Change orders |
| Size | M |
| Dependencies | S5-005, S2 catalog, S1-011 files, S4 schedule |
| Branch | `ticket/S5-006-change-order-catalog-lines-attachments-and-schedule-impact` |

---

## User story
As a **project manager**, I want **to pick lines from my cost catalog, attach photos or drawings, and say how many days the change adds and which schedule item it affects**, so that **the change order is quick to write, backed up by documents, and the schedule stays honest**.

## Context
M10: "line items (from the catalog or ad hoc), attachments, schedule impact (days)", and on approval "optionally extend the linked schedule item" (applied by S5-012). **Interfaces assumed:** S2 `catalog.service.search_items(ctx, query)` returning name, cost code, unit, unit cost, default markup; S1 files service for attaching existing project files or uploading new ones (S1-011) and the attachment link (`Attachment(file_id, attachable_type, attachable_id)`, spec §6); S4 `schedule.service.list_items_for_picker(ctx, project_id)` (internal view, all items) for the linked item. Catalog values are **copied** onto the line when picked (later catalog edits never change an existing change order).

## Acceptance criteria
- [ ] AC1: Given a draft change order, when the user searches the catalog by name or cost code and picks an item, then a line is added with description, cost code, unit, unit cost and markup copied from the item, quantity defaulting to 1, and price calculated with the S5-005 rule. All values stay editable on the line.
- [ ] AC2: Given a line created from the catalog, when the catalog item's cost changes afterwards, then the existing change order line keeps its copied values (test). A catalog item archived later still displays on old lines.
- [ ] AC3: Given the catalog search, then results are limited to the user's organization, return at most 20 matches, and an empty search shows recent or common items; with no catalog items it shows "Your catalog is empty. Add a line manually." and the manual line option still works.
- [ ] AC4: Given a draft, when the user attaches files (photos, PDFs, drawings: choose existing project files or upload new ones), then they are listed on the change order with name and thumbnail, can be removed from the change order without deleting the project file, and are limited to 20 attachments per change order. Uploads follow the S1-011 limits and blocked types.
- [ ] AC5: Given attachments, then they are **internal by default**; a per-attachment "Show to client" toggle (default off) controls whether the client can see it on the change order. Turning it on writes an audit entry. A file shared this way is served to the client only through the change order's own client route and only while the change order is pending or decided (not while Draft).
- [ ] AC6: Given the **schedule impact**, then the user can enter whole days (0 to 365; default 0) and optionally pick the schedule item that will be extended (from the project's items); a pick with 0 days is allowed but flagged "No days to add". A schedule item of another project or organization is rejected (404, nothing saved).
- [ ] AC7: Given the schedule impact days, then they are shown to the client as plain text ("This change adds N working days") but the linked schedule item's internal details are never sent to the client, only its public title if that item is shared with clients (S4 flag), else just the days.
- [ ] AC8: Given a draft, then the user can set two approval-time options: "Create an invoice draft when approved" (default off) and "Extend the linked schedule item when approved" (default on only if a linked item and days above 0 exist). They are stored, shown on the detail screen to the builder only, and read later by S5-012.
- [ ] AC9: Permissions and tenancy: Owner and Project Manager only (403 for others, Office read-only on the detail); catalog items, files and schedule items of another organization or project cannot be used (404 or 422, nothing saved); the new tables are registered in the tenant-isolation registry (`change_orders_lines.py`) with isolation tests.
- [ ] AC10: Audit: adding or removing a line, changing a line's price and changing the two approval options write audit-log entries (financial change).
- [ ] AC11: Mobile: the catalog picker opens as a full-screen sheet at 375 px with search, 44 px rows and a "Done" action; attachments can be added from the phone camera.
- [ ] AC12: Edge cases: adding the same catalog item twice creates two lines; an attachment that is removed from the project's files shows "File removed" on the change order; a change order with attachments but no lines is still a draft until S5-007's checks.

## Out of scope
- Applying the schedule extension or invoice flag (S5-012); signed PDFs of the change order (S5-011).
- Editing the catalog, creating catalog items from a line ("save to catalog"); attachments on lines.

## Dependencies
- **Depends on:** S5-005, S2 (catalog), S1-011/S1-012 (files), S4 (schedule item picker).
- **Blocks:** S5-007 (the send step freezes schedule days and attachments), S5-012.
- **Can be built in parallel with:** the budget track (S5-003, S5-004) and the portal track (S5-002, S5-008 to S5-010). Not with the rest of the change-order chain.

---

## Technical approach
*(cto-architect)*

Owns: the `CHANGE_ORDER` member of `files.service_attachments.AttachmentParent` (one line) and its CHECK migration, `change_orders/catalog_lines/**`, `change_orders/attachments/**`, `change_orders/options/**`, section `change_orders_lines.py`, seeder `seeders/change_order_attachments.py`, and the four slot files handed over by S5-005 (`CatalogLineSlot`, `AttachmentsSlot`, `ScheduleImpactSlot`, `ApprovalOptionsSlot`). All `change_orders` columns already exist (S5-005). Every write uses S5-005's `lock_change_order(require_status={draft})` and ends with `finish_draft_edit` (totals, `lock_version`, audit, one commit).

### Data (one add-only migration `…_change_order_attachments`)
1. **Reuse the S4-011 generic attachments.** `files.service_attachments.AttachmentParent` gains `CHANGE_ORDER = "change_order"` (one line in `files/service_attachments.py`, owned by S4-011 and merged before this ticket; the only edit to an S4 file) and the migration replaces the `file_attachments` parent-type CHECK with one that also allows `'change_order'` (drop and re-create the constraint; add-only in effect, existing rows valid).
2. **Per-attachment client flag** (AC5 needs a toggle per file, while S4's rule makes attachments visible exactly when their parent is shared, and a change order has no share flag):

| Table | Columns | Indexes |
|---|---|---|
| `change_order_attachment_flags` | `organization_id FK`, `change_order_id FK change_orders`, `file_id UUID FK project_files`, `visible_to_client bool NOT NULL default false`, `file_name_snapshot varchar(255) NOT NULL`, `updated_by_user_id`, `updated_at` | PK `(organization_id, change_order_id, file_id)` |
A row is written when a file is attached (flag off) and kept after detaching (history; ignored unless the file is attached again). Detaching uses S4's `detach_file` (the project file is untouched).

### Backend
**Catalog lines (`catalog_lines/service.py`):**
```python
async def add_catalog_lines(db, ctx, co_id, data: CatalogLinesIn) -> ChangeOrderDetailOut   # CHANGE_ORDERS_MANAGE
# CatalogLinesIn{items: list[{catalog_item_id: UUID, quantity: QuantityInput}] (1..20; duplicates allowed → one line each), base_version?}
#   matches the S2-007 CatalogPickerSheet onConfirm payload (items with quantity strings; groupId/newGroupName ignored)
```
`catalog.items.service.get_item_snapshots(db, ctx, ids)` (S2-004); any missing or foreign id → 422 `catalog_item_invalid` and nothing saved. Values are **copied**: description = item name, `cost_code_id`, `unit`, `unit_cost`, `markup_pct`, the chosen quantity, `source="catalog"`, `catalog_item_id`; price via S5-005 pricing. Later catalog edits never touch the line (AC2). The 100-line limit applies. Catalog search for the picker uses the existing S2-004 endpoint (`search_items`: org-scoped; the picker requests `limit=20`; empty query returns the first page), so no new search route (AC3).

**Attachments (`attachments/service.py`):**
```python
async def list_attachments(db, ctx, co_id) -> list[ChangeOrderAttachmentOut]          # any of CHANGE_ORDERS_MANAGE, FINANCIALS_VIEW
async def attach_files(db, ctx, co_id, data: AttachFilesIn) -> list[ChangeOrderAttachmentOut]   # CHANGE_ORDERS_MANAGE; draft only
async def set_attachment_visibility(db, ctx, co_id, file_id, data: AttachmentVisibilityIn) -> ChangeOrderAttachmentOut   # draft only
async def remove_attachment(db, ctx, co_id, file_id) -> None                           # draft only
# same-module helper for S5-007 / S5-011
async def client_visible_attachments(db, *, organization_id, change_order_id) -> list[AttachmentRow{file_id, name, kind}]
```
- Attach: `lock_change_order(require_status={draft})`, then `files.service_attachments.attach_files(db, ctx, parent=AttachmentParent.CHANGE_ORDER, parent_id=co.id, project_id=co.project_id, file_ids=…, max_per_parent=20, allowed_kinds=<all S1-011 kinds>, allow_own_pending=False, commit=False)` (S4-011 checks org, project, file state and the per-parent limit: other-project file → 404, 21st → 422, nothing saved), upsert the flag rows (`visible_to_client=false`, `file_name_snapshot`), `finish_draft_edit` (audit, one commit). New uploads go through the normal S1-011 upload routes into the project, then are attached by id. Remove: S4's `detach_file(..., commit=False)` + audit.
- `AttachFilesIn{file_ids: list[UUID] (1..20)}`. `ChangeOrderAttachmentOut{file_id, name, kind, extension, size_bytes, thumbnail_url | None, visible_to_client, file_removed: bool}` built from S4's `list_attachments(parent=CHANGE_ORDER, parent_ids=[co.id])` joined with the flag rows; a file removed from Files (absent from S4's list or marked removed there) shows `file_removed=True` with `file_name_snapshot` ("File removed", AC12).
- Visibility toggle writes audit `change_order.attachment_visibility_changed {file_id, from, to}` (AC5). Client serving (only from the change order's own portal route, only for non-draft change orders and only for attachments frozen into the sent snapshot) is S5-011.

**Options and schedule impact (`options/service.py`):**
```python
async def update_options(db, ctx, co_id, data: OptionsIn) -> ChangeOrderDetailOut        # CHANGE_ORDERS_MANAGE; draft only
# OptionsIn{schedule_impact_days: int 0..365, schedule_item_id: UUID | None, option_extend_schedule: bool, option_create_invoice_draft: bool, base_version?}
```
- The item is validated with `schedule.service.require_item_in_project(db, ctx, item_id=…, project_id=co.project_id) -> ScheduleItemRef{id, project_id, title, start_date, end_date, duration_workdays, percent_complete, visible_to_client}` (S4-004): missing, foreign or another project → 404, nothing saved (AC6). `option_extend_schedule=true` with no item → 422 `extend_needs_item`. A pick with 0 days is accepted; the response carries `warnings: ["no_days_to_add"]` (AC6 "No days to add"). The UI sets the extend default on when an item is picked and days > 0 (AC8); the server stores what it is sent.
- Audit `change_order.options_changed {from, to}` (AC10). The picker needs items for a user who may lack `schedule.view` (Office has it; Owner/PM too), so it uses `GET /api/v1/change-orders/{id}/schedule-item-options` → `schedule.service.list_item_refs(db, ctx, project_id)` (S4-004) mapped to `{id, title, start_date, end_date, percent_complete}`.

**Endpoints** (tag `change_orders`; handler names prefixed `catalog_lines_`, `attachments_`, `options_`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `POST /api/v1/change-orders/{id}/catalog-lines` | `CatalogLinesIn` | 201 `ChangeOrderDetailOut` | `CHANGE_ORDERS_MANAGE` |
| `GET /api/v1/change-orders/{id}/attachments` | | `list[ChangeOrderAttachmentOut]` | any of CO manage, financials view |
| `POST /api/v1/change-orders/{id}/attachments` | `AttachFilesIn` | 201 `list[…]` | `CHANGE_ORDERS_MANAGE` |
| `PATCH /api/v1/change-orders/{id}/attachments/{file_id}` | `{visible_to_client: bool}` | `ChangeOrderAttachmentOut` | `CHANGE_ORDERS_MANAGE` |
| `DELETE /api/v1/change-orders/{id}/attachments/{file_id}` | | 204 | `CHANGE_ORDERS_MANAGE` |
| `PUT /api/v1/change-orders/{id}/options` | `OptionsIn` | `ChangeOrderDetailOut` (+ `warnings`) | `CHANGE_ORDERS_MANAGE` |
| `GET /api/v1/change-orders/{id}/schedule-item-options` | | `list[ScheduleItemOptionOut]` | `CHANGE_ORDERS_MANAGE` |
Office: reads only (403 on writes); Field, Client, Sub 403 (AC9).

### Frontend (fills the four S5-005 slots)
- `CatalogLineSlot`: "Add from catalog" opens S2-007's `features/estimates/catalog-picker/CatalogPickerSheet.tsx` (full-screen sheet at 375 px, search, 44 px rows, "Done"); props per the S2 layout: `groups={[]}`, `allowNewGroup={false}`, `confirmLabel={n => \`Add ${n} lines\`}`, `onConfirm={({items}) => post catalog-lines with items}` (quantities stay strings; the sheet shows the error if the promise rejects). Empty catalog shows "Your catalog is empty. Add a line manually." with the manual line action (AC3, AC11).
- `AttachmentsSlot`: list with thumbnail, name, "File removed" state, a "Show to client" switch (label includes the file name), remove (confirm "Remove from this change order? The file stays in Files."); "Add files" sheet: tabs "Project files" (S1-011 list endpoint, multi-select) and "Upload" / "Take photo" (`capture="environment"`; direct PUT via S1-011 `putToStorage`, complete, then attach). Count "N of 20".
- `ScheduleImpactSlot`: days stepper (0–365, 44 px buttons, `inputMode="numeric"`), item select (`schedule-item-options`, title and dates), "No days to add" hint, client-facing preview text "This change adds N working days".
- `ApprovalOptionsSlot`: two switches "Create an invoice draft when approved" and "Extend the linked schedule item when approved" (disabled without an item), with "Visible to your team only".

### Security and tenancy
Catalog items, files and schedule items are resolved through their own modules' services with the builder's `ctx` (org-scoped) and checked against the change order's project; nothing is written before every id validates. Attachments are internal by default; the client sees only attachments frozen into the sent snapshot (S5-007) and served by S5-011. `seeders/change_order_attachments.py` adds an internal attachment whose file name is a sentinel.

### Tests to write (`backend/tests/change_orders/`)
| AC | Tests |
|---|---|
| AC1, AC2 | `test_catalog_lines.py::test_values_copied_and_priced`, `::test_catalog_change_does_not_touch_line`, `::test_archived_item_line_displays` |
| AC3 | `::test_foreign_item_422_nothing_saved`; FE `CatalogLineSlot.test.tsx` (empty-catalog text, manual option) |
| AC4 | `test_attachments.py::test_attach_existing_and_list`, `::test_other_project_file_404`, `::test_21st_rejected`, `::test_remove_keeps_project_file` |
| AC5 | `::test_internal_by_default`, `::test_toggle_audited` |
| AC6 | `test_options.py::test_days_bounds`, `::test_item_of_other_project_404`, `::test_zero_days_warning`, `::test_extend_without_item_422` |
| AC7 | covered by S5-007 snapshot tests (title only when shared); here `::test_item_ref_exposes_visibility` |
| AC8 | `::test_options_stored_and_returned`; FE default-on logic |
| AC9 | `test_lines_access.py` (Office writes 403, Field/Client/Sub 403); registry `change_orders_lines.py`: resource `change_order_attachment_flags` (`no_access_path_reason`: "read and written only through the change-order attachment routes"), `ScopedRoute`s for catalog-lines, attachments list/attach/patch/delete, options and schedule-item-options with proofs in `test_lines_isolation.py`; `::test_check_constraint_allows_change_order_parent` (migration) |
| AC10 | `test_lines_audit.py` (line added from catalog, removal, price change, options change) |
| AC11 | FE picker sheet at mobile width; camera input attribute |
| AC12 | `::test_same_item_twice_two_lines`, `::test_removed_file_shows_file_removed`, `::test_attachments_without_lines_still_draft` |

### Risks / open questions
- The one-line `AttachmentParent.CHANGE_ORDER` edit and the CHECK migration touch S4-011's file and table; S4-011 must be merged first (it is, by wave order).
- S4's `list_attachments_for_audience` is not used for clients: change-order attachments reach the client only through the sent snapshot and S5-011's route.

### Work split and order
1. backend-dev: migration, three services, routers, registry, seeder, tests. 2. frontend-dev: `make gen-api`, four slots, tests.
**Parallel with:** S5-003, S5-004, S5-002, portal tabs. After S5-005; blocks S5-007.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
