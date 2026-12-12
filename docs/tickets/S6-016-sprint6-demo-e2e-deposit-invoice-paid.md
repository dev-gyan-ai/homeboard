# S6-016: Sprint 6 demo end-to-end test: invoice a deposit, the client pays, the invoice shows paid

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 (and M13 portal) |
| Size | M |
| Dependencies | S6-002, S6-003, S6-004, S6-006 |
| Branch | `ticket/S6-016-sprint6-demo-e2e-deposit-invoice-paid` |

---

## User story
As the **team and the human approver**, I want **an automated end-to-end test of the sprint demo**, so that **we know a deposit can be invoiced, paid by a client with a Stripe test payment, and shown as paid, every time we change the code**.

## Context
Roadmap Phase 1, Sprint 6 demo: "Invoice a deposit, the client pays by card or ACH, the invoice shows as paid." Playwright runs in Docker against the running stack (`docker compose --profile e2e run --rm playwright`); the `stripe-cli` profile can forward test-mode webhooks. Test mode only; Stripe test keys are supplied by the human as environment variables or CI secrets (credentials are never committed). Hosted Stripe Checkout pages are third-party, can change and need network access, so how the test pays is an open question; the recommendation is the two-level approach below.

Recommended approach (open question for the human): **Level 1, on every pull request:** the test drives our app up to the Stripe redirect, asserts a real Checkout session was created on the test connected account (the redirect goes to Stripe's checkout address), then completes the payment by sending a correctly signed `checkout.session.completed` test event to our real webhook endpoint with the test webhook secret (so our verification, idempotency and settlement run for real, but Stripe's page is not driven). **Level 2, nightly and before a phase gate:** the same scenario drives Stripe's hosted Checkout page with the test card 4242 4242 4242 4242 and relies on `stripe-cli` forwarding the real event. Both levels share one scenario file with a switch.

## Acceptance criteria
- [ ] AC1: Given the seeded Owner of a Pro-trial organization with a pre-onboarded test-mode connected account (S6-006 AC12) and a project with a signed proposal that has a "Deposit 10%" milestone, when the test creates an invoice from that milestone, sends it, then the invoice shows Sent with the amount equal to 10 % of the contract value to 2 decimals.
- [ ] AC2: The test opens the emailed link from Mailpit as the client (portal magic link through the Continue button), sees the invoice in the Invoices tab, which marks it Viewed (the builder's invoice list then shows Viewed), and presses Pay.
- [ ] AC3: Level 1: the redirect target is Stripe Checkout for the correct amount; the test then posts a signed completed-payment event to the webhook endpoint; the invoice shows Paid with one payment of the full amount (method card), in both the client portal and the builder view, and the builder and client emails (paid notice and receipt) appear in Mailpit. A second identical event changes nothing (one payment).
- [ ] AC4: Level 2 (nightly or on demand): the test completes Stripe's hosted page with the test card and an ACH test bank account variant is run as a separate case showing "Payment processing" first and Paid after the async success event; the card invoice reaches Paid within 60 seconds of payment, and the ACH invoice reaches Paid within 5 minutes of the async success event being sent.
- [ ] AC5: Negative checks in the same run: an event with a bad signature is rejected (400) and the invoice stays unpaid; a Field user cannot open the Invoices area; a client of another project cannot open this invoice (404); another organization's Owner cannot see it.
- [ ] AC6: Offline path: the Owner records a check for a second invoice and it shows Paid.
- [ ] AC7: Mobile: the client part (open link, view invoice, press Pay) runs at a 375 px viewport.
- [ ] AC8: The test is deterministic: it creates its own organization and data, does not depend on test order, cleans up or isolates by organization, and passes three times in a row; Level 1 runs in under 3 minutes in CI.
- [ ] AC9: Stripe keys missing: the Level 1 spec fails with a clear message naming the missing variables (it does not silently skip); the CI configuration documents which secrets are needed. No secret appears in logs or traces.
- [ ] AC10: Screenshots and traces are kept on failure only.

## Out of scope
- The full core loop and onboarding timing (S6-017), live mode, refunds, testing on real devices.

## Dependencies
- **Depends on:** S6-002 (milestone invoices), S6-003 (send, portal), S6-004 (offline payments), S6-006 (Connect, Checkout, settlement); S0-003 e2e profile; S3 and S5 flows used to prepare data (the test may create data through the API or seed rather than the UI).
- **Blocks:** S6-017.
- **Can be built in parallel with:** S6-007, S6-010, S6-012, S6-014, S6-015 (it touches only `e2e/`).

---

## Technical approach
*(cto-architect)*

Implements **DR-0027 (proposed)**: Level 1 on every pull request (real test-mode Checkout session, then a synthetic signed event posted to our real connect webhook), Level 2 nightly (hosted Checkout with `stripe-cli` forwarding). One spec file, switched by `STRIPE_E2E_LEVEL` (`1` default, `2` nightly). Owns `e2e/helpers/stripe.ts`, `e2e/specs/sprint6/deposit-invoice-paid.spec.ts`, `e2e/fixtures/sprint6.ts`, and (backend-dev) the CI wiring: `.github/workflows/ci.yml` e2e job env, new `.github/workflows/e2e-nightly.yml`, and the playwright service env pass-through in `docker-compose.yml`.

### Data / migrations
None. Each test builds its own data.

### Backend
No product code. Uses existing dev-only routes (mounted only with `APP_ENV=local`, which the e2e stack uses): S0-009 dev login, S6-006 `POST /api/v1/payments/dev/link-test-account` (moves the shared test account to the test's organization), S6-011 `POST /api/v1/billing/dev/trial-end` (not needed here; the new org is a Pro trial). CI (backend-dev):
- PR job: passes `STRIPE_SECRET_KEY`, `STRIPE_E2E_CONNECTED_ACCOUNT_ID` from GitHub secrets to `api` and `playwright`; generates `STRIPE_CONNECT_WEBHOOK_SECRET=whsec_ci_$(openssl rand -hex 24)` per run and gives the same value to both; `STRIPE_WEBHOOK_SECRET` likewise.
- Nightly workflow (`schedule: cron "0 7 * * *"` and `workflow_dispatch`): starts the `stripe` compose profile, reads the secret from `stripe listen --print-secret`, sets it as both webhook secrets for `api`, runs all specs with `STRIPE_E2E_LEVEL=2` plus `@nightly`.
- Secrets are masked (`::add-mask::`); Playwright `trace: "retain-on-failure"`, `screenshot: "only-on-failure"`, `video: "off"` (AC10).

### Frontend (e2e only)
**`e2e/helpers/stripe.ts`** (Node `fetch` and `crypto`; never Playwright's `request` fixture, so keys never enter traces):
```ts
export function requireStripeEnv(level: 1 | 2): StripeEnv   // throws "Missing STRIPE_SECRET_KEY, STRIPE_E2E_CONNECTED_ACCOUNT_ID, STRIPE_CONNECT_WEBHOOK_SECRET" (AC9); never skips
export function captureCheckoutRedirect(page: Page): Promise<string>       // page.route("https://checkout.stripe.com/**") -> records URL, aborts (Level 1)
export function sessionIdFromUrl(url: string): string                       // cs_test_…
export async function retrieveSession(env, sessionId): Promise<CheckoutSessionJson>   // GET /v1/checkout/sessions/{id} with Stripe-Account header
export function buildCompletedEvent(session, opts: { paymentIntentId: string; paymentStatus: "paid" | "unpaid" }): StripeEventJson
export function signPayload(body: string, secret: string, timestamp?: number): string   // "t=…,v1=" + HMAC-SHA256(secret, `${t}.${body}`)
export async function postConnectEvent(env, event, opts?: { badSignature?: boolean }): Promise<number>   // http://api:8000/api/webhooks/stripe/connect
export async function payOnHostedCheckout(page, method: "card" | "ach"): Promise<void>  // Level 2: 4242 4242 4242 4242, any future date, CVC, ZIP; ACH: test institution, success account
```
**`e2e/fixtures/sprint6.ts`:** `setupPaidDemoOrg()` creates a fresh organization and Owner (unique `e2e+<uuid>@example.test`), a Field user, two client contacts on two projects, and a project with a **signed proposal** whose schedule has "Deposit 10%" (reusing the S3/S5 e2e helpers through the API: estimate, proposal, client signature), then links the test connected account. A second organization with its own Owner is created for the tenancy check.

**Spec `deposit-invoice-paid.spec.ts`** (`test.describe.configure({ mode: "serial" })`; the payment project runs with `workers: 1` because the connected account is shared):
1. Builder (desktop): Invoices -> New -> From payment schedule -> Deposit 10% -> Create -> Send to the client; assert "Sent" and amount = 10 % of the contract value to 2 decimals (computed in the test with integer cents, AC1).
2. Client (375 px context, AC7): Mailpit message -> S5 portal link (`/portal/{slug}/magic?next=…`) -> Continue -> Invoices tab -> invoice detail (`/portal/{slug}/projects/{projectId}/invoices/{invoiceId}`); builder list now shows "Viewed" (AC2); press Pay.
3. **Level 1 (AC3):** capture the Checkout redirect; `retrieveSession` asserts `amount_total` equals the invoice cents and the session lives on the test account; build and post `checkout.session.completed` (`payment_status: "paid"`); expect 200; poll the portal (up to 30 s) for "Paid"; builder view shows one card payment of the full amount; Mailpit has the client receipt and the builder "paid" email; post the identical event again -> 200 and still one payment.
4. **Level 2 (AC4):** pay on the hosted page with the card; then a separate test with ACH: portal shows "Payment processing" after return, then "Paid" after the forwarded async success event; card: Paid within 60 s of the hosted-page payment; ACH: Paid within 5 minutes of the `checkout.session.async_payment_succeeded` event being sent (time taken from that event's `created`, retrieved via the Stripe events API; the test polls every 10 s).
5. **Negatives (AC5):** a bad-signature post -> 400, invoice unchanged (run before step 3's real event in a separate invoice); Field user: no Invoices nav and `/invoices` shows the no-access page; the other project's client gets 404 on the invoice API; the other org's Owner gets 404.
6. **Offline (AC6):** second invoice (flat amount) sent; Owner records a check for the full balance; "Paid".

### Security and tenancy
- Test-mode keys only (`sk_test_`; the helper refuses anything else); secrets come from env or CI secrets and are never printed; Stripe calls are outside Playwright traces.
- The negative checks cover client-of-another-project, Field and cross-organization access in the same run.

### Tests to write
| AC | Covered by |
|---|---|
| AC1, AC2 | spec steps 1-2 |
| AC3 | step 3 (`@level1`) |
| AC4 | step 4 (`@level2`, nightly) |
| AC5 | step 5 |
| AC6 | step 6 |
| AC7 | client context at 375 x 812 |
| AC8 | fresh organization per run; `--repeat-each=3` evidence in Build notes; Level 1 runtime under 3 minutes recorded |
| AC9 | `requireStripeEnv` unit check (`e2e/helpers/stripe.selftest.spec.ts` runs without network and asserts the error text) |
| AC10 | Playwright config |

### Risks / open questions
1. **Human actions:** onboard one Express **test** connected account (hosted onboarding with Stripe test data) and add GitHub secrets `STRIPE_SECRET_KEY` (sk_test) and `STRIPE_E2E_CONNECTED_ACCOUNT_ID`. DR-0027 must be accepted.
2. ACH Level 2 now allows up to 5 minutes (product-manager); card stays at 60 seconds. The nightly job timeout accounts for it.
3. Level 2 depends on Stripe's hosted page markup (maintenance risk accepted in DR-0027).

### Work split and order
1. backend-dev: CI and compose env wiring, nightly workflow.
2. frontend-dev (owns `e2e/**`): helpers, fixture, spec.
3. After S6-002..S6-006 are merged; parallel with S6-007, S6-014, S6-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
