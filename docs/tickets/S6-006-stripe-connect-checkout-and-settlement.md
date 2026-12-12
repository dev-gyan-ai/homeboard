# S6-006: Stripe Connect onboarding, client Checkout payment and webhook settlement (test mode)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 Online payments, M13 |
| Size | L (three parts that must be reviewed together as one money flow; Part A can start as soon as S6-005 is merged) |
| Dependencies | S6-001, S6-003, S6-004, S6-005 |
| Branch | `ticket/S6-006-stripe-connect-checkout-and-settlement` |

---

## User story
As a **builder owner**, I want **to connect my company to Stripe from inside the app in a few minutes**, so that **clients can pay me by card or bank transfer and the money goes to my bank**. As a **homeowner**, I want **to pay an invoice by card or bank transfer from my phone in a few taps**, so that **I settle my bill without writing a check or calling the builder**. As a **builder**, I want **an invoice to show as paid, with the payment recorded, as soon as Stripe confirms the money**, so that **my books are right without checking Stripe and my client gets a receipt**.

## Context
Roadmap risk table: "Stripe Connect onboarding friction for builders: use Stripe Express onboarding inside the app; allow manual payment records as a fallback." MVP spec M12: "ACH and card, plus Apple/Google Pay through Stripe Checkout... Webhooks mark invoices paid" and §6 (`Organization.stripe_connect_id`, `Payment`). Tech stack §8: webhooks verified and idempotent; idempotency keys on payment endpoints. Test mode only: no real identity, bank or card data. **Part A** Connect onboarding (Owner only, `billing.manage`; account events arrive through S6-005). **Part B** the client is sent to Stripe-hosted Checkout, created on the builder's connected account for the invoice balance; marking paid happens only from webhooks, never from the browser return. **Part C** turns verified Stripe events (de-duplicated by S6-005) into `Payment` records using the balance and status rules from S6-004 Part A; card payments settle immediately, ACH is asynchronous. This is a money, credentials and security sensitive ticket: full review (two rounds), built with the developer agents on opus.

## Acceptance criteria

### Part A: Connect Express onboarding for the builder
- [ ] AC1: Given an Owner with no connected account, when they open Settings > Payments and press "Set up online payments", then a Stripe Express connected account is created once for the organization and the browser is sent to Stripe's hosted onboarding; when they return to the app, the screen refreshes and shows the current status.
- [ ] AC2: Statuses shown with plain words: "Not set up", "Setup incomplete (Stripe needs more information)" with a "Continue setup" button, "Active: you can accept card and bank payments", "Restricted: action needed" with a button to Stripe's update link. A "Test mode" badge shows when the platform keys are test keys.
- [ ] AC3: Status is kept current by Stripe's account-updated events (through S6-005) and refreshed on return; a test posts a signed event that makes the account active and the status changes without the user reloading Stripe.
- [ ] AC4: Idempotency: pressing the button twice, or two tabs, creates one connected account (never two); an expired onboarding link is replaced by a fresh one on the next press.
- [ ] AC5: Abandon: given the Owner leaves Stripe midway, then the status is "Setup incomplete" and nothing breaks; clients see no Pay button (S6-003 AC25).
- [ ] AC6: Permissions: only the Owner (`billing.manage`) can start, continue or see account details (the Stripe account id is never sent to other roles). Project Manager, Office and Field get 403 on those endpoints; users with `financials.view` can read only a boolean "online payments active" and the status label, so invoice screens can show or hide Pay.
- [ ] AC7: Tenancy: a connected account belongs to exactly one organization (unique); another organization cannot read or change it (404); events for an account map only to its organization. Registered in the isolation registry with get and update isolation tests.
- [ ] AC8: Audit: account created, status changes (not active to active and so on) and "continue setup" requests are written to `audit_log`.
- [ ] AC9: Not configured: with no Stripe keys in the environment, the screen says "Online payments aren't available in this environment" and the Owner can still record offline payments (S6-004).
- [ ] AC10: Returning from Stripe with an error or a cancelled flow shows a friendly message with a retry; the return address only accepts known app paths (no open redirect).
- [ ] AC11: Mobile: the Payments settings screen and its buttons are usable at 375 px with 44 px targets.
- [ ] AC12: A test helper or documented script can create a fully onboarded test-mode connected account for development and end-to-end tests (needed by S6-016), and links it to a given organization only when the environment is local or test.

### Part B: client pays with Stripe Checkout (card or ACH)
- [ ] AC13: Given a signed-in client of the project, a Sent, Viewed, Partially paid or Overdue invoice with balance above 0, and an active connected account, when the client presses "Pay", then a Checkout session is created for the full balance and the browser goes to Stripe's hosted page offering card and US bank account (ACH); Apple Pay and Google Pay appear where Checkout shows them for the device.
- [ ] AC14: The amount is calculated on the server from the stored balance, never from client input. A test shows a balance of 1,234.56 becomes 123456 minor units exactly, with no float anywhere, and tampered amounts in the request body are ignored or rejected.
- [ ] AC15: The session carries the invoice, organization and project identifiers (so settlement can match the payment), a description with the invoice number and builder name, and the client's email prefilled. It expires in 24 hours at most.
- [ ] AC16: Idempotency: pressing Pay twice quickly, or reloading, reuses the open session or creates one equivalent session; never two live sessions that could both succeed in a way that pays twice. If the balance changed since the session was created (an offline payment was recorded), the old session is expired and a new one is made for the new balance.
- [ ] AC17: Return pages: after paying, the client returns to the invoice and sees "Thanks, we're confirming your payment" (not "Paid") until the webhook arrives; the page refreshes itself until the status changes or shows "Bank payments can take a few business days" for ACH. After cancelling at Stripe, the client returns to the invoice with no change and no error.
- [ ] AC18: Blocked cases: given the builder has no active connected account, the invoice is Draft, Paid or Void, the balance is 0.00, or the plan or trial does not allow online payments, then the request returns 409 with a clear reason and the portal shows no Pay button. A client of another project, another client of the same organization, a builder-only user, and another organization's user get 404 or 403 as the portal pattern dictates.
- [ ] AC19: Builder preview: users with `invoices.manage` see a "Copy payment link" action on a sent invoice (the link requires the client to sign in), but cannot pay on a client's behalf.
- [ ] AC20: Stripe unavailable: if Stripe returns an error, the client sees "We couldn't start the payment. Please try again" and the builder sees nothing wrong; the error is logged without secrets.
- [ ] AC21: Audit: payment attempts started are logged (invoice, amount, session id) without card data.
- [ ] AC22: Mobile and accessibility: Pay button is full width and at least 44 px at 375 px, the invoice and balance are visible above it, and the return states are announced to screen readers.
- [ ] AC23: Tests use the fake Stripe; one end-to-end check against Stripe test mode is covered in S6-016.

### Part C: payment settlement from Stripe webhooks
- [ ] AC24: Given a signed "checkout completed and paid" event for a card payment, when processed, then one payment (method card, amount, Stripe payment id, received time) is recorded on the invoice, the balance is reduced, and the status becomes Paid or Partially paid by the S6-004 rules. The client portal shows Paid without the client doing anything.
- [ ] AC25: ACH: given a completed event whose payment is still pending, then the invoice shows "Payment processing" (amount, date started) and stays unpaid; when the "async payment succeeded" event arrives, the payment is recorded (method ACH) and the invoice updates; when the "async payment failed" event arrives, the pending state is removed, the invoice stays payable, the client and the builder are notified ("Your bank payment failed"), and the client can try again.
- [ ] AC26: Idempotency: given the same payment delivered by duplicate or concurrent events, or the same Stripe payment id arriving through two different event types, then exactly one payment is recorded (a uniqueness rule on the Stripe payment id per organization). A duplicate event returns 200 with no change.
- [ ] AC27: Matching and tenancy: the invoice is found by identifiers carried on the session AND the event must come from the connected account that belongs to the invoice's organization; a mismatch (wrong account, unknown invoice, invoice of another organization) records nothing, is stored as unmatched or failed, and alerts the platform (Sentry), without exposing data.
- [ ] AC28: Amount handling: the recorded amount is the amount Stripe actually collected for the invoice portion, converted from minor units to a 2-decimal Decimal exactly. If the collected amount exceeds the current balance (for example the builder recorded a check meanwhile), then the payment is still recorded (the money moved), the balance stays at 0.00 (never negative), the invoice shows "Overpaid by $X" and the Owner is notified to refund in Stripe. A test covers an exact payment, an underpayment and an overpayment.
- [ ] AC29: Void and late events: a payment for an invoice that was voided after the session started is recorded and flagged "Paid after void" with an Owner notification; nothing else changes about the void.
- [ ] AC30: Notifications: the builder (project manager, owner, office) gets "Invoice INV-0001 paid" and the client receives a receipt email (amount, invoice number, builder name, date, method, remaining balance) through `notify()`; each is sent once per payment even if processing is retried.
- [ ] AC31: Refunds and disputes: refund and dispute events are stored (via S6-005), do not change invoice balances in this sprint, and notify the Owner "A refund or dispute was recorded in Stripe; update your records manually"; no error is raised.
- [ ] AC32: Retries: a failure while recording (for example a database error) returns a failure to the receiver so Stripe retries, and the retry records once.
- [ ] AC33: Audit: each online payment recorded, pending created and failed is written to `audit_log` with the Stripe payment id and amounts; online payments can never be edited or deleted by users (S6-004 AC5).
- [ ] AC34: Platform fee fields: when an application fee or card-fee surcharge applies (S6-007), the payment stores them separately and only the invoice portion reduces the balance; before S6-007 these fields are empty.
- [ ] AC35: Money unit tests: minor unit conversion for 0.01, 999999999.99, amounts with trailing zeros; a sequence of partial and overlapping payments; no float is used (a static check or review item).
- [ ] AC36: Tenancy tests: events for organization A's invoice never create data under organization B; payment tables are registered with isolation tests.

## Out of scope
- Live mode and real verification (Phase 2); disconnecting or replacing a connected account; payout schedule settings; 1099 reporting; custom Stripe branding; payout or balance dashboards (the Owner uses the Stripe dashboard).
- Partial online payments, saved cards or "pay later", payment plans, tips, receipts as PDF, multiple invoices in one payment, currency other than USD.
- Refund and dispute handling, payouts and payout reconciliation, Stripe balance reports, automatic retry of failed ACH, subscription events (S6-012).
- Gating by plan (S6-014) and the application fee and fee pass-through settings (S6-007).

## Dependencies
- **Depends on:** S6-001, S6-003 (sent invoices, portal invoice page), S6-004 (balance and status rules), S6-005 (receiver and registry).
- **Blocks:** S6-007, S6-014, S6-016, S6-017.
- **Can be built in parallel with:** subs track (S6-008, S6-009, S6-010), billing track (S6-011, S6-012, S6-013, S6-015). Part A (Connect) may start as soon as S6-005 is merged, while S6-003 and S6-004 are still in progress; Parts B and C wait for them. Not with S6-007 (shared payment files).

---

## Technical approach
*(cto-architect)*

Implements DR-0025 (Express, **direct charges** through hosted Checkout on the connected account, connect webhook endpoint) and DR-0027 (fakes, signed events). **Two PRs:** PR 1 = Part A (after S6-005); PR 2 = Parts B+C together (after S6-003 and S6-004 PR 1), one money flow, full review in two rounds, opus. Owns `payments/{connect,checkout,settlement}/**`, `payments/stripe_handlers.py`, `core/stripe/connect_api.py`, `tests/fakes/stripe_connect.py`, templates `payment_receipt.*`, `payment_bank_failed.*`, FE `features/payments/settings/PaymentsSettingsPage.tsx`, `features/portal/invoices/slots/PaySlot.tsx`, `features/invoices/detail/slots/OnlinePaymentSlot.tsx`, sections `payments_connect.py`, `payments_checkout.py`.

### Data / migrations
**PR 1 `…_connected_accounts`:** `connected_accounts(id, organization_id FK UNIQUE, stripe_account_id varchar(255) UNIQUE, status varchar(12) (ConnectStatus), charges_enabled bool, payouts_enabled bool, details_submitted bool, disabled_reason varchar(100) NULL, requirements_due_count int, pass_card_fees bool NOT NULL DEFAULT false, pass_card_fees_updated_by_user_id NULL, pass_card_fees_updated_at NULL, created_by_user_id, created_at, updated_at, last_synced_at)`. The two `pass_card_fees*` columns are for S6-007 (it adds no migration). Index: the unique on `organization_id` leads.

**PR 2 `…_checkout_sessions`:** `checkout_sessions(id, organization_id FK, invoice_id FK, project_id, stripe_session_id varchar(255) UNIQUE, stripe_account_id, status varchar(12) (CheckoutStatus), method_choice varchar(5) NULL (card, ach; NULL = both), invoice_amount, card_fee_amount, application_fee_amount, amount_total (NUMERIC(14,2)), url text, expires_at, request_id uuid NULL, created_by_user_id, stripe_payment_intent_id NULL, created_at, completed_at)`; partial `uq (organization_id, invoice_id) WHERE status = 'open'` (never two live sessions per invoice, AC16), partial `uq (organization_id, request_id)`, `ix (organization_id, invoice_id, created_at)`. Never deleted.

### Backend
**`core/stripe/connect_api.py`** (real implementation over `StripeClient` async calls, all through `call_stripe`; the fake mirrors it):
```python
class ConnectApi(Protocol):
    async def create_express_account(self, *, organization_id: UUID, email: str | None, idempotency_key: str) -> AccountSnapshot
    async def retrieve_account(self, account_id: str) -> AccountSnapshot                       # charges_enabled, payouts_enabled, details_submitted, disabled_reason, requirements_due_count
    async def create_onboarding_link(self, account_id: str, *, refresh_url: str, return_url: str) -> str   # type account_onboarding
    async def create_checkout_session(self, account_id: str, params: CheckoutParams, *, idempotency_key: str) -> CreatedSession   # id, url, expires_at
    async def expire_checkout_session(self, account_id: str, session_id: str) -> Literal["expired", "already_complete"]
```
Account creation: `type="express"`, `country="US"`, capabilities `card_payments`, `transfers`, `us_bank_account_ach_payments` requested, `metadata {hb_organization_id}`. `CheckoutParams` -> `mode="payment"`, one line item per amount (`price_data {currency "usd", unit_amount: to_minor_units(x), product_data {name}}`, quantity 1), `payment_method_types` (`["card","us_bank_account"]` or the chosen one), `customer_email`, `expires_at` (now + 24 h), `metadata` and `payment_intent_data.metadata` = `{hb_organization_id, hb_invoice_id, hb_project_id, hb_checkout_id}`, `payment_intent_data.description` "Invoice INV-0001 from <builder>", `payment_intent_data.application_fee_amount` only when > 0, `success_url`, `cancel_url`. Requests use the `stripe_account` option (direct charge).

**Part A, `payments/connect/service.py`** (replaces the S6-001 stub):
```python
async def get_online_status(db, ctx, settings) -> OnlineStatusOut     # any of financials.view, invoices.manage, billing.manage: {available_in_environment, active, status_label, test_mode}
async def get_connect_account(db, ctx, settings) -> ConnectAccountOut # billing.manage: + stripe_account_id, status, requirements_due_count, pass_card_fees
async def start_onboarding(db, ctx, api: ConnectApi, settings) -> OnboardingLinkOut
    # billing.manage; billing.entitlements.require_feature(ONLINE_PAYMENTS) (no-op until S6-014); pg_advisory_xact_lock('connect:'||org);
    # no row -> create_express_account(idempotency_key=f"acct:{organization_id}") then insert (unique org => one account even across tabs);
    # always a fresh onboarding link with fixed server-side URLs {APP_BASE_URL}/settings/payments?stripe=return|refresh (no client redirect input, AC10);
    # audit payments.connect_account_created / payments.connect_setup_continued
async def refresh_status(db, ctx, api) -> ConnectAccountOut           # billing.manage; retrieve_account, apply
async def system_apply_account_snapshot(db, *, organization_id, snapshot: AccountSnapshot) -> None
    # status: not details_submitted -> incomplete; charges_enabled and not disabled_reason -> active; else restricted; change -> audit payments.connect_status_changed {from, to}
async def system_online_payments_active(db, *, organization_id) -> bool
async def system_get_active_account(db, *, organization_id) -> ConnectedAccountRef | None
async def system_org_for_account(db, *, stripe_account_id: str) -> UUID | None
```
`payments/connect/dev_router.py` (mounted only when `APP_ENV=local`, like the S0-009 dev router; handler re-checks): `POST /api/v1/payments/dev/link-test-account {stripe_account_id}` (Owner) retrieves the account, requires `charges_enabled`, upserts the row; if that account is already linked to another organization, the link **moves** to the caller's organization (local only; e2e runs reuse one test account across fresh organizations, so payment specs run serially). Script `python -m app.devtools.link_connected_account --organization-id … --account …` refuses unless `APP_ENV in (local, test)` (AC12).

**Part B, `payments/checkout/service.py`:**
```python
async def create_checkout(db, portal: PortalContext, api: ConnectApi, settings, invoice_id, data: CheckoutIn, *, request_id: UUID) -> CheckoutOut   # {url}
async def get_payment_state(db, portal: PortalContext, invoice_id) -> PaymentStateOut                       # portal polling: none | processing | paid, pending_amount, balance, display_status
async def get_builder_payment_link(db, ctx, invoice_id) -> PaymentLinkOut                                    # invoices.manage; portal invoice URL, no token (AC19)
async def system_expire_open_sessions(db, api, *, organization_id, invoice_id) -> int                         # replaces the S6-001 stub; used by S6-004 void (AC7 there)
```
`create_checkout`: S5 `CurrentPortalProject` (other project, other client's project, builder user, other org -> 404/403 per the S5 pattern) and the invoice must be in `portal.project_id`; same `request_id` -> return the stored URL; `invoices.ledger.system_lock_invoice`; 409 with a reason code when status not payable, balance 0.00, `pending_online_amount > 0`, `online_payments_allowed` false, or no active account (AC18); `CheckoutIn{method: Literal["card","ach"] | None}` with `extra="forbid"` (an amount field is rejected, AC14). Amounts are computed only on the server: `invoice_amount = balance`; `card_fee_amount = 0` and `application_fee_amount = 0` until S6-007 fills `payments/fees.py`; `amount_total = invoice_amount + card_fee_amount`. Reuse (AC16): an `open` row with the same `invoice_amount` and `method_choice` expiring more than 5 minutes from now returns its URL; otherwise `expire_checkout_session` first (`already_complete` -> 409 `payment_in_progress`), mark it `superseded`, then create with `idempotency_key=f"chk:{new_row_id}"`, insert `open`, `ledger.system_set_checkout_open_until`, audit `payment.checkout_started {invoice_id, amount, session_id}` (no card data, AC21). Stripe errors -> rollback and 502 `stripe_unavailable` "We couldn't start the payment. Please try again" (AC20). Success URL `{APP_BASE_URL}/portal/{slug}/projects/{project_id}/invoices/{invoice_id}?checkout=success` (`slug` from S5 `portal.service.get_org_slug`), cancel `…?checkout=cancel`; `customer_email` = the signed-in client user's email (`portal.tenant.user_id` via `auth.service.get_user_emails`). `system_expire_open_sessions`: every `open` row of the invoice -> `expire_checkout_session` (both `expired` and `already_complete` mark the row `expired`; the late payment settles as "Paid after void"), clears `checkout_open_until`; Stripe errors raise 502 so the void does not happen.

**Part C, `payments/stripe_handlers.py` (CONNECT handlers) + `payments/settlement/service.py`:**
| Event | Effect |
|---|---|
| `account.updated` | `system_apply_account_snapshot` (AC3) |
| `checkout.session.completed` | match (below); `payment_status == "paid"` -> `system_record_online_payment(method=card)`; `"unpaid"` (US bank account) -> row `processing`, `ledger.system_set_online_pending(amount=invoice_amount)`, event `ONLINE_PENDING`, audit `payment.online_pending` |
| `checkout.session.async_payment_succeeded` | `system_record_online_payment(method=ach)`; clear pending |
| `checkout.session.async_payment_failed` | clear pending, row `failed`, event `ONLINE_FAILED`, audit `payment.online_failed`, `notify("payment.bank_failed", email_action_label="View invoice")` to PM and owners, deferred job `payments.send_bank_failed_email` to the client (AC25) |
| `checkout.session.expired` | row `expired`; clear `checkout_open_until` if it is this session |
| `charge.refunded`, `charge.dispute.created` | `notify("payment.refund_or_dispute")` to owners; balances unchanged (AC31) |

**Matching (AC27):** the checkout row is found by `stripe_session_id` **and** `organization_id` = the organization resolved from `event.account` **and** `stripe_account_id = event.account`; `metadata.hb_invoice_id`/`hb_organization_id` must equal the row's. Any mismatch -> handler returns `UNMATCHED` (stored, 200), records nothing and calls `sentry_sdk.capture_message("stripe_settlement_mismatch", level="error")` with ids only.
```python
async def system_record_online_payment(db, *, organization_id, checkout: CheckoutSession, payment_intent_id: str,
                                       method: PaymentMethod, amount_total_cents: int, received_at: datetime, ctx: HandlerContext) -> None
```
Lock the invoice; `gross = from_minor_units(amount_total_cents)`; `invoice_portion = gross - checkout.card_fee_amount`; `gross != checkout.amount_total` -> `flags.amount_mismatch` + `notify("payment.needs_attention")`. `INSERT … ON CONFLICT (organization_id, stripe_payment_intent_id) DO NOTHING RETURNING id` (duplicates through a second event type record nothing, AC26). Invoice void -> `counted=false`, `flags.paid_after_void`, owner notification, nothing else changes (AC29). Otherwise `payments.core.ledger.recompute`; if `amount_paid > amount_due_now` set `flags.overpaid_by` and notify owners "Overpaid by $X; refund the difference in Stripe" (balance stays 0.00, AC28). Clear pending, row `completed`, event `PAYMENT_RECORDED`, audit `payment.recorded_online {payment_intent_id, amount, card_fee_amount, application_fee_amount}` (AC33), defer `payments.send_receipt {organization_id, payment_id}` (job sends once, guarded by `receipt_sent_at`, to the invoice's last recipients: amount, invoice number, builder name, date, method, remaining balance, AC30). The builder "paid" notice comes from the ledger's Paid transition (S6-004), once.

**Endpoints**

| Method and path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/payments/online-status` | | `OnlineStatusOut` | any of `financials.view`, `invoices.manage`, `billing.manage` |
| `GET /api/v1/payments/connect` | | `ConnectAccountOut` | `billing.manage` |
| `POST /api/v1/payments/connect/onboarding-link` | | `OnboardingLinkOut{url}` | `billing.manage` |
| `POST /api/v1/payments/connect/refresh` | | `ConnectAccountOut` | `billing.manage` |
| `POST /api/v1/portal/orgs/{organization_id}/projects/{project_id}/invoices/{invoice_id}/checkout` | header `Idempotency-Key`; `CheckoutIn` | `CheckoutOut{url}`; 409, 502 | `CurrentPortalProject` |
| `GET /api/v1/portal/orgs/{organization_id}/projects/{project_id}/invoices/{invoice_id}/payment-state` | | `PaymentStateOut` | `CurrentPortalProject` |
| `GET /api/v1/invoices/{id}/payment-link` | | `PaymentLinkOut{url}` | `invoices.manage` |

`connect/router.py` holds the first four; `checkout/router.py` holds the builder `payment-link` route; the two portal routes live in `checkout/portal_router.py`, mounted only through `portal/sections/invoices.py` (S6-001; S5's sectioned portal registry), never by the `payments/router.py` aggregator. They are listed as `PORTAL_ROUTES` in section `payments_checkout.py` with `assert_client_safe` proofs.

### Frontend
- `PaymentsSettingsPage.tsx` (Owner): status card in plain words ("Not set up", "Setup incomplete (Stripe needs more information)" + "Continue setup", "Active: you can accept card and bank payments", "Restricted: action needed" + "Update in Stripe"), "Test mode" badge, "Online payments aren't available in this environment" when `available_in_environment` is false (offline payments still mentioned). The button calls `onboarding-link` and assigns `window.location`; `?stripe=return` calls `refresh` once and shows the result; `?stripe=refresh` starts a new link; errors show a friendly retry. `<CardFeeSettingSlot/>` stays rendered (S6-007).
- `PaySlot.tsx` (portal): full-width 44 px "Pay $1,234.56" below the balance when `can_pay_online`; posts checkout with one `Idempotency-Key` per click session, disables while pending, then `window.location.assign(url)`. `?checkout=success` shows "Thanks, we're confirming your payment" (`aria-live="polite"`) and polls `payment-state` every 3 s for 60 s; `processing` shows "Bank payments can take a few business days"; `paid` refreshes the invoice. `?checkout=cancel` shows the invoice unchanged. 409/502 messages inline.
- `OnlinePaymentSlot.tsx` (builder detail): "Payment processing: $X since <date>", flags ("Overpaid by $X", "Paid after void"), "Copy payment link" for `invoices.manage` on sent invoices.
- Invoice screens read `online-status` to show or hide online-payment copy.

### Security and tenancy
- Account ids are returned only to `billing.manage`; other roles get the boolean and label. One account per organization (unique); account events map only through `connected_accounts`.
- The amount is never taken from the browser; minor units only via `core/minor_units`; no floats (grep test over `payments/`).
- Settlement only from verified connect webhooks, never from the browser return; double guarded by the event-id table (S6-005) and the unique payment-intent id.
- Return and refresh URLs are server-built constants (no open redirect).
- Portal checkout uses S5 `CurrentPortalProject`; builder users cannot pay (403 from the S5 dependency).

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC4, AC5 | `tests/payments/test_connect.py` (first press creates one account and returns a link; two concurrent presses one account; second press after expiry gets a fresh link; abandon leaves `incomplete`) with `FakeConnectApi` |
| AC2, AC3 | `::test_status_labels`; `test_connect_webhooks.py::test_account_updated_signed_event_activates` (signed event to the real route) |
| AC6, AC7 | `test_connect_permissions.py` (PM/Office/Field 403 on connect routes; `online-status` for `financials.view` has no account id in raw JSON); section `payments_connect.py` (resource `connected_accounts`: get `GET /payments/connect`, `ApiAction` refresh; unique org) |
| AC8 | audit rows for create, status change, continue |
| AC9 | `::test_not_configured_message` (no key -> `available_in_environment=false`, onboarding 503) |
| AC10, AC11 | FE `PaymentsSettingsPage.test.tsx` (states, return and refresh handling, 375 px) |
| AC12 | `test_dev_link.py` (route absent outside local; script refuses in staging) |
| AC13-AC16 | `tests/payments/test_checkout.py` (fake receives `unit_amount=123456` for 1,234.56; body with `amount` -> 422; reuse same session; offline payment then Pay expires old and creates new; `already_complete` -> 409; partial unique blocks a second open row) |
| AC17, AC22 | FE `PaySlot.test.tsx` (return states announced, polling stops, 375 px full width) |
| AC18 | `::test_blocked_cases_409` (draft, paid, void, zero, no account, not allowed, processing); `::test_other_project_and_builder_user_denied` |
| AC19 | `::test_payment_link_no_token` |
| AC20, AC21 | `::test_stripe_error_502_no_secret_logged`, audit of attempt without card data |
| AC24, AC26, AC27, AC28, AC32 | `tests/payments/test_settlement.py` via signed events through `/api/webhooks/stripe/connect`: card paid -> one payment, Paid; duplicate event and the same intent through `async_payment_succeeded` -> one payment; wrong account, unknown session, metadata of another org -> unmatched, nothing recorded; exact, under and over payment (overpaid flag, balance 0.00, owner notice); DB error injected -> 500, retry records once |
| AC25 | `::test_ach_processing_then_succeeded`, `::test_ach_failed_clears_pending_and_notifies` |
| AC29 | `::test_paid_after_void_flagged_not_counted` |
| AC30 | `::test_receipt_and_paid_notice_once_on_retry` |
| AC31 | `::test_refund_and_dispute_notify_only` |
| AC33 | audit rows for recorded, pending, failed; online payments 409 on void (S6-004 path) |
| AC34 | `::test_fee_columns_zero_before_fees` |
| AC35 | `tests/core/test_minor_units.py` (shared) plus `::test_partial_then_online_overlap` sequence |
| AC36 | section `payments_checkout.py` (`ScopedRoute` checkout and payment-state with proofs; `checkout_sessions` resource via `RecordRef(invoice)`); `::test_event_for_org_a_never_writes_org_b` |
| AC23 | all of the above use fakes; S6-016 covers real test mode |

### Risks / open questions
1. **DR-0025 must be accepted** (direct charges, two endpoints) before PR 2 merges; PR 1 needs only Express accounts.
2. **Human setup:** enable Connect in the Stripe **test** dashboard (platform profile), and register the connect webhook endpoint on staging with the events in the table above.
3. Aligned with S5-001/S5-002: `CurrentPortalProject`, `get_org_slug` for return URLs, S6's own `PORTAL_ROUTES` sections.
4. US bank account payments in Checkout need the `us_bank_account_ach_payments` capability to be active on the account; until it is, Checkout shows card only (the status card should say so when Stripe reports it inactive; low priority).

### Work split and order
1. PR 1: backend-dev (opus): migration, connect API, services, account handler, dev route and script, section, tests; frontend-dev: settings page.
2. PR 2: backend-dev (opus): checkout migration and service, settlement handlers, jobs and templates, sections, tests; frontend-dev (opus, money ticket): Pay slot, return states, builder slot.
3. Parallel with the subs and billing tracks; not with S6-007 (shared files).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
