# Sprint 5: Change orders, budget and client portal, module layout and file ownership

*cto-architect, 2026-12-12. Applies to S5-001 .. S5-016. Builds on the S1-001 contract (module registry, tenancy sections, `RecordRef`/`ScopedRoute`/`ApiAction`, `MoneyInput`, `core/pagination`, `RequirePermission`, `lib/money.ts`, merge rules for generated files and Alembic heads), the S2 layout (`core/numbers.py`, `estimates.pricing.line_price`, cost codes, catalog, `projectTabs.ts` with `anyOf`), and the S3/S4 interfaces named in each ticket. Proposed decision record: DR-0021 (client portal identity). Accessibility tooling reuses the S3 record DR-0010 (no S5 record). Subs are out of this layout: S6 uses contact-scoped sessions (DR-0026).*

S5-001 lays down every shared edit and every slot. After it merges, each file below belongs to exactly one ticket. Tickets in the same wave touch disjoint files.

## Build order (waves)

| Wave | Tickets (parallel inside a wave) | Needs merged |
|---|---|---|
| 0 | S5-001 | Sprints 1-4 |
| 1 | S5-002 (portal access, sign-in, branding), S5-003 (budget core), S5-005 (change-order core), S5-008, S5-009, S5-010 (portal tabs) | S5-001 |
| 2 | S5-004 (needs S5-003), S5-006 (needs S5-005) | wave 1 as listed |
| 3 | S5-007 (needs S5-006, S5-002), S5-013 (needs S5-003, S5-004) | wave 2 |
| 4 | S5-011 (needs S5-007) | S5-007 |
| 5 | S5-012 (needs S5-011, S5-003) | S5-011 |
| 6 | S5-014 (needs S5-012, S5-013), S5-015 (needs all portal tickets, S5-012, S5-013) | wave 5 |
| 7 | S5-016 | all |

Changes against the PM drafts: the portal tabs (S5-008/009/010) no longer wait for S5-002, because S5-001 delivers the portal access table, the `get_portal_project_context` dependency and a `make_portal_client` test factory. S5-013 no longer waits for S5-012: change-order budget lines are a `source_type` of the S5-003 table, so the report is built and tested with factory rows.

## Portal identity (DR-0021)

A client is a **user** with a **`client` membership** in the builder's organization (S0-007 role, permission `portal.client`) plus one `portal_accesses` row per (organization, contact) (clients only, no `audience` column). Which projects they can open is decided only by `project_clients` (S1-009). Sessions, refresh, CSRF, rate limits, password and audit are the S0-006 ones. Portal links use S0-009 `issue_token`/`consume_token` with purpose `portal_access`, scope `client`. No contact-scoped session type exists.

`core/tenancy.get_tenant_context` now refuses (403) any membership without `app.access`, so Client and Sub roles can never call a builder route even if a route forgot its permission dependency. Portal routes use their own dependency.

## Backend

```
backend/app/core/tenancy.py                    # S5-001: APP_ACCESS required in get_tenant_context (frozen again)
backend/app/core/config.py, .env.example       # S5-001: portal_link_ttl_minutes (PORTAL_LINK_TTL_MINUTES, default 4320 = 72 h)
backend/app/modules/registry.py, models_registry.py, app/jobs/registry.py   # S5-001 adds change_orders, budget, portal (+ portal public router)
backend/app/modules/notifications/events/change_orders.py, portal.py   # S5-001 (new files in the S3-001 collector; collector not edited)
backend/app/modules/comments/targets/task.py, daily_log.py   # S5-008 (new files in the S3-001 comment-target collector)
backend/app/modules/budget/on_project_converted.py   # S5-003 (new file in the S3-001 "project converted" collector, ORDER 10)
backend/app/modules/files/service_attachments.py   # S5-006: one line, AttachmentParent.CHANGE_ORDER (+ CHECK migration); S4-011 file
backend/app/dev/e2e_sprint5_fixtures.py (+ one include line in dev/router.py)   # S5-016 (S3-014 pattern)
backend/app/modules/orgs/service.py            # S5-001 appends system_member_user_ids, system_get_org_names; S5-002 appends system_remove_membership
backend/app/modules/auth/                      # S5-002: TokenPurpose.PORTAL_ACCESS, set_password service + POST /auth/password/set
backend/app/modules/projects/service_portal.py # S5-001 (new, frozen): client project reads, managers of record
backend/app/modules/projects/service_contract.py # S5-001 creates (get_contract_value + adjust stub) -> S5-012
backend/app/modules/files/service_shared_links.py # S5-001 (new, frozen): get_shared_file_refs, sign_shared_file
backend/app/modules/files/service_audience_folders.py # S5-009 (new)
backend/app/modules/comments/service_portal.py # S5-008 (new): system_create_comment (named by S3), edit/remove own
backend/app/modules/dashboard/router.py        # S5-001 includes router_financial (stub) -> S5-014 owns router_financial.py, service_financial.py

backend/app/modules/portal/                    # tag "portal"
  __init__.py jobs.py models.py router.py service.py(facade) public_router.py(stub -> S5-002)   # S5-001
  router.py                                    # S5-001 (frozen collector): includes core/router.py + every sections/*.py ROUTER
  sections/__init__.py                         # S5-001; one file per portal feature: access/auth/branding (S5-002), overview/messages (S5-008),
                                               #   schedule/files (S5-009), updates (S5-010), change_orders (S5-011); S6 adds invoices.py
  core/{models,deps,service,schemas,router}.py # S5-001: PortalAccess, PortalBranding(slug), deps, GET /portal/me, ensure_org_slug
  access/{models,schemas,service,router,jobs}.py   # S5-002 (invite, resend, revoke, ensure_client_access, system_issue_client_link)
  auth/{schemas,service,router}.py             # S5-002 (sign-in-link request, link consume)
  branding/{models,schemas,service,router,colors}.py  # S5-002 (settings, logo, slug change + history, public branding)
  tabs/overview/{schemas,service,router}.py    # S5-008
  tabs/messages/{schemas,service,router}.py    # S5-008
  tabs/schedule/{schemas,service,router}.py    # S5-009
  tabs/files/{schemas,service,router}.py       # S5-009
  tabs/updates/{schemas,service,router}.py     # S5-010

backend/app/modules/budget/                    # tag "budget"
  __init__.py jobs.py models.py router.py service.py(facade)   # S5-001
  core/{models,schemas,service,router,calc}.py # S5-003
  core/service_change_orders.py                # S5-012 (new file)
  costs/queries.py                             # S5-001 stub (project_has_active_costs -> False) -> S5-004
  costs/{models,schemas,service,router}.py     # S5-004
  report/{schemas,service,router,calc,csv_export}.py   # S5-013

backend/app/modules/change_orders/             # tag "change_orders"
  __init__.py jobs.py models.py router.py service.py(facade) enums.py events.py   # S5-001
  subscribers/__init__.py                      # S5-001 (discovery, dispatch); subscriber files: money.py, followups.py (S5-012)
  core/{models,schemas,service,router,pricing,queries}.py   # S5-005 (queries.count_pending stub by S5-001)
  catalog_lines/{schemas,service,router}.py    # S5-006
  attachments/{models,schemas,service,router}.py   # S5-006 (S4 file_attachments + change_order_attachment_flags)
  options/{schemas,service,router}.py          # S5-006
  send/{models,schemas,service,router,snapshot,jobs}.py   # S5-007
  decision/{schemas,service}.py                # S5-011
  portal/{schemas,service,router,builder_router,pdf,jobs}.py  # S5-011 (router registered via portal/sections/change_orders.py)
  effects/{schemas,service,router,jobs}.py     # S5-012
  summaries.py                                 # S5-014
backend/app/templates/email/portal/*, email/change_orders/*, pdf/change_order_signed.html.j2   # owners as above
```

Rules (in addition to S1/S2):
- **Facades.** `budget/service.py`, `change_orders/service.py` and `portal/service.py` are the only names other modules and later sprints import. S5-001 writes them as thin delegators to sub-package functions (stubs raise `NotImplementedError` until their ticket lands). Sub-packages of one module may import each other's models and same-module helpers; they never edit each other's files.
- **Column completeness.** `change_orders` (S5-005) and `budget_lines` (S5-003) are created with every column Sprint 5 uses, so S5-006/007/011/012 add tables but never columns to them.
- **Change-order writes** go through `change_orders.core.service.lock_change_order` (row lock, status and `lock_version` checks) and draft edits end with `finish_draft_edit` (recompute totals, bump `lock_version`, audit, one commit). Mutation bodies carry optional `base_version`; mismatch is 409 `change_order_stale`; a non-draft is 409 `change_order_locked`.
- **Money.** Budget lines and cost entries hold **cost**; contract value and change-order totals hold **price** (PM recommendation, adopted). `NUMERIC(14,2)`, `Decimal`, `MoneyInput` in, `Money` strings out; percentages via `core/numbers.py`; no floats anywhere, including the browser (ESLint `parseFloat`/`Number(` ban extended to `features/{change_orders,budget,portal}/**`).
- **Financial records are never hard-deleted:** budget lines and cost entries are voided; change orders are soft-deleted only as drafts; signatures, change-order events, recipients and portal accesses are append-only or status-changed.
- **Cross-module calls** only through the service functions named in the tickets; FKs by table name.

### Tenant-isolation sections (S5-001 creates each as an empty file; owner in brackets)
`portal_core.py` [S5-001, filled], `portal_access.py`, `portal_branding.py` [S5-002], `budget_core.py` [S5-003], `budget_costs.py` [S5-004], `change_orders_core.py` [S5-005], `change_orders_lines.py` [S5-006], `change_orders_send.py` [S5-007], `portal_overview.py`, `portal_messages.py`, `comments_work_targets.py` [S5-008], `portal_schedule.py`, `portal_files.py` [S5-009], `portal_updates.py` [S5-010], `portal_change_orders.py`, `change_orders_decision.py` [S5-011], `change_orders_effects.py` [S5-012], `budget_report.py` [S5-013], `dashboard_financial.py` [S5-014].
Sections may now also export `PORTAL_ROUTES: list[PortalRoute]` and `PORTAL_UNAUTHENTICATED_ROUTES: dict[str, str]` (S5-001 registry change). S6 adds its own section files the same way.

### Client-visibility test kit (S5-001)
`tests/helpers/client_visibility.py` (`assert_client_safe`, `assert_text_client_safe`, `find_leaks`, `FORBIDDEN_KEY_PATTERNS`, `sentinel`, `money_sentinel`); `tests/client_visibility/world.py` + `conftest.py` (`client_world` fixture); seeders auto-discovered from `tests/client_visibility/seeders/*.py`, one file per owning ticket: `core.py`, `files.py`, `schedule.py`, `daily_logs.py`, `comments.py` [S5-001], `budget.py` [S5-003], `cost_entries.py` [S5-004], `change_orders.py` [S5-005], `change_order_attachments.py` [S5-006], `change_orders_sent.py` [S5-007], `change_orders_decided.py` [S5-011], `change_order_effects.py` [S5-012]. `tests/portal/factories.py` (`make_portal_client`) [S5-001].

## Frontend

```
src/features/projects/frame/tabs/change-orders.tab.ts (order 70), budget.tab.ts (order 75)   # S5-001 (new files in the S3-001 collector; projectTabs.ts and app/nav.ts not edited; no S5 nav entry)
src/features/tasks/slots/TaskCommentsSlot.tsx, features/daily-logs/slots/DailyLogCommentsSlot.tsx   # S5-001 stubs (one mount line each in the S4 task sheet and log detail) -> S5-008
src/routes/_builder/projects/$projectId/change-orders/index.tsx, $changeOrderId.tsx, budget.tsx   # S5-001 (thin, validateSearch included)
src/features/change_orders/ChangeOrdersTab.tsx, ChangeOrderDetailPage.tsx   # S5-001 placeholders -> S5-005
src/features/change_orders/detail/slots/{CatalogLineSlot,AttachmentsSlot,ScheduleImpactSlot,ApprovalOptionsSlot}.tsx  # S5-005 stubs -> S5-006
src/features/change_orders/detail/slots/{SendBarSlot,HistorySlot}.tsx       # S5-005 stubs -> S5-007
src/features/change_orders/detail/slots/DecisionSlot.tsx                    # S5-005 stub -> S5-011
src/features/change_orders/detail/slots/EffectsSlot.tsx                     # S5-005 stub -> S5-012
src/features/budget/BudgetTab.tsx                                           # S5-001 placeholder -> S5-003
src/features/budget/slots/BudgetSummarySlot.tsx                             # S5-003 (implemented) -> S5-013 takes over
src/features/budget/slots/BudgetReportSlot.tsx                              # S5-003 stub -> S5-013
src/features/budget/slots/CostEntriesSlot.tsx                               # S5-003 stub -> S5-004
src/features/change_orders/dashboard/{ChangeOrdersCard,AwaitingApprovalCard}.tsx, features/budget/dashboard/BudgetCard.tsx  # S5-001 placeholders -> S5-014
src/features/projects/overview/cards/{ChangeOrdersCard,BudgetCard}.tsx      # S5-001: render the slot components above (frozen)
src/features/home/HomeDashboard.tsx                                         # S5-001: renders AwaitingApprovalCard (frozen again)
src/features/projects/people/ProjectPeopleSection.tsx                       # S5-001: renders <ClientPortalAccessSlot/> per client row
src/features/portal-admin/ClientPortalAccessSlot.tsx                        # S5-001 stub -> S5-002
src/routes/_builder/settings/client-portal.tsx + features/portal-admin/settings/PortalSettingsPage.tsx  # S5-001 -> S5-002
src/routes/_builder.tsx, routes/_account/select-organization.tsx, OrgSwitcher.tsx  # S5-001: builder memberships only; client-only users -> /portal

src/routes/portal/index.tsx                                    # S5-001 thin -> features/portal/picker/AllPortalsPage.tsx (S5-002)
src/routes/portal/$orgSlug.tsx                                 # S5-001: PortalOrgLayout (PortalBrandProvider + header)
src/routes/portal/$orgSlug/{index,sign-in,magic,account}.tsx   # S5-001 thin -> features/portal/{picker,auth,account}/* (S5-002)
src/routes/portal/$orgSlug/projects/$projectId.tsx             # S5-001: RequirePortalProject + PortalProjectFrame
src/routes/portal/$orgSlug/projects/$projectId/index.tsx       # -> features/portal/overview/OverviewTab.tsx (S5-008)
  .../schedule.tsx -> features/portal/schedule/ScheduleTab.tsx (S5-009)
  .../files.tsx -> features/portal/files/FilesTab.tsx (S5-009)
  .../updates.tsx -> features/portal/updates/UpdatesTab.tsx (S5-010)
  .../messages.tsx -> features/portal/messages/MessagesTab.tsx (S5-008)
  .../change-orders/index.tsx, $changeOrderId.tsx -> features/portal/change-orders/* (S5-011)
  .../invoices/index.tsx -> features/portal/invoices/PortalInvoicesTab.tsx (S5-001 placeholder -> S6; S6-001 adds invoices/$invoiceId.tsx beside it)
src/features/portal/frame/{PortalProjectFrame,RequirePortalProject,PortalNotAllowed,PortalPage,PortalEmptyState}.tsx, portalTabs.ts, usePortalOrg.ts   # S5-001 (frozen)
src/features/portal/frame/tabs/*.tab.ts                        # S5-001 creates 7; new tabs = new files (auto-discovered)
src/features/portal/branding/{PortalBrandProvider,PortalBrandSlot}.tsx   # S5-001 stubs -> S5-002
src/features/portal/session/{usePortalMe,portalKeys}.ts        # S5-001
```

- **Portal tab registry.** `portalTabs.ts` collects `import.meta.glob("./tabs/*.tab.ts", { eager: true })`; each file default-exports `PortalTabDef = {id; label; to; order; icon}`; tabs sort by `order` (Overview 10, Schedule 20, Updates 30, Files 40, Change orders 50, Invoices 60, Messages 70). A later sprint adds a tab with one new `*.tab.ts` file plus its route file, and edits nothing.
- **Portal import fence.** ESLint `no-restricted-imports` on `src/routes/portal/**`, `src/features/portal/**` and `src/features/*/portal/**`: only `@/features/portal/**`, `@/features/*/portal/**`, `@/features/signatures/**` (S3 capture component), `@/components/**`, `@/lib/**`, `@/api/**` are allowed. A Vitest scan (`portalImports.test.ts`) enforces the same rule.
- **Portal query keys** start with `["portal", orgId, ...]`; builder keys keep `["org", orgId, ...]`.
- **Portal API paths:** `/api/v1/portal/orgs/{organization_id}/projects/{project_id}/...`; the portal frontend gets `organization_id` from `GET /api/v1/portal/me` by matching the URL slug. No `X-Organization-Id` header is used by the portal.

## Generated and shared files
Same merge rules as S1-001: regenerate `schema.d.ts`/`routeTree.gen.ts` on conflict; rebase Alembic `down_revision` onto the single head. `vercel.json`: S5-001 adds one `/portal/(.*)` header entry (`X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`); nobody else in S5.

Two late, sequential exceptions to "S5-001 owns shared edits" (no parallel conflict possible): S5-013 changes the `view` search default in `routes/_builder/projects/$projectId/budget.tsx` to `"report"` (after S5-003 merged); S5-016 adds `app/dev/e2e_sprint5_fixtures.py` and one include line in the S3-014 `app/dev/router.py` in the last wave. S5-006 adds one enum member to S4-011's `files/service_attachments.py` (after S4 merged). S5-001 adds one slot mount line each to the S4 task sheet and daily-log detail. S5-009 may move the file viewer to `components/file-viewer/` (import fence), updating the one builder import.

**Earlier-sprint collectors used by adding files only** (S3-001): project tabs (`frame/tabs/*.tab.ts`), notification events (`notifications/events/*.py`), comment targets (`comments/targets/*.py`), "project converted" hooks (`<module>/on_project_converted.py`). S5 edits none of the collectors.

## Interfaces for Sprint 6

All take `db: AsyncSession` first; `ctx: TenantContext` second unless marked `system_`. Ticket in brackets.

**Change-order event and invoice requests**
```python
# app/modules/change_orders/events.py  [S5-001]
class ChangeOrderApprovedPayload(BaseModel):          # frozen, extra="forbid"
    event: Literal["change_order.approved"]
    organization_id: UUID; project_id: UUID; change_order_id: UUID; number: str   # "CO-003"
    revision: int; occurred_at: datetime
    total_price: Money; total_cost: Money              # 2-decimal strings in JSON
    schedule_impact_days: int; extend_schedule: bool; extend_schedule_item_id: UUID | None
    create_invoice_draft: bool
    approved_by_user_id: UUID; approved_by_contact_id: UUID; signature_id: UUID
# sent / declined / withdrawn payloads share the base fields (see S5-001)
# app/modules/change_orders/subscribers/__init__.py  [S5-001]
@dataclass(frozen=True) class Subscriber: name: str; event: str; phase: Literal["in_transaction", "after_commit"]; order: int; handler: Callable[[AsyncSession, ChangeOrderEvent], Awaitable[None]]
# S6 subscribes by adding one file app/modules/change_orders/subscribers/<name>.py (S6: invoice_draft.py) exporting SUBSCRIBERS = (Subscriber(..., phase="after_commit"),)
# after_commit subscribers run in the job "change_orders.dispatch_event" (enqueued via core.after_commit.defer) and must be idempotent.
# approved_by_user_id (the signing client's user id) IS in the payload, with approved_by_contact_id and signature_id.
# app/modules/change_orders/service.py (facade)
async def list_invoice_requests(db, ctx, project_id: UUID, *, include_fulfilled: bool = False) -> list[InvoiceRequestOut]   # [S5-012] FINANCIALS_VIEW
    # ONLY change orders approved with "create invoice draft" ticked (the marker).
    # InvoiceRequestOut{change_order_id, number, title, amount: Money, requested_at, approved_at, fulfilled_at, invoice_id}
async def list_approved_change_orders_for_invoicing(db, ctx, project_id: UUID) -> list[ApprovedChangeOrderForInvoice]   # [S5-012] FINANCIALS_VIEW
    # EVERY approved change order of the project (marker or not): use this for the "From change order" picker.
async def get_change_order_lines_for_invoice(db, ctx, change_order_id: UUID) -> ApprovedChangeOrderForInvoice   # [S5-012] FINANCIALS_VIEW; 404 unless approved
async def system_get_change_order_for_invoice(db, *, organization_id: UUID, change_order_id: UUID) -> ApprovedChangeOrderForInvoice | None   # [S5-012] for after-commit subscribers
    # ApprovedChangeOrderForInvoice{change_order_id, project_id, number, title, total_price, approved_at, approved_by_user_id, approved_by_contact_id,
    #   invoice_requested_at, invoice_requested_amount, invoice_fulfilled_at, invoice_id,
    #   lines: [{line_id, description, quantity, unit, price}]}   # client prices only; flat fee = one line (line_id = change_order_id); lines sum to total_price
async def mark_invoice_request_fulfilled(db, ctx, change_order_id: UUID, *, invoice_id: UUID, commit: bool = True) -> None   # [S5-012] FINANCIALS_MANAGE (or S6's invoices permission), idempotent
```

**Portal frame, tabs, access checks and links**
```python
# app/modules/portal/core/deps.py  [S5-001]
@dataclass(frozen=True, slots=True) class PortalContext: tenant: TenantContext; contact_ids: frozenset[UUID]; access_ids: tuple[UUID, ...]; project_id: UUID | None
async def get_portal_context(organization_id: UUID, principal, db) -> PortalContext          # path param; 401 / 404 non-member / 403 builder role / 404 revoked
async def get_portal_project_context(organization_id: UUID, project_id: UUID, principal, db) -> PortalContext   # + 404 unless a client of the project
CurrentPortal, CurrentPortalProject                                                          # Annotated aliases
# app/modules/portal/service.py (facade)
async def ensure_client_access(db, ctx, *, project_id: UUID, contact_id: UUID, commit: bool = True) -> PortalAccessRef   # [S5-002] creates user + client membership + access if needed; no email
async def system_ensure_client_access(db, *, organization_id, project_id, contact_id, actor_user_id, commit: bool = False) -> PortalAccessRef   # [S5-002] optional
async def system_issue_client_link(db, *, organization_id: UUID, access_id: UUID, project_id: UUID, redirect_path: str,
                                   extra_scope: Mapping[str, str | int] | None = None) -> str                          # [S5-002] /portal/{slug}/magic?next=<path>#token=...; TTL PORTAL_LINK_TTL_MINUTES (72 h); call only inside a job
async def get_org_slug(db, *, organization_id: UUID) -> str                                                           # [S5-001]
async def get_builder_contact(db, *, organization_id: UUID, project_id: UUID) -> BuilderContactOut                    # [S5-008] optional
```
- **Portal API router registration:** add `app/modules/portal/sections/invoices.py` exporting `ROUTER` (import your `invoices/portal/router.py`); the frozen `portal/router.py` collects it. Paths `/api/v1/portal/orgs/{organization_id}/projects/{project_id}/invoices...` with `CurrentPortalProject`; register each in your tenancy section's `PORTAL_ROUTES` with a proof test that calls `assert_client_safe`.
- Frontend: the Invoices tab already exists (`features/portal/frame/tabs/invoices.tab.ts`, route `routes/portal/$orgSlug/projects/$projectId/invoices/index.tsx`); S6 owns `features/portal/invoices/**` and replaces `PortalInvoicesTab.tsx` (props `{organizationId: string; projectId: string}`) and adds `invoices/$invoiceId.tsx`. Portal hooks: `usePortalOrg()` (`{organizationId, slug, companyName}`), `usePortalProjectParams()`.
- Sub portal (S6): **not** this pattern. DR-0026 gives subs contact-scoped sessions under `/api/v1/sub/{organization_id}/...`; `portal_accesses` is client-only. The S5 pieces S6 may reuse for subs are the S1-012 audience functions, `files/service_shared_links.py`, the tenancy `PORTAL_ROUTES` idea (S6 adds its own list) and the visibility helper.
- Links: `system_issue_client_link` returns `/portal/{slug}/magic?next=<path>#token=...`; a signed-in client skips consumption. Account-less document links (S3 proposals, DR-0011 `access_links`) are a separate mechanism and are not used for change orders (DR-0021).

**Client-visibility helper** (`backend/tests/helpers/client_visibility.py`, [S5-001]): `assert_client_safe(response_or_payload, *, sentinels=None, allow_keys=())`, `assert_text_client_safe(text, *, sentinels=None)` (emails, PDFs), `FORBIDDEN_KEY_PATTERNS`. S6 adds `seeders/invoices.py` and extends nothing else.

**Contract value, budget and financial summary**
```python
# app/modules/projects/service_contract.py
async def get_contract_value(db, ctx, project_id: UUID) -> Decimal | None                              # [S5-001] FINANCIALS_VIEW
async def system_adjust_contract_value(db, *, organization_id, project_id, delta: Decimal, source_type: str, source_id: UUID,
                                       actor_user_id: UUID | None, actor_label: str) -> ContractValueChange   # [S5-012] atomic increment + audit
# app/modules/budget/service.py (facade)
async def get_financial_summary(db, ctx, project_id: UUID) -> ProjectFinancialSummaryOut               # [S5-013] contract, original, change orders, revised, actual, variance, pct_spent, expected_profit, margin_pct
async def create_original_budget(db, ctx, *, project_id: UUID, estimate_id: UUID, commit: bool = True) -> BudgetOut           # [S5-003] manual use; S3 conversion calls budget/on_project_converted.py HOOK
async def system_create_original_budget(db, *, organization_id: UUID, project_id: UUID, estimate_id: UUID, actor_user_id: UUID | None, commit: bool = False) -> UUID   # [S5-003]
```
