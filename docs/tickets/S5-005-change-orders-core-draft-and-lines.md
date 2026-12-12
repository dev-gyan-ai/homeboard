# S5-005: Change orders: create a draft with priced lines and a flat-fee option

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10 Change orders |
| Size | M |
| Dependencies | S5-001, S1-008, S2 cost codes |
| Branch | `ticket/S5-005-change-orders-core-draft-and-lines` |

---

## User story
As a **project manager**, I want **to write up a change order with a number, title, description and priced lines**, so that **every change the homeowner asks for is priced and written down before work starts**.

## Context
M10 and mission promise 3 ("every change is priced, signed and billed"). This ticket is the first slice: the draft change order, its numbering per project, ad hoc lines with cost, markup and price (same shape as an estimate line, spec §6 `ChangeOrderLine`), the flat-fee option and the internal-notes field. Catalog lines, attachments and schedule impact are S5-006; sending is S5-007; the client's view and decision are S5-011. **Interfaces assumed from S2:** `catalog.service.list_cost_codes` and the shared price calculation `estimates.pricing.line_price(qty, unit_cost, markup_pct)` so estimates and change orders round the same way. Money rules: `NUMERIC(14,2)`, strings in JSON, never floats.

**Money definitions used across S5:** *cost* = qty x unit cost (what the work costs the builder, feeds the budget); *price* = cost plus markup (what the client pays, feeds contract value). Line price = qty x unit cost x (1 + markup % / 100), rounded half up to 2 decimals **per line**; the change-order total is the sum of the rounded line prices, so the total always equals the visible lines.

## Acceptance criteria
- [ ] AC1: Given a user with `change_orders.manage` (Owner, Project Manager) who can see the project, when they create a change order with a title (required, 1 to 120 characters) and optional description (up to 5000 characters), then it is saved as Draft with the next number for that project (`CO-001`, `CO-002`, ...), the creator and date; two simultaneous creations on one project never get the same number, and numbers are not reused after a draft is deleted or voided.
- [ ] AC2: Given a draft, when the user adds an ad hoc line (description required, optional cost code, quantity, unit, unit cost, markup %), then price is calculated and shown per line and the total updates. Example: quantity 3, unit cost 33.33, markup 10 % gives line cost 99.99 and line price 109.99 (109.989 rounds half up); a 0 % markup line prices equal to cost.
- [ ] AC3: Given the limits, then quantity must be greater than 0 with up to 3 decimals, unit cost 0 or more with up to 2 decimals, markup between 0 and 999.99 % with up to 2 decimals (the shared limit used by catalog and estimates; amended from "1000 %" by cto-architect, 2026-12-12, at the orchestrator's request, see S5-001 Notes), a line description up to 300 characters, and at most 100 lines; a draft must have at least one line (or flat fee) before it can be sent (checked in S5-007). Each violation shows a field error naming the field.
- [ ] AC4: Given the **flat-fee** option, when the user turns it on, then the lines are replaced by a single price field (a positive amount with 2 decimals), an optional estimated cost with a cost code (used for the budget; blank means 0.00), and the total equals the flat price. Switching back asks for confirmation before discarding the flat price, and vice versa for lines.
- [ ] AC5: Given the money inputs, then amounts are accepted only as strings with at most 2 decimals (the shared `MoneyInput` rule), responses return 2-decimal strings, and unit tests cover half-up rounding, a 100-line sum equal to the sum of the displayed line prices, and totals of at least 12 integer digits.
- [ ] AC6: Given a draft, then **internal notes** can be written (up to 5000 characters). Internal notes and per-line cost and markup are returned only to roles allowed to see financials; they are never part of any response to a client (verified by S5-015).
- [ ] AC7: Given a draft, then the user can edit title, description, lines and notes, and delete the whole draft (a soft delete that keeps an audit entry, because the number is consumed). Only Draft change orders are editable here; other statuses are read-only for this ticket.
- [ ] AC8: Given the change orders list for a project, then it shows number, title, status, total price, created date and creator, newest first, with a status filter; Office sees it read-only (no create or edit buttons), Field cannot open it (403 on the API, no tab).
- [ ] AC9: Permissions: Owner and Project Manager create and edit; Office can read the list and detail (`financials.view`) but gets 403 on create, edit and delete; Field, Client and Sub get 403. A Field user is not told whether change orders exist.
- [ ] AC10: Audit: creating, editing totals, and deleting a draft write audit-log entries with actor, project, change order number and the old and new total (financial change). Change orders are never hard-deleted.
- [ ] AC11: Tenancy: another organization cannot list, read, edit or delete these change orders or lines (404); a project the user cannot see (a Field user's unassigned project, another organization's project) returns 404; tables are registered in the tenant-isolation registry (`change_orders_core.py`) with get, list, update and delete tests.
- [ ] AC12: Mobile (builder side, office and truck): the create and edit screens are a single column at 375 px with 44 px targets, numeric keypad for quantity and money fields, and lines as stacked cards, not a wide table.
- [ ] AC13: Empty and edge cases: a project with no change orders shows "No change orders yet. Create one when the scope changes."; a duplicate line description is allowed; a line with a cost code from another organization is rejected (422, nothing saved); a cost code archived later still displays.

## Out of scope
- Catalog lines, attachments, schedule impact days (S5-006); sending and status changes (S5-007); the client view and decision (S5-011).
- Deductive (credit) change orders and negative lines; change order templates; copying a change order; comment threads on change orders.

## Dependencies
- **Depends on:** S5-001, S1-008 (projects, access rules), S2 (cost codes, pricing function), S0-007 (permissions).
- **Blocks:** S5-006, S5-007, S5-011, S5-012, S5-014.
- **Can be built in parallel with:** the budget track (S5-003, S5-004) and the portal track (S5-002, S5-008 to S5-010). S5-003 does not need change orders to exist.

---

## Technical approach
*(cto-architect)*

Owns: `change_orders/core/**` (incl. the S5-001 `queries.py` stub), section `change_orders_core.py`, seeder `seeders/change_orders.py`, `features/change_orders/**` except the slot files handed over below and `dashboard/`. **Money:** cost = qty x unit cost (feeds the budget); price = cost plus markup (feeds contract value); both rounded half up per line, totals are sums of rounded lines (PM rule, adopted).

### Data (one add-only migration `…_change_orders`): complete for Sprint 5
| Table | Columns | Indexes / constraints |
|---|---|---|
| `change_orders` | **core:** `id`, `organization_id FK`, `project_id FK projects`, `number int NOT NULL`, `title varchar(120) NOT NULL`, `description text NULL`, `status varchar(10) NOT NULL default 'draft'` CHECK in (`draft`,`pending`,`approved`,`declined`), `is_flat_fee bool NOT NULL default false`, `flat_price NUMERIC(14,2) NULL CHECK (flat_price > 0)`, `flat_cost NUMERIC(14,2) NULL CHECK (flat_cost >= 0)`, `flat_cost_code_id UUID NULL FK cost_codes`, `internal_notes text NULL`, `total_price NUMERIC(14,2) NOT NULL default 0`, `total_cost NUMERIC(14,2) NOT NULL default 0`, `line_count int NOT NULL default 0`, `revision int NOT NULL default 1`, `lock_version int NOT NULL default 0`, `created_by_user_id`, `updated_by_user_id NULL`, timestamps, `deleted_at NULL`, `deleted_by_user_id NULL`. **S5-006:** `schedule_impact_days smallint NOT NULL default 0 CHECK (0..365)`, `schedule_item_id UUID NULL` (plain; validated through S4), `option_extend_schedule bool NOT NULL default false`, `option_create_invoice_draft bool NOT NULL default false`. **S5-007:** `sent_at`, `sent_by_user_id`, `snapshot jsonb NULL`, `snapshot_hash char(64) NULL`, `viewed_at NULL`. **S5-011:** `approved_at`, `approved_by_user_id`, `approved_by_contact_id`, `signature_id UUID NULL`, `declined_at`, `declined_by_user_id`, `declined_by_contact_id`, `decline_reason varchar(1000)`, `decision_ip varchar(45)`, `decision_user_agent varchar(500)`, `signed_pdf_status varchar(10) NOT NULL default 'none'` CHECK in (`none`,`pending`,`ready`,`failed`), `signed_pdf_key varchar(300) NULL`, `signed_pdf_sha256 char(64) NULL`. **S5-012:** `contract_value_before NUMERIC(14,2) NULL`, `contract_value_after NUMERIC(14,2) NULL`, `effects_applied_at NULL`, `schedule_effect_status varchar(15) NOT NULL default 'not_applicable'`, `schedule_effect_detail jsonb NULL`, `schedule_effect_at NULL`, `invoice_requested_at NULL`, `invoice_requested_amount NUMERIC(14,2) NULL`, `invoice_fulfilled_at NULL`, `invoice_id UUID NULL` (S6 writes) | unique `(organization_id, project_id, number)` (deleted rows included: numbers never reused); `ix (organization_id, project_id, status, created_at DESC)`; `ix (organization_id, status, sent_at) WHERE deleted_at IS NULL`; CHECKs: `status <> 'approved' OR (approved_at IS NOT NULL AND signature_id IS NOT NULL)`, `status <> 'declined' OR declined_at IS NOT NULL`, `NOT is_flat_fee OR flat_price IS NOT NULL OR status = 'draft'` |
| `change_order_number_sequences` | `organization_id`, `project_id`, `last_value int NOT NULL` | PK `(organization_id, project_id)` |
| `change_order_lines` | `id`, `organization_id FK`, `change_order_id FK`, `sort_order int`, `description varchar(300) NOT NULL`, `cost_code_id UUID NULL FK cost_codes`, `quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0)`, `unit varchar(20) NULL`, `unit_cost NUMERIC(14,2) NOT NULL CHECK (unit_cost >= 0)`, `markup_pct NUMERIC(5,2) NOT NULL CHECK (markup_pct >= 0)`, `cost NUMERIC(14,2) NOT NULL`, `price NUMERIC(14,2) NOT NULL`, `source varchar(10) NOT NULL default 'manual'` CHECK in (`manual`,`catalog`), `catalog_item_id UUID NULL` (plain), timestamps, `deleted_at NULL` | `ix (organization_id, change_order_id, sort_order) WHERE deleted_at IS NULL` |
| `change_order_events` (history, append-only) | `id`, `organization_id FK`, `change_order_id FK`, `kind varchar(30)` (S5-001 `ChangeOrderEventKind`), `revision int`, `actor_user_id NULL`, `actor_contact_id NULL`, `detail jsonb NOT NULL default '{}'` (money as strings), `created_at` | `ix (organization_id, change_order_id, created_at)` |
Lines and change orders are soft-deleted only (`deleted_at`); events are never updated or deleted.

### Backend (`change_orders/core/`)
**Pricing (`pricing.py`, pure):** `line_amounts(quantity, unit_cost, markup_pct) -> LineAmounts` delegates to `estimates.pricing.line_price` (S2-003) so estimates and change orders round the same way; `compute_totals(lines: Sequence[LineAmounts], *, flat_price, flat_cost) -> Totals(price, cost)` (flat: `flat_price`, `flat_cost or 0.00`). The AC2 examples are pinned in this ticket's tests (3 x 33.33 at 10 % → cost 99.99, price 109.99; 0 % → price = cost) so a change in S2's engine is caught here.

**Service (`service.py`):**
```python
async def list_change_orders(db, ctx, project_id, *, statuses: set[ChangeOrderStatus] | None, cursor, limit) -> ChangeOrderPage   # any of CHANGE_ORDERS_MANAGE, FINANCIALS_VIEW
async def get_change_order(db, ctx, change_order_id) -> ChangeOrderDetailOut                         # same
async def create_change_order(db, ctx, project_id, data: ChangeOrderCreate) -> ChangeOrderDetailOut  # CHANGE_ORDERS_MANAGE
async def update_change_order(db, ctx, co_id, data: ChangeOrderUpdate) -> ChangeOrderDetailOut       # title, description, internal_notes
async def set_pricing_mode(db, ctx, co_id, data: PricingModeIn) -> ChangeOrderDetailOut
async def add_line(db, ctx, co_id, data: LineCreate) -> ChangeOrderDetailOut
async def update_line(db, ctx, line_id, data: LineUpdate) -> ChangeOrderDetailOut
async def remove_line(db, ctx, line_id, *, base_version: int | None) -> ChangeOrderDetailOut
async def delete_change_order(db, ctx, co_id, *, base_version: int | None) -> None                   # draft only; soft delete
# same-module helpers (S5-006, S5-007, S5-011, S5-012 call them; nobody else)
async def lock_change_order(db, *, organization_id: UUID, change_order_id: UUID, ctx: TenantContext | None,
                            require_status: frozenset[ChangeOrderStatus] | None, base_version: int | None) -> ChangeOrder
    # SELECT … FOR UPDATE; with ctx also require_visible_project; missing/deleted/foreign → 404; status → 409 change_order_locked; version → 409 change_order_stale
async def finish_draft_edit(db, ctx, co: ChangeOrder, *, audit_action: str, audit_meta: Mapping[str, Any]) -> ChangeOrderDetailOut
    # recompute totals and line_count, lock_version += 1, audit (adds change_order.totals_changed {from, to} when totals moved), commit
def format_number(n: int) -> str                                  # "CO-001" … "CO-999", "CO-1000"
# queries.py (fills the S5-001 stub)
async def count_pending(db, *, organization_id, project_id) -> int
```
- Schemas: `ChangeOrderCreate{title: 1..120 trimmed, description: ≤5000 | None}`; `ChangeOrderUpdate{title?, description?, internal_notes? (≤5000), base_version?}`; `PricingModeIn{is_flat_fee, flat_price: MoneyInput | None, flat_cost: MoneyInput | None, flat_cost_code_id: UUID | None, discard_confirmed: bool = False, base_version?}`; `LineCreate{description 1..300, cost_code_id?, quantity: QuantityInput, unit? (≤20), unit_cost: MoneyInput, markup_pct: PercentInput, base_version?}`, `LineUpdate` same fields optional. Field errors name the field (AC3). `quantity == 0` → 422 "Quantity must be more than 0"; `flat_price` must be > 0.
- **Markup limit:** `PercentInput` (S2-001), 0.00–999.99, `NUMERIC(5,2)`, the same rule as catalog and estimates (AC3 amended).
- **Numbering (AC1):** `INSERT INTO change_order_number_sequences … ON CONFLICT (organization_id, project_id) DO UPDATE SET last_value = last_value + 1 RETURNING last_value` in the create transaction; concurrent creators serialize on the row; numbers never reused (unique index includes deleted rows).
- **Flat fee (AC4):** switching to flat soft-deletes active lines, switching back clears flat fields; when data would be discarded and `discard_confirmed` is false → 409 `confirm_discard`. `flat_cost` blank means 0.00 for the budget (S5-012).
- **Limits:** at most 100 active lines (422 `too_many_lines`); cost codes through `catalog.cost_codes.service.require_active_cost_codes` (foreign → 422 on `body.cost_code_id`, AC13); archived codes still display on existing lines (`get_cost_code_refs`).
- **Edit lock (AC7):** every mutation uses `lock_change_order(require_status={draft})`; non-draft → 409 `change_order_locked` (also used by S5-007 AC3).
- **Visibility of internal fields (AC6):** builder responses set `internal_notes`, `unit_cost`, `markup_pct`, `cost`, `total_cost`, `flat_cost` only when `ctx.has(FINANCIALS_VIEW)` (`response_model_exclude_unset=True`); every role that can read change orders holds it today, so this is defense in depth. No client route uses these schemas (S5-011 has its own).
- `ChangeOrderDetailOut` (complete for the sprint; later tickets populate from their columns without changing this schema): `{id, project_id, number, title, description, status, revision, lock_version, is_flat_fee, flat_price, flat_cost, flat_cost_code, internal_notes, lines: list[ChangeOrderLineOut{id, description, cost_code, quantity: Quantity, unit, unit_cost, markup_pct: Percent, cost, price, source, catalog_item_id}], total_price, total_cost, schedule_impact_days, schedule_item_id, option_extend_schedule, option_create_invoice_draft, sent_at, sent_by: UserRef | None, viewed_at, decision: DecisionOut{status, at, by_name, by_contact_id, reason, signature_id, signed_pdf_status} | None, effects: EffectsOut{contract_value_before, contract_value_after, budget_cost_added, schedule_status, schedule_detail, invoice_requested_amount, invoice_requested_at, invoice_fulfilled_at} | None, created_by: UserRef, created_at, updated_at}`. `ChangeOrderPage(CursorPage[ChangeOrderSummaryOut{id, number, title, status, total_price, created_at, created_by, sent_at}])`, newest first, keyset `(created_at, id)`.
- **Audit (AC10):** `change_order.created {number}`, `change_order.updated {fields}`, `change_order.totals_changed {from: {price, cost}, to: {...}}`, `change_order.line_added/line_updated/line_removed {line, price}`, `change_order.deleted {number, total_price}`; history event `created`.

**Endpoints** (`core/router.py`, tag `change_orders`; reads `require_any_permission(CHANGE_ORDERS_MANAGE, FINANCIALS_VIEW)`, writes `CHANGE_ORDERS_MANAGE`):
| Method, path | Body | Response |
|---|---|---|
| `GET /api/v1/projects/{project_id}/change-orders` | `status` (repeatable), `cursor`, `limit` | `ChangeOrderPage` |
| `POST /api/v1/projects/{project_id}/change-orders` | `ChangeOrderCreate` | 201 `ChangeOrderDetailOut` |
| `GET /api/v1/change-orders/{id}` | | `ChangeOrderDetailOut` |
| `PATCH /api/v1/change-orders/{id}` | `ChangeOrderUpdate` | `ChangeOrderDetailOut` |
| `PUT /api/v1/change-orders/{id}/pricing-mode` | `PricingModeIn` | `ChangeOrderDetailOut` |
| `POST /api/v1/change-orders/{id}/lines` | `LineCreate` | 201 `ChangeOrderDetailOut` |
| `PATCH /api/v1/change-order-lines/{id}` | `LineUpdate` | `ChangeOrderDetailOut` |
| `DELETE /api/v1/change-order-lines/{id}` | `base_version` query | `ChangeOrderDetailOut` |
| `DELETE /api/v1/change-orders/{id}` | `base_version` query | 204 |
Permission is checked before lookup, so Field gets 403 on every id and learns nothing (AC9); invisible/foreign → 404.

### Frontend (`features/change_orders/`)
- `api.ts`: keys `["org", orgId, "projects", projectId, "change-orders", params]`, `["org", orgId, "change-orders", id]`; mutations write the detail cache from the response and always send `base_version`; 409 `change_order_stale` refetches with a toast.
- `ChangeOrdersTab.tsx` (replaces placeholder): status filter chips, list (number, title, status badge with text, total via `formatMoney`, created date and creator), "New change order" only with `change_orders.manage`, empty state "No change orders yet. Create one when the scope changes.", cards below `md`.
- `ChangeOrderDetailPage.tsx`: header (number, title, status), editable form when Draft and `change_orders.manage`, read-only otherwise (Office). Sections in order: details (title, description), `<CatalogLineSlot/>`, lines (stacked `LineCard`s with description, qty x unit cost, markup, cost and price; `LineSheet` with S2 `QuantityInput`, `MoneyInput`, `PercentInput`, `CostCodePicker`), flat-fee switch with confirm dialogs, `<AttachmentsSlot/>`, `<ScheduleImpactSlot/>`, `<ApprovalOptionsSlot/>`, internal notes (label "Internal notes (never shown to the client)"), `<HistorySlot/>`, `<DecisionSlot/>`, `<EffectsSlot/>`, sticky `TotalsBar` (price, cost, margin) with `<SendBarSlot/>`. All slot files are created here returning `null` with final props `{changeOrder: ChangeOrderDetailOut; canManage: boolean}` and are handed to S5-006 (Catalog, Attachments, ScheduleImpact, ApprovalOptions), S5-007 (SendBar, History), S5-011 (Decision), S5-012 (Effects).
- Delete draft (confirm "Delete CO-003? Its number won't be reused."). Single column, numeric keypads, 44 px targets at 375 px.

### Security and tenancy
Org from `TenantContext`, project via `require_visible_project`, every row filtered by `organization_id`; foreign cost codes rejected before write. `seeders/change_orders.py` seeds a draft with a sentinel title (drafts must never reach a client) and sentinel internal notes, unit costs and markups.

### Tests to write (`backend/tests/change_orders/`)
| AC | Tests |
|---|---|
| AC1 | `test_core.py::test_create_draft_numbered`, `::test_concurrent_numbers_unique` (two sessions, `asyncio.gather`), `::test_number_not_reused_after_delete`; `test_numbering.py::test_format_number` |
| AC2 | `test_pricing.py::test_ac2_examples`, `::test_zero_markup` |
| AC3 | `test_validation.py` (qty 0, 4 decimals; unit cost 3 decimals; markup 1000.00; description 301; 101st line; each 422 names the field) |
| AC4 | `test_flat_fee.py` (switch requires `discard_confirmed`; totals equal flat price; blank cost = 0.00) |
| AC5 | `test_pricing.py::test_100_line_sum_equals_displayed_lines`, `::test_12_integer_digit_totals`, `::test_strings_only` |
| AC6 | `::test_internal_fields_absent_without_financials_view` (custom ctx); client-safety is S5-011/S5-015 |
| AC7 | `::test_edit_draft`, `::test_soft_delete_audited`, `::test_non_draft_locked_409` (status set directly) |
| AC8 | `::test_list_newest_first_with_filter`; FE `ChangeOrdersTab.test.tsx` (Office has no create button) |
| AC9 | `test_access.py` (Owner/PM write; Office read, writes 403; Field 403 on list and on any id; Client/Sub 403) |
| AC10 | `test_audit.py` (create, totals change with old/new, delete) |
| AC11 | registry `change_orders_core.py`: resource `change_order` (get, list via `RecordRef(path_params={"project_id"})`, update PATCH `{"title": "Changed"}`, delete, actions `PUT …/pricing-mode` with `{"is_flat_fee": false}`), resource `change_order_line` (update, delete), `change_order_number_sequences` and `change_order_events` (`no_access_path_reason`); `ScopedRoute`s for create and add-line with proofs in `test_core_isolation.py` |
| AC12 | FE `ChangeOrderDetailPage.test.tsx` (single column at mobile width, `inputMode`, line cards) |
| AC13 | `::test_empty_state` (FE), `::test_duplicate_description_ok`, `::test_foreign_cost_code_422_nothing_saved`, `::test_archived_cost_code_displays` |

### Risks / open questions
1. **Markup cap (settled):** 999.99 %; AC3 now says so. Decided by the human, 2026-12-12 (a higher cap would need a wider `NUMERIC` and a separate input type).
2. If S2-003's `line_price` rounds differently from the S5 rule, the pinned tests fail here first; resolve in S2's engine, not with a second formula.

### Work split and order
1. backend-dev (opus, money): migration, pricing, service, helpers, router, registry, seeder, tests. 2. frontend-dev: `make gen-api`, list, detail/editor, line sheet, slot stubs, tests.
**Parallel with:** S5-002, S5-003, S5-008/009/010. Blocks S5-006 and the rest of the change-order chain.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
