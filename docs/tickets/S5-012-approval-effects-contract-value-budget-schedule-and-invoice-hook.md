# S5-012: Approved change order: contract value, revised budget, schedule extension and invoice hook

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10 Change orders, M11 Budget, M12 groundwork |
| Size | M |
| Dependencies | S5-011, S5-003, S5-006, S4 auto-shift |
| Branch | `ticket/S5-012-approval-effects-contract-value-budget-schedule-and-invoice-hook` |

---

## User story
As a **builder owner**, I want **an approved change order to raise the contract value, appear in the budget as a change-order revision, push out the affected schedule item and flag that an invoice is due**, so that **my numbers and schedule are right the moment the client signs and nothing is retyped or forgotten**.

## Context
M10 "When approved: the contract value is updated, lines are added to the budget as a 'CO' revision, optionally create an invoice draft, optionally extend the linked schedule item." This is the money core of the sprint demo. CLAUDE.md rules 2 and 8. **Money part (one transaction with the approval):** S1-008 owns the contract value, so this ticket adds `projects.service.adjust_contract_value(system_ctx, project_id, delta, source=("change_order", id))` (a documented system function because the client triggered it) and `budget.service.add_change_order_lines(...)`, run through the `change_order.approved` event contract (S5-001). The architect decides in-process call versus queued job; either way the money effect is atomic or safely retried with exactly-once behavior. Budget amounts are **cost**; contract value moves by **price**. **Follow-ups (not part of the money transaction):** the schedule uses the S4 auto-shift (`schedule.service.extend_item(ctx_or_system, item_id, workdays, reason)`, which moves dependents and notifies assignees); invoices are S6, so "create invoice draft" only records an "invoice requested" marker and keeps the event flag that S6 turns into a draft. No invoice is created here. Full review (money), opus.

## Acceptance criteria
**Contract value and budget**
- [ ] AC1: Given a Pending change order with a total price of 1,234.50, when the client approves it, then the project's contract value increases by exactly 1,234.50 (for example 250,000.00 becomes 251,234.50), the change order stores the contract value before and after, and an audit-log entry records the old value, the new value, the actor (the signing client), the source change order and the project.
- [ ] AC2: Given the approved change order's lines, then one budget line per change-order line is added to the project's budget with source = change order, source id, the line's cost code and the line's **cost** (qty x unit cost to 2 decimals, not the marked-up price), and the revised budget (original plus approved change-order lines) increases by the sum of those costs. A flat-fee change order adds one line with its estimated cost (0.00 if blank), under its cost code or "Unassigned".
- [ ] AC3: Given cost-code subtotals, then the budget screen shows the new change-order lines in a separate "Change orders" column or group with the change-order number, so Original, Change orders and Revised can be told apart; unit tests prove revised = original + approved change orders after one, two and three approvals, and that declined or pending change orders contribute nothing.
- [ ] AC4: Given a project **with no budget yet**, when a change order is approved, then the contract value still updates, and the budget is created implicitly as empty (original 0.00) with the change-order lines as its only lines, so Revised equals the change-order cost and no data is lost; the budget screen shows "No original budget was created for this project".
- [ ] AC5: Given the approval, then the contract value update, the budget lines and the status change succeed or fail together (a forced failure in the budget step leaves the change order Pending, the contract value unchanged and no signature stored); approving the same change order twice (retry or duplicate event) changes the contract value and budget exactly once (idempotent by change order id; test with a replayed event).
- [ ] AC6: Given concurrent approvals of two different change orders on the same project, then both deltas are applied and the final contract value equals the original plus both totals (row lock or atomic increment; test with concurrent requests).
- [ ] AC7: Given a project whose contract value was empty or 0.00, then the approval still adds the delta to 0.00; cost-plus projects are updated the same way (no special handling in Sprint 5).
- [ ] AC8: Given money rounding, then all values are stored `NUMERIC(14,2)` and returned as 2-decimal strings; a unit test covers a change order of three lines (33.33 x 3 at 10 %) whose line prices sum to 329.97 and costs sum to 299.97, and checks the contract delta (329.97) and budget delta (299.97) separately.
- [ ] AC9: Given the project's Overview and Budget views, then the new contract value and revised budget show on next load for roles with `financials.view`; Field sees no change; the client's portal views show the new change-order status but never the contract value or budget (S5-015).
- [ ] AC10: Permissions: the effects are not callable from any public or client endpoint other than through the approval; no user, including the Owner, can edit a change-order budget line directly (adjustments need a new change order); Field, Client, Sub get 403 on budget routes.
- [ ] AC11: Audit and immutability: contract value change, budget lines added and the link back to the signature record are in `audit_log`; financial records are never hard-deleted; an approved change order cannot be deleted or reopened in Sprint 5 (409).
- [ ] AC12: Tenancy: effects only touch the project and budget of the change order's own organization; a test using two organizations with the same project numbers proves no cross-update; new fields or tables are in the `change_orders_effects.py` registry section.

**Schedule extension**
- [ ] AC13: Given an approved change order with `extend_schedule_item_id` set, schedule impact of N days above 0 and the extend option on, then the linked schedule item's end moves out by N **workdays** (organization work week and holidays from S4), and its dependent items shift through the S4 auto-shift in the same operation; the response and an audit entry list the items that moved (id, old and new dates).
- [ ] AC14: Given the change order shows the result, then its builder-side detail displays "Schedule extended by N days on <item>" with the affected-items count, or the reason it was skipped ("Linked item no longer exists", "No days to add", "Extend option was off").
- [ ] AC15: Given the schedule step fails or is rejected by S4 (item archived, dates invalid), then the approval, contract value and budget effects still stand; the change order shows "Schedule not updated" with a retry button for Owner and Project Manager (403 for Office and Field), and the failure is logged and notified to the project manager of record.
- [ ] AC16: Given a retry or duplicate event, then the schedule extension is applied at most once per change order (idempotency marker; test with a replayed event and a manual retry after success).
- [ ] AC17: Given the extend option is off or no item is linked, then no schedule item changes, even if days are above 0 (the days remain informational). A completed (100 %) item is not extended and the result says so; 0 days with the option on does nothing and is not an error; extending beyond the project's projected completion does not change the project date (a note is shown).
- [ ] AC18: Given a schedule item of another organization or project, then it can never be extended through a change order (validated at save in S5-006 and re-checked here, 404 and nothing moved; test added to `change_orders_effects.py`). Schedule extension, retry and failure write audit-log entries.

**Invoice-requested hook**
- [ ] AC19: Given `create_invoice_draft` is on, then the approved change order carries an "Invoice requested" marker (date and amount, shown to roles with `financials.view`) and a `change_order.approved` event payload with `create_invoice_draft = true` is available to later consumers; when off, no marker exists. The marker is read through `change_orders.service.list_invoice_requests(ctx, project_id)`, which S6 will call, and no invoice, invoice number or payment record is created in Sprint 5 (test asserts there is none). The marker write is audited.
- [ ] AC20: Given the marker, then the builder's change-order detail and the project dashboard card (S5-014) show "Invoice to create: $X" so the person knows to bill it, and Office can see it. Clients see nothing about invoice requests.
- [ ] AC21: Mobile: the builder's change-order detail shows the effect results, the retry button and the invoice marker at 375 px with 44 px targets.

## Out of scope
- Creating the invoice draft, invoice numbering, sending or payment (S6); un-approving or voiding an approved change order (a later "reversal" ticket; see open question); progress billing.
- Reducing the schedule on a credit or reversal; re-sequencing beyond the S4 auto-shift rules; notifications to subs beyond what S4 sends.

## Dependencies
- **Depends on:** S5-011 (approval and event), S5-003 (budget module and lines), S5-006 (stored options and linked item), S1-008 (project contract value field and the new adjust function), S4 (auto-shift service).
- **Blocks:** S5-013, S5-014, S5-015, S5-016, and S6 invoice-draft creation.
- **Can be built in parallel with:** S5-004 (cost entries) and the portal read-only tabs (S5-008 to S5-010). Not with S5-011.

---

## Technical approach
*(cto-architect)*

Owns: `change_orders/subscribers/money.py`, `change_orders/subscribers/followups.py`, `change_orders/effects/**`, `budget/core/service_change_orders.py`, `projects/service_contract.py` (takes over the S5-001 stub), section `change_orders_effects.py`, seeder `seeders/change_order_effects.py`, `EffectsSlot.tsx` (handed over by S5-005). No migration (all columns exist: S5-005 `change_orders`, S5-003 `budget_lines` with the partial unique index).

**Decision: in-process for money, queued for the schedule.** Contract value, budget lines and the invoice marker run as **in-transaction subscribers** of `change_order.approved`, inside S5-011's approval transaction (signature + status + money commit or roll back together, AC5). The schedule extension is an **after-commit subscriber** run by the `change_orders.dispatch_event` job (S5-001), because it is a follow-up whose failure must not undo the approval (AC15). Exactly-once: `effects_applied_at` (money) and `schedule_effect_status` (schedule), both checked under the change order's row lock, plus the budget partial unique index as a second guard.

### Backend
**Contract value (`projects/service_contract.py`):**
```python
class ContractValueChange(BaseModel): before: Money; after: Money; delta: Money
async def get_contract_value(db, ctx, project_id) -> Decimal | None          # FINANCIALS_VIEW (S5-001)
async def system_adjust_contract_value(db, *, organization_id: UUID, project_id: UUID, delta: Decimal, source_type: str, source_id: UUID,
                                       actor_user_id: UUID | None, actor_label: str) -> ContractValueChange
```
`UPDATE projects SET contract_value = COALESCE(contract_value, 0) + :delta, updated_at = now() WHERE id = :p AND organization_id = :org RETURNING contract_value` (atomic; the row lock serializes concurrent approvals on one project, AC6); no row → `NotFoundError`; `before = after - delta`; quantized to 2 decimals; overflow of `NUMERIC(14,2)` → `ConflictError("contract_value_overflow")` (rolls back the approval). Audit `project.contract_value_changed {from, to, delta, source_type, source_id, actor_label}`, actor = the client user (AC1). No commit; caller's transaction. Documented as "system: callable only from change-order effects".

**Budget (`budget/core/service_change_orders.py`, exported through the budget facade):**
```python
class ChangeOrderBudgetLineIn(BaseModel): source_line_id: UUID; cost_code_id: UUID | None; description: str; amount: Money
async def add_change_order_lines(db, *, organization_id, project_id, change_order_id: UUID, change_order_number: str,
                                 lines: Sequence[ChangeOrderBudgetLineIn], actor_user_id: UUID | None) -> BudgetChangeOrderResult{budget_id, created_budget: bool, added: int, total_cost: Money}
```
`core.service.lock_budget(create_origin="change_order")` (creates the empty budget when none exists: AC4, origin `change_order`, `has_original_budget=False`); `INSERT … ON CONFLICT (organization_id, source_line_id) WHERE source_type = 'change_order' AND voided_at IS NULL DO NOTHING` (idempotency backstop); `source_type="change_order"`, `source_id`, `change_order_number`, `sort_order` after existing lines. Audit `budget.change_order_lines_added {change_order_id, number, count, total_cost, created_budget}`. No commit.

**Money subscriber (`subscribers/money.py`):** `SUBSCRIBERS = (Subscriber("change_order_money", "change_order.approved", "in_transaction", 10, apply_money_effects),)`; also registers nothing for declined/withdrawn.
```python
async def apply_money_effects(db, event: ChangeOrderApprovedPayload) -> None
```
1. Load the change order (already locked by S5-011 in this transaction; re-select `FOR UPDATE` is a no-op); `effects_applied_at IS NOT NULL` → return (replayed event, AC5).
2. Contract: `system_adjust_contract_value(delta=co.total_price, source_type="change_order", source_id=co.id, actor_user_id=event.approved_by_user_id, actor_label=f"Client {name}")`; store `contract_value_before/after`.
3. Budget lines from live `change_order_lines` (frozen while pending, identical to the snapshot): per line `amount=line.cost`, its cost code, its description; flat fee: one line, `source_line_id = co.id`, description = title, `amount = flat_cost or 0.00`, `cost_code_id = flat_cost_code_id` (AC2). Then `budget.service.add_change_order_lines`.
4. Invoice marker (AC19): if `option_create_invoice_draft`: `invoice_requested_at = now()`, `invoice_requested_amount = total_price`, history `invoice_requested`, audit `change_order.invoice_requested {amount}`.
5. Schedule decision: extend option off → `skipped` + detail `{reason: "option_off"}`; no item → `skipped {reason: "no_item"}`; days = 0 → `skipped {reason: "no_days"}`; else `pending`.
6. `effects_applied_at = now()`; history `effects_applied {contract_before, contract_after, budget_cost}`; audit `change_order.effects_applied {…, signature_id}` (links back to the signature record, AC11).

**Schedule follow-up (`subscribers/followups.py`, `effects/service.py`):** `SUBSCRIBERS = (Subscriber("change_order_schedule", "change_order.approved", "after_commit", 10, run_schedule_extension),)`.
```python
async def system_apply_schedule_extension(db, *, organization_id: UUID, change_order_id: UUID) -> ScheduleEffectOut
async def retry_schedule_extension(db, ctx, change_order_id: UUID) -> ChangeOrderDetailOut     # CHANGE_ORDERS_MANAGE (Owner, PM)
async def list_invoice_requests(db, ctx, project_id, *, include_fulfilled: bool = False) -> list[InvoiceRequestOut]   # FINANCIALS_VIEW
async def mark_invoice_request_fulfilled(db, ctx, change_order_id, *, invoice_id: UUID, commit: bool = True) -> None   # FINANCIALS_MANAGE (S6 may switch to its invoices permission); idempotent
# invoicing reads for S6 (facade change_orders.service); client prices only, never cost
# list_invoice_requests (above) covers ONLY change orders with "create invoice draft" ticked (the AC19 marker).
# S6's "From change order" picker uses this one, which covers EVERY approved change order:
async def list_approved_change_orders_for_invoicing(db, ctx, project_id) -> list[ApprovedChangeOrderForInvoice]     # FINANCIALS_VIEW; all approved, not deleted, newest approval first
async def get_change_order_lines_for_invoice(db, ctx, change_order_id) -> ApprovedChangeOrderForInvoice             # FINANCIALS_VIEW; 404 unless approved and visible
async def system_get_change_order_for_invoice(db, *, organization_id, change_order_id) -> ApprovedChangeOrderForInvoice | None   # for S6's after-commit subscriber (subscribers/invoice_draft.py)
# ApprovedChangeOrderForInvoice{change_order_id, project_id, number, title, total_price: Money, approved_at, approved_by_user_id,
#   approved_by_contact_id, invoice_requested_at, invoice_requested_amount, invoice_fulfilled_at, invoice_id,
#   lines: list[{line_id, description, quantity: Quantity, unit, price: Money}]}
#   lines come from change_order_lines (frozen since sending; ids stable); flat fee → one line with line_id = change_order_id,
#   description = title, quantity 1, price = total_price. Sum of line prices == total_price (tested).
```
`system_apply_schedule_extension`, one transaction: lock the change order; status not `pending` → return current (applied once, AC16). `schedule.service.system_get_item_ref(db, *, organization_id, item_id)` (S4-004): `None` or `project_id` ≠ the change order's → `skipped {reason: "item_missing"}` (AC18, nothing moved). Else `schedule.service.system_extend_item(db, *, organization_id=…, project_id=co.project_id, item_id=…, workdays=days, reason=f"Change order {number}", source=("change_order", co.id), actor_user_id=None, commit=False) -> ExtendResult{status: "extended" | "skipped_completed" | "skipped_zero" | "already_applied", batch_id, moved: list[ItemDateChange{id, title, old_start, old_end, new_start, new_end}], beyond_projected_completion}` (S4-006: org work week and holidays, auto-shifts dependents in the same transaction, idempotent per `source`, audits `schedule.item_extended`, defers the grouped "dates changed" notification, never changes project dates, `NotFoundError` for missing/foreign/other-project items). Map: `extended` and `already_applied` → `applied`; `skipped_completed` → `skipped {reason: "item_completed"}` (AC17); `skipped_zero` → `skipped {reason: "no_days"}`; `NotFoundError` → `skipped {reason: "item_missing"}`. Success → `schedule_effect_detail = {days, item_title, moved, batch_id, beyond_projected_completion}`, history `schedule_extended`, audit `change_order.schedule_extended {moved}`; `commit_and_run_deferred(db)` (sends S4's deferred notification). Any other S4 error (validation, archived item) or unexpected exception → rollback, then in a new transaction `failed {reason: "s4_rejected", message}`, history `schedule_failed`, audit, `notifications.service.notify(db, organization_id=…, event_key="change_order.schedule_not_updated", recipient_user_ids=[manager of record], title=f"Schedule not updated for {number}", body=message, link_path=<builder detail>, dedupe_key=f"co-sched-failed-{co}")`, commit; the job does not re-raise for these (manual retry exists). S4's own idempotency per `source` is a second guard against double extension. Retry: only `failed` → set `pending` and run the same function synchronously; `applied` → 409 `schedule_already_applied`; `skipped` → 409 `schedule_not_applicable`. Project projected completion is never changed (AC17 note from `beyond_projected_completion`).
- `InvoiceRequestOut{change_order_id, number, title, amount: Money, requested_at, approved_at, fulfilled_at, invoice_id}`; no invoice rows are created anywhere in Sprint 5 (AC19).

**Endpoints** (tag `change_orders`, `effects/router.py`):
| Method, path | Response | Permission |
|---|---|---|
| `POST /api/v1/change-orders/{id}/schedule-effect/retry` | `ChangeOrderDetailOut` | `CHANGE_ORDERS_MANAGE` (Office/Field 403) |
| `GET /api/v1/projects/{project_id}/invoice-requests` | `list[InvoiceRequestOut]` (`include_fulfilled` query) | `FINANCIALS_VIEW` |
No endpoint applies money effects directly (AC10); they run only through S5-011's approval.

### Frontend
- `EffectsSlot.tsx` (approved change orders, `financials.view` or `change_orders.manage`): "Contract value: $250,000.00 → $251,234.50", "Added to budget: $299.97 cost (3 lines)" with a link to the Budget tab, schedule result text ("Schedule extended by 3 days on Framing (4 items moved)", "Not extended: Linked item no longer exists / No days to add / Extend option was off / Item is complete", "Schedule not updated" + "Retry" button for `change_orders.manage`), "Note: the new end date is after the projected completion date", and "Invoice to create: $1,234.50" (Office sees it). Single column, 44 px Retry.
- Budget tab (S5-003) already groups CO lines with the number badge and the Original/Change orders/Revised columns (AC3); nothing to change there.

### Security and tenancy
Effects run only inside the approval transaction or the after-commit job with ids from the payload, re-verified against the change order's own organization and project; contract update and budget insert filter by `organization_id`; schedule item re-checked for org and project. Budget and contract value never appear in portal responses (S5-015 scans; seeder `change_order_effects.py` puts sentinel contract and budget values after an approval).

### Tests to write (`backend/tests/change_orders/effects/`)
| AC | Tests |
|---|---|
| AC1 | `test_money_effects.py::test_contract_value_increases_exactly` (250,000.00 → 251,234.50, before/after stored, audit with client actor) |
| AC2 | `::test_budget_lines_at_cost`, `::test_flat_fee_one_line_blank_cost_zero_unassigned` |
| AC3, AC8 | `test_effects_calc.py::test_revised_after_one_two_three_approvals`, `::test_pending_declined_contribute_nothing`, `::test_ac8_three_lines_contract_329_97_budget_299_97` |
| AC4 | `::test_no_budget_creates_change_order_budget` (origin `change_order`, original 0.00, notice) |
| AC5 | `::test_forced_budget_failure_rolls_back_signature_status_and_contract` (monkeypatched `add_change_order_lines` raises), `::test_replayed_event_applies_once` (call `apply_money_effects` twice; dispatch job replay) |
| AC6 | `test_effects_concurrency.py::test_two_change_orders_concurrent` (two sessions, `asyncio.gather`; final = original + both) |
| AC7 | `::test_null_and_zero_contract` |
| AC9 | `test_effects_visibility.py` (Field: project response without contract; portal overview/CO detail `assert_client_safe` after approval) |
| AC10 | `::test_no_effects_route` (route scan), `::test_co_budget_line_not_editable_409` (S5-003 route) |
| AC11 | `::test_approved_cannot_delete_or_reopen_409`, `::test_audit_links_signature` |
| AC12 | section `change_orders_effects.py`: resource for `invoice-requests` (`ScopedRoute`, proof `test_effects_isolation.py::test_same_project_numbers_two_orgs_no_cross_update`), retry route; `::test_foreign_schedule_item_never_moved` |
| AC13, AC14 | `test_schedule_effect.py::test_extends_workdays_and_dependents` (S4 fixtures), `::test_detail_text_reasons` |
| AC15 | `::test_s4_rejects_marks_failed_notifies_keeps_money`, `::test_retry_permissions` (Owner/PM ok; Office/Field 403) |
| AC16 | `::test_replayed_job_extends_once`, `::test_retry_after_success_409` |
| AC17 | `::test_option_off_no_change`, `::test_completed_item_skipped`, `::test_zero_days_noop`, `::test_beyond_projected_completion_note` |
| AC18 | `::test_item_of_other_project_skipped_nothing_moved`, audit rows for extension/retry/failure |
| AC19 | `test_invoice_marker.py` (marker only when on, amount = total price, audited, `list_invoice_requests`, no invoice table rows); `test_invoicing_reads.py` (`list_approved_change_orders_for_invoicing` includes approved change orders without the marker, `get_change_order_lines_for_invoice`, `system_get_change_order_for_invoice`: approved only, no cost keys, line prices sum to total, flat fee single line, foreign org None/404) |
| AC20, AC21 | FE `EffectsSlot.test.tsx` (texts, Office sees invoice marker, retry hidden for Office, 44 px) |

### Risks / open questions
1. S4 names and `ExtendResult` statuses are fixed in the S4 layout; the mapping above must follow them if S4 changes them at build.
2. Credits (negative change orders) are out of scope; `total_price > 0` is enforced at send (S5-007), so `delta` is always positive in Sprint 5.
3. A later "reversal" ticket would add a reversing change order (new budget lines with negative amounts would need the CHECK relaxed; design then).

### Work split and order
1. backend-dev (opus, money): contract function, budget service, both subscribers, effects service, router, section, seeder, tests. 2. frontend-dev: `make gen-api`, `EffectsSlot`, tests.
**After:** S5-011 and S5-003. **Parallel with:** S5-004, S5-013, portal tabs.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
