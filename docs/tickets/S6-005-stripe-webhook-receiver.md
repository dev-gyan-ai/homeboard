# S6-005: Stripe webhook receiver: signature verification, idempotency and dispatch

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 and M1 groundwork |
| Size | M |
| Dependencies | S6-001 |
| Branch | `ticket/S6-005-stripe-webhook-receiver` |

---

## User story
As a **platform operator**, I want **every Stripe event to be verified, recorded once and handed to the right module**, so that **payments and subscriptions are never forged, double-counted or lost**.

## Context
Tech stack §3 and §8: "Webhooks are verified and handled idempotently"; "Stripe, QStash and cron request signatures always verified"; Stripe webhook follow-up work goes to queued jobs. S0-003 provides an optional `stripe-cli` compose profile that forwards test-mode webhooks to the api (its target path may be renamed by this ticket; keep them in sync). Two event sources arrive: events about the platform account (our subscriptions, S6-012) and events from builders' connected accounts (invoice payments, S6-006); Stripe signs them with different endpoint secrets. This ticket builds the receiver and a registry that other tickets plug handlers into; it handles no business events itself. It needs its own full review (signature and idempotency). Test mode only.

## Acceptance criteria
- [ ] AC1: Given a POST with a valid Stripe signature header made with the configured webhook secret, when received, then the response is 200 and the event is stored once. Given a missing, malformed or wrong signature, then the response is 400, nothing is stored and no handler runs. A timestamp outside Stripe's tolerance (5 minutes) is rejected the same way.
- [ ] AC2: The body used for verification is the exact raw bytes received; a test with a body re-serialized (different whitespace) fails verification.
- [ ] AC3: Idempotency: given the same Stripe event id delivered twice, or twice at the same moment, then its handler runs exactly once and the second delivery returns 200 without side effects. A test fires two concurrent deliveries.
- [ ] AC4: Dispatch: given handlers registered by event type (by other modules), when an event arrives, then the matching handler runs; an event type with no handler is stored as "ignored" and returns 200. Handlers receive the event and the resolved organization (when known).
- [ ] AC5: Failure and retry: given a handler that raises, then the response is a 5xx so Stripe retries, the stored event is marked failed with an error summary (no secrets), and a later successful retry processes it once and marks it processed. Slow follow-up work is enqueued, not done in the request.
- [ ] AC6: Sources: events of platform and connected-account kinds are verified with their own secrets; an event verified with the wrong source's secret is rejected. A connected-account event is mapped to the organization that owns that account id; an event for an unknown account is stored as "unmatched", logged, and returns 200 (Stripe must not retry forever).
- [ ] AC7: Stored events keep the event id, type, source, account id, organization id (when resolved), received time, status (received, processed, ignored, failed, unmatched) and a minimal payload; no card or bank numbers are stored or logged; the log is append-only (never hard-deleted).
- [ ] AC8: Not configured: given the webhook secret is not set, then the route returns 503 with "Webhooks are not configured" and never accepts unsigned events, even locally.
- [ ] AC9: Tenancy: the stored-event table is registered in the isolation registry (organization column nullable with a documented reason); no endpoint exposes it to builder users; the route is registered as explicitly global with a reason.
- [ ] AC10: Local development: with the `stripe-cli` profile running, a Stripe test event (for example triggered through the CLI) reaches the receiver and is stored; the steps are documented in the README and `.env.example` names the secrets. Tests use signed fixtures and never reach Stripe.
- [ ] AC11: Observability: each event logs type, id, outcome and organization id (structured), without payload data; failed events raise a Sentry error.

## Out of scope
- Business handlers: connected account status and invoice payments (S6-006), subscription events (S6-012).
- A replay or admin UI for events; an automatic dead-letter process beyond Stripe's own retries.
- Live-mode endpoint registration (Phase 2).

## Dependencies
- **Depends on:** S6-001 (webhook slot, fake Stripe, env).
- **Blocks:** S6-006, S6-012.
- **Can be built in parallel with:** S6-002, S6-003, S6-004 (invoices), S6-008, S6-009 (subs), S6-011, S6-013 (billing). Touches only its own module and its registry section.

---

## Technical approach
*(cto-architect)*

Implements DR-0025 (two endpoints, two secrets) and DR-0027 (signed fixtures, no network). Owns `app/modules/stripe_events/{models,service,redact}.py`, `app/core/stripe/webhook_signature.py`, `tests/fakes/stripe_events.py`, the `stripe_events.py` registry section and the README "Stripe locally" section. `stripe_events/handlers.py` (the merge of handler maps) is frozen from S6-001. Full review, opus.

### Data / migrations
Migration `…_stripe_events` (add-only):

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `stripe_event_id` | varchar(255) NOT NULL | **unique** (the idempotency key) |
| `source` | varchar(10) | `platform`, `connect` |
| `type` | varchar(100) | |
| `stripe_account_id` | varchar(255) NULL | connect only |
| `organization_id` | UUID NULL FK `organizations` | `nullable_reason`: "unmatched and platform-level events have no organization; only rows with one are tenant data" |
| `livemode` | bool | |
| `event_created_at`, `received_at`, `processed_at` | timestamptz | |
| `status` | varchar(12) | `processed`, `ignored`, `failed`, `unmatched` (`received` exists only inside the processing transaction) |
| `attempts` | int default 1 | |
| `error_summary` | varchar(300) NULL | exception class and a safe message; never payload or secrets |
| `summary` | jsonb | redacted allow-list (below) |

Indexes: `uq (stripe_event_id)`, `ix (organization_id, received_at)` (tenancy rule), `ix (status, received_at)` (operations). Append-only: no update except status/attempts/error/processed_at by the receiver, no delete path.

### Backend
**Signature (`core/stripe/webhook_signature.py`):** `def verify(body: bytes, header: str | None, secret: str, *, now: int | None = None, tolerance: int = 300) -> dict[str, Any]`: decode the **exact received bytes** as UTF-8 (failure -> invalid), call `stripe.WebhookSignature.verify_header(payload, header, secret, tolerance)` (local HMAC check, no network), then `json.loads`; any failure raises `InvalidWebhookSignature` (no detail leaked).

**Receiver (`stripe_events/service.py`):**
```python
class EventSource(StrEnum): PLATFORM = "platform"; CONNECT = "connect"
@dataclass(frozen=True) class StripeEventEnvelope: id; type; source; account: str | None; created: datetime; livemode: bool; object: Mapping[str, Any]; previous_attributes: Mapping[str, Any] | None
@dataclass class HandlerContext: db: AsyncSession; organization_id: UUID | None; settings: Settings; deferred_jobs: list[tuple[str, BaseModel]]   # enqueued after commit
class HandlerOutcome(StrEnum): PROCESSED; IGNORED; UNMATCHED
Handler = Callable[[StripeEventEnvelope, HandlerContext], Awaitable[HandlerOutcome]]
Resolver = Callable[[AsyncSession, StripeEventEnvelope], Awaitable[UUID | None]]
async def receive(db, jobs: JobQueue, settings, *, source: EventSource, body: bytes, signature: str | None) -> WebhookResponse   # (status_code, {"received": true} | error envelope)
```
Flow (the route only calls `receive`):
1. Secret for the source empty -> 503 `webhooks_not_configured` ("Webhooks are not configured"), always, in every environment (AC8). Body over 1 MB -> 413.
2. `verify(...)`; failure -> 400 `invalid_signature`, nothing stored, no handler (AC1, AC2).
3. Source check: `connect` requires a non-empty `account`; `platform` requires none; mismatch -> 400 (AC6; locally both secrets are the CLI's, so this rule is what keeps the streams apart).
4. `livemode: true` -> stored as `ignored` (DR-0025), 200.
5. In **one transaction**: `INSERT … ON CONFLICT (stripe_event_id) DO NOTHING`, then `SELECT … FOR UPDATE` the row (a concurrent duplicate blocks here until the first commits). Status `processed`, `ignored` or `unmatched` -> commit, 200, no side effects (AC3). Otherwise (new or `failed`): resolve the organization with the source's resolver from `handlers.py` (`payments.stripe_handlers.resolve_org` for connect: account id -> organization; `billing.stripe_handlers.resolve_org` for platform: customer id or metadata); look up the handler by `(source, type)`; none -> `ignored`; resolver `None` for a type that has a handler -> `unmatched` (logged, 200, AC6); else run the handler in the same transaction and store its outcome; set `organization_id`, `processed_at`, `summary`; commit; then enqueue `ctx.deferred_jobs` (slow follow-up work such as receipts goes to QStash, AC5).
6. Handler raises -> rollback; new transaction upserts the row as `failed` (`attempts + 1`, `error_summary`), commit, `sentry_sdk.capture_exception`, return **500** so Stripe retries; a later successful retry runs the handler once and marks `processed` (AC5, AC32 of S6-006).
- Business effects and the `processed` mark commit together, so settlement is exactly once per event (AC3). Per-payment uniqueness across different events is the handler's job (S6-006 unique `stripe_payment_intent_id`).
- **Redaction (`redact.py`, AC7):** `summarize(envelope) -> dict` keeps `object`, `id` and an allow-list per object type: checkout session (`mode`, `status`, `payment_status`, `amount_total`, `currency`, `payment_intent`, `customer`, `subscription`, `metadata` keys starting `hb_`), account (`charges_enabled`, `payouts_enabled`, `details_submitted`, `requirements.disabled_reason`), subscription (`status`, price ids, `current_period_end`, `cancel_at`, `cancel_at_period_end`), invoice (`subscription`, `status`, `attempt_count`), charge/refund/dispute (`amount`, `amount_refunded`, `payment_intent`, `status`). Nothing else: no `payment_method_details`, `billing_details`, `customer_details`, bank or card fields, emails or addresses.
- **Logging (AC11):** one structlog line per delivery `stripe_event {event_id, type, source, outcome, organization_id, duplicate}`; never the body. `failed` captures a Sentry error; `unmatched` logs a warning.
- **Routes** (frozen from S6-001, `include_in_schema=False`): `POST /api/webhooks/stripe/platform`, `POST /api/webhooks/stripe/connect`.

**Local development (AC10), README section "Stripe locally":** set `STRIPE_SECRET_KEY` (test), run `docker compose --profile stripe up -d stripe-cli`, read the `whsec_…` from `docker compose logs stripe-cli`, put it in **both** `STRIPE_WEBHOOK_SECRET` and `STRIPE_CONNECT_WEBHOOK_SECRET`, restart `api`, then `docker compose exec stripe-cli stripe trigger payment_intent.succeeded` and see a `stripe_events` row with status `ignored`. Staging: register two endpoints in the Stripe test dashboard (`https://staging.homeboard.live/api/webhooks/stripe/{platform,connect}?x-vercel-protection-bypass=<secret>`, the second as "events on connected accounts") with the event lists in S6-006/S6-012.

### Frontend
None.

### Security and tenancy
- No cookies, CSRF or `TenantContext`; the organization comes only from the verified event and the stored account or customer mapping, never from request input.
- Separate secrets per source plus the `account` presence rule; tolerance 300 s; constant-time comparison inside the SDK.
- The table is registered as a tenant resource with `nullable_reason` and **no** API (`no_access_path_reason`: "internal ledger of provider events; never exposed"). Routes are in `GLOBAL_ROUTES` (S6-001).
- No secrets, card or bank data in rows or logs (test inspects stored `summary` and captured logs).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/stripe_events/test_receiver.py::test_valid_signature_200_stored_once`, `::test_missing_malformed_wrong_signature_400_nothing_stored`, `::test_timestamp_outside_tolerance_400` |
| AC2 | `::test_reserialized_body_fails` (same JSON, different whitespace) |
| AC3 | `::test_duplicate_delivery_runs_handler_once`, `::test_concurrent_deliveries_run_once` (two sessions, `asyncio.gather`, a test handler counting calls) |
| AC4 | `::test_dispatch_by_type_with_org`, `::test_no_handler_ignored_200` |
| AC5 | `::test_handler_error_500_marked_failed_then_retry_processed_once`, `::test_deferred_jobs_enqueued_after_commit_only` |
| AC6 | `::test_connect_event_on_platform_path_400` (and the reverse), `::test_wrong_source_secret_400` (distinct secrets), `::test_unknown_account_unmatched_200` |
| AC7 | `test_redact.py` (a full checkout session fixture with card and customer details: summary has only allow-listed keys); no delete path test |
| AC8 | `::test_not_configured_503_even_local` |
| AC9 | registry section `stripe_events.py` (resource with `nullable_reason` and `no_access_path_reason`); coverage passes |
| AC10 | `tests/fakes/stripe_events.py::sign_event` self-test (verifies with the SDK); README steps recorded in Build notes with the stored row |
| AC11 | `::test_structured_log_no_payload` (captured logs contain id, type, outcome; no amount or email), Sentry capture called on failure (stub) |

### Risks / open questions
1. Locally the CLI uses one secret for both streams; separation is enforced by path plus `account`. Deployed environments use two different secrets.
2. Event ordering is not guaranteed by Stripe; handlers must be order-tolerant (S6-006 uses ids and statuses; S6-012 uses `event_created_at` guards).
3. Preview deployments get no webhooks (URLs change); staging is the deployed test bed.

### Work split and order
1. backend-dev (opus): migration, signature module, receiver, redaction, logging, fakes, section, README, tests.
2. No frontend work. Parallel with every wave-1 ticket; blocks S6-006 PR 1 and S6-012.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
