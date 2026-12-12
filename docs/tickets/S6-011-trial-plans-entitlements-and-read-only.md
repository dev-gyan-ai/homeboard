# S6-011: 14-day free trial, plans, entitlements and read-only after expiry

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M1 Self-serve onboarding and billing |
| Size | M |
| Dependencies | S6-001, S0-007 |
| Branch | `ticket/S6-011-trial-plans-entitlements-and-read-only` |

---

## User story
As a **new builder owner**, I want **a 14-day free trial with all Pro features and no credit card**, so that **I can try the product on a real job before paying**. As a **developer**, I want **one place to ask "what does this organization's plan allow?"**, so that **limits and gates are enforced the same way everywhere**. As a **builder owner whose trial ended**, I want **to keep seeing all my data and subscribe in one click, without losing anything**, so that **I am encouraged, not punished, and my clients are not hurt by my delay**.

## Context
MVP spec M1: 14-day free trial with no card required; plans Starter $99/mo (3 internal users, 5 active projects), Pro $249/mo (unlimited users and projects, online payments, sub access), Scale $449/mo (QuickBooks sync, custom roles, priority support, all later features); clients and subs always free and unlimited. Mission promise 5: honest, transparent pricing; promise 6: your data is yours. S0-007 creates organizations without any plan; subscription and trial logic was explicitly left to this sprint. **Part A** creates the plan and trial state and a service interface other modules call for entitlements (limits and features); enforcement of limits and gates per module is S6-014. **Part B** is the read-only behavior after the trial ends. Recommended behavior (decided by the human 2026-12-12; see S6-001 Notes): when the trial ends without a subscription, or a subscription is canceled, the builder app becomes read-only: everything can be viewed, nothing can be created, changed, sent or deleted, and the Owner can subscribe at any time and gets full access when the verified webhook arrives (reactivation is tested in S6-012). Data is never deleted. The client and sub portals keep working for what was already shared, because clients and subs are free and the builder should not be hurt in front of homeowners; payments keep flowing to the builder. Past-due (failed card) keeps full access with a banner (S6-012 AC4). Trial expiry runs from a daily cron (slot from S6-001). The final route-walk test (AC12) can only be completed when the other S6 routes exist; it is written to fail automatically for any later route that is neither blocked nor allowed. Authorization-sensitive: full review.

## Acceptance criteria

### Part A: trial, plan catalog, entitlements
- [ ] AC1: Given a user creates an organization, then in the same transaction the organization starts a trial that ends 14 days later (length from configuration, default 14) with Pro entitlements and no payment method required; an audit entry records the trial start. A forced failure leaves no organization and no trial.
- [ ] AC2: Given organizations that existed before this ticket (including seeded ones), when it ships, then each gets a trial starting at that moment (backward-compatible migration: add first, then fill) so nobody is locked out.
- [ ] AC3: Plan catalog: the Starter, Pro and Scale plans are readable by any builder user with name, monthly price as a 2-decimal string ("99.00", "249.00", "449.00"), included limits (Starter: 3 internal users, 5 active projects; Pro and Scale: unlimited) and features (online payments and sub access: Pro and Scale, not Starter). Scale lists QuickBooks sync and custom roles as "coming soon". Prices and limits come from one configuration source and a test fails if two places disagree.
- [ ] AC4: Entitlements service: any module can ask for an organization's plan state (trialing, trial expired, active, past due, canceled), plan, limits, usage-independent features and trial end, using the caller's `TenantContext`, without reading billing tables. Unit tests cover every state and plan combination, and a trial grants Pro entitlements.
- [ ] AC5: Trial banner: given an organization in a trial, then every builder user sees a slim banner "N days left in your free trial" (N from the organization's time zone, last day shows "Trial ends today"), with a "Choose a plan" button for the Owner only (others see "Ask your account owner to choose a plan"). Clients and subs never see it. The banner is dismissible per session, except during the last 3 days when it stays.
- [ ] AC6: Date math: trial end is stored as an instant and day counts use the organization's time zone; tests cover a trial created at 23:30 local time, a leap year, and the DST change.
- [ ] AC7: Access: any builder user (`app.access`) can read their own organization's plan state; only the Owner (`billing.manage`) sees billing actions. Client and Sub get 403. Another organization's state is 404.
- [ ] AC8: Tenancy: new tables are registered in the isolation registry with isolation tests.
- [ ] AC9: Mobile: the banner wraps cleanly at 375 px, with a 44 px action.
- [ ] AC10: Test and e2e support: the trial length and a way to set a trial end in the past are available in local and test environments only (needed to test expiry), and are refused in deployed environments.

### Part B: trial expiry and read-only builder app
- [ ] AC11: Given a trial that ended with no subscription, then the organization's state is "trial expired" within a day at most (cron) and immediately on request (the check also reads the end time), and the same applies to a canceled subscription after its paid period ends.
- [ ] AC12: Read-only enforcement: given the state is trial expired or canceled, then every builder-side request that creates, updates, deletes, sends or invites returns a clear "plan required, read-only" error (one error code, readable message "Your trial has ended. Choose a plan to keep editing."), and every read still works. A test walks the API's list of routes and fails if any builder-side non-read route is neither blocked nor on the explicit allowed list, so future routes cannot slip through.
- [ ] AC13: Allowed list while read-only: sign-in and sign-out, selecting an organization, the billing and subscription actions for the Owner, reading and downloading existing data (PDFs, files, exports when available), personal notification state (mark read, preferences), and the webhook, cron and job endpoints. Comments are blocked.
- [ ] AC14: UI: a persistent banner shows "Your trial has ended. Your data is safe. Choose a plan to keep editing." with the Owner's "Choose a plan" button (others: "Ask your account owner"); create and edit buttons are disabled with the reason rather than failing silently; no screen crashes in read-only mode.
- [ ] AC15: Client and sub portals while the builder is read-only: clients can still view, pay already-sent invoices, and sign or approve items already sent to them; subs can still view and mark tasks complete; Stripe webhooks and invoice reminders keep processing; the builder cannot send new items. A test per portal action.
- [ ] AC16: Trial reminders: the Owner receives an email and in-app notice 3 days before the trial ends and on the day it ends, each sent once per organization (idempotent across cron runs), with a link to choose a plan.
- [ ] AC17: Cron: requires the cron secret; processes organizations in batches; one organization's failure does not stop the others; time zone is the organization's for "3 days before".
- [ ] AC18: Permissions and tenancy: state changes affect only the organization concerned (two-organization test with one expired and one active); Client and Sub roles are never shown the expired banner; registered as a scoped system route in the isolation registry.
- [ ] AC19: Audit: the change to trial expired and to reactivated are written to `audit_log`.
- [ ] AC20: Mobile: banner and disabled-button reasons are readable at 375 px.

## Out of scope
- Subscribing and paying, billing page (S6-012), enforcing limits and feature gates (S6-014), annual plans, coupons, taxes on subscriptions, a public pricing page (Phase 3).
- Deleting or archiving data after a lapse, a grace period beyond what is stated, partial feature locks, data export screen (Phase 3), win-back emails.

## Dependencies
- **Depends on:** S6-001 (cron slot), S0-007 (organization creation). The reactivation test lives in S6-012.
- **Blocks:** S6-012, S6-014, S6-015, S6-017.
- **Can be built in parallel with:** the invoices track, Stripe tracks (S6-005, S6-006), subs track, S6-013. Finish the AC12 route-walk test last, after other S6 routes have merged.

---

## Technical approach
*(cto-architect)*

One service answers "what may this organization do": `billing/entitlements.py`. One gate enforces read-only: `core/plan_gate.enforce_writable`, already called by `get_tenant_context` (S6-001) for every builder request after the membership check. Owns `billing/plans.py`, `billing/core/**`, the bodies of `core/plan_gate.py` and of `get_entitlements` / `system_get_entitlements` / `has_feature` in `billing/entitlements.py` (S6-014 later fills `require_feature` and `check_limit` in the same file, sequentially; no email templates, since notices use `notify`), FE `features/billing/{usePlanState.ts,PlanBannerSlot.tsx,RequireWritable.tsx,globalErrors.ts}`, `RequireWritable` wrapping of primary create/edit buttons in S1–S5 screens, sections `billing_core.py`, `tests/billing/test_read_only_route_walk.py`. Full review (authorization), opus. Wave 1; the route walk (AC12) is completed last (see order).

### Data / migrations
1. `…_billing_accounts` (add):

| Column | Type | Notes |
|---|---|---|
| `organization_id` | UUID PK FK organizations | one row per organization |
| `trial_started_at`, `trial_ends_at` | timestamptz NOT NULL | instants (AC6) |
| `state` | varchar(14) | last stored `PlanState` (for cron transitions and audit) |
| `plan` | varchar(10) NULL | paid plan (`PlanCode`); NULL while trialing |
| `stripe_customer_id`, `stripe_subscription_id` | varchar(255) NULL UNIQUE | S6-012 |
| `subscription_status` | varchar(20) NULL | raw Stripe status (S6-012) |
| `current_period_end`, `cancel_at` | timestamptz NULL | S6-012 |
| `last_stripe_event_created` | timestamptz NULL | ordering guard (S6-012) |
| `pending_checkout_session_id`, `pending_checkout_plan`, `pending_checkout_url`, `pending_checkout_expires_at` | varchar(255) / varchar(10) / text / timestamptz NULL | S6-012 (columns complete early) |
| `read_only_since` | timestamptz NULL | |
| `created_at`, `updated_at` | | |

`billing_notices(id, organization_id FK, kind varchar(30), dedupe_key varchar(100), created_at)` with `uq (organization_id, kind, dedupe_key)` (trial reminders and S6-012 payment notices; never deleted).
2. `…_billing_backfill` (separate revision, data only, AC2): `INSERT INTO billing_accounts (organization_id, trial_started_at, trial_ends_at, state, …) SELECT id, now(), now() + interval '14 days', 'trialing', … FROM organizations ON CONFLICT DO NOTHING`. The code also self-heals: `_load_or_start_trial` inserts a trial row with `ON CONFLICT DO NOTHING` if one is missing, so no request ever fails between deploy and migration.

### Backend
**Plan catalog (`billing/plans.py`, the single source, AC3):**
```python
@dataclass(frozen=True) class PlanDef: code: PlanCode; name: str; monthly_price: Decimal; limits: Mapping[Limit, int | None]; features: frozenset[Feature]; coming_soon: tuple[str, ...]; stripe_price_setting: str
PLANS: Final[Mapping[PlanCode, PlanDef]]   # STARTER "99.00", {INTERNAL_USERS: 3, ACTIVE_PROJECTS: 5}, features {} ; PRO "249.00", unlimited (None), {ONLINE_PAYMENTS, SUB_ACCESS}; SCALE "449.00", unlimited, {ONLINE_PAYMENTS, SUB_ACCESS}, coming_soon ("QuickBooks sync", "Custom roles")
TRIAL_PLAN: Final = PlanCode.PRO
```
**State (pure, `billing/core/state.py`):** `def effective_state(acct, now) -> PlanState`: subscription present -> by `subscription_status` (`active`/`trialing` -> ACTIVE; `past_due` -> PAST_DUE; `unpaid`/`incomplete_expired`/`canceled` -> ACTIVE until `current_period_end` > now, then CANCELED); no subscription -> TRIALING while `trial_ends_at > now`, else TRIAL_EXPIRED. `READ_ONLY_STATES = {TRIAL_EXPIRED, CANCELED}`. The request-time check reads `trial_ends_at` directly, so expiry is immediate (AC11).

**Entitlements (`billing/entitlements.py`, AC4):**
```python
@dataclass(frozen=True) class Entitlements: organization_id; state: PlanState; plan: PlanCode; is_trial: bool; trial_ends_at: datetime; trial_days_left: int | None; read_only: bool; limits: Mapping[Limit, int | None]; features: frozenset[Feature]; current_period_end: datetime | None; cancel_at: datetime | None
async def get_entitlements(db, ctx: TenantContext) -> Entitlements                 # any builder role; cached on ctx for the request
async def system_get_entitlements(db, *, organization_id: UUID, now: datetime | None = None) -> Entitlements
async def has_feature(db, *, organization_id, feature: Feature) -> bool              # replaces the S6-001 stub
```
`plan` = `TRIAL_PLAN` while trialing (a trial grants Pro); in read-only states, the last paid plan or Pro. `trial_days_left` = `(local date of trial_ends_at - org today)` in the org time zone (`orgs.system_get_org_timezone`), 0 = "ends today". Other modules never read `billing_accounts`.

**Org creation (AC1):** `billing/core/on_org_created.py` (registered in `ORG_CREATED_HOOKS` by S6-001, runs inside the creating transaction): insert the account (`trial_ends_at = now + TRIAL_LENGTH_DAYS`), audit `billing.trial_started {trial_ends_at}`. A raised error rolls back organization and trial together.

**Read-only gate (`core/plan_gate.enforce_writable`, AC12, AC13, AC15):**
- Returns at once for `GET`, `HEAD`, `OPTIONS`; for a `client` membership role (portal actions keep working: view, pay, sign, approve); for endpoints marked `@allow_when_read_only(reason)`.
- Otherwise loads `system_get_entitlements` (one PK query, cached on `request.state`) and raises `PlanReadOnlyError` (403, code `plan_read_only`, message "Your trial has ended. Choose a plan to keep editing.").
- Routes without a `TenantContext` are never gated: auth, public, cron, webhooks, jobs (QStash), sub portal (`SubContext`), organization creation and selection. Therefore Stripe webhooks, invoice reminders and sub task completion keep working.
- Marked builder routes (each with a reason, listed in `READ_ONLY_ALLOWLIST` in `tests/billing/read_only_allowlist.py`): billing state/checkout/portal/subscribe (S6-012), dev routes, notification mark-read and preferences (personal state), PDF and download-link POSTs (S3-007, S6-003, S1-011 download, S5 document PDFs), organization switch if it is a tenant route, sign-out if tenant-scoped. The owning ticket adds the decorator; this ticket's route walk enforces it.

**Cron (`billing/core/cron.py`, AC11, AC16, AC17):** `run(db, jobs, settings, *, now)` (behind `/api/cron/trial-expiry`, `CRON_SECRET`): keyset batches of 500 accounts with (`stripe_subscription_id IS NULL AND trial_ends_at <= now + 4 days AND state IN ('trialing','trial_expired')`) or (`state != 'canceled' AND current_period_end <= now AND subscription_status IN ('canceled','unpaid','incomplete_expired')`); enqueue `billing.trial_check {organization_id, run_at}` each. Job (each organization isolated; errors to Sentry):
- `eff = effective_state(…)`; if it differs from `state`: store it; to TRIAL_EXPIRED or CANCELED set `read_only_since`, audit `billing.read_only_started {from, to}` (AC19).
- Reminders (org time zone): `trial_days_left == 3` -> notice `trial_ending_3d`; `== 0` -> `trial_ends_today`; each inserted into `billing_notices` with `dedupe_key = trial_ends_at.isoformat()` and `ON CONFLICT DO NOTHING`; only a new row sends `notify("billing.trial_ending", recipients = orgs.system_user_ids_with_permission(BILLING_MANAGE), link "/settings/billing", email_action_label="Choose a plan")` (in-app plus email; the event is declared `required=True` in `notifications/events/billing.py`, so preferences cannot mute it; AC16). A missed day is not caught up for the 3-day notice (the run on day 2 sends nothing for it).

**Endpoints (`billing/core/router.py`):**

| Method and path | Response | Permission |
|---|---|---|
| `GET /api/v1/billing/state` | `BillingStateOut{state, plan, plan_name, is_trial, trial_ends_at, trial_days_left, read_only, limits, features, current_period_end, cancel_at, can_manage_billing}` | `app.access` (any builder role; Client and Sub 403) |
| `GET /api/v1/billing/plans` | `list[PlanOut{code, name, monthly_price: Money, limits, features, coming_soon}]` | `app.access` |
| `POST /api/v1/billing/dev/trial-end` `{ends_at}` | `BillingStateOut` | Owner; **dev router mounted only when `APP_ENV in ("local","test")`**, handler re-checks (AC10) |
| `POST /api/v1/billing/dev/plan` `{plan, subscription_status}` | `BillingStateOut` | same dev router; sets a fake paid plan without Stripe (S6-014 tests and the S6-017 plans spec use Starter) |

Limits serialize as `int | null` (null = unlimited).

### Frontend
- `usePlanState.ts`: `GET /billing/state`, key `["org", orgId, "billing", "state"]`, stale 60 s, refetched on focus and after any `plan_read_only` error.
- `PlanBannerSlot.tsx` (rendered by `BuilderShell`, S6-001; never in portal layouts): trial: "N days left in your free trial" / "Trial ends today"; Owner gets "Choose a plan" (to `/settings/billing`), others "Ask your account owner to choose a plan"; dismiss stored in `sessionStorage` per org, not offered when `trial_days_left <= 3`. Read-only: persistent "Your trial has ended. Your data is safe. Choose a plan to keep editing." (canceled: "Your subscription has ended…"). `role="status"`, wraps at 375 px, 44 px button.
- `RequireWritable.tsx`: `<RequireWritable>{(disabled, reason) => …}</RequireWritable>` or `<RequireWritable><Button/></RequireWritable>` cloning `disabled` and adding a visible reason line or `aria-describedby` text "Read-only: choose a plan to edit"; applied to primary create, edit, send and invite buttons across S1–S6 screens (AC14).
- `globalErrors.ts` (mutation cache hook from S6-001): on `plan_read_only`, show one dialog with the message and (Owner) "Choose a plan", invalidate billing state; nothing crashes.

### Security and tenancy
- Plan state is read per organization from the `TenantContext`; `system_*` variants take `organization_id` explicitly; another organization is never readable (the endpoint has no id parameter; foreign `X-Organization-Id` is 404 by S0-007).
- The gate runs after membership, so outsiders still get 404, not a plan error. Client roles are exempt by role, not by path; subs never reach it.
- Dev routes absent in staging and production (settings validator plus mount check).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/billing/test_trial_start.py::test_org_creation_starts_trial_and_audits`, `::test_forced_failure_leaves_no_org_or_trial` |
| AC2 | `test_billing_backfill.py` (migration on a DB with existing orgs creates trials; self-heal when a row is missing) |
| AC3 | `test_plans.py` (API equals `PLANS`; prices "99.00"/"249.00"/"449.00"; limits; coming soon); FE grep test: no price literals outside generated code; S6-012 adds the Stripe price check |
| AC4 | `test_entitlements.py` (table test over every state x plan; trial grants Pro; past due keeps access; `has_feature`) |
| AC5, AC9, AC20 | FE `PlanBannerSlot.test.tsx` (owner vs others, dismiss rules, last 3 days sticky, not in portal layouts, 375 px) |
| AC6 | `test_trial_dates.py` (created 23:30 local, leap year, DST change: days left correct) |
| AC7, AC18 | `test_billing_state_permissions.py` (all builder roles 200, `can_manage_billing` Owner only; Client, Sub 403; two orgs, one expired one active, gate affects only the expired) |
| AC8 | section `billing_core.py` (`billing_accounts` singleton per org: `ScopedRoute` `GET /billing/state` with proof `::test_state_is_own_org`; `billing_notices` no API with reason) |
| AC10 | `test_billing_dev.py` (present in local/test; absent and refused in staging settings) |
| AC11 | `test_effective_state.py` (expiry at request time; canceled after period end) |
| AC12, AC13 | `test_read_only_route_walk.py`: every unsafe `/api/v1` route that depends on `get_tenant_context`, called as Owner of a read-only org with dummy ids and `{}`: expects 403 `plan_read_only` unless the endpoint is marked **and** listed in `READ_ONLY_ALLOWLIST` (marker without listing or listing without marker fails); unsafe routes without a tenant context must be in the reviewed `NON_TENANT_UNSAFE_ROUTES` list; GETs still 200 on seeded data |
| AC14 | FE `RequireWritable.test.tsx`, `globalErrors.test.ts` (dialog, no crash) |
| AC15 | `test_read_only_portals.py` (client views, pays an already-sent invoice via checkout, signs and approves; sub marks a task complete; Stripe webhook and reminders process; builder send blocked) |
| AC16, AC17 | `test_trial_cron.py` (401 without secret; batches; failing org isolated; 3-day and same-day notices once across two runs; org time zone) |
| AC19 | `::test_read_only_transition_audited` |

### Risks / open questions
1. **Allow-list scope** is a judgement call (human may override): reads, downloads, PDFs, billing actions and personal notification state stay open; everything else is blocked, including comments and task completion by builder users.
2. Billing notices use S3's `required=True` event flag, so they cannot be muted.
3. Some S3/S5 PDF or download routes may be POSTs owned by earlier tickets; the route walk will flag each, and the decorator is added to those routes in this ticket (listed in Build notes).

### Work split and order
1. backend-dev (opus): migrations, plans, state, entitlements, hook, gate, cron and job, dev router, sections, tests.
2. frontend-dev: plan state hook, banner, `RequireWritable` and wrapping, global error handling, tests.
3. Wave 1. The AC12 route walk lands with this ticket and runs on every later PR, so each later S6 ticket marks its own exempt routes; the orchestrator re-runs it after wave 4 before S6-017.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
