# Sprint 6 ("Get paid"): module layout, file ownership and build waves

*cto-architect, 2026-12-12. Applies to S6-001 .. S6-017. Builds on the S1-001 contract (module registry, tenancy sections, `RecordRef`/`ScopedRoute`/`ApiAction`, `core/money.MoneyInput`, `core/pagination`, `RequirePermission`, `lib/money.ts`, merge rules for generated files and Alembic heads) and the S2 additions (`core/numbers.py`: `round_half_up`, `PercentInput`, `QuantityInput`; `lib/numbers.ts`; `components/inputs/*`). Decision records: DR-0025 (Stripe payments shape), DR-0026 (sub portal sessions), DR-0027 (Stripe test and e2e strategy), all `proposed`.*

The goal: after S6-001 merges, three tracks run in parallel (money, subs, billing) and no two parallel branches edit the same file. S6-001 is the only S6 ticket that edits shared or earlier-sprint files, except the explicit per-ticket edits listed under "Edits to earlier-sprint files".

## Build waves

| Wave | Tickets (parallel inside a wave) | Needs merged |
|---|---|---|
| 0 | S6-001 | Sprints 1-5 (S5 portal frame only for S6-001 AC8) |
| 1 | S6-002 **PR 1 (Part A)**, S6-005, S6-008, S6-009, S6-011, S6-013 | S6-001 |
| 2 | S6-002 PR 2 (Parts B+C), S6-003, S6-004 **PR 1 (Parts A+C)**, S6-006 **PR 1 (Part A, Connect)**, S6-010, S6-012, S6-015 | S6-003/S6-004: S6-002 PR 1. S6-006 PR 1: S6-005. S6-010: S6-009. S6-012: S6-005, S6-011. S6-015: S6-011, S6-013 |
| 3 | S6-004 PR 2 (Part B, reminders), S6-006 PR 2 (Parts B+C, one money flow) | S6-004 PR 2: S6-003. S6-006 PR 2: S6-003, S6-004 PR 1 |
| 4 | S6-007, S6-014, S6-016 | S6-007: S6-006. S6-014: S6-006, S6-009, S6-011, S6-013. S6-016: S6-002..S6-006 |
| 5 | S6-017 | everything (its core-loop spec can be written progressively) |

Internal splits (one ticket, several PRs, each reviewed): S6-002 (PR 1 Part A; PR 2 Parts B+C), S6-004 (PR 1 Parts A+C; PR 2 Part B), S6-006 (PR 1 Part A; PR 2 Parts B+C reviewed together, full review), S6-017 (PR 1 core loop + onboarding timing; PR 2 sub, plans and nightly CI).

## Backend

```
backend/app/core/
  config.py                        # S6-001 adds the S6 settings (see Environment) + live-key validator (frozen again)
  tenancy.py                       # S6-001: get_tenant_context calls core/plan_gate.enforce_writable after membership (frozen again)
  plan_gate.py                     # S6-001 stub (no-op enforce_writable, allow_when_read_only decorator) -> S6-011 body
  sub_context.py                   # S6-001: SubContext dataclass + get_sub_context dependency (calls sub_portal.access.service.resolve_sub_session) -> body from S6-009
  minor_units.py                   # S6-001: to_minor_units(Decimal)->int, from_minor_units(int)->Decimal (Stripe boundary only)
  stripe/__init__.py client.py     # S6-001: build StripeClient (HTTPXClient), refuses in APP_ENV=test, StripeNotConfiguredError, StripeUnavailableError
  stripe/webhook_signature.py      # S6-005
  stripe/connect_api.py            # S6-001 Protocol stub -> S6-006 (accounts, account links, checkout sessions on connected accounts)
  stripe/billing_api.py            # S6-001 Protocol stub -> S6-012 (customers, subscription checkout, customer portal)
backend/app/webhooks/router.py     # S6-001: POST /api/webhooks/stripe/{platform,connect} -> stripe_events.service.receive (stub 503/200)
backend/app/cron/                  # S6-001 adds 3 routes (invoice-reminders, sub-insurance, trial-expiry) calling module run() stubs
backend/app/modules/registry.py    # S6-001 adds invoices, payments, billing, stripe_events, sub_portal, onboarding, orgs.invitations, contacts.subs routers/tags/jobs (frozen again)
backend/app/models_registry.py     # S6-001 adds the module model aggregators (frozen again)

backend/app/modules/invoices/      # tag "invoices"
  __init__.py enums.py             # S6-001 (frozen): InvoiceKind, InvoiceStatus, InvoiceDisplayStatus, SourceType, InvoiceEventType, ReminderStep
  models.py router.py jobs.py      # S6-001 aggregators (frozen): import/include core, sources, delivery, portal, ledger, reminders, summary
  math.py                          # S6-002 (pure money: line amount, totals, tax, retainage, milestone, percent-of-line, balance, display status)
  core/{models,schemas,service,router,numbering,events}.py           # S6-002 Part A (Invoice, InvoiceLine, InvoiceCounter, InvoiceEvent; ALL invoice columns)
  sources/{models,schemas,service,router,jobs}.py                    # S6-002 Parts B+C (InvoiceSource)
  delivery/{models,schemas,service,router,jobs,pdf}.py               # S6-003 Parts A+B (InvoiceEmailDelivery, InvoiceDocument; PDFs via core.pdf.render_and_store_pdf)
  portal/{schemas,service,router}.py                                 # S6-003 Part C (client portal under /api/v1/portal/orgs/{organization_id}/projects/{project_id}/invoices…, CurrentPortalProject; mounted by app/modules/portal/sections/invoices.py, see below)
backend/app/modules/portal/sections/invoices.py                    # S6-001 creates (ROUTER includes invoices/portal/router.py and payments/checkout/portal_router.py; S5's frozen portal/router.py collects it). The S6 module aggregators do NOT include these portal routers.
backend/app/modules/change_orders/subscribers/invoice_draft.py      # S6-002 PR 2 (exports SUBSCRIBERS; after_commit on change_order.approved)
backend/app/modules/notifications/events/{invoices,payments,subs,tasks_sub,billing}.py   # S6-001 (one EVENTS file per area; billing events required=True)
backend/tests/helpers/seeders/invoices.py                          # S6-003 (S5 client-visibility seeders; sentinels for invoices)
  ledger/{schemas,service,router}.py                                 # S6-004 Part A (lock, set amount paid, void invoice)
  reminders/{models,schemas,service,router,jobs,cron}.py             # S6-004 Part B (InvoiceReminder, InvoiceSettings)
  summary/{schemas,service,router}.py                                # S6-004 Part C (cash due, invoiced vs paid)

backend/app/modules/payments/      # tag "payments"
  __init__.py enums.py             # S6-001 (frozen): PaymentMethod, PaymentStatus, PaymentSource, ConnectStatus, CheckoutStatus
  models.py router.py jobs.py      # S6-001 aggregators (frozen)
  core/{models,schemas,service,router,ledger}.py                     # S6-001 stubs service.py (system_list_payments_for_document -> []) + schemas.py (ClientPaymentOut); S6-004 Part A (Payment table with ALL columns, incl. online/fee ones)
  connect/{models,schemas,service,router,dev_router}.py              # S6-001 creates service.py stub (system_online_payments_active -> False); S6-006 Part A
  checkout/{models,schemas,service,router,portal_router}.py          # S6-006 Part B (CheckoutSession); portal_router.py is mounted only via portal/sections/invoices.py (S6-001 creates it empty)
  settlement/{service,jobs}.py                                       # S6-006 Part C
  stripe_handlers.py               # S6-001 stub (HANDLERS = {}, resolve_org -> None) -> S6-006
  fees.py                          # S6-007 (pure: card fee gross-up, application fee)

backend/app/modules/stripe_events/ # no public tag; S6-005 owns all files except handlers.py
  handlers.py                      # S6-001 (frozen): merges payments.stripe_handlers + billing.stripe_handlers, duplicate check
  models.py service.py redact.py   # S6-005

backend/app/modules/billing/       # tag "billing"
  __init__.py enums.py             # S6-001 (frozen): PlanCode, PlanState, Feature, Limit
  models.py router.py jobs.py      # S6-001 aggregators (frozen)
  entitlements.py                  # S6-001 stub (require_feature, check_limit: no-op; has_feature -> True) -> S6-011 (get_entitlements, system_get_entitlements, has_feature) -> S6-014 (require_feature, check_limit); sequential
  plans.py core/{models,schemas,service,router,dev_router,cron,on_org_created}.py   # S6-011
  subscriptions/{schemas,service,router}.py                                          # S6-012
  stripe_handlers.py               # S6-001 stub -> S6-012
  usage/{schemas,service}.py       # S6-012 (system_get_usage: counts for the Billing page) -> S6-014 extends (limit checks, usage hints); usage/router.py S6-014

backend/app/modules/contacts/subs/{__init__,schemas,service,router,cron,jobs}.py     # S6-001 stubs -> S6-008 (+ column on contacts.models, see edits)
backend/app/modules/sub_portal/    # tag "sub_portal"
  __init__.py models.py router.py jobs.py                            # S6-001 aggregators (frozen)
  access/{models,schemas,service,router,public_router,jobs}.py       # S6-001 service.py stub (statuses "never_invited", resolve -> None) -> S6-009
  content/{schemas,service,router}.py                                # S6-010 (schedule, tasks, files for the sub)
backend/app/modules/orgs/invitations/{__init__,models,schemas,service,router,public_router,jobs}.py  # S6-001 service.py stub (count_pending -> 0) -> S6-013
backend/app/modules/orgs/team_admin/{schemas,service,router}.py      # S6-013
backend/app/modules/orgs/hooks.py  # S6-001: ORG_CREATED_HOOKS (billing.core.on_org_created, onboarding.on_org_created)
backend/app/modules/onboarding/{__init__,models,schemas,service,router,on_org_created}.py   # S6-001 stubs -> S6-015
backend/app/templates/email/       # new template files per ticket (no shared file)
backend/app/templates/pdf/invoice.html.j2                            # S6-003
```

Rules (in addition to S1/S2):
- **Columns complete early.** S6-002's migration creates every `invoices` column later tickets need; S6-004's migration creates every `payments` column (online, fee and flag columns); S6-006's migration creates the connect-settings columns S6-007 uses. Later tickets add tables, never columns, to these.
- **One-way dependencies inside the money track:** `payments.*` may call `invoices.ledger.service` and `invoices.core.service`; `invoices.core`, `invoices.ledger`, `invoices.math` never import `payments`. `invoices.portal` and `invoices.delivery` may call `payments.connect.service` (read-only status) and `payments.core.service` (client-safe payment list).
- **Every invoice money write** takes the invoice row lock (`invoices.ledger.service.system_lock_invoice` or `core.service._lock_invoice`), recomputes through `invoices.math`, bumps `doc_revision` and `lock_version`, writes `invoice_events` and `audit_log`, then commits once.
- **Never hard-deleted:** `invoices`, `invoice_lines` (soft `deleted_at` while draft), `invoice_sources` (released, not deleted), `payments` (void), `stripe_events`, `checkout_sessions`. A test per ticket asserts no DELETE path exists for its tables.
- **Stripe amounts** are converted only in `core/minor_units.py` and only at the `core/stripe/*` boundary; no float anywhere (ruff `flake8-builtins` plus a grep test for `float(` in `invoices/`, `payments/`, `billing/`).
- **Money JSON:** responses use `Money` (2-decimal strings); requests use `MoneyInput`, `PercentInput`, `QuantityInput`, and the new `TaxRateInput` (3 decimals, 0..100) in `invoices/core/schemas.py`.
- **Client-facing email** (invoice sent, reminders, receipts, bank payment failed, sub link, team invitation) goes through job handlers using `EmailSender` directly; `notify()` (S3-004) is builder-team only.
- **Idempotency keys:** header `Idempotency-Key` (UUID) on invoice send/resend, record payment, checkout, onboarding link, subscribe; stored in a unique `request_id` column of the record the request creates (`invoices.send_request_id`, `invoice_events.request_id`, `payments.request_id`, `checkout_sessions.request_id`).

## Tenancy registry sections (created empty by S6-001; one owner each)
`s6_system.py` (S6-001: cron and webhook `GLOBAL_ROUTES`), `invoices_core.py` (S6-002 A), `invoices_sources.py` (S6-002 B/C), `invoices_delivery.py` (S6-003 A/B), `invoices_portal.py` (S6-003 C), `payments_offline.py` + `invoices_ledger.py` (S6-004 A), `invoices_reminders.py` (S6-004 B), `invoices_summary.py` (S6-004 C), `stripe_events.py` (S6-005), `payments_connect.py` (S6-006 A), `payments_checkout.py` (S6-006 B/C), `payments_fees.py` (S6-007), `subs_directory.py` (S6-008), `sub_access.py` (S6-009), `sub_portal_content.py` (S6-010), `billing_core.py` (S6-011), `billing_subscriptions.py` (S6-012), `team_invitations.py` (S6-013), `billing_usage.py` (S6-014), `onboarding.py` (S6-015).
`get_sub_context` is added to the harness `TENANT_DEPENDENCIES` by S6-001, so sub routes are tenant routes (ScopedRoute + proof) and also go through the sub-visibility route walk (S6-010).

## Frontend

```
src/app/nav/{invoices,subcontractors}.nav.ts     # S6-001 (S3-001 collector; nav.ts is not edited)
src/features/settings/settingsItems.ts           # S6-001 (create or extend): Payments, Billing, Team, Invoices, Starter templates entries with anyOf
src/features/projects/frame/tabs/invoices.tab.ts # S6-001 (order 80, anyOf financials.view; projectTabs.ts is not edited)
src/routes/_builder.tsx                          # S6-001: calls features/onboarding/onboardingRedirect.ts (stub returns null) after org selection
src/components/layout/BuilderShell.tsx           # S6-001: renders <PlanBannerSlot/> (stub null) -> S6-011
src/app/queryClient.ts (S0-005 file)             # S6-001: mutationCache.onError -> features/billing/globalErrors.ts (stub) -> S6-011, then S6-014
src/features/projects/ProjectsPage.tsx (S1)      # S6-001: renders <ProjectUsageHintSlot/> (stub) -> S6-014

src/features/invoices/list/InvoicesListPage.tsx            # S6-001 placeholder -> S6-002
src/features/invoices/project/ProjectInvoicesTab.tsx       # S6-001 placeholder -> S6-002
src/features/invoices/detail/InvoiceDetailPage.tsx         # S6-001 frame (header + slots) -> S6-002 owns the frame after
src/features/invoices/detail/slots/{DraftEditorSlot}.tsx                        # -> S6-002
src/features/invoices/detail/slots/{SendActionsSlot,HistorySlot,PdfActionSlot}.tsx   # -> S6-003
src/features/invoices/detail/slots/{PaymentsSlot,VoidActionSlot,RemindersSlot}.tsx    # -> S6-004
src/features/invoices/detail/slots/OnlinePaymentSlot.tsx                        # -> S6-006
src/features/invoices/create/*                    # S6-002 (NewInvoiceSheet, flat/lines form, milestone, estimate lines, change order pickers)
src/features/invoices/send/*  pdf/*               # S6-003
src/features/invoices/payments/* reminders/*      # S6-004
src/features/invoices/dashboard/{CashDueCard,ProjectInvoicesCard}.tsx           # S6-004 (S1-014 CashDueCard and S1-010 overview/cards/InvoicesCard re-export these; the re-export edit is S6-001)
src/features/portal/invoices/PortalInvoicesTab.tsx   # S5-001 placeholder (props {organizationId, projectId}; route routes/portal/$orgSlug/projects/$projectId/invoices/index.tsx and tab file already exist) -> S6-003 replaces it
src/routes/portal/$orgSlug/projects/$projectId/invoices/$invoiceId.tsx   # S6-001 (thin route beside S5's index.tsx) -> features/portal/invoices/PortalInvoiceDetail.tsx
src/features/portal/invoices/PortalInvoiceDetail.tsx # S6-001 placeholder -> S6-003
src/features/portal/invoices/slots/PaySlot.tsx    # S6-001 stub -> S6-006 (S6-007 edits it after)
# All three sit inside the S5 portal import fence (only @/features/portal/**, @/features/*/portal/**, @/components/**, @/lib/**, @/api/** imports).
src/features/payments/settings/PaymentsSettingsPage.tsx   # S6-001 placeholder -> S6-006
src/features/payments/settings/slots/CardFeeSettingSlot.tsx  # S6-001 stub -> S6-007
src/features/subs/{SubsPage,SubDetailPage}.tsx    # S6-001 placeholders -> S6-008
src/features/subs/slots/SubAccessSlot.tsx         # S6-001 stub -> S6-009
src/features/sub-portal/**                        # S6-001 layout + placeholders; shell, landing, expired -> S6-009; schedule/, tasks/, files/ -> S6-010
src/features/billing/{PlanBannerSlot,globalErrors,ProjectUsageHintSlot,TeamUsageHintSlot}.tsx/.ts  # S6-001 stubs
src/features/billing/** (plan state, banner, RequireWritable)     # S6-011; BillingPage, plans/ -> S6-012; usage/, prompts/ -> S6-014
src/features/team-admin/**                        # S6-013 (TeamSettingsPage placeholder by S6-001; accept landing route by S6-013)
src/features/onboarding/**                        # S6-015 (WizardPage placeholder + onboardingRedirect stub by S6-001)

src/routes/_builder/invoices/{index,$invoiceId}.tsx, projects/$projectId/invoices.tsx, subcontractors/{index,$contactId}.tsx,
           settings/{index,payments,billing,team,invoices}.tsx, welcome.tsx                                      # S6-001 (thin; never edited later)
src/routes/sub/{magic,$orgId}.tsx, sub/$orgId/{index,schedule,tasks,files,expired}.tsx                  # S6-001
src/routes/join.tsx                              # S6-013 (team invitation landing, outside _builder)
```

- No money math in the browser: totals, fees, balances and previews come from the server as strings. The S2 ESLint `parseFloat`/`Number(` rule is extended by S6-001 to `features/{invoices,payments,billing,portal/invoices}/**`.
- Query keys: `["org", orgId, "invoices", …]`, `["org", orgId, "payments", …]`, `["org", orgId, "billing", …]`, `["org", orgId, "subs", …]`, `["org", orgId, "team-admin", …]`, `["org", orgId, "onboarding"]`; sub portal: `["sub", orgId, …]`.
- New S6 write buttons use `RequireWritable` (S6-011) once it exists; until then the global `plan_read_only` dialog covers them.

## Edits to earlier-sprint files (owner in brackets; nobody else edits them in S6)
- S0/S1 frozen files, `docker-compose.yml` (stripe-cli command), `vercel.json` (3 crons, `/sub/(.*)` headers), `.env.example`, `tests/conftest.py`, `tests/tenancy/harness.py` (`TENANT_DEPENDENCIES`), `orgs/service.py` (org-created hook call + `system_*` helpers below), `contacts/service.py` (`system_get_contact_ref`), `projects/service.py` (`system_count_active_projects`, `system_list_team_user_ids`), S1-014 `CashDueCard` and S1-010 `InvoicesCard` re-exports [**S6-001**]. Nav items, project tab and notification events are **new collector files** (S3-001 pattern), not edits; the S5 portal tab and route already exist and are not edited.
- `contacts/models.py` (+2 columns) and the S1-002 contact detail ("Make this a subcontractor" button for vendors) [**S6-008**]; `files` model/migration (`uploaded_by_contact_id`, nullable `uploaded_by_user_id`) `file_attachments.attached_by_contact_id`, new `files/service_sub.py`, `tasks/service_sub.py`, `projects/service_sub.py`, and `schedule/service_sub.py` (created by S6-008 with one function, `system_upcoming_assignment_counts`; S6-010 extends it, sequentially) — all use S4's `schedule.service.audience_items_clause`, never a copy [**S6-010**]; `projects/service.py` create/convert/reopen limit hook [**S6-014**]; S2-005 `create_estimate` (the single place defaults are read) reads org defaults [**S6-015**]; primary create/edit buttons in S1-S5 screens wrapped with `RequireWritable` [**S6-011**]; `auth/service.py` `get_user_emails` [**S6-013**].

## Shared helpers added by S6-001 (signatures)
```python
# orgs/service.py
async def system_get_org_timezone(db, *, organization_id: UUID) -> ZoneInfo
async def system_org_today(db, *, organization_id: UUID, now: datetime | None = None) -> date
async def system_user_ids_with_permission(db, *, organization_id: UUID, perm: Perm, among: Collection[UUID] | None = None) -> list[UUID]
async def system_count_internal_members(db, *, organization_id: UUID) -> int          # owner, project_manager, field, office
async def get_estimate_defaults(db, ctx) -> EstimateDefaults                           # {markup_pct: Decimal, tax_rate_pct: Decimal}; 0.00 when unset
async def set_estimate_defaults(db, ctx, data: EstimateDefaults, *, commit: bool = True) -> None   # org.manage; audited
async def set_business_type(db, ctx, business_type: PackId, *, commit: bool = True) -> None        # org.manage; settings["business_type"]
async def system_get_org_name(db, *, organization_id: UUID) -> str
# contacts/service.py
async def system_get_contact_ref(db, *, organization_id: UUID, contact_id: UUID) -> ContactRef | None   # id, type, name, company, email, phone, archived
# projects/service.py
async def system_count_active_projects(db, *, organization_id: UUID) -> int            # status != closed, deleted_at IS NULL
async def system_list_team_user_ids(db, *, organization_id: UUID, project_id: UUID) -> list[UUID]
```

## Interfaces S6 uses from Sprints 2-5 (real names, aligned 2026-12-12)
| Need | Provider |
|---|---|
| Signed payment schedule | S3-006 `proposals.service.get_signed_payment_schedule(db, ctx, *, project_id) -> list[PaymentMilestoneOut]` (`id` = stable `proposal_schedule_rows.id`, `proposal_id`, `proposal_number`, `position`, `label`, `percent`, `amount`) |
| Estimate lines | S2-006 `estimates.lines.service.get_budget_source_lines(db, ctx, estimate_id)` / `system_get_budget_source_lines(db, *, organization_id, estimate_id)` -> `BudgetSource.lines[BudgetSourceLine{line_id (stable), group_id, group_name, group_position, position, cost_code_id, description, quantity, unit, price, …}]`; S6 copies only client-safe fields (never `unit_cost`, `cost`, `markup`). The proposal snapshot has no cost code. |
| Change orders | S5: `change_order.approved` payload (`ChangeOrderApprovedPayload`, incl. `total_price`, `number`, `create_invoice_draft`, `approved_by_user_id`); subscriber file `change_orders/subscribers/<name>.py` exporting `SUBSCRIBERS` (`phase="after_commit"`, runs in job `change_orders.dispatch_event`, must be idempotent); `change_orders.service.list_approved_change_orders_for_invoicing(db, ctx, project_id)` (every approved CO; the picker), `get_change_order_lines_for_invoice`, `mark_invoice_request_fulfilled` (ctx); `system_get_change_order_for_invoice(db, *, organization_id, change_order_id)` (the subscriber) |
| Notifications | S3-004 `notify(..., email_action_label=…)`; events declared as `EVENTS` tuples in `notifications/events/<module>.py` (`NotificationEvent(..., required=…)`) |
| PDFs | S3-007 `core.pdf.render_and_store_pdf(template_name, context, *, key) -> StoredPdf{key, size_bytes, sha256, created}` (write-once) |
| Client portal | S5-001 `CurrentPortalProject` (`get_portal_project_context`: 404 unless a client of the project, 403 builder role); route prefix `/api/v1/portal/orgs/{organization_id}/projects/{project_id}/…`; `portal.service.ensure_client_access(db, ctx, *, project_id, contact_id, commit) -> PortalAccessRef`; `system_issue_client_link(db, *, organization_id, access_id, project_id, redirect_path, extra_scope=None)` (jobs only); `get_org_slug(db, *, organization_id)`; tenancy `PORTAL_ROUTES` (S6 adds its own section); `tests/helpers/client_visibility.assert_client_safe` + `seeders/` |
| Account-less document links | S3 `access_links.service.*` (DR-0011, amended) — not used by S6 (invoices use the S5 client portal; subs use DR-0026) |
| Sub audience | S4-004 `schedule.service.audience_items_clause(*, organization_id, audience, sub_contact_id=None)`; S4-014 `schedule.service.list_upcoming_assignments_for_contact(db, ctx, *, contact_id, days=14)`; S4-010 `tasks.service.system_set_task_done(..., actor_contact_id=…)`, `list_tasks_for_contact`; S6's `service_sub.py` files wrap these for `SubContext` |
| Seeds | S2-012 `apply_pack_for_new_organization(db, ctx, *, business_type)`; S4-009 `system_seed_starter_templates(db, *, organization_id, keys=[STARTER_KEY_BY_PACK[pack]])`; S3-002 `add_starter_template(db, ctx)`; S2-005 `create_estimate` reads org defaults (S6-015 edit) |

## Environment (S6-001 adds to `.env.example`, empty values, comments)
`STRIPE_SECRET_KEY` (already listed by S0-003/S0-001), `STRIPE_WEBHOOK_SECRET` (platform endpoint), `STRIPE_CONNECT_WEBHOOK_SECRET`, `STRIPE_PRICE_STARTER_MONTHLY`, `STRIPE_PRICE_PRO_MONTHLY`, `STRIPE_PRICE_SCALE_MONTHLY`, `TRIAL_LENGTH_DAYS=14`, `PLATFORM_APPLICATION_FEE_BPS=0`, `CARD_FEE_PERCENT=2.9`, `CARD_FEE_FIXED=0.30`, `SUB_LINK_TTL_DAYS=14`, `SUB_SESSION_DAYS=30`, `TEAM_INVITE_TTL_DAYS=7`. E2E only (not read by the app): `STRIPE_E2E_CONNECTED_ACCOUNT_ID`, `STRIPE_E2E_LEVEL=1`.

## Cron (vercel.json, UTC)
`/api/cron/invoice-reminders` `0 15 * * *`; `/api/cron/sub-insurance` `10 15 * * *`; `/api/cron/trial-expiry` `20 15 * * *`. Each handler only enqueues per-organization jobs.

## Notification event keys (S6-001 adds `notifications/events/<area>.py` files; the S3 collector discovers them)
`invoices.py`: `invoice.viewed`, `invoice.paid`, `invoice.overdue`, `invoice.draft_ready`, `invoice.credit_needs_manual`; `payments.py`: `payment.bank_failed`, `payment.needs_attention` (overpaid, paid after void, amount mismatch), `payment.refund_or_dispute`; `subs.py`: `sub.insurance_expiring`; `tasks_sub.py`: `task.completed_by_sub`; `billing.py`: `billing.trial_ending`, `billing.payment_failed` with **`required=True`** (cannot be muted). Defaults: in-app on, email on. Producers pass `email_action_label` ("View invoice", "Choose a plan", …).

## Merge rules
As S1-001: regenerate `schema.d.ts`/`routeTree.gen.ts` on conflict; one Alembic head (rebase `down_revision`, no merge revisions). Several S6 tickets add migrations in the same wave.
