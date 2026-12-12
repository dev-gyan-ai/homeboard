# 0025: Stripe integration shape: Connect Express with direct charges through hosted Checkout, two webhook endpoints, no live mode

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S6-001, S6-005, S6-006, S6-007, S6-012, S6-016 |

## Context
`tech-stack.md` §3 says "Stripe Python SDK: Billing (subscriptions) + Connect Express (client payments); webhooks are verified and handled idempotently" and §8 "idempotency keys on payment endpoints". It does not say:
1. **who is the merchant of record** for a homeowner paying a builder (the charge type), which decides where events arrive, who pays Stripe's fees and how the "pass card fees to the client" option (M12) can make the builder whole;
2. **how the client pays** (Stripe-hosted Checkout, the embedded Payment Element, or Stripe Invoicing);
3. **how webhooks are split** between platform events (our own subscriptions, S6-012) and connected-account events (invoice payments, S6-006);
4. **how live keys are kept out** while the roadmap keeps live mode as a Phase 2 human decision (S0-001 AC7, S6-001 Notes).

## Options considered
**Charge type**
1. **Direct charges on the connected account** (Checkout session created with the `Stripe-Account` header; optional `application_fee_amount`). Pros: the builder is the merchant of record (their name on the card statement, payments in their Express dashboard); Stripe's processing fee is debited from the builder's balance, so the card-fee gross-up (S6-007) exactly restores the invoice balance; events arrive on the Connect endpoint carrying `account`, so the event's account must match the invoice's organization (S6-006 AC27). Cons: Stripe recommends destination charges for Express by default; for Express accounts the platform is still liable for negative balances (true for both options).
2. **Destination charges** (platform charges, `transfer_data.destination`, `on_behalf_of`). Pros: Stripe's default for Express; one place for disputes. Cons: events arrive on the platform endpoint mixed with our subscription events; the platform pays Stripe fees, so pass-through and the "builder receives the full balance" promise need extra transfer math; the matching rule "event comes from the invoice's connected account" no longer exists.

**Payment surface**
1. **Stripe-hosted Checkout (redirect).** Card, US bank account (ACH via Financial Connections), Apple Pay and Google Pay with no frontend Stripe library, no publishable key, smallest PCI scope (SAQ A). Matches M12 and the tickets.
2. **Payment Element (embedded).** Pros: stays in our page. Cons: adds `@stripe/stripe-js`, a publishable key, CSP changes for Stripe frames and more UI states. Not needed for the MVP.
3. **Stripe Invoicing on the connected account.** Cons: duplicates our invoice model, numbering and portal; violates "one source of truth per job".

## Decision
- **Connect Express accounts with direct charges through Stripe-hosted Checkout.** Accounts are created with capabilities `card_payments`, `transfers` and `us_bank_account_ach_payments`, country `US`. Sessions use `mode=payment`, `payment_method_types` `card` and/or `us_bank_account`, `expires_at` at most 24 hours, `metadata` with our invoice, organization, project and checkout ids, and `payment_intent_data.application_fee_amount` only when the platform fee is above 0.
- **Two webhook endpoints, two secrets:** `POST /api/webhooks/stripe/platform` (`STRIPE_WEBHOOK_SECRET`; events without `account`) and `POST /api/webhooks/stripe/connect` (`STRIPE_CONNECT_WEBHOOK_SECRET`; events must carry `account`). Both mounted outside `/api/v1` (no cookies, no CSRF), verified on the exact raw body with Stripe's signature scheme and a 300-second tolerance, de-duplicated by a unique `stripe_events.stripe_event_id`, and processed in the same database transaction as the business effect.
- **SDK usage:** the official `stripe` package (already chosen in the tech stack), current 15.x pinned in `uv.lock`, through `StripeClient` with the SDK's `HTTPXClient` (we already ship `httpx`) and the `*_async` methods. All calls live in `app/core/stripe/` behind small Protocols so tests inject fakes. Amounts cross the boundary only through `core/minor_units.py` (Decimal 2 places to integer cents and back; no float).
- **No live mode in Phase 1:** settings refuse any `sk_live_`/`rk_live_` key (and any `pk_live_`) in every environment with a startup error that names this record. Webhook events with `livemode: true` are stored as `ignored`. Allowing live keys in production is a Phase 2 human decision and a follow-up record.

## Consequences
- Easier: one matching rule for settlement (account plus metadata), no Stripe code in the browser, fee pass-through is a simple gross-up, Billing and Connect events never mix.
- Harder: two endpoints to register per deployed environment (staging uses the Vercel protection-bypass query parameter, S0-011); the platform owner must enable Connect in test mode and configure the Billing customer portal (human tasks); refunds and disputes are handled in the Stripe dashboard in this phase.
- Locally, `stripe listen` signs both forwarded streams with the same CLI secret, so `.env` sets both webhook secrets to that one value; the source is still enforced by path plus the presence or absence of `account`.
- `tech-stack.md` §3 "Payments" row, once accepted: "Stripe Python SDK (`StripeClient`, async, HTTPX): Billing Checkout and Customer Portal for subscriptions; Connect Express with **direct charges** through hosted Checkout for client payments; platform and Connect webhook endpoints with separate secrets; live keys refused until Phase 2."
