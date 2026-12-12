# S6-004: Offline payments, void, overdue and reminders, and cash-due dashboards

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 Invoices and payments, M3 dashboards |
| Size | L (three parts; Part A first because Parts B and C and S6-006 reuse its balance rules) |
| Dependencies | S6-001, S6-003, S1-010, S1-014 |
| Branch | `ticket/S6-004-offline-payments-void-overdue-and-cash-due` |

---

## User story
As an **office user or owner**, I want **to record a check, wire or cash payment, void mistakes, see invoices turn Overdue by themselves with polite automatic reminders, and see my cash due at a glance**, so that **my records match the money I received, I stop chasing money by phone, and I know my cash position**.

## Context
MVP spec M12 (offline payments; statuses Partially paid, Paid and Overdue; automatic reminders before the due date and when overdue), §6 (`Payment`) and M3 dashboards ("cash due", "invoiced vs. paid"). Roadmap risk table: "allow manual payment records as a fallback" to Stripe onboarding friction. Payments and invoices are never hard-deleted (CLAUDE.md rule 8): mistakes are corrected by voiding. **Part A owns the shared balance and status rules** that online payments (S6-006 settlement) reuse. **Part B** uses the cron slot from S6-001 (Vercel Cron to `/api/cron/...` with the cron secret; email work goes to queued jobs) and the organization's time zone (S1-001 `org_today`). **Part C** fills the "Cash due" placeholder card left by S1-014 and the "invoiced vs. paid" area of the S1-010 job dashboard, reading through the invoices service only; budgets and margins are out of scope. Mission principle 4: defaults over configuration (reminders on by default with a single switch).

## Acceptance criteria

### Part A: offline payments, balances, void
- [ ] AC1: Given a Sent, Viewed, Partially paid or Overdue invoice, when a user with `payments.manage` records a payment with method (check, wire, cash), amount, received date and optional reference and note, then the payment is saved, the invoice balance = total minus retainage held minus payments, and the status becomes Partially paid (balance above 0) or Paid (balance 0.00).
- [ ] AC2: Amounts: strings with at most 2 decimals, above zero. A payment larger than the balance is rejected with "That is more than the balance of $X" (422); the balance never goes negative. A payment on a Draft, Paid or Void invoice is rejected (409). The received date cannot be in the future (organization time zone) and cannot be before the invoice date.
- [ ] AC3: Given two payments recorded at the same moment that together exceed the balance, then only one can succeed (the other is rejected as above); no double-counting. A duplicate submit with the same idempotency key records once.
- [ ] AC4: Retainage: given an invoice with retainage held, then it is Paid when the amount due now is fully paid, and the held retainage is displayed as "Retainage held" and not as a balance.
- [ ] AC5: Voiding a payment: given a recorded payment made in error, when a user with `payments.manage` voids it with a reason, then the payment stays visible marked Void, no longer counts, the invoice balance and status are recalculated (Paid can go back to Partially paid or Sent/Viewed), and the action is audited. Online (card or ACH) payments cannot be voided here (409 "Refund it in Stripe"); refunds are out of scope.
- [ ] AC6: Voiding an invoice: given a Sent, Viewed, Partially paid or Overdue invoice with no counted payments, when a user with `invoices.manage` voids it with a reason, then it is marked Void, disappears from the client's payable list (the client portal shows it as Void or not at all), cannot be paid, and its milestone or source-line billing is released (S6-002 AC16 and AC26). A Paid or Partially paid invoice cannot be voided (409 with "Void the payments first"). The invoice number stays reserved.
- [ ] AC7: Given an invoice with open Checkout sessions (S6-006) and no payment in progress, when the user voids it, then those sessions are expired at Stripe and the void succeeds; if a payment completes in the race, it is recorded and flagged "Paid after void" (S6-006 AC29). An ACH payment already submitted and still processing blocks the void with a message until it resolves.
- [ ] AC8: Detail screen shows a payments table (date, method, reference, amount, who recorded, Void state) and the running balance, as 2-decimal strings.
- [ ] AC9: Permissions: Owner and Office (`payments.manage`) can record and void payments. Project Manager can view payments but gets 403 recording or voiding payments (can void an invoice with no payments). Field, Client, Sub get 403. Tenancy: another organization (or inaccessible project) gets 404; registered with proof tests; the new payments table has the standard isolation tests.
- [ ] AC10: Audit: every payment recorded, payment voided and invoice voided writes `audit_log` with actor, amounts and reason. No payment or invoice row is deleted; a test asserts the absence of any delete path.
- [ ] AC11: Notifications: when an invoice becomes Paid, the project manager and owner are notified (`notify()`).
- [ ] AC12: Mobile: the "Record payment" sheet is usable at 375 px with 44 px targets and a numeric keypad for the amount.
- [ ] AC13: Money unit tests: sums of many small payments (for example 3 x 33.33 against 99.99) reach exactly Paid; 0.01 remaining stays Partially paid.

### Part B: overdue status and automatic reminders
- [ ] AC14: Given a Sent, Viewed or Partially paid invoice with balance above 0 whose due date is before today in the organization's time zone, then it is shown as Overdue (with days overdue) everywhere (lists, detail, client portal, PDF label), within a day at most; a Paid or Void invoice is never Overdue. When a payment brings the balance to 0 it becomes Paid; a partial payment keeps it Overdue while the due date is past.
- [ ] AC15: Default reminder schedule (organization-wide): 3 days before the due date, on the due date, and 3, 7 and 14 days after it. Each reminder is an email to the invoice's client recipients with the amount due and the portal link, sent at most once per step per invoice, even if the cron runs twice or is retried (idempotent).
- [ ] AC16: No reminder is sent for Draft, Paid, Void invoices, or invoices with a balance of 0.00; a reminder step is skipped (not sent late) if the invoice only became eligible after that step's day passed, except the overdue steps, which send on the next run when the invoice is first found overdue.
- [ ] AC17: A Partially paid invoice reminds for the remaining balance, never the original total.
- [ ] AC18: Settings: a user with `invoices.manage` can turn automatic reminders on or off for the organization (default on) and per invoice ("Pause reminders"); a paused invoice and an organization with reminders off send nothing. Other schedule steps are not editable in this sprint.
- [ ] AC19: Reminder log: the invoice history shows each reminder sent (step, date, recipients). The builder (project manager and owner) gets one in-app notification per invoice that becomes Overdue.
- [ ] AC20: Cron: the handler requires the cron secret bearer token (401 otherwise); it processes organizations in batches and enqueues one email job per reminder; a failure on one invoice does not stop the others. A run for 1,000 invoices completes within the function time limit by enqueuing.
- [ ] AC21: Time zone: a test shows an invoice due "today" in `America/Los_Angeles` is not Overdue at 02:00 UTC the next day while still "today" locally, and is Overdue the following local day.
- [ ] AC22: Permissions and tenancy: reminders only reach recipients of that invoice in that organization; the cron handler never mixes organizations (test with two organizations and different time zones). Toggle endpoints: Owner, Project Manager and Office allowed; Field, Client, Sub 403; other organization 404.
- [ ] AC23: Mobile: the pause control and reminder history are usable at 375 px.
- [ ] AC24: Reminders keep going out for already-sent invoices when the builder's trial has expired or the plan is canceled (the builder is owed money and the client is free; see S6-011 AC15). A test with an expired trial shows the reminder is still sent. Pausing and the organization switch (AC18) remain the only ways to stop them.

### Part C: cash due and invoiced vs. paid
- [ ] AC25: Given a user with `financials.view`, when they open the home screen, then a "Cash due" card shows: total outstanding (sum of balances of Sent, Viewed, Partially paid, Overdue invoices), overdue total and count, and due in the next 7 days, each as a 2-decimal amount linking to the Invoices list with the matching filter. Draft and Void invoices are excluded; retainage held is excluded from outstanding.
- [ ] AC26: The card lists up to 5 overdue invoices (number, client, project, days overdue, balance), oldest first, each linking to the invoice. Paid-in-last-30-days total is also shown.
- [ ] AC27: Given a project, the job dashboard shows "Invoiced vs. paid": total invoiced (non-void, non-draft), total paid, outstanding, and a simple bar of paid over invoiced; with contract value shown for context only to roles with `financials.view`. Amounts are exact sums of 2-decimal values (unit test with 3 invoices of 33.33).
- [ ] AC28: Roles: users without `financials.view` (Field) do not see the cards and the data is not sent to them (raw response check). Project Manager sees only projects they may see; the home "Cash due" for a Project Manager covers projects they can see.
- [ ] AC29: Tenancy: figures cover only the signed-in organization (two-organization test); new routes are registered in the isolation registry with proof tests.
- [ ] AC30: "Today" and "next 7 days" use the organization's time zone (`org_today`).
- [ ] AC31: Empty state: "No invoices outstanding" and "Nothing invoiced yet" with a link to create an invoice for roles allowed; the card fails independently of other cards.
- [ ] AC32: Performance: with 2,000 invoices in the organization the card data loads in under 1 second in the test environment.
- [ ] AC33: Mobile: cards stack in one column at 375 px with 44 px targets.

## Out of scope
- Refunds, chargebacks, credit memos, write-offs, lien waivers, bank reconciliation and accounting sync.
- Online payments and their settlement (S6-006).
- Late fees and interest, editable reminder schedules, SMS reminders (Phase 4), phone-call tasks, dunning for the builder's own subscription (S6-012).
- Cash-flow forecasting, aging buckets beyond overdue, charts over time, budget vs. actual (Sprint 5), exports.

## Dependencies
- **Depends on:** S6-001 (cron slot), S6-003 (sent invoices, recipients, status model), S1-010 (job dashboard frame), S1-014 (home dashboard card slot).
- **Blocks:** S6-006 (balance and status rules), S6-016.
- **Can be built in parallel with:** S6-005, S6-008, S6-009, S6-011, S6-013, S6-015. Not with S6-002 or S6-003 on the same files unless the architect splits the invoices module.

---

## Technical approach
*(cto-architect)*

Layout and rules: `docs/architecture/sprint6-get-paid-layout.md`. **Two PRs:** PR 1 = Parts A+C (needs S6-002 PR 1; parallel with S6-003); PR 2 = Part B (needs S6-003, because reminders reuse its email delivery). Owns `payments/core/**`, `invoices/ledger/**`, `invoices/summary/**`, `invoices/reminders/**`, `templates/email/invoice_reminder.*`, FE `features/invoices/{payments,reminders,dashboard}/**` and slots `PaymentsSlot`, `VoidActionSlot`, `RemindersSlot`. Full review (money, audit).

### Data / migrations
**PR 1 `…_payments_core`** creates the **complete** `payments` table (S6-006/S6-007 add no columns):

| Column | Type | Notes |
|---|---|---|
| `id`, `organization_id` FK, `invoice_id` FK `invoices.id`, `project_id` | UUID | |
| `source` | varchar(10) | `offline`, `stripe` |
| `method` | varchar(10) | check, wire, cash, card, ach |
| `status` | varchar(10) | `recorded`, `void` |
| `amount` | NUMERIC(14,2) > 0 | invoice portion (what reduces the balance) |
| `card_fee_amount`, `application_fee_amount` | NUMERIC(14,2) default 0 | S6-006/S6-007 |
| `gross_amount` | NUMERIC(14,2) | amount collected (offline: = amount) |
| `counted` | bool default true | false when paid after void (S6-006 AC29) |
| `flags` | jsonb default `{}` | `paid_after_void`, `amount_mismatch`, `overpaid_by` (strings) |
| `received_on` date, `received_at` timestamptz | | org-local date and instant |
| `reference` varchar(100), `note` varchar(500) | NULL | internal; never sent to clients |
| `recorded_by_user_id` | NULL | null for Stripe |
| `stripe_payment_intent_id`, `stripe_checkout_session_id`, `stripe_account_id` | varchar(255) NULL | |
| `request_id` | uuid NULL | idempotency key |
| `voided_at`, `voided_by_user_id`, `void_reason varchar(500)` | | |
| `receipt_sent_at` | timestamptz NULL | S6-006 |
| `created_at` | | |

Constraints: partial `uq (organization_id, stripe_payment_intent_id) WHERE stripe_payment_intent_id IS NOT NULL`, partial `uq (organization_id, request_id)`, `ix (organization_id, invoice_id, received_at)`, `ix (organization_id, received_on)`; `CHECK (amount > 0)`.

**PR 2 `…_invoice_reminders`:** `invoice_reminder_settings(organization_id PK FK, reminders_enabled bool NOT NULL DEFAULT true, updated_by_user_id, updated_at)` (missing row = enabled); `invoice_reminders(id, organization_id, invoice_id FK, step varchar(10), status varchar(10) (pending, sent, skipped), event_id NULL, basis_due_date date, created_at, sent_at)` with `uq (organization_id, invoice_id, step)` (at most once per step per invoice, AC15).

### Backend
**Part A, ledger in `invoices/ledger/service.py`** (the only writer of `amount_paid`, `balance`, payment-driven status and void):
```python
async def system_lock_invoice(db, *, organization_id, invoice_id) -> LedgerInvoice      # FOR UPDATE; LedgerInvoice{id, project_id, number, status, amount_due_now, amount_paid, balance, invoice_date, pending_online_amount, checkout_open_until, voided}
async def system_set_amount_paid(db, *, organization_id, invoice_id, amount_paid: Decimal, last_payment_at: datetime | None, actor_user_id: UUID | None) -> LedgerInvoice
    # balance_state + payment_status from invoices.math (void stays void); paid_at set on first PAID; doc_revision++, lock_version++;
    # event PAID on transition; notify("invoice.paid", PM on the project team + owners, dedupe f"invoice.paid:{id}:{paid_at}", email_action_label="View invoice") (AC11)
async def system_set_online_pending(db, *, organization_id, invoice_id, amount: Decimal, since: datetime | None) -> None   # S6-006
async def system_set_checkout_open_until(db, *, organization_id, invoice_id, until: datetime | None) -> None                # S6-006
async def void_invoice(db, ctx, invoice_id, *, reason: str) -> InvoiceDetailOut
    # invoices.manage; caller already holds the lock; status in (sent, viewed) and amount_paid == 0, else 409 invoice_has_payments "Void the payments first";
    # pending_online_amount > 0 (ACH submitted, still processing) -> 409 payment_processing "A bank payment is processing; try again when it clears" (AC7);
    # Draft -> 409 (discard instead); status void, voided_at/by, void_reason, checkout_open_until = NULL;
    # sources.service.release_for_invoice(reason="voided"); event VOIDED; audit invoice.voided {reason, total, expired_sessions}
```
**Void orchestration (AC7)** lives in `payments/core/service.py` (payments may call invoices, never the reverse), and the route `POST /api/v1/invoices/{id}/void` is declared in `payments/core/router.py`:
```python
async def void_invoice_and_expire_sessions(db, ctx, api: ConnectApi | None, invoice_id, *, reason: str) -> InvoiceDetailOut
    # invoices.ledger.system_lock_invoice; pending_online_amount > 0 -> 409 payment_processing;
    # payments.checkout.service.system_expire_open_sessions(db, api, organization_id=…, invoice_id=…) (S6-001 stub returns 0; S6-006 body:
    #   expire every open session at Stripe and mark it expired; "already_complete" does not block: the payment settles later and is flagged "Paid after void");
    # then invoices.ledger.service.void_invoice(...); one commit
```
**Part A, `payments/core/`:**
```python
async def record_offline_payment(db, ctx, invoice_id, data: OfflinePaymentIn, *, request_id: UUID | None) -> PaymentOut
    # payments.manage; same request_id already stored -> return it (AC3); lock invoice; status in (sent, viewed, partially_paid) else 409 invoice_not_payable;
    # received_on <= org_today and >= invoice_date else 422; amount > balance -> 422 amount_exceeds_balance "That is more than the balance of $X";
    # insert, ledger.recompute, event PAYMENT_RECORDED, audit payment.recorded {method, amount, reference_present}
async def void_payment(db, ctx, payment_id, *, reason: str) -> PaymentOut
    # payments.manage; source stripe -> 409 refund_in_stripe "Refund it in Stripe"; already void -> 409; lock invoice first, then payment;
    # status void, recompute, event PAYMENT_VOIDED, audit payment.voided {amount, reason}
async def list_payments(db, ctx, invoice_id) -> list[PaymentOut]                  # financials.view; PaymentOut{id, received_on, method, reference, amount, card_fee_amount, recorded_by_name, status, flags, void_reason}
async def system_list_payments_for_document(db, *, organization_id, invoice_id) -> list[ClientPaymentOut]   # replaces the S6-001 stub; counted, recorded only; no reference or note
async def system_sum_received(db, *, organization_id, since: date, project_ids: Select | None) -> Decimal      # for the cash-due card
# payments/core/ledger.py
async def recompute(db, *, organization_id, invoice_id, actor_user_id) -> LedgerInvoice
    # amount_paid = SUM(amount) WHERE status='recorded' AND counted; last_payment_at = MAX(received_at); calls invoices.ledger.system_set_amount_paid
```
`OfflinePaymentIn{method: Literal["check","wire","cash"], amount: MoneyInput (> 0), received_on: date, reference?: str ≤ 100, note?: str ≤ 500}`. The invoice row lock taken before validating the amount serializes concurrent payments (AC3). Retainage (AC4) needs nothing extra: `amount_due_now` already excludes it, and `balance` never includes it.

**Part C, `invoices/summary/service.py`** (`financials.view`; visible projects only via `projects.service.visible_project_ids_select(ctx)`; `today = orgs.org_today(ctx)`):
```python
async def cash_due(db, ctx) -> CashDueOut
    # one aggregate query over invoices (status in sent/viewed/partially_paid, not discarded): total_outstanding = SUM(balance),
    # overdue_total/count (due_date < today), due_next_7_total (today <= due_date <= today+7); top 5 overdue oldest first with client and project names;
    # paid_last_30_total = payments.core.service.system_sum_received(since=today-30)
async def project_invoice_summary(db, ctx, project_id) -> ProjectInvoiceSummaryOut
    # total_invoiced = SUM(total) non-draft non-void; total_paid = SUM(amount_paid) (invoice portions only, never fees); outstanding = SUM(balance);
    # paid_pct string "45.00"; contract_value from S5-001 projects.service_contract.get_contract_value(db, ctx, project_id)
```
Index from S6-002 `(organization_id, status, due_date)` keeps 2,000 invoices well under 1 s (AC32 test with 2,000 rows).

**Part B, reminders (`invoices/reminders/`)**
- `cron.run(db, jobs, settings, *, now)` (replaces the S6-001 stub): keyset batches of 500 `SELECT DISTINCT organization_id FROM invoices WHERE status IN ('sent','viewed','partially_paid') AND balance > 0 AND discarded_at IS NULL`, enqueue `invoices.reminders_for_org {organization_id, run_at}` per organization; returns counts. No plan check anywhere on this path (AC24).
- Job `reminders_for_org`: settings disabled -> return; `today = orgs.system_org_today(organization_id)`; for candidate invoices of that organization only (batches of 500, `reminders_paused = false`), each inside `db.begin_nested()` so one failure is logged (Sentry) and skipped (AC20):
  - steps: `before_3` only when `today == due-3`; `due` only when `today == due`; overdue: the largest N in (14, 7, 3) with `today >= due+N` whose row doesn't exist is sent, smaller unsent overdue steps are inserted as `skipped` (AC16: never sent late, but the first overdue run sends);
  - `INSERT … ON CONFLICT DO NOTHING RETURNING id`: only a new row proceeds; event `REMINDER_SENT {step, recipients}`; `delivery.service.system_queue_client_emails(kind="reminder", event_id, contact_ids = recipients of the latest sent/resent event)` (template `invoice_reminder`: balance due now, due date, days overdue, portal link);
  - Overdue notice: display status overdue and `overdue_notified_at IS NULL` -> set it, event `OVERDUE`, `notify("invoice.overdue", PM on the project team + owners, dedupe f"invoice.overdue:{id}")` (AC19).
- Endpoints: `GET`/`PUT /api/v1/invoice-settings/reminders` (`ReminderSettingsOut{reminders_enabled}`; `invoices.manage`; audit `invoice_settings.reminders_changed`), `POST /api/v1/invoices/{id}/reminders/pause` and `/resume` (`invoices.manage`; event and audit), `GET /api/v1/invoices/{id}/reminders` (`list[ReminderOut{step, status, sent_at}]`, `financials.view`).

**Endpoints (Parts A, C)**

| Method and path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/invoices/{invoice_id}/payments` | | `list[PaymentOut]` | `financials.view` |
| `POST /api/v1/invoices/{invoice_id}/payments` | header `Idempotency-Key`; `OfflinePaymentIn` | 201 `PaymentOut`; 409, 422 | `payments.manage` |
| `POST /api/v1/payments/{id}/void` | `{reason: 1..500}` | `PaymentOut`; 409 | `payments.manage` |
| `POST /api/v1/invoices/{id}/void` (in `payments/core/router.py`) | `{reason: 1..500}` | `InvoiceDetailOut`; 409, 502 (Stripe unreachable: nothing voided) | `invoices.manage` |
| `GET /api/v1/dashboard/cash-due` | | `CashDueOut` | `financials.view` |
| `GET /api/v1/projects/{project_id}/invoice-summary` | | `ProjectInvoiceSummaryOut` | `financials.view` |

### Frontend
- `PaymentsSlot`: payments table (date, method label, reference, amount, recorded by, "Void" badge and reason), running balance, "Record payment" (`payments.manage`) opening `payments/RecordPaymentSheet.tsx` (method radio, `MoneyInput` with `inputMode="decimal"`, date input defaulting to today, reference, note; server error for the balance shown inline; one `Idempotency-Key` per opening) and "Void payment" with a reason (hidden for card/ACH with the text "Refund it in Stripe"). Shows "Retainage held" separately from the balance.
- `VoidActionSlot`: "Void invoice" for `invoices.manage` on Sent/Viewed without payments; dialog with reason; disabled with reason ("Void the payments first", "A bank payment is processing"); open card checkouts do not block (they are expired on void).
- `RemindersSlot`: "Pause reminders" switch and the reminder list (step label, date).
- `reminders/InvoiceSettingsPage.tsx` at `/settings/invoices` (placeholder route from S6-001): "Send automatic reminders" switch and the fixed schedule described in words.
- `dashboard/CashDueCard.tsx` (home; rendered only with `financials.view`; its own query so it fails alone): total outstanding, overdue total and count, due in 7 days, paid last 30 days, each linking to `/invoices?status=…`; up to 5 overdue rows; empty "No invoices outstanding" with "Create an invoice" link for `invoices.manage`. `dashboard/ProjectInvoicesCard.tsx` (job dashboard): invoiced, paid, outstanding, a bar whose width is the server's `paid_pct`, contract value line when present; empty "Nothing invoiced yet".
- 375 px: sheets full screen, cards one column, 44 px targets.

### Security and tenancy
- Every write locks the invoice row; Stripe payments cannot be voided here; no DELETE route or service exists for `payments`, `invoices`, `invoice_reminders` (test walks routes and greps services for `delete(` on these models).
- Summary endpoints and cards: `financials.view` in the route and the service; Field gets 403 and the card is not rendered, so no figures reach Field (raw response test).
- Cron and reminder jobs take `organization_id` from rows they selected themselves; every query in the job filters by it; emails go only to that invoice's recorded recipients.

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC2, AC4 | `tests/payments/test_offline.py` (partial then paid; status labels; 422 above balance with the message; 409 on Draft/Paid/Void; future and before-invoice dates 422; retainage invoice becomes Paid at amount due now) |
| AC3 | `::test_concurrent_payments_one_succeeds` (two sessions, gather; one 422, sum never exceeds), `::test_same_idempotency_key_records_once` |
| AC5 | `test_void_payment.py` (Paid -> Partially paid -> Viewed; stripe payment 409; audit) |
| AC6, AC7 | `tests/invoices/test_void_invoice.py` (void releases milestone and line sources; with payments 409; number stays; processing ACH -> 409 `payment_processing`; open sessions -> expire hook called and void succeeds (spy in PR 1; S6-006 adds `test_void_expires_sessions.py` with the fake: sessions expired at Stripe, `already_complete` still voids and the later settlement is flagged paid after void; Stripe error -> 502 and invoice not voided)) |
| AC8, AC12, AC23 | FE `PaymentsSlot.test.tsx`, `RecordPaymentSheet.test.tsx` (numeric keypad, 44 px, string values), `RemindersSlot.test.tsx` |
| AC9, AC22 | `test_payments_permissions.py` (Owner/Office record and void; PM 403 recording, may void a payment-free invoice; Field/Client/Sub 403); sections `payments_offline.py` (`payments` resource: list via `RecordRef(invoice)`, `ApiAction` void) and `invoices_ledger.py` (`ApiAction` invoice void) |
| AC10 | `test_payments_audit.py`; `test_no_delete_paths.py` |
| AC11 | `test_paid_notification.py` (once per transition) |
| AC13, AC27 | `tests/invoices/test_ledger_math.py` (3 x 33.33 -> Paid at 99.99; 0.01 left stays Partially paid; three 33.33 invoices sum to 99.99 in the summary) |
| AC14 | `test_overdue.py` (display status everywhere: list, detail, portal, PDF render key; partial payment keeps Overdue; Paid/Void never) |
| AC15-AC17 | `tests/invoices/test_reminders.py` (each step on its day; cron twice -> one email; late eligibility skips before/due steps but sends the latest overdue step once; partial invoice reminds for the balance) |
| AC18 | `::test_org_switch_off_and_invoice_paused_send_nothing` |
| AC19 | `::test_reminder_events_in_history`, `::test_overdue_notification_once` |
| AC20 | `test_reminders_cron.py` (401 without secret; batches; a raising invoice doesn't stop others; 1,000 invoices only enqueue, measured) |
| AC21 | `::test_los_angeles_due_today_not_overdue_at_0200_utc` |
| AC22 | `::test_two_orgs_two_time_zones_never_mixed`; section `invoices_reminders.py` (settings resource; pause/resume `ApiAction`s) |
| AC24 | `::test_expired_trial_still_reminds` (billing state set to trial_expired through the S6-011 service or a direct row in PR 2) |
| AC25, AC26, AC30-AC33 | `tests/invoices/test_cash_due.py` (figures, draft/void/retainage excluded, top 5 oldest, paid last 30, 7-day window in org zone, 2,000 invoices < 1 s); FE `CashDueCard.test.tsx` (independent failure, empty state, links) |
| AC27-AC29 | `test_project_summary.py`; Field 403 raw check; section `invoices_summary.py` (`ScopedRoute`s with proofs `test_summary_isolation.py::test_cash_due_two_orgs`, `::test_project_summary_foreign_404`) |

### Risks / open questions
1. AC7 (as updated by product-manager): void expires open Checkout sessions and blocks only while an ACH payment is processing. The Stripe call happens under the invoice lock before commit; if the commit then fails, the sessions are expired but the invoice is not voided (harmless: the client can press Pay again).
2. Reminder recipients are the last send's recipients; a client added to the project later gets reminders only after a Resend.

### Work split and order
1. PR 1: backend-dev (opus): payments migration, ledger, offline payments, void, summary, sections, tests; frontend-dev: payments, void, cards, tests.
2. PR 2 (after S6-003): backend-dev: reminders migration, cron, jobs, settings and pause endpoints, tests; frontend-dev: reminders slot and settings page.
3. Parallel with S6-003 (PR 1), S6-005, S6-006 PR 1, subs and billing tracks.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
