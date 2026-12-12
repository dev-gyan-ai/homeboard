# S6-012: Subscribe with Stripe Billing, billing page and Customer Portal

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M1 Self-serve onboarding and billing |
| Size | M |
| Dependencies | S6-005, S6-011 |
| Branch | `ticket/S6-012-subscribe-and-billing-settings` |

---

## User story
As a **builder owner**, I want **to pick a plan and pay for it by card in Stripe's secure page at any time, then see my plan and usage on one Billing page and change my card, switch plan or cancel in Stripe's portal**, so that **I keep using the product with no sales call and stay in control, with the right to cancel anytime**.

## Context
MVP spec M1: "Stripe Billing (Checkout and Customer Portal) handles subscriptions." Mission: not sales-led; promise 5: cancel anytime, no hidden fees. This subscription is the builder paying the platform (platform Stripe account), separate from clients paying builders (Connect, S6-006). **Part A** subscribe; **Part B** Billing page and Customer Portal. The trial and entitlements ticket (S6-011) stays separate because Part A here depends on its plan state; the reactivation test (AC19) lives here because it needs subscribing. Money and credentials: test mode only; the human creates the three test-mode products and prices and supplies their identifiers in the environment (S6-001 AC9). Events arrive through the S6-005 receiver. Mission principle 6: trust is a feature, so the browser never decides that a plan is active, only verified webhooks do. The Billing nav entry and placeholder exist from S6-001.

## Acceptance criteria

### Part A: subscribe
- [ ] AC1: Given an Owner on the plan screen, when they choose Starter, Pro or Scale and press "Subscribe", then a Stripe customer is created once for the organization and the browser goes to Stripe's hosted Checkout in subscription mode for that plan's monthly price, with the Owner's email prefilled.
- [ ] AC2: Trial handling: given the Owner subscribes while still trialing, then the remaining trial days are kept (the first charge happens when the trial ends); given the trial has already ended, the first charge is immediate. The screen states which applies before redirect.
- [ ] AC3: Activation by webhook only: on return the app shows "Confirming your subscription" until a verified event arrives, then the plan state becomes active with the chosen plan; returning without paying (cancel) changes nothing. A test posts signed events and shows state changes only after them.
- [ ] AC4: Lifecycle events handled idempotently through S6-005: subscription created or updated (plan and status changes), payment failed (state "past due": full access stays, banner for the Owner "Update your payment method", email to the Owner), payment recovered (back to active), subscription canceled or unpaid (state "canceled"). A duplicate event changes nothing twice and sends one email.
- [ ] AC5: Idempotency: pressing Subscribe twice or from two tabs creates one customer and does not create two live subscriptions; an organization that already has an active subscription gets 409 with a pointer to "Manage billing" (Part B).
- [ ] AC6: Plan identifiers are never trusted from the browser as prices; the server maps the plan name to the configured price id. A request with an unknown plan returns 422. A missing or wrong price configuration shows "Subscriptions aren't available in this environment" rather than an error page.
- [ ] AC7: Permissions: only the Owner (`billing.manage`) can start Checkout; Project Manager, Office, Field get 403; clients and subs 403. Tenancy: customer and subscription ids belong to one organization (unique); events resolve to the organization by stored customer id; unmatched events are stored and ignored; another organization cannot read or change billing state (404). Registered with isolation tests.
- [ ] AC8: Audit: subscription started, plan changed, state changes (past due, canceled) are in `audit_log`.
- [ ] AC9: Mobile: plan choice and the return states are usable at 375 px with 44 px targets.
- [ ] AC10: Tests use the fake Stripe and signed event fixtures; no real card is used and live mode is impossible (a startup check refuses live keys outside the production environment, and in this phase refuses live keys entirely, pending the Phase 2 decision).

### Part B: Billing page and Customer Portal
- [ ] AC11: Given the Owner opens Settings > Billing, then they see: current plan and state (Trial with days left, Active, Past due, Canceled, Ends on a date), monthly price as a 2-decimal amount, next renewal date, and usage versus limits: internal users (active members plus pending invitations) and active projects, for example "2 of 3 users, 4 of 5 projects" on Starter and "Unlimited" on Pro.
- [ ] AC12: A plan comparison shows Starter, Pro and Scale with prices, limits and features from the catalog (S6-011 AC3), highlights the current plan, and offers "Subscribe" (no subscription) or "Manage billing".
- [ ] AC13: Given an organization with a subscription, when the Owner presses "Manage billing", then they are sent to Stripe's customer portal (update card, view invoices, change plan, cancel) and return to the app; the return address is a known app path only.
- [ ] AC14: Given a plan change or cancellation made in Stripe's portal, then after the verified webhook the page shows the new plan, or "Your plan ends on {date}; you keep access until then", and entitlements change on the effective date, not before.
- [ ] AC15: Given an organization with no subscription, then "Manage billing" is not offered; the page offers "Subscribe" (Part A).
- [ ] AC16: Permissions: Owner only (`billing.manage`); other builder roles get 403 and the page is hidden from them (they see the plan name and trial banner only, S6-011 AC7); Client, Sub 403. Tenancy: another organization's billing data returns 404.
- [ ] AC17: Not configured: without Stripe keys the page shows plan state and usage and "Billing isn't available in this environment".
- [ ] AC18: Mobile: usable at 375 px; the comparison becomes stacked cards; 44 px targets.

### Reactivation (moved here from the trial/read-only ticket because it needs subscribing)
- [ ] AC19: Given an organization in "trial expired" or "canceled" (read-only, S6-011 Part B), when the Owner subscribes and the verified event arrives, then full access returns without logging out and nothing was lost; a test creates data before expiry, shows edits are blocked, subscribes through signed events, and edits succeed afterwards.

## Out of scope
- Annual plans, coupons, seats billing, proration rules beyond Stripe's defaults, tax on subscriptions, invoices or receipts shown in our UI (Stripe emails them), plan change confirmation emails beyond Stripe's, usage-based billing, dunning beyond Stripe's retries, live mode.

## Dependencies
- **Depends on:** S6-005 (receiver), S6-011 (plan state and read-only enforcement); S6-013 for the pending-invitation count in usage (soft).
- **Blocks:** S6-017 (the plans spec subscribes with the test card).
- **Can be built in parallel with:** the invoices track, S6-006, subs track, S6-013, S6-015.

---

## Technical approach
*(cto-architect)*

Platform Stripe account (not Connect), DR-0025: events arrive at `/api/webhooks/stripe/platform` (S6-005). The browser never activates a plan. Owns `billing/subscriptions/**`, `billing/stripe_handlers.py` (S6-001 stub), `billing/usage/{schemas,service}.py`, `core/stripe/billing_api.py`, `tests/fakes/stripe_billing.py`, FE `features/billing/{BillingPage.tsx,plans/**}`, section `billing_subscriptions.py`. Full review (money, credentials), opus. Wave 2 (after S6-005 and S6-011); parallel with S6-006 (different files and webhook source).

### Data / migrations
None. Every column is in S6-011's `billing_accounts` (customer and subscription ids unique, status, period end, cancel date, ordering guard, pending checkout fields) and `billing_notices`.

### Backend
**`core/stripe/billing_api.py`** (Protocol + real implementation via `StripeClient` async; fake mirrors it):
```python
class BillingApi(Protocol):
    async def create_customer(self, *, organization_id: UUID, email: str, name: str, idempotency_key: str) -> str
    async def retrieve_price(self, price_id: str) -> PriceSnapshot        # unit_amount (int cents), currency, interval, active
    async def create_subscription_checkout(self, p: SubscriptionCheckoutParams, *, idempotency_key: str) -> CreatedSession   # id, url, expires_at
    async def expire_checkout_session(self, session_id: str) -> Literal["expired", "already_complete"]
    async def create_portal_session(self, *, customer_id: str, return_url: str) -> str
```

**Subscribe (`billing/subscriptions/service.py`, AC1, AC2, AC5, AC6):**
```python
async def start_checkout(db, ctx, api: BillingApi, settings, data: SubscribeIn, *, request_id: UUID) -> CheckoutRedirectOut   # {url}
async def get_overview(db, ctx, settings) -> BillingOverviewOut
async def create_portal_session(db, ctx, api: BillingApi, settings) -> PortalRedirectOut
```
1. `ctx.require(BILLING_MANAGE)`. `SubscribeIn{plan: PlanCode}` (unknown value -> 422). Price id from `settings.stripe_price_<plan>`; missing price or secret key -> 503 `billing_not_configured` ("Subscriptions aren't available in this environment").
2. `retrieve_price`: must be active, `usd`, monthly, and `unit_amount == to_minor_units(PLANS[plan].monthly_price)`; otherwise 503 `billing_not_configured` and a Sentry error naming the setting (this is also the "two places disagree" check of S6-011 AC3).
3. Lock `billing_accounts` (`FOR UPDATE`). A subscription whose status is `active`, `trialing` or `past_due` -> 409 `subscription_exists` "You already have a plan. Use Manage billing." A pending session for the same plan expiring more than 5 minutes from now -> return its URL (two tabs or double click give one session). A pending session for another plan -> `expire_checkout_session` first (`already_complete` -> 409 `subscription_pending`).
4. Customer once: `stripe_customer_id` NULL -> `create_customer(email = owner's email, name = org name, metadata {hb_organization_id}, idempotency_key=f"cust:{organization_id}")`, stored in the same transaction (the row lock plus the stored id prevent a second customer).
5. Trial (AC2): if effective state is TRIALING and `trial_ends_at - now >= 48 h` -> `subscription_data.trial_end = trial_ends_at` (exact); if less than 48 hours remain -> `subscription_data.trial_period_days = ceil(hours_left / 24)` (Stripe requires a trial end at least 48 hours ahead; this keeps the remaining time, rounded up to whole days); trial ended -> no trial, immediate charge.
6. `create_subscription_checkout(mode="subscription", customer, line_items=[{price, quantity: 1}], client_reference_id=str(organization_id), metadata and subscription_data.metadata {hb_organization_id, hb_plan}, success_url f"{APP_BASE_URL}/settings/billing?checkout=success", cancel_url "…?checkout=cancel", idempotency_key=f"subchk:{request_id}")`; store `pending_checkout_*`; audit `billing.checkout_started {plan}`; commit; return the URL.

**Overview (AC11, AC12, AC15, AC17):** `BillingOverviewOut{state, plan, plan_name, monthly_price: Money | None, is_trial, trial_days_left, next_renewal_on (current_period_end when active and not canceling), ends_on (cancel_at), has_subscription, billing_available (keys and three price settings present; no Stripe call), pending_confirmation (pending session and no subscription yet), first_charge: "at_trial_end" | "today", first_charge_on, usage: UsageOut}`. `UsageOut{internal_users: {used, limit}, active_projects: {used, limit}}` from `billing/usage/service.system_get_usage(db, *, organization_id)` = `orgs.system_count_internal_members` + `orgs.invitations.service.system_count_pending` (S6-013; stub 0 before) and `projects.system_count_active_projects`; `limit` null = Unlimited.

**Customer portal (AC13, AC15):** needs a customer and a subscription (else 409 `no_subscription`); `create_portal_session(return_url=f"{APP_BASE_URL}/settings/billing")` (fixed path, no client input). The portal configuration (update card, invoices, switch among the three prices, cancel at period end) is set by the human in the Stripe test dashboard.

**Webhooks (`billing/stripe_handlers.py`, PLATFORM source, AC3, AC4, AC14, AC19):**
- `resolve_org`: `customer` id -> `billing_accounts.stripe_customer_id`; for `checkout.session.completed` only, fall back to `client_reference_id` when that organization's stored customer equals the event's customer. Unknown -> `UNMATCHED` (stored, 200).
- Ordering guard: lock the account; an event with `created` older than `last_stripe_event_created` changes nothing (returns PROCESSED); otherwise update the guard.

| Event | Effect |
|---|---|
| `checkout.session.completed` (mode subscription) | set `stripe_subscription_id` if empty; clear `pending_checkout_*` |
| `customer.subscription.created` / `updated` | set subscription id, `subscription_status`, plan from the price id (reverse map of the three settings; unknown price -> Sentry, plan unchanged), `current_period_end` (from the subscription item), `cancel_at` (or `current_period_end` when `cancel_at_period_end`) |
| `customer.subscription.deleted` | `subscription_status = canceled`, `current_period_end = ended_at` (access ends now) |
| `invoice.payment_failed` | `billing_notices(kind="payment_failed", dedupe_key=invoice id)`; only a new row sends `notify("billing.payment_failed", recipients = users with billing.manage, link "/settings/billing", email_action_label="Update payment method")` (in-app and email, once; `required=True` event) |
| `invoice.paid` | nothing beyond the guard (recovery arrives as `subscription.updated` -> active) |

After each change: compute `effective_state` (S6-011) before and after; write `state`; audits `billing.subscription_started` (first ACTIVE), `billing.plan_changed {from, to}`, `billing.state_changed {from, to}` (past due, canceled), `billing.reactivated` when leaving a read-only state (clears `read_only_since`) (AC8, AC19). Entitlements follow automatically because the gate reads state per request; no logout needed.

**Endpoints**

| Method and path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/billing/overview` | | `BillingOverviewOut` | `billing.manage` |
| `POST /api/v1/billing/checkout` | header `Idempotency-Key`; `SubscribeIn` | `CheckoutRedirectOut`; 409, 422, 503 | `billing.manage`, `@allow_when_read_only("owner subscribes")` |
| `POST /api/v1/billing/portal-session` | | `PortalRedirectOut`; 409, 503 | `billing.manage`, `@allow_when_read_only("owner manages billing")` |

### Frontend
- `BillingPage.tsx` at `/settings/billing` (Owner; other roles see only the plan name and the S6-011 banner): status card ("Trial: 9 days left", "Active", "Past due: update your payment method", "Canceled", "Your plan ends on 3 Jan; you keep access until then"), price, next renewal, usage lines "2 of 3 users", "4 of 5 projects" or "Unlimited"; "Manage billing" only with a subscription; "Billing isn't available in this environment" when `billing_available` is false (state and usage still shown).
- `plans/PlanComparison.tsx`: three cards from `GET /billing/plans` (stacked below `md`), current plan highlighted, "Coming soon" items, "Subscribe" per plan. `plans/SubscribeConfirm.tsx`: states "You won't be charged until {first_charge_on}" or "You'll be charged $249.00 today" before redirect; one `Idempotency-Key` per confirm; `window.location.assign(url)`.
- Return: `?checkout=success` shows "Confirming your subscription" (`aria-live`) and polls `GET /billing/overview` every 3 s up to 60 s until `has_subscription` and state ACTIVE, then refreshes billing state; after 60 s "This can take a minute; this page will update". `?checkout=cancel` shows "No changes were made".
- 375 px, 44 px targets; prices come from the server as strings.

### Security and tenancy
- Price ids only from settings; the browser sends a plan code; amounts verified against `plans.py`.
- Customer and subscription ids are unique columns; events resolve only via the stored customer id; one organization per customer.
- Return URLs are fixed server paths. Live keys are refused by the S6-001 settings validator (all environments in this phase, DR-0025).
- Overview and actions are Owner only (403 for others; Client, Sub 403); no id parameters, so another organization is unreachable (header `X-Organization-Id` of a non-member is 404).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/billing/test_subscribe.py::test_creates_customer_once_and_checkout_session` (fake asserts mode, price, customer, email on customer) |
| AC2 | `::test_trial_end_kept_when_48h_or_more`, `::test_short_trial_rounds_up_days`, `::test_expired_trial_no_trial`; FE `SubscribeConfirm.test.tsx` statements |
| AC3, AC19 | `test_billing_webhooks.py::test_state_changes_only_after_signed_events` (overview unchanged after checkout; active after `customer.subscription.created`); `test_reactivation.py` (data created, trial expired, edit 403 `plan_read_only`, signed events, edit 200, same session) |
| AC4 | `::test_payment_failed_past_due_one_email` (duplicate event: one notice), `::test_recovered_active`, `::test_deleted_canceled`, `::test_out_of_order_update_ignored` |
| AC5 | `::test_double_click_and_two_tabs_one_session_one_customer` (gather), `::test_existing_subscription_409` |
| AC6, AC17 | `::test_unknown_plan_422`, `::test_missing_price_503`, `::test_price_amount_mismatch_503` |
| AC7, AC16 | `test_billing_permissions.py` (PM, Office, Field 403; Client, Sub 403); `::test_unmatched_customer_stored_ignored`; section `billing_subscriptions.py` (`ScopedRoute`s overview, checkout, portal with proof `::test_two_orgs_independent_customers`) |
| AC8 | audit rows for started, plan changed, past due, canceled, reactivated |
| AC9, AC18 | FE `BillingPage.test.tsx`, `PlanComparison.test.tsx` (375 px stacked, 44 px) |
| AC10 | all tests use `FakeBillingApi` and `sign_event`; `::test_live_key_refused` (settings) |
| AC11, AC12, AC15 | `test_overview.py` (usage counts incl. pending invitations; unlimited; no Manage billing without subscription) |
| AC13 | `::test_portal_session_fixed_return_url`, `::test_portal_without_subscription_409` |
| AC14 | `::test_cancel_at_period_end_keeps_access_until_date` (state ACTIVE until `current_period_end`, CANCELED after), `::test_plan_change_updates_plan` |

### Risks / open questions
1. **Human setup (test mode):** create products and monthly prices of 99.00, 249.00 and 449.00 USD, set `STRIPE_PRICE_STARTER_MONTHLY`, `STRIPE_PRICE_PRO_MONTHLY`, `STRIPE_PRICE_SCALE_MONTHLY`; configure the Customer Portal (card update, invoices, plan switch among the three, cancel at period end); register the platform webhook endpoint with the six events in the table.
2. Trials with under 48 hours left get up to one extra day (rounded up) because of Stripe's 48-hour minimum; recommendation: accept.
3. Downgrading to Starter above its limits is allowed by Stripe's portal; S6-014 decides what happens (over-limit means no new items, nothing removed).

### Work split and order
1. backend-dev (opus): billing API and fake, subscribe, overview, usage, portal, webhook handlers, section, tests.
2. frontend-dev: `make gen-api`; billing page, comparison, confirm, return states, tests.
3. Wave 2; S6-014 and S6-017 (plans spec) follow.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
