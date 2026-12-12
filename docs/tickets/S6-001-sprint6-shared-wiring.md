# S6-001: Sprint 6 shared wiring (invoices, payments, billing and sub-portal slots)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | Groundwork for M12, M14, M1 |
| Size | S |
| Dependencies | S0-007, S0-009, S0-010, S0-011, S1-001 (merged); S5 client portal frame (for the Invoices tab slot) |
| Branch | `ticket/S6-001-sprint6-shared-wiring` |

---

## User story
As a **developer on the Sprint 6 team**, I want **the shared plumbing for invoices, payments, billing, the Stripe webhook entry, cron entries and the sub portal laid down once**, so that **three tracks (money, subs, billing) can be built at the same time without editing the same shared files**. As a **builder team member**, I want **to see Invoices, Subcontractors and the Payments, Billing and Team settings in the navigation where my role allows it**, so that **the new areas feel like one app from the first merge**.

## Context
Sprint 6 ("Get paid") delivers M12 invoices and Stripe Connect payments, M14 the sub magic-link portal, and M1 subscription billing, the free trial and the onboarding wizard (roadmap Phase 1, MVP spec M1, M12, M14). Like S1-001, this ticket does the shared editing once (module registry, model registry, tenant-isolation registry sections, navigation, route trees, `vercel.json` cron entries, `.env.example`) and is the only S6 ticket allowed to touch those shared files. It adds no user-visible behavior beyond navigation and placeholders. The architect decides names, paths and structure; this ticket states the outcomes.

Interfaces this ticket assumes from earlier sprints (the architect reconciles names): S1-001 module registry, route-tree and nav patterns; S0-009 magic-link token service (purpose and scope); S0-003 `cron` runner reading `vercel.json` and the optional `stripe-cli` profile; S5 client portal frame with an Invoices tab placeholder; S4/S1 projects tab list (`projectTabs`).

## Acceptance criteria
- [ ] AC1: Given the backend starts, then empty module areas for invoices, payments, billing and sub portal are registered with the API (visible as tags in the OpenAPI document) and their models are included in migration discovery, so later tickets add files only inside their own module. A test fails if two modules register the same job name or route.
- [ ] AC2: Webhook slot: given a third-party webhook entry point group exists, then routes in it take no cookies, no CSRF check and no `TenantContext`, can read the raw request body, and each route is listed in the tenant-isolation registry as "explicitly global" with a reason. A test shows a POST without a CSRF token reaches the slot (and gets the stub response), and an authenticated cookie is ignored.
- [ ] AC3: Cron slot: given the three Sprint 6 scheduled jobs (invoice reminders and overdue, insurance-expiry reminders, trial expiry), then each has a cron entry in `vercel.json` and a stub handler that returns 200 with "no work" when called with the correct `CRON_SECRET` bearer token and 401 without it. Later tickets fill in only the handler. The local `cron` container calls them (S0-003 AC9).
- [ ] AC4: Registry sections: given the tenant-isolation registry (S0-010/S1-001), then each S6 ticket that adds a table or route has its own empty section file ready, named after the ticket area, so no two S6 tickets edit the same lines. The coverage test still passes.
- [ ] AC5: Navigation (builder app): Owner, Project Manager and Office see "Invoices" (needs `invoices.manage` or `financials.view`); Owner, Project Manager and Office see "Subcontractors" (needs `contacts.manage`); a Settings area has entries "Payments" (needs `billing.manage`), "Billing" (needs `billing.manage`) and "Team" (needs `members.manage`), shown to Owner only. A Field user sees none of these. Each entry opens a placeholder with a friendly "Coming soon in this sprint" state; a user without permission who opens the address directly sees the standard "not allowed" screen.
- [ ] AC6: Project frame: given a project detail screen, then an "Invoices" tab exists for users with `financials.view`, as its own placeholder that a later ticket replaces. Field users do not see the tab and get the "not allowed" screen at the address.
- [ ] AC7: Sub portal route tree: given an address under the sub portal area, then it renders a separate layout (no builder navigation, no builder sign-in guard) with a "Sub portal" placeholder for the routes "My schedule", "My tasks" and "Files". Visiting it without a sub session shows a friendly "Open the link from your email" page, not a builder sign-in form.
- [ ] AC8: Client portal Invoices tab slot: given the S5 client portal, then the Invoices tab renders a placeholder component that S6-003 replaces without editing S5 files.
- [ ] AC9: Environment: `.env.example` lists, with comments and empty values, the Stripe test keys and webhook secrets (platform and connected-account events), the Stripe test price identifiers for the three plans, the trial length (default 14 days) and the platform application fee setting (default 0). The app starts and all tests pass with these empty; Stripe-dependent screens then show "Not available in this environment" instead of failing. No real keys are committed (secret scan passes).
- [ ] AC10: Test doubles: given any backend test, then no test calls Stripe over the network; a reusable fake Stripe is available for S6 tickets and a test fails if a real Stripe call is attempted.
- [ ] AC11: Mobile: at 375 px the new navigation entries are reachable through the mobile navigation pattern, tap targets are at least 44 px, and there is no horizontal scroll.

## Notes (decided by the human, 2026-12-12)
All recommended answers to this sprint's open product questions are decided; the full list is in [DR-0028](../decisions/0028-sprint2-6-product-decisions.md).
- Test mode only. No live keys, no real money. Switching Stripe to live mode is a Phase 2 human decision (roadmap Phase 2).
- Platform application fee: **0 %** (decided by the human, 2026-12-12). `.env.example` and the settings default carry `PLATFORM_APPLICATION_FEE_BPS=0`. Card-fee pass-through stays test-mode only until a lawyer reviews the surcharge rules (S6-007).
- Roles: Owner, Project Manager and Office create, edit and send invoices (`invoices.manage`). Owner and Office record offline payments (`payments.manage`). The Project Manager can see payments but not record them. Only the Owner sets up Stripe Connect and manages the subscription (`billing.manage`). Field has no access to any of it.
- Currency is USD, US only (MVP spec open decision 2). Money is `NUMERIC(14,2)`, `Decimal`, strings in JSON; rounding is half-up to 2 places everywhere.
- Invoice numbers look like `INV-0001`, sequential per organization. Default payment terms: due 14 days after sending, editable.
- Tax is one rate (percent) per invoice, defaulting to the organization default (S2) or 0. Retainage (optional %) is computed on subtotal plus tax and is only recorded and shown; releasing retainage is Phase 5 (progress invoicing).
- Clients pay the full remaining balance online (no partial online payments). Partial payments are possible through offline records.
- Trial gives Pro entitlements for 14 days with no card. After the trial the builder app is read-only (S6-011). Clients and subs are always free and never count toward limits.
- Existing organizations (including seeded ones) get a fresh 14-day trial when S6-011 ships.
- Sub access links are sent by users with `contacts.manage`.
- Automatic lead-to-project conversion after a signed proposal, when the Starter active-project limit is reached, leaves the proposal Signed and marks conversion failed until the plan is upgraded (nothing is lost).
- The read-only allow-list is: reads, downloads and PDFs, billing actions and personal notification state. Comments are blocked.
- A trial with under 48 hours left may get up to one extra day (day counting is not exact to the hour).
- The Team screen's activity column is labelled "Last opened".
- Every builder gets the generic proposal boilerplate; there is no per-business-type proposal text in the MVP.

## Out of scope
- Any real invoice, payment, billing or sub-portal behavior (S6-002 onward).
- Choosing libraries, table designs or endpoint paths (cto-architect).
- Live-mode Stripe, refunds, disputes, QuickBooks sync, custom roles.

## Dependencies
- **Depends on:** S0-007, S0-009, S0-010, S0-011, S1-001, and the S5 portal frame (only for AC8; the rest can start before S5 is merged).
- **Blocks:** every other S6 ticket (S6-002 to S6-017). Merge this first.
- **Can be built in parallel with:** nothing in S6; it should land within the first day. It can run alongside the tail of Sprint 5 if AC8 waits for the portal frame.

---

## Technical approach
*(cto-architect)*

This is the **Sprint 6 contract**, the S6 counterpart of S1-001/S2-001. The full ownership map, build waves, shared helper signatures, env list, cron schedule and event keys are in `docs/architecture/sprint6-get-paid-layout.md`; this section specifies what S6-001 itself builds. S6-001 is the only S6 ticket that edits the frozen S0/S1 files and the earlier-sprint files listed under "Edits to earlier-sprint files" in the layout doc. Decision records it depends on: DR-0025, DR-0026, DR-0027 (proposed; the stubs below don't need them accepted, S6-005/006/009/012/016 do).

### Data / migrations
None. (No tables; every S6 table is created by the ticket that owns it.)

### Backend

**1. Module packages (AC1).** Create every package and stub file named in the layout doc. Each stub `router.py` is `APIRouter(tags=["<tag>"])` with no prefix (full paths per route); each stub `models.py` is a docstring; each `jobs.py` is `JOBS: dict[str, JobSpec] = {}`. Module aggregators (`invoices/{models,router,jobs}.py`, `payments/…`, `billing/…`, `sub_portal/…`) import/include every sub-package in the order listed in the layout doc and are frozen after this ticket. Tags added to `MODULE_TAGS`: `invoices` ("Invoices"), `payments` ("Payments and Stripe Connect"), `billing` ("Plans, trial and subscription"), `sub_portal` ("Subcontractor portal"), `onboarding` ("Onboarding wizard"), `team` ("Team management"). `contacts/subs/router.py` uses tag `contacts`; `orgs/invitations` and `orgs/team_admin` use `team`. Public routers (`PUBLIC_V1_ROUTERS`): `orgs/invitations/public_router.py` (S6-013). Enums (frozen):
```python
# invoices/enums.py
class InvoiceKind(StrEnum): FLAT="flat"; LINES="lines"; MILESTONE="milestone"; ESTIMATE_LINES="estimate_lines"; CHANGE_ORDER="change_order"
class InvoiceStatus(StrEnum): DRAFT="draft"; SENT="sent"; VIEWED="viewed"; PARTIALLY_PAID="partially_paid"; PAID="paid"; VOID="void"
class InvoiceDisplayStatus(StrEnum): ... same + OVERDUE="overdue"          # derived, never stored
class SourceType(StrEnum): PROPOSAL_MILESTONE="proposal_milestone"; ESTIMATE_LINE="estimate_line"; CHANGE_ORDER_LINE="change_order_line"; CHANGE_ORDER="change_order"
class InvoiceEventType(StrEnum): CREATED, EDITED, DISCARDED, SENT, RESENT, VIEWED, DUE_DATE_CHANGED, PDF_GENERATED, PAYMENT_RECORDED, PAYMENT_VOIDED, ONLINE_PENDING, ONLINE_FAILED, PAID, VOIDED, REMINDER_SENT, REMINDERS_PAUSED, REMINDERS_RESUMED, OVERDUE
class ReminderStep(StrEnum): BEFORE_3="before_3"; DUE="due"; AFTER_3="after_3"; AFTER_7="after_7"; AFTER_14="after_14"
# payments/enums.py
class PaymentMethod(StrEnum): CHECK, WIRE, CASH, CARD, ACH        # values lower-case
class PaymentStatus(StrEnum): RECORDED="recorded"; VOID="void"
class PaymentSource(StrEnum): OFFLINE="offline"; STRIPE="stripe"
class ConnectStatus(StrEnum): NOT_SET_UP, INCOMPLETE, ACTIVE, RESTRICTED
class CheckoutStatus(StrEnum): OPEN, PROCESSING, COMPLETED, EXPIRED, FAILED, SUPERSEDED
# billing/enums.py
class PlanCode(StrEnum): STARTER, PRO, SCALE
class PlanState(StrEnum): TRIALING, TRIAL_EXPIRED, ACTIVE, PAST_DUE, CANCELED
class Feature(StrEnum): ONLINE_PAYMENTS, SUB_ACCESS, QUICKBOOKS_SYNC, CUSTOM_ROLES
class Limit(StrEnum): INTERNAL_USERS, ACTIVE_PROJECTS
```
`tests/test_module_wiring.py` (extended): tags present; model aggregators imported; `MODULE_JOBS` unique; **new**: no two routes share `(method, path)` across the whole app (AC1 "same route").

**2. Webhook slot (AC2).** `app/webhooks/router.py`: `APIRouter(prefix="/webhooks", include_in_schema=False)` mounted in `main.py` on the `/api` router (sibling of `/jobs` and `/cron`, outside `/v1`, so no CSRF dependency and no cookie reading). Routes `POST /api/webhooks/stripe/platform` and `POST /api/webhooks/stripe/connect`, each `async def (request: Request, db: DbSession)` that reads `await request.body()` and calls `stripe_events.service.receive(db, source=..., body=..., signature=request.headers.get("stripe-signature"), settings=...)`. The S6-001 stub of `receive` returns 503 `webhooks_not_configured` when the source's secret is empty, else 200 `{"received": true}` without storing anything. Both routes go into `sections/s6_system.py` `GLOBAL_ROUTES` with reason "Stripe webhook: signature-verified, organization resolved from the event, never from the caller".

**3. Cron slot (AC3).** Three routes in the existing `app/cron` router (`GET`, `Authorization: Bearer ${CRON_SECRET}` via the S0-003 cron-secret dependency, 401 otherwise): `/api/cron/invoice-reminders` -> `invoices.reminders.cron.run`, `/api/cron/sub-insurance` -> `contacts.subs.cron.run`, `/api/cron/trial-expiry` -> `billing.core.cron.run`. Stub signature for all three: `async def run(db, jobs: JobQueue, settings: Settings, *, now: datetime) -> CronResult` returning `CronResult(status="no work", organizations=0, enqueued=0)`; the route returns it as JSON 200. `vercel.json` `crons` gets the three entries with the schedules in the layout doc; `GLOBAL_ROUTES` entries with reason "cron: secret-gated, enqueues per-organization jobs".

**4. Core additions (frozen again after this ticket).**
- `core/config.py`: the settings listed in the layout doc § Environment (`SecretStr | None` for keys and secrets; `Decimal` for `CARD_FEE_PERCENT` 0..10 and `CARD_FEE_FIXED` 0..5; ints with ranges: `TRIAL_LENGTH_DAYS` 1..60, `PLATFORM_APPLICATION_FEE_BPS` 0..1000, `SUB_LINK_TTL_DAYS` 1..30, `SUB_SESSION_DAYS` 1..90, `TEAM_INVITE_TTL_DAYS` 1..30). Validator: any `STRIPE_*` value starting with `sk_live_`, `rk_live_` or `pk_live_` raises `SettingsError("Live Stripe keys are refused in this phase (DR-0025).")` in **every** environment; webhook secrets must start with `whsec_` when set; price ids with `price_`. Derived helpers: `stripe_configured`, `billing_configured` (key plus three prices), `webhook_secret_for(source)`.
- `core/minor_units.py`: `to_minor_units(amount: Decimal) -> int` (requires `amount == amount.quantize(Decimal("0.01"))`, `0 <= amount <= 999_999_999_999.99`, returns `int(amount.scaleb(2))`, raises `TypeError` for non-Decimal and `ValueError` otherwise); `from_minor_units(cents: int) -> Decimal` (`Decimal(cents).scaleb(-2).quantize(Decimal("0.01"))`, rejects `bool`/non-int).
- `core/stripe/client.py`: `def build_stripe_client(settings) -> StripeClient` (raises `StripeNotConfiguredError` (503, code `stripe_not_configured`, message "Online payments aren't available in this environment") when the key is missing; raises `RealStripeCallInTestError` when `settings.app_env == "test"`), `StripeUnavailableError(AppError)` (502, code `stripe_unavailable`, "We couldn't reach the payment provider. Please try again."), and `async def call_stripe(fn, *args, **kwargs)` that maps `stripe.StripeError` to `StripeUnavailableError` and logs `type(err).__name__`, `err.code`, `err.request_id` only. `connect_api.py` and `billing_api.py`: `Protocol` classes with the method names their owners fill (bodies `raise NotImplementedError`) and dependency providers `get_connect_api`, `get_billing_api`. Add `stripe` to `pyproject.toml` (tech stack already names it), lockfile and `api/requirements.txt` export.
- `core/plan_gate.py`: `def allow_when_read_only(reason: str)` (decorator that sets `endpoint.__hb_read_only_exempt__ = reason`), `def read_only_exempt_reason(request) -> str | None`, `async def enforce_writable(request, db, *, organization_id, role) -> None` (**no-op stub**; S6-011 implements). `core/tenancy.get_tenant_context` calls `await enforce_writable(...)` right after the membership is resolved (so outsiders still get 404 first).
- `core/sub_context.py`: `@dataclass(frozen=True) class SubContext: organization_id; contact_id; access_id; session_id`; `async def get_sub_context(request, organization_id: UUID (path param), db) -> SubContext` that lazily calls `sub_portal.access.service.resolve_sub_session(db, organization_id=…, cookie_value=…)`; stub returns `None`, so the dependency raises 401 `sub_session_required`. `CurrentSub = Annotated[SubContext, Depends(get_sub_context)]`.

**5. Cross-module helpers and hooks.** Add the `orgs`, `contacts`, `projects` helpers whose signatures are in the layout doc § "Shared helpers" (system functions take an explicit `organization_id` from a server-resolved record, never from request input). `orgs/hooks.py`: `ORG_CREATED_HOOKS: tuple[Callable[[AsyncSession, UUID, UUID], Awaitable[None]], ...]` = (`billing.core.on_org_created.on_org_created`, `onboarding.on_org_created.on_org_created`), both stubs; `orgs.service.create_organization` awaits each hook (args `db, organization_id, owner_user_id`) **before** its single commit, so a hook failure rolls the organization back (S6-011 AC1). Stubs: `payments/connect/service.py` (`system_online_payments_active -> False`, `get_online_status`), `payments/checkout/service.py` (`async def system_expire_open_sessions(db, api, *, organization_id, invoice_id) -> int` returning 0; S6-004 void calls it, S6-006 fills it), `payments/stripe_handlers.py` and `billing/stripe_handlers.py` (`HANDLERS: dict[str, Handler] = {}`, `async def resolve_org(db, event) -> UUID | None: return None`), `stripe_events/handlers.py` (merges both into `PLATFORM_HANDLERS`/`CONNECT_HANDLERS`, duplicate key raises at import), `sub_portal/access/service.py` (`get_access_statuses(db, ctx, contact_ids) -> dict[UUID, SubAccessStatusOut]` all `never_invited`, `resolve_sub_session -> None`, `async def system_revoke_for_contact(db, *, organization_id, contact_id, actor_user_id, reason: str) -> None` no-op), `orgs/invitations/service.py` (`system_count_pending(db, *, organization_id) -> int: return 0`), `billing/entitlements.py` (`async def require_feature(db, *, organization_id, feature) -> None` and `async def check_limit(db, *, organization_id, limit, adding: int = 1) -> None`, both no-op; `async def has_feature(db, *, organization_id, feature) -> bool` returning `True`), `payments/core/service.py` (`async def system_list_payments_for_document(db, *, organization_id, invoice_id) -> list[ClientPaymentOut]` returning `[]`; `ClientPaymentOut{received_on, method_label, amount}` in `payments/core/schemas.py`).

**6. Notification events.** No edit to S3 files: add `notifications/events/{invoices,payments,subs,tasks_sub,billing}.py`, each exporting `EVENTS: tuple[NotificationEvent, ...]` (S3-001 collector auto-discovers them) with the twelve keys from the layout doc, labels, `required_any` permissions and default channels (in-app and email on). `billing.trial_ending` and `billing.payment_failed` are `required=True` (cannot be muted). Producers only emit them and pass `email_action_label`.

**7. Test doubles (AC10).** `tests/fakes/__init__.py`, `tests/fakes/stripe_base.py` (recording base class: `calls: list[tuple[str, dict]]`, deterministic ids `acct_test_…`, `cs_test_…`); per-area fakes are added by their tickets. `tests/conftest.py` (frozen file, edited here): an autouse fixture sets the S6 settings to empty test values; `build_stripe_client` already refuses in `APP_ENV=test`, so any path that reaches the real SDK fails with `RealStripeCallInTestError`. Self-test: `tests/core/test_stripe_guard.py` calls `build_stripe_client` with a fake `sk_test_…` key in the test app and expects the error.

**8. Compose and docs.** `docker-compose.yml` `stripe-cli` command: `listen --api-key ${STRIPE_SECRET_KEY} --forward-to api:8000/api/webhooks/stripe/platform --forward-connect-to api:8000/api/webhooks/stripe/connect`. `.env.example`: every variable in the layout doc with a comment and an empty value (or the stated default), including `PLATFORM_APPLICATION_FEE_BPS=0` with the comment "Platform fee in basis points; 0 decided by the human 2026-12-12; changing it needs a new human decision"; `.gitleaks.toml` unchanged (no real values). README "Stripe locally" section is written by S6-005.

**9. Tenancy sections (AC4).** Create the twenty empty section files listed in the layout doc (`RESOURCES = []`, `GLOBAL_TABLES = {}`, `GLOBAL_ROUTES = {}`, `SCOPED_ROUTES = []`), fill `s6_system.py` with the five routes above. `tests/tenancy/harness.py`: `TENANT_DEPENDENCIES |= {get_sub_context}`.

### Frontend
- **Nav (AC5, AC11).** `nav.ts` is not edited (S3-001 collector). New files `src/app/nav/invoices.nav.ts` (`NAV_ITEM {label: "Invoices", to: "/invoices", icon: Receipt, anyOf: [invoices.manage, financials.view], order: 60}`) and `src/app/nav/subcontractors.nav.ts` (`{label: "Subcontractors", to: "/subcontractors", icon: HardHat, anyOf: [contacts.manage], order: 70}`); add `settings.nav.ts` (`/settings`, `anyOf: null`, last) only if no earlier sprint created a Settings entry. `features/settings/settingsItems.ts` (create it, or extend it if an earlier sprint created it): `Payments` (`/settings/payments`, `billing.manage`), `Billing` (`/settings/billing`, `billing.manage`), `Team` (`/settings/team`, `members.manage`), `Invoices` (`/settings/invoices`, `invoices.manage`; reminder switch, S6-004), `Starter templates` (`/welcome?mode=settings`, `org.manage`; S6-015), plus the existing settings pages with their own `anyOf`. `/settings` index lists the items the user may see (Field sees only items without a permission, e.g. Notifications).
- **Routes and placeholders (AC5-AC8).** Thin route files exactly as in the layout doc, each `RequirePermission anyOf` + feature component that renders `PlaceholderPage`. Project tab: new file `features/projects/frame/tabs/invoices.tab.ts` exporting `TAB {label: "Invoices", to: "/projects/$projectId/invoices", anyOf: [financials.view], order: 80}` (`projectTabs.ts` is not edited). Invoice detail frame `InvoiceDetailPage.tsx`: header placeholder and the eight slot stubs (each returns `null`, prop `{invoiceId: string}`).
- **Client portal (AC8).** S5-001 already ships the tab (`features/portal/frame/tabs/invoices.tab.ts`), the route `routes/portal/$orgSlug/projects/$projectId/invoices/index.tsx` and the placeholder `features/portal/invoices/PortalInvoicesTab.tsx` (props `{organizationId, projectId}`). **Decision: a detail route, not a search param.** S6-001 adds `routes/portal/$orgSlug/projects/$projectId/invoices/$invoiceId.tsx` beside S5's `index.tsx` (no S5 file edited), rendering the placeholder `features/portal/invoices/PortalInvoiceDetail.tsx` (props `{organizationId, projectId, invoiceId}`), and the stub `features/portal/invoices/slots/PaySlot.tsx` (returns `null`). All paths are inside the S5 portal import fence (`@/features/portal/**`, `@/components/**`, `@/lib/**`, `@/api/**` only).
- **Portal API mount.** `backend/app/modules/portal/sections/invoices.py` exporting `ROUTER` (an `APIRouter` that includes `invoices.portal.router.router` and `payments.checkout.portal_router.router`; both empty stubs now), collected by S5's frozen `portal/router.py`. The invoices and payments aggregators do not include these portal routers, so each portal route is mounted exactly once (the unique method+path wiring test guards this).
- **Sub portal (AC7).** `routes/sub/$orgId.tsx` renders `features/sub-portal/SubPortalLayout.tsx` (no builder shell, no builder guard; header placeholder, main landmark) with children `schedule`, `tasks`, `files` placeholders ("Sub portal") and `index` redirecting to `schedule`; the layout calls `GET /api/v1/sub/{orgId}/me` (added by S6-009; until then the layout treats any error as "no session") and on 401 renders `NoSubSessionPage` ("Open the link from your email"). `routes/sub/magic.tsx` and `sub/$orgId/expired.tsx` render placeholders (S6-009 replaces the feature components).
- **Shared slots:** `BuilderShell` renders `<PlanBannerSlot/>` above the main content; `queryClient.ts` `mutationCache.onError` calls `handleGlobalMutationError(err)` from `features/billing/globalErrors.ts` (stub: no-op); `ProjectsPage.tsx` renders `<ProjectUsageHintSlot/>` under its heading; `_builder.tsx` guard calls `await onboardingRedirect({me, currentOrg, location})` (stub returns `null`) after the organization is chosen. `CashDueCard` (S1-014) and `overview/cards/InvoicesCard` (S1-010) become one-line re-exports of `features/invoices/dashboard/{CashDueCard,ProjectInvoicesCard}.tsx`, which are "Available soon" placeholders until S6-004.
- **Lint.** Extend the S2 `no-restricted-syntax` rule (`parseFloat`, `Number(`) to `features/{invoices,payments,billing,portal/invoices}/**`.
- **"Not available in this environment" (AC9).** `GET /api/v1/payments/online-status` and `GET /api/v1/billing/state` arrive with S6-006/S6-011; this ticket only adds `features/payments/useStripeAvailability.ts` stub returning `{available: false}` so placeholders can show the message.

### Security and tenancy
- Webhook routes: no cookies, no CSRF, no `TenantContext`; the organization comes only from the verified event (S6-005). Cron routes: bearer secret. Both listed as explicitly global with reasons.
- `get_tenant_context` gains the plan-gate call after membership resolution, so non-members keep getting 404 and plan state never leaks to outsiders.
- Sub routes are tenant routes through `get_sub_context`; builder routes never read the sub cookie.
- Live Stripe keys cannot start the app; tests cannot construct a real Stripe client.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/test_module_wiring.py` (tags, aggregators, jobs unique, **unique method+path across the app**); `tests/test_org_hooks.py` (hooks run in order inside the create transaction; a raising hook leaves no organization, membership or audit row) |
| AC2 | `tests/webhooks/test_slot.py`: POST without CSRF reaches the stub (200 with secret set, 503 `webhooks_not_configured` without); a request carrying valid builder cookies gets the same result and `get_principal` is never called (spy); both routes in `GLOBAL_ROUTES`; routes absent from OpenAPI |
| AC3 | `tests/cron/test_s6_cron_slots.py`: each route 401 without/wrong bearer, 200 `{"status": "no work"}` with it; `tests/deploy/test_vercel_config.py` (extended) finds the three paths with valid schedules |
| AC4 | existing `test_registry_coverage.py` passes with the empty sections; `test_registry_sections.py` discovers them; harness detects `get_sub_context` routes as tenant routes (fake route in the self-test) |
| AC5 | FE `NavLinks.test.tsx` (Owner: Invoices, Subcontractors, Settings; Office: Invoices, Subcontractors; Field: none of the two); `SettingsIndex.test.tsx` (Owner sees Payments, Billing, Team; PM and Office none of them); `s6Placeholders.test.tsx` (each route renders its placeholder; Field on `/invoices`, `/subcontractors`, `/settings/billing` gets `NotAllowedPage`) |
| AC6 | FE `projectFrame.test.tsx` (extended): Invoices tab for Owner/PM/Office, absent for Field; Field at `/projects/x/invoices` sees `NotAllowedPage` |
| AC7 | FE `SubPortalLayout.test.tsx`: no builder nav rendered; 401 from `/me` shows "Open the link from your email"; no sign-in form |
| AC8 | FE `PortalInvoicesTab.test.tsx` (S5 placeholder renders inside the S5 frame); `/portal/$orgSlug/projects/$projectId/invoices/$invoiceId` renders the detail placeholder; S5 `portalImports.test.ts` and the ESLint fence pass; backend `test_portal_sections.py` finds `sections/invoices.py` collected once |
| AC9 | `tests/core/test_settings_s6.py`: app starts with all S6 vars empty; `sk_live_…`, `rk_live_…`, `pk_live_…` refused in `local`, `staging`, `production`; bad `whsec`/`price_` prefixes refused; `stripe_configured` false when empty; `.env.example` contains every S6 variable name (parsed test) |
| AC10 | `tests/core/test_stripe_guard.py` (real client refused under `APP_ENV=test`); `tests/core/test_minor_units.py` (0.01->1, 1234.56->123456, 999999999.99->99999999999, `Decimal("1.005")` raises, float raises, round trip for 10,000 random 2-decimal values) |
| AC11 | FE nav at 375 px (mobile Sheet contains the new entries, `min-h-11`); manual 375 px check recorded |

### Risks / open questions
1. **S5 dependency for AC8:** relies on S5-001's Invoices tab, route and `PortalInvoicesTab` placeholder (confirmed in the S5 layout, "Interfaces for Sprint 6").
2. Notification events, nav items and the project tab are new collector files (S3-001), so no earlier-sprint list is edited.
3. `get_tenant_context` change touches every request; the stub is a no-op, and S6-011 adds at most one indexed lookup on unsafe methods only.

### Work split and order
1. backend-dev (opus: touches tenancy core, webhooks, secrets): packages, enums, stubs, registry/main/models_registry, webhook and cron slots, core additions, helpers and hooks, notification event files, tenancy sections and harness, compose, `.env.example`, `vercel.json`, tests.
2. frontend-dev: `make gen-api`; nav, settings items, routes, placeholders, slots, portal and sub-portal layouts, lint rule, tests.
3. Merge first (day 1). Parallel: nothing in S6.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
