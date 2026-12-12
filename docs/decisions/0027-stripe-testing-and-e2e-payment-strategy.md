# 0027: Stripe testing and the end-to-end payment strategy

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S6-001, S6-005, S6-006, S6-012, S6-016, S6-017 |

## Context
`tech-stack.md` §8 requires Playwright end-to-end tests for the core loop ending in "invoice paid" and says tests use real services in containers. Stripe is the one service with no local stand-in: S0-003 has only an optional `stripe-cli` profile that forwards test-mode events. Hosted Checkout is a third-party page that can change and needs the internet. The roadmap's Phase 1 exit criterion needs a Stripe test payment, and the PM recommended two levels (S6-016 Context).

## Options considered
1. **Backend tests with in-process fakes only; no Stripe in e2e.** Cons: never proves our Checkout parameters or the webhook path end to end.
2. **`stripe-mock` container for e2e.** Pros: offline, no secrets. Cons: stateless canned fixtures (session amounts and URLs are not ours), so "the redirect is for the correct amount" cannot be asserted; another image to pin; behaviour differs from real Stripe exactly where we need confidence (Checkout and Connect).
3. **Two levels (PM recommendation).** Level 1 on every pull request: real test-mode API calls to create the Checkout session on a pre-onboarded test connected account, then a correctly signed synthetic `checkout.session.completed` built from the retrieved real session is posted to our real webhook endpoint. Level 2 nightly and before a phase gate: drive the hosted Checkout page with Stripe test cards and bank accounts, with `stripe-cli` forwarding the real events.

## Decision
- **Backend unit and integration tests** never reach Stripe: `core/stripe/client.py` refuses to build a real client when `APP_ENV=test`, and fakes (`tests/fakes/stripe_*.py`) are injected through FastAPI dependency overrides. Signed webhook fixtures are produced by `tests/fakes/stripe_events.sign_event(payload, secret, timestamp)` (the same `t=…,v1=HMAC-SHA256` scheme Stripe uses).
- **Level 1 (pull requests):** the Playwright container gets `STRIPE_SECRET_KEY` (test), `STRIPE_E2E_CONNECTED_ACCOUNT_ID` and the app's `STRIPE_CONNECT_WEBHOOK_SECRET` (a CI-generated value; Stripe never sends to CI). An `e2e/helpers/stripe.ts` helper retrieves the session over Stripe's REST API with `fetch`, asserts `amount_total`, builds the event and signs it with Node's `crypto` (no new npm dependency). A second identical post proves idempotency.
- **Level 2 (nightly workflow and on demand):** runs the `stripe` compose profile; the workflow starts `stripe listen --print-secret` first and passes that secret to the api as both webhook secrets; the spec pays with `4242 4242 4242 4242` and the Stripe test bank account.
- **Connected account for e2e:** the human onboards one Express test account once through hosted onboarding with Stripe test data and supplies its id; a local-only dev route and a script link it to the test organization.
- No `stripe-mock`, no Stripe npm package.

## Consequences
- PR e2e needs network access to `api.stripe.com` and three CI secrets; missing secrets fail Level 1 with a message naming them (S6-016 AC9).
- Level 2 depends on Stripe's hosted page markup; failures there are triaged as test maintenance, not product bugs, unless Level 1 also fails.
- `tech-stack.md` §8 testing bar, once accepted, gains: "Stripe: fakes in backend tests; Level 1 e2e with real test-mode Checkout sessions and signed synthetic webhooks on PRs; Level 2 hosted Checkout with `stripe-cli` nightly."
