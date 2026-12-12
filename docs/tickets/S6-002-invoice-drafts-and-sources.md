# S6-002: Invoice drafts and sources (flat amount, lines, proposal milestone, estimate and change-order lines)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 Invoices (all three invoice types), M5 and M10 links |
| Size | L (three parts; Part A first, then B and C; can be split back by part if the architect prefers) |
| Dependencies | S6-001, S1-008, S1-002, S2 (estimates), S3 (proposal payment schedule), S5 (change orders) |
| Branch | `ticket/S6-002-invoice-drafts-and-sources` |

---

## User story
As a **project manager or office user**, I want **to create a draft invoice on a project as a flat amount such as "Deposit 10%", from lines I type, from a milestone of the signed proposal, or from selected estimate or change-order lines (with tax and optional retainage), and to get a draft automatically when a change order is approved**, so that **I bill exactly what was agreed in a minute, never double-bill, and never forget an approved change**.

## Context
MVP spec M12 (the three invoice types), M10 ("When approved ... can optionally create an invoice draft"), §6 (`Invoice`, `InvoiceLine`). This ticket delivers the draft invoice record, its money math, numbering, the project Invoices tab, the org-wide Invoices list, and the three ways of creating a draft: **Part A** manual (flat amount or lines), **Part B** from a proposal payment-schedule milestone (the path of the sprint demo), **Part C** from estimate or change-order lines plus the automatic draft on change-order approval. Sending, PDF, portal, payments, void and reminders are S6-003 and S6-004. Invoices are financial records: never hard-deleted, changes audited (CLAUDE.md rules 2 and 8). Interfaces assumed (the architect reconciles): S1-008 projects service (visible project, contract value); S1-002 contacts (bill-to client); S2 org tax default and approved-estimate lines with client price only (never cost or markup); S3 signed proposal milestones (id, label, percent or amount) with a way to mark a milestone invoiced and release it; S5 approved change-order lines and amount, and an event or flag "create invoice draft" recorded on approval (the architect decides event versus flag so S5 does not depend on S6).

## Acceptance criteria

### Part A: drafts, money math, lists
- [ ] AC1: Given a user with `invoices.manage` and access to a project, when they create an invoice of type "Flat amount" with a description (for example "Deposit 10%"), an amount, due date and optional notes, then a Draft invoice is saved with one line and appears in the project's Invoices tab and the org Invoices list.
- [ ] AC2: Given type "Lines", when the user adds lines (description, quantity, unit price), then each line amount is quantity x unit price rounded half-up to 2 decimals, the subtotal is the sum of lines, and totals update on screen as lines change. Quantities allow up to 3 decimals; amounts and unit prices up to 2 decimals.
- [ ] AC3: Tax and retainage: given a tax rate (percent, 0 to 100, up to 3 decimals) and an optional retainage percent (0 to 50, up to 2 decimals), then tax = subtotal x rate, total = subtotal + tax, retainage held = total x retainage % and amount due now = total - retainage held, each rounded half-up to 2 decimals. Example: lines 333.33 and 100.00, tax 8.25 %, retainage 10 % gives subtotal 433.33, tax 35.75, total 469.08, retainage 46.91, amount due now 422.17. Unit tests cover these and edge values (0 %, 100 % tax, `0.005` rounding).
- [ ] AC4: Validation: amounts are strings with at most 2 decimals, not negative and above zero for a flat amount; at least one line is required; descriptions are required and at most 200 characters; due date is required and cannot be before the invoice date; a tax rate or retainage outside range is rejected with a field error. Money values are never accepted as JSON numbers.
- [ ] AC5: Numbering: given an organization, then invoices get the next number `INV-0001`, `INV-0002`, ... automatically; two simultaneous creations never share a number; numbers are unique per organization and the same number may exist in another organization. A voided or deleted-draft number is never reused.
- [ ] AC6: Editing: given a Draft invoice, when a user edits lines, dates, tax, retainage or notes, then it is saved; once the invoice is no longer Draft, its lines and amounts cannot be edited (409 with a clear message); notes and due date edits after sending are handled in S6-003.
- [ ] AC7: A Draft with no payments can be discarded; it then disappears from lists but stays in the database with who and when, and its number is not reused. Sent invoices cannot be discarded (void is in S6-004).
- [ ] AC8: Audit: creating a draft, changing any money field, and discarding write an `audit_log` entry with actor, old and new values.
- [ ] AC9: Lists: the project Invoices tab and the org Invoices list show number, client, project, status, due date, total and balance, filter by status, search by number or client, paginate, and show totals as 2-decimal strings. Projects the user cannot see are excluded from the org list.
- [ ] AC10: Permissions: Owner, Project Manager and Office (`invoices.manage`) can create, edit and discard drafts. Field, Client and Sub get 403 on every invoice endpoint and do not see the tab or nav entry. A test with a role that has `financials.view` but not `invoices.manage` shows read access and 403 on create.
- [ ] AC11: Tenancy: another organization cannot list, read, update or discard these invoices (404). New tables are registered in the tenant-isolation registry with get, list, update and delete isolation tests; a Project Manager cannot create an invoice on a project they cannot see (404).
- [ ] AC12: Mobile: the invoice list becomes cards at 375 px; the create form is single column with 44 px targets; line editing works one-handed (no horizontal scroll).
- [ ] AC13: Empty states: with no invoices the project tab shows "No invoices yet" with a "Create invoice" button; search with no match shows "No invoices match".

### Part B: from a proposal payment-schedule milestone
- [ ] AC14: Given a project with a signed proposal that has a payment schedule, when a user with `invoices.manage` opens "New invoice" and chooses "From payment schedule", then the milestones are listed with label, percent or amount, the computed amount and whether each is already invoiced.
- [ ] AC15: Given a percentage milestone, when it is picked, then a Draft invoice is created with one line (the milestone label and percent) whose amount is the signed schedule amount stored on the proposal (percent or fixed), not recomputed from the current contract value. Example: a "Deposit 10%" milestone signed as 25,000.00 stays 25,000.00 even if the contract value later changes.
- [ ] AC16: Given a milestone that is already invoiced by a non-void invoice, then it is shown as "Invoiced" with a link to that invoice and cannot be picked again (409 if forced through the API). When that invoice is voided (S6-004) or its draft discarded, then the milestone becomes available again.
- [ ] AC17: Given a milestone amount, then the user can still change the due date, tax, retainage and notes on the draft (AC6), and the amount line stays tied to the milestone label.
- [ ] AC18: Given a project with no signed proposal or an empty payment schedule, then the option shows "No payment schedule on this project" and links to creating a flat-amount invoice instead. A proposal that is not signed does not offer milestones.
- [ ] AC19: Given the sum of percentage milestones is not 100 % in the proposal, then invoicing still works per milestone and no total check is applied here.
- [ ] AC20: Permissions: Owner, Project Manager and Office can create from a milestone; Field, Client, Sub get 403. Tenancy: another organization (or a project the user cannot see) gets 404 for milestone lists and creation; a milestone id from another project is rejected with 404. Registered in the isolation registry as a scoped route with a proof test.
- [ ] AC21: Audit: creation from a milestone writes an audit entry naming the milestone and proposal.
- [ ] AC22: Mobile: the milestone picker is usable at 375 px with 44 px targets.
- [ ] AC23: Money unit tests cover signed amounts kept exactly to 2 decimals and a milestone of 0.00 (the milestone is shown but a zero-amount invoice is rejected with a clear message).

### Part C: from estimate lines, change-order lines and the change-order draft
- [ ] AC24: Given a project with an approved estimate, when a user with `invoices.manage` chooses "From estimate lines", then the estimate lines are listed with description and client price (never cost, markup or margin), grouped as in the estimate, and the user selects lines and a share (full line, or a percent of the line) to bill.
- [ ] AC25: Given selected lines, then a Draft invoice is created with one invoice line per selection: description, amount = line price x percent billed, rounded half-up to 2 decimals, and a reference back to the source line. Example: a 7,500.00 line billed at 33.33 % gives 2,499.75; a 100.01 line billed at 50 % gives 50.01 (50.005 rounded half-up).
- [ ] AC26: Over-billing guard: given a source line already billed in non-void invoices, then the screen shows how much remains and billing more than 100 % of a line in total is rejected with a clear message naming the line (409 via the API). Voiding (S6-004) or discarding releases the billed amount.
- [ ] AC27: Given an approved change order, when the user chooses "From change order", then its lines (or its flat-fee amount) are listed and a Draft invoice can be created for the full amount or selected lines, with the same over-billing guard; a change order not yet approved is not offered.
- [ ] AC28: Change-order draft: given a change order that is approved with "create invoice draft" chosen, then exactly one Draft invoice for the change order amount exists for that project, created once even if approval processing is retried, with the change order number in its description, assigned the next invoice number, and not sent. A notification (S3 `notify()`) tells the project manager that a draft is ready. A change order approved without the choice creates nothing.
- [ ] AC29: A negative-amount change order (credit) does not create a draft invoice; the project manager is told instead that a credit needs manual handling. Credit notes are out of scope.
- [ ] AC30: Tax and retainage defaults come from the Part A rules (AC3); the user can edit them on the draft.
- [ ] AC31: Permissions: Owner, Project Manager, Office can create from lines; Field, Client, Sub get 403. The automatic draft is created by the system on behalf of approval and records the approver as the source in the audit log.
- [ ] AC32: Tenancy: lines or change orders of another organization or inaccessible project return 404; registered with proof tests in the isolation registry.
- [ ] AC33: Audit: creation from lines and the automatic draft write audit entries with source ids and amounts.
- [ ] AC34: Mobile: line selection is usable at 375 px, one-handed, with 44 px targets and a sticky "Create draft" action.
- [ ] AC35: Empty states: a project with no approved estimate shows "No approved estimate yet"; a project with no approved change orders shows "No approved change orders".

## Out of scope
- Sending, viewed tracking, PDF, portal view (S6-003); payments, void, reminders (S6-004).
- Editing the proposal's payment schedule (S3), the estimate or the change order from here.
- Automatically creating invoices when a milestone date arrives or work completes.
- Progress invoicing and schedule of values (Phase 5), recurring invoices, credit notes, deposits applied against later invoices (a deposit is billed as its own invoice), multiple tax rates, per-line tax, discounts.

## Dependencies
- **Depends on:** S6-001, S1-008 (projects service), S1-002 (bill-to contact); for Part B S3 proposals (payment schedule) and lead to project conversion; for Part C S2 estimates and S5 change orders (approval flag or event). If S3 or S5 is late, Part A ships first and Parts B and C follow.
- **Blocks:** S6-003, S6-004, S6-006, S6-016, S6-017.
- **Can be built in parallel with:** S6-005 (Stripe webhook receiver), S6-008, S6-009 (subs), S6-011, S6-013 (billing). Not with S6-003 or S6-004 on the same files unless the architect splits the invoices module.

---

## Technical approach
*(cto-architect)*

Layout, ownership and shared rules: `docs/architecture/sprint6-get-paid-layout.md`. **Built as two PRs on this branch:** PR 1 = Part A (`invoices/math.py`, `invoices/core/**`, list/tab/detail screens); PR 2 = Parts B+C (`invoices/sources/**`, the source pickers). S6-003 and S6-004 start as soon as PR 1 merges. Full review (money).

### Data / migrations
**PR 1 migration `…_invoices_core` (add-only).** Creates **every** invoice column the sprint needs, so S6-003/004/006 add tables, never invoice columns.

| Table | Columns | Constraints / indexes |
|---|---|---|
| `invoices` | `id`, `organization_id` FK, `project_id` FK `projects.id`, `number_seq int`, `number varchar(20)`, `kind varchar(20)` (InvoiceKind), `status varchar(20)` (InvoiceStatus, default `draft`), `bill_to_contact_id uuid NULL`, `invoice_date date`, `due_date date`, `tax_rate_pct NUMERIC(6,3)`, `retainage_pct NUMERIC(5,2)`, `subtotal`, `tax_amount`, `total`, `retainage_amount`, `amount_due_now`, `amount_paid`, `balance`, `pending_online_amount` (all `NUMERIC(14,2) NOT NULL DEFAULT 0`), `pending_online_since timestamptz NULL`, `checkout_open_until timestamptz NULL`, `online_payments_allowed bool NOT NULL DEFAULT false`, `notes varchar(2000) NULL` (client-visible), `internal_notes varchar(2000) NULL`, `lock_version int`, `doc_revision int`, `auto_source_key varchar(80) NULL`, `sent_at`, `sent_by_user_id`, `send_request_id uuid NULL`, `first_viewed_at`, `paid_at`, `last_payment_at`, `voided_at`, `voided_by_user_id`, `void_reason varchar(500)`, `reminders_paused bool DEFAULT false`, `overdue_notified_at`, `discarded_at`, `discarded_by_user_id`, `created_by_user_id NULL` (system drafts), timestamps | `uq (organization_id, number_seq)`, `uq (organization_id, number)`, partial `uq (organization_id, auto_source_key) WHERE auto_source_key IS NOT NULL`, partial `uq (organization_id, send_request_id)`; `CHECK` amounts `>= 0`, `tax_rate_pct BETWEEN 0 AND 100`, `retainage_pct BETWEEN 0 AND 50`, status/kind in enum; `ix (organization_id, project_id, created_at DESC, id)`, `ix (organization_id, created_at DESC, id)`, partial `ix (organization_id, status, due_date) WHERE discarded_at IS NULL` |
| `invoice_lines` | `id`, `organization_id`, `invoice_id` FK, `position smallint`, `description varchar(200)`, `quantity NUMERIC(12,3)`, `unit_price NUMERIC(14,2)`, `amount NUMERIC(14,2)`, `source_type varchar(30) NULL`, `source_id uuid NULL`, `percent_billed NUMERIC(5,2) NULL`, `deleted_at` (draft edits soft-replace lines) | `ix (organization_id, invoice_id, position)` |
| `invoice_counters` | `organization_id` PK FK, `last_value int NOT NULL` | PK |
| `invoice_events` (append-only history, written by every S6 invoice ticket) | `id`, `organization_id`, `invoice_id` FK, `type varchar(30)` (InvoiceEventType), `actor_user_id NULL`, `actor_contact_id NULL`, `data jsonb NOT NULL DEFAULT '{}'` (no secrets, no tokens), `request_id uuid NULL`, `created_at` | `ix (organization_id, invoice_id, created_at)`, partial `uq (organization_id, request_id)` |

**PR 2 migration `…_invoice_sources`:** `invoice_sources(id, organization_id, project_id, invoice_id FK, invoice_line_id FK NULL, source_type varchar(30), source_id uuid, source_parent_id uuid (proposal, estimate or change-order id), billed_amount NUMERIC(14,2), billed_percent NUMERIC(5,2) NULL, released_at NULL, released_reason varchar(20) NULL (discarded, voided), created_at)`; `ix (organization_id, source_type, source_id)`; partial `uq (organization_id, source_type, source_id) WHERE released_at IS NULL AND source_type IN ('proposal_milestone','change_order')` (a milestone or a whole flat change order can be on one live invoice only, race-safe).

### Backend
**Money math, `invoices/math.py` (pure, no DB; reused by S6-003/004/006/007):**
```python
def line_amount(quantity: Decimal, unit_price: Decimal) -> Decimal                    # round_half_up(q * p)
@dataclass(frozen=True) class InvoiceTotals: subtotal; tax_amount; total; retainage_amount; amount_due_now
def invoice_totals(line_amounts: Sequence[Decimal], *, tax_rate_pct: Decimal, retainage_pct: Decimal) -> InvoiceTotals
    # subtotal=sum; tax=round_half_up(subtotal*rate/100); total=subtotal+tax; retainage=round_half_up(total*r/100); due_now=total-retainage
def percent_of(amount: Decimal, pct: Decimal) -> Decimal                              # round_half_up(amount*pct/100)
@dataclass(frozen=True) class BalanceState: balance; overpaid
def balance_state(amount_due_now: Decimal, amount_paid: Decimal) -> BalanceState       # balance=max(due-paid,0); overpaid=max(paid-due,0)
def payment_status(*, amount_due_now, amount_paid, first_viewed_at) -> InvoiceStatus  # paid>=due -> PAID; paid>0 -> PARTIALLY_PAID; else VIEWED if first_viewed_at else SENT
def display_status(status: InvoiceStatus, *, due_date: date, balance: Decimal, today: date) -> InvoiceDisplayStatus  # OVERDUE iff status in (sent, viewed, partially_paid) and balance>0 and due_date<today
def days_overdue(due_date: date, today: date) -> int
```
Uses S2 `core/numbers.round_half_up` only; every argument must be `Decimal` (TypeError otherwise).

**Part A, `invoices/core/`.**
- Schemas: `TaxRateInput` (new, request-only: JSON string `^\d{1,3}(\.\d{1,3})?$`, `0..100`, messages "Enter a tax rate like 8.25", "Tax rate must be between 0 and 100", "Use at most 3 decimal places"); retainage uses S2 `PercentInput` plus a `<= 50` check ("Retainage must be between 0 and 50"). `LineIn{description: str 1..200 trimmed, quantity: QuantityInput, unit_price: MoneyInput}`; `InvoiceCreate{kind: Literal["flat","lines"], flat_description?, flat_amount?: MoneyInput (> 0), lines?: list[LineIn] (1..200), due_date: date, tax_rate_pct?: TaxRateInput, retainage_pct?: PercentInput, notes?: str ≤ 2000, internal_notes?: str ≤ 2000, bill_to_contact_id?: UUID}` with a validator (flat needs description and amount > 0; lines needs ≥ 1 line); `due_date >= invoice_date` (invoice date = `org_today` at creation) else field error. `InvoiceDraftUpdate` = same editable fields, all optional, plus `base_version: int | None`. Outputs: `InvoiceListItemOut{id, number, project: ProjectRefOut, client_name, status, display_status, days_overdue, due_date, total, balance}`, `InvoiceDetailOut` (+ lines, tax and retainage fields, `amount_due_now`, `amount_paid`, `overpaid`, `pending_online_amount`, notes, internal_notes, dates, `lock_version`, `kind`), `InvoicePage(CursorPage[InvoiceListItemOut])`, `InvoiceTotalsOut`, `InvoiceEventOut{type, at, actor_name, data}`, `InvoiceDefaultsOut{tax_rate_pct, retainage_pct: "0.00", due_date, bill_to: list[ContactRefOut]}`.
- Service (`ctx` first; reads need `invoices.manage` **or** `financials.view`, writes `invoices.manage`; every project-scoped call goes through `projects.service.require_visible_project`):
```python
async def calculate(ctx, data: CalculateIn) -> InvoiceTotalsOut                       # stateless preview for the editor (no DB)
async def get_create_defaults(db, ctx, project_id) -> InvoiceDefaultsOut             # tax from orgs.get_estimate_defaults, due = org_today + 14, project clients
async def create_invoice(db, ctx, project_id, data: InvoiceCreate) -> InvoiceDetailOut
async def get_invoice(db, ctx, invoice_id) -> InvoiceDetailOut
async def list_invoices(db, ctx, f: InvoiceFilters, *, cursor, limit) -> InvoicePage  # org list, only visible projects (visible_project_ids_select)
async def list_project_invoices(db, ctx, project_id, f, *, cursor, limit) -> InvoicePage
async def update_draft(db, ctx, invoice_id, data: InvoiceDraftUpdate) -> InvoiceDetailOut   # non-draft -> 409 invoice_not_editable
async def discard_draft(db, ctx, invoice_id) -> None                                 # draft only, else 409; sets discarded_at/by; sources released
async def list_events(db, ctx, invoice_id) -> list[InvoiceEventOut]
# same-module helpers (used by sources, delivery, ledger):
async def system_create_draft(db, *, organization_id, project_id, kind, lines: Sequence[NewLine], actor_user_id: UUID | None,
                              tax_rate_pct: Decimal | None = None, retainage_pct=Decimal("0"), due_date: date | None = None,
                              notes=None, auto_source_key: str | None = None, audit_metadata: Mapping | None = None) -> Invoice | None  # None when auto_source_key already exists (ON CONFLICT DO NOTHING)
async def lock_invoice(db, *, organization_id, invoice_id) -> Invoice                # SELECT … FOR UPDATE, discarded -> NotFound
def apply_totals(inv: Invoice, lines: Sequence[InvoiceLine]) -> None
async def record_event(db, inv, type, *, actor_user_id=None, actor_contact_id=None, data=None, request_id=None) -> None
async def next_number(db, organization_id) -> tuple[int, str]                        # numbering.py
```
- **Numbering (AC5):** `INSERT INTO invoice_counters (organization_id, last_value) VALUES (:org, 1) ON CONFLICT (organization_id) DO UPDATE SET last_value = invoice_counters.last_value + 1 RETURNING last_value` in the creating transaction; number `f"INV-{n:04d}"` (grows past 9999). The row lock serializes concurrent creators; a committed number is never reused because discarding and voiding never touch the counter.
- **Writes:** create inserts invoice and lines, `apply_totals`, `balance = amount_due_now`, event `created`, audit `invoice.created {number, kind, total, tax_rate_pct, retainage_pct}`; update (draft only, `base_version` mismatch -> 409 `invoice_stale`) soft-deletes old lines, inserts new ones, recomputes, bumps `lock_version` and `doc_revision`, audit `invoice.updated {changed: {field: {from, to}}}` with Decimal strings; discard audit `invoice.discarded`. One commit per request.
- **Lists (AC9):** filter `status` (any InvoiceStatus or `overdue`, evaluated with `org_today`), `q` (number `ILIKE` or `bill_to_contact_id IN contacts.service.search_contact_ids(q)`), `project_id`; discarded excluded; keyset on `(created_at DESC, id)`; client name from `contacts.service.get_contact_summaries`.
- **Endpoints (tag `invoices`):**

| Method and path | Body / query | Response | Permission |
|---|---|---|---|
| `POST /api/v1/invoices/calculate` | `CalculateIn{lines \| flat_amount, tax_rate_pct, retainage_pct}` | `InvoiceTotalsOut` | `invoices.manage` |
| `GET /api/v1/projects/{project_id}/invoices/defaults` | | `InvoiceDefaultsOut` | `invoices.manage` |
| `POST /api/v1/projects/{project_id}/invoices` | `InvoiceCreate` | 201 `InvoiceDetailOut` | `invoices.manage` |
| `GET /api/v1/projects/{project_id}/invoices` | `status, q, cursor, limit` | `InvoicePage` | any of `invoices.manage`, `financials.view` |
| `GET /api/v1/invoices` | `status, q, project_id, cursor, limit` | `InvoicePage` | same |
| `GET /api/v1/invoices/{id}` | | `InvoiceDetailOut` | same |
| `PATCH /api/v1/invoices/{id}` | `InvoiceDraftUpdate` | `InvoiceDetailOut`; 409 | `invoices.manage` |
| `POST /api/v1/invoices/{id}/discard` | | 204; 409 | `invoices.manage` |
| `GET /api/v1/invoices/{id}/events` | | `list[InvoiceEventOut]` | read |

**Part B, `invoices/sources/` (milestones).**
```python
async def list_milestones(db, ctx, project_id) -> MilestonesOut
    # S3-006 proposals.service.get_signed_payment_schedule(db, ctx, project_id=…) -> list[PaymentMilestoneOut]; [] -> MilestonesOut(available=False, reason="no_schedule")
    # each row: id (stable proposal_schedule_rows.id), proposal_number, label, percent, amount (the signed stored amount, never recomputed; AC15),
    # invoiced_by: {invoice_id, number} | None
async def create_from_milestone(db, ctx, project_id, data: FromMilestoneIn) -> InvoiceDetailOut
    # advisory xact lock on hashtextextended('invoice-sources:' || project_id); row must belong to this project's signed schedule (else 404);
    # live source exists -> 409 milestone_already_invoiced; amount 0.00 -> 422 zero_amount ("This milestone is 0.00, so there is nothing to invoice");
    # system_create_draft(kind=milestone, one line "Deposit 10% (10.00%)" quantity 1, unit_price=amount) + InvoiceSource(proposal_milestone); audit invoice.created_from_milestone {proposal_id, milestone_id, amount}
async def release_for_invoice(db, inv: Invoice, *, reason: Literal["discarded","voided"]) -> None   # PR 1 ships a no-op; PR 2 sets released_at on all its sources
```
`FromMilestoneIn{milestone_id, due_date?, tax_rate_pct?, retainage_pct?, notes?}`. The line amount is `PaymentMilestoneOut.amount` exactly as signed (AC15: a "Deposit 10%" signed as 25,000.00 stays 25,000.00 after a change order); the contract value is not read.

**Part C (estimate lines, change orders, automatic draft).**
```python
async def list_estimate_lines(db, ctx, project_id) -> EstimateLinesSourceOut
    # S2-005 estimates.service.get_accepted_estimates(db, ctx, project_id=…) then S2-006 estimates.lines.service.get_budget_source_lines(db, ctx, estimate_id)
    # -> BudgetSourceLine; copy ONLY line_id (stable), group_id, group_name, group_position, position, description, quantity, unit, price
    # (never unit_cost, cost, markup; cost_code_id stays server-side); ordered by group_position, position;
    # billed = SUM(billed_amount) of live sources; remaining = price - billed. Empty -> available=False ("No approved estimate yet")
async def create_from_estimate_lines(db, ctx, project_id, data: FromLinesIn) -> InvoiceDetailOut
    # selections [{line_id, percent: PercentInput 0.01..100}]; amount = percent_of(price, pct); billed + amount > price -> 409 over_billed
    # ("'Cabinets' has 2,500.00 left to bill"); one invoice line per selection (description = estimate line description, "(33.33%)" suffix when < 100)
async def list_change_orders(db, ctx, project_id) -> ChangeOrderSourcesOut
    # EVERY approved CO from S5 change_orders.service.list_approved_change_orders_for_invoicing(db, ctx, project_id) (not list_invoice_requests,
    # which covers only ticked ones; the invoice_requested_* fields drive a "Requested" badge); lines (line_id, description, quantity, unit, price;
    # no cost) come in the same result, get_change_order_lines_for_invoice(db, ctx, co_id) re-reads one CO on create; remaining per line
async def create_from_change_order(db, ctx, project_id, data: FromChangeOrderIn) -> InvoiceDetailOut  # mode full | lines; same guard; CO not approved -> 404;
    # then, only if the CO has invoice_requested_at, S5 mark_invoice_request_fulfilled(db, ctx, co_id, invoice_id=…, commit=False) (idempotent)
async def system_create_change_order_draft(db, payload: ChangeOrderApprovedPayload) -> UUID | None
```
- **Automatic draft (AC28, AC29):** new file `app/modules/change_orders/subscribers/invoice_draft.py` (S5 pattern) exporting `SUBSCRIBERS = (Subscriber(name="invoices.change_order_draft", event="change_order.approved", phase="after_commit", order=50, handler=…),)`; S5 runs it in its job `change_orders.dispatch_event`, so S6 adds no job. The handler returns unless `payload.create_invoice_draft`, then calls `invoices.sources.service.system_create_change_order_draft(db, payload)`, which reads the CO with S5 `change_orders.service.system_get_change_order_for_invoice(db, organization_id=payload.organization_id, change_order_id=payload.change_order_id)` (`None`, i.e. no longer approved -> stop). `total_price < 0` -> `notify("invoice.credit_needs_manual")` to project team users with `invoices.manage` and stop; `0` or any amount already billed for this CO through `invoice_sources` -> stop (the builder bills the rest by hand from the picker); else `system_create_draft(kind=change_order, auto_source_key=f"co-approved:{change_order_id}")` with one invoice line per returned CO line (description, quantity, unit, price; client prices only, lines sum to `total_price`; a flat-fee CO is one line), each with a `change_order` source carrying `change_order_line_id`, a `change_order` source, audit `invoice.created_from_change_order {change_order_id, amount, source: "change_order_approval", approver_user_id}` with `actor_user_id = approved_by_user_id`, `notify("invoice.draft_ready", email_action_label="Review draft")` with dedupe key `invoice.draft_ready:{invoice_id}`. The unique `auto_source_key` makes retries and duplicate dispatches create exactly one draft. The S5 invoice request is marked fulfilled when a builder opens the draft from the "From change order" picker (ctx-only S5 call; or by S5's system variant if it maps one).
- **Endpoints (Part B/C):** `GET /api/v1/projects/{project_id}/invoice-sources/milestones`, `POST /api/v1/projects/{project_id}/invoices/from-milestone`, `GET …/invoice-sources/estimate-lines`, `POST …/invoices/from-estimate-lines`, `GET …/invoice-sources/change-orders`, `POST …/invoices/from-change-order`. Reads: `invoices.manage` (the pickers are for creators); writes: `invoices.manage`.
- **Concurrency:** all Part B/C creates take the per-project advisory transaction lock before reading billed totals, so two simultaneous creations cannot over-bill; the partial unique index is the second guard for milestones and flat COs.

### Frontend
- `features/invoices/list/InvoicesListPage.tsx` (org list) and `project/ProjectInvoicesTab.tsx`: TanStack Table at `md+`, cards below (`InvoiceCard`: number, client, project, status badge with text, due date, total, balance via `formatMoney`); status filter chips (All, Draft, Sent, Viewed, Partially paid, Overdue, Paid, Void) and search in the URL (`validateSearch`); `useInfiniteQuery` + `LoadMoreButton`; empty states "No invoices yet" + "Create invoice" (with `invoices.manage`) and "No invoices match".
- `features/invoices/create/NewInvoiceSheet.tsx` (full-screen sheet below `md`): type chooser (Flat amount, Lines, From payment schedule, From estimate lines, From change order). `FlatOrLinesForm` (React Hook Form + Zod; `MoneyInput`, `QuantityInput`, `PercentInput`, a `TaxRateInput` component on `DecimalInput` with scale 3; line rows as stacked cards on phones; totals panel fed by a debounced `POST /invoices/calculate`, never computed in the browser); `MilestonePicker` (rows with label, percent, signed amount, "Invoiced" badge linking to the invoice, disabled when invoiced; empty: "No payment schedule on this project" + "Create a flat-amount invoice"); `EstimateLinesPicker` (grouped lines, checkbox + percent per line, remaining shown, sticky "Create draft" bar); `ChangeOrderPicker` (approved COs, "Full amount" or line selection). On success: navigate to `/invoices/$invoiceId`.
- `detail/InvoiceDetailPage.tsx` (owned from here on): header, lines, totals, notes, and `DraftEditorSlot` (S6-002: edit form + Discard with confirm, only while Draft). Generated calls only; query keys `["org", orgId, "invoices", …]`; mutations invalidate the list and project tab.
- Mobile: single column, 44 px targets, numeric keypads, sticky primary action.

### Security and tenancy
- Every endpoint: route dependency (`require_permission`/`require_any_permission`) **and** `ctx.require`/`has_any` in the service; project visibility through `require_visible_project` (PM on an unseen project gets 404); invoice reads filter `organization_id = ctx.organization_id` and visible projects.
- Source reads never return cost, markup or margin: the S2 budget-source line is mapped field by field into `EstimateLineSourceOut` (a test asserts the key set).
- System functions (`system_create_draft`, `system_create_change_order_draft`) take `organization_id` from the S5 `ChangeOrderApprovedPayload`, built server-side by S5; the project must belong to that organization (checked).
- No delete endpoint exists for any invoice table.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/invoices/test_create.py::test_flat_amount_draft` (one line, Draft, appears in project and org lists) |
| AC2, AC3, AC23 | `tests/invoices/test_math.py`: `line_amount` 3-decimal quantities; AC3 example (433.33 / 35.75 / 469.08 / 46.91 / 422.17); 0 % and 100 % tax; `0.005` -> `0.01`; `percent_of` 10 % of 250,000.00, 33.33 % of 100,000.01, 0.00 contract; `balance_state`, `payment_status`, `display_status` tables; floats raise `TypeError` |
| AC4 | `test_validation.py` (parametrized: JSON number amounts, 3 decimals, negative, zero flat amount, no lines, 201-char description, due before invoice date, tax 100.001 / 3 decimals OK / 4 rejected, retainage 50.01) |
| AC5 | `test_numbering.py::test_sequential`, `::test_concurrent_creates_unique` (two sessions, `asyncio.gather`), `::test_numbers_per_org`, `::test_discarded_number_not_reused` |
| AC6 | `test_edit.py::test_draft_edit_recomputes`, `::test_sent_invoice_lines_409` (status set via fixture), `::test_stale_base_version_409` |
| AC7 | `test_discard.py` (hidden from lists, row kept with who/when, number not reused, sent -> 409) |
| AC8, AC21, AC33 | `test_audit.py` (create, money edit with from/to strings, discard, from milestone, from lines, automatic draft with approver) |
| AC9 | `test_lists.py` (filters incl. overdue at org-local date, search by number and client, pagination, PM excluded from unseen project, totals are strings) |
| AC10, AC20, AC31 | `test_permissions.py` (Owner/PM/Office create; Field/Client/Sub 403 on every invoice endpoint; custom ctx with `financials.view` only reads and gets 403 on create) |
| AC11, AC20, AC32 | registry sections `invoices_core.py` (resources `invoices` get/list/update/delete-as-discard via `ApiAction`; `invoice_lines`, `invoice_counters`, `invoice_events` reached through the invoice) and `invoices_sources.py` (`ScopedRoute`s for the six source routes with proofs `test_sources_isolation.py::test_foreign_project_404`, `::test_foreign_milestone_404`, `::test_foreign_estimate_line_404`, `::test_foreign_change_order_404`) |
| AC12, AC13, AC22, AC34, AC35 | FE `InvoicesListPage.test.tsx` (cards at 375 px, empty states), `NewInvoiceSheet.test.tsx` (single column, 44 px, totals come from `/calculate` mock, values stay strings), `MilestonePicker.test.tsx`, `EstimateLinesPicker.test.tsx` (sticky action, empty state), `ChangeOrderPicker.test.tsx` |
| AC14-AC19 | `test_milestones.py` (list with signed amounts and invoiced flag; create uses the signed amount: 25,000.00 stays 25,000.00 after the contract value changes; second create 409; discard releases; unsigned proposal offers nothing; schedule not totalling 100 % still works; edits of due date/tax/retainage keep the line) |
| AC24-AC27, AC30 | `test_from_lines.py` (no cost/markup keys in the response, 7,500.00 at 33.33 % -> 2,499.75, 100.01 at 50 % -> 50.01, over 100 % -> 409 naming the line, concurrent over-billing -> one 409, discard releases), `test_from_change_order.py` (approved only, full and lines, guard) |
| AC28, AC29 | `test_change_order_draft.py` (subscriber discovered by the S5 registry; one draft, number assigned, not sent, CO number in description; dispatch job run twice and duplicate event -> one draft; flag off -> nothing; negative total -> no draft + credit notification; notification once) |

### Risks / open questions
1. Interfaces aligned with S2-006, S3-006 and S5 (layout doc "Interfaces S6 uses"). S6 tracks "invoiced" itself, so S3 needs no mark/release.
2. **S5 names (settled):** the picker uses `list_approved_change_orders_for_invoicing` (every approved CO); the subscriber uses `system_get_change_order_for_invoice` and copies the CO lines. S5 has no system variant of `mark_invoice_request_fulfilled`, so an auto draft leaves the S5 request open until the builder creates an invoice from that CO in the picker; the picker's "Requested" badge therefore also checks for an existing `co-approved:{id}` draft, so the builder is not prompted twice.
3. S5 says change orders only add, so AC29 is defensive.

### Work split and order
1. PR 1 (Part A): backend-dev (opus): migration, `math.py`, `core/**`, registry section, tests; frontend-dev: `make gen-api`, list, tab, sheet (flat and lines), detail frame and draft editor, tests.
2. PR 2 (Parts B+C): backend-dev: sources migration, services, the `change_orders/subscribers/invoice_draft.py` subscriber, sections, tests; frontend-dev: three pickers, tests.
3. Parallel with S6-005, S6-008, S6-009, S6-011, S6-013 (PR 1) and with S6-003/S6-004 (PR 2; disjoint files).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
