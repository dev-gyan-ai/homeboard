# S5-001: Sprint 5 module wiring, portal tab slots and client-visibility test helper

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | Groundwork for M10, M11, M13 |
| Size | S |
| Dependencies | S1-001, S1-008, S1-010 (merged); S3 and S4 wiring tickets (project tab list, portal route tree additions) |
| Branch | `ticket/S5-001-sprint5-module-wiring-and-client-visibility-helper` |

---

## User story
As a **developer on the Sprint 5 team**, I want **the shared plumbing for change orders, budget and the client portal laid down once**, so that **several developers can build those areas at the same time without editing the same shared files**. As a **builder team member**, I want **to see Change orders and Budget tabs on a project (when my role allows)**, and as a **future client**, I want **a portal frame with the tabs I will use**, so that **the new screens feel like one app from the first merge**.

## Context
Sprint 5 ("Change and track", roadmap Phase 1) adds M10 change orders, M11 budget / job costing and M13 client portal. Like S1-001, this ticket is the **only S5 ticket allowed to edit shared files** (module registry, models registry, tenancy sections, `projectTabs.ts`, the portal route tree and tab list). Later S5 tickets add files only inside their own module or feature folder.

It also fixes the one test helper that the sprint's exit criterion depends on: *"the client portal shows only items the builder chose to share; the budget is never visible to clients"* (roadmap Phase 1 exit criteria; mission principle 5; CLAUDE.md rule 7).

**Interfaces this sprint assumes from earlier sprints (names for the architect to reconcile):**
- S1: `projects.service.get_project / require_visible_project`, `projects.service.adjust_contract_value` (new in S5-012; projects module owns the field), `files.service.list_visible_files(ctx, project_id, audience)` and signed-download rule (S1-012), `contacts.service.get_contact_summaries`, `orgs.service.get_org_timezone`, project tab list `projectTabs.ts`, job-dashboard card slots (S1-010), org home card slots (S1-014).
- S2: cost codes (`catalog.service.list_cost_codes`), catalog items, estimate lines and the shared price calculation (`estimates.pricing.line_price`), and `estimates.service.get_budget_source_lines(ctx, estimate_id)` returning the lines of an accepted estimate (cost code, description, cost, price; optional lines only if accepted).
- S3: reusable **signatures module** (`signatures.service.request_signature / sign / get_signature_record`, typed or drawn, IP, user agent, timestamp, document hash, PDF audit page, writes `audit_log`), the PDF job, lead-to-project conversion (which will call `budget.service.create_original_budget`, see S5-003), **comments** (visibility internal / client / sub) and **notifications** (`notifications.service.notify(event, recipients, payload)`, in-app plus email, preferences).
- S4: schedule items with `visible_to_client` / `visible_to_subs` and auto-shift (`schedule.service.extend_item(ctx, item_id, days)`, `schedule.service.list_visible_items(ctx, project_id, audience)`, `schedule.service.progress_summary(...)`), daily logs with visibility flags and photos (`daily_logs.service.list_visible_logs(ctx, project_id, audience, cursor)`).
- S6 will reuse: the `change_order.approved` event with its `create_invoice_draft` flag (this ticket defines the payload), the budget and CO read services, the portal tab list (the **Invoices** tab slot stays a placeholder here), and the client-visibility helper for the invoice endpoints.

**Naming fixed here** so tickets do not collide: backend modules `change_orders`, `budget`, `portal`; tag names `change_orders`, `budget`, `portal`; tenancy section files `change_orders_core.py`, `change_orders_lines.py`, `change_orders_send.py`, `change_orders_decision.py`, `change_orders_effects.py`, `budget_core.py`, `budget_costs.py`, `budget_report.py`, `portal_access.py`, `portal_branding.py`, `portal_overview.py`, `portal_schedule.py`, `portal_updates.py`, `portal_files.py`, `portal_messages.py`, `portal_change_orders.py`, `dashboard_financial.py`.

## Acceptance criteria
- [ ] AC1: Given the backend, when it starts, then empty module packages `change_orders`, `budget` and `portal` are registered with the API (their tags appear in the OpenAPI document) and their models are included in migration discovery, so later tickets add files only inside their own module. Portal routes live under their own path prefix, separate from builder routes.
- [ ] AC2: Given the tenant-isolation registry, when a later ticket adds a table or route, then it appends a new file in `tests/tenancy/sections/` named as listed in Context; no S5 ticket edits `registry.py` or another ticket's section. The registry coverage test still passes with the empty sections.
- [ ] AC3: Given a builder user, when the project detail frame renders, then **Change orders** appears as a tab for roles with `change_orders.manage` or `financials.view` (Owner, Project Manager, Office), and **Budget** appears for roles with `financials.view` (Owner, Project Manager, Office). A Field user sees neither tab. Each tab is its own placeholder screen that a later ticket replaces without editing the other.
- [ ] AC4: Given a user without the permission who opens a Change orders or Budget address directly, then the standard "not allowed" screen is shown (not the placeholder), and the API call behind a later screen would be refused (UI hiding is not the control).
- [ ] AC5: Given the client portal route tree from S0-005, when a signed-in user with `portal.client` opens a project, then a project frame shows the tabs Overview, Schedule, Updates, Files, Change orders, Invoices and Messages in that order, each its own placeholder route. The Invoices tab states "Invoices will appear here" and is the slot S6 fills. A builder-role user opening a portal project address is shown "not allowed"; an anonymous visitor is sent to the portal sign-in.
- [ ] AC6: Given the portal frontend, then no component from the builder feature folders is imported into portal routes (a lint or test rule fails the build if it happens), so builder-only data cannot leak through shared components.
- [ ] AC7: Given the job dashboard (S1-010) and org home (S1-014), then the "Change orders" and "Budget" cards are each a self-contained slot component in `features/change_orders/dashboard/` and `features/budget/dashboard/`, and a "Awaiting client approval" slot exists for the org home. They still show "Available soon" with no numbers; S5-014 fills them. Budget and money slots stay hidden from roles lacking `financials.view`.
- [ ] AC8: Client-visibility test helper (backend `tests/helpers/client_visibility.py`): (a) a fixture seeds an organization and project whose financial and internal fields all contain unique sentinel values (budget amounts, cost entries, markup, margin, internal notes, contract cost, vendor names); (b) `assert_client_safe(response)` fails if any JSON key named in a forbidden list (for example `budget`, `markup`, `margin`, `unit_cost`, `cost`, `internal_notes`, `actual`, `variance`, `profit`, `vendor`) or any sentinel string appears anywhere in the body, including nested values and error messages; (c) a self-test proves the helper catches a deliberately leaky test route and passes a clean one.
- [ ] AC9: Portal route coverage: every route under the portal path prefix must be listed in a portal route registry with the name of a test that uses `assert_client_safe`; a coverage test fails when a portal route is added without one, and when a portal route does not require `portal.client`.
- [ ] AC10: Change-order event contract: the module defines (data shapes only, no consumers) the event names `change_order.sent`, `change_order.approved`, `change_order.declined` and `change_order.withdrawn`, and an `approved` payload containing change order id, project id, organization id, total price (string, 2 decimals), schedule impact days, `create_invoice_draft` (bool) and `extend_schedule_item_id` (nullable). A unit test validates the payload shape and that amounts serialise as strings.
- [ ] AC11: Mobile: at 375 px the new builder tabs scroll inside the tab bar (no page-level horizontal scroll) and the portal tab bar does the same, with 44 px tap targets.
- [ ] AC12: The generated API client is regenerated and committed; the existing S0 and S1 tests still pass.

## Notes (decided by the human, 2026-12-12)
All recommended answers to this sprint's open product questions are decided; the full list is in [DR-0028](../decisions/0028-sprint2-6-product-decisions.md).
- **Sprint shape:** Sprint 5 is 16 tickets (S5-001 to S5-016), consolidated to fit a one-day parallel build.
- **Budget creation moment:** the original budget is created from the accepted estimate **when the lead is converted to a project on proposal acceptance** (S3 calls the budget service). Projects created manually can create it from an estimate or start empty (S5-003).
- **Budget is cost, contract is price:** budget lines hold **cost** (before markup); the contract value and change-order totals hold **price**. Profit = contract value minus revised cost.
- **Portal address:** `/portal/{orgSlug}/projects/{projectId}/...` inside the S0-005 portal tree (the spec's `/c/{org}` is the same idea). The architect confirms the slug approach (S5-002).
- **Client identity:** a client is a user with the `client` membership (S0-007) linked to a contact through project clients (S1-009). Exact storage is the architect's call (S5-002).
- **Roles:** Owner and Project Manager create, edit and send change orders; Office can view change orders and view the budget; Owner and Office enter and void cost entries (`financials.manage`); Field has no change-order or financial access; Project Manager can view but not enter costs under today's permission map (open question).
- **Change orders only add** in Sprint 5 (no deductive or credit change orders), and an approved change order cannot be undone in Sprint 5.
- **Client sees prices, not costs:** the client sees line descriptions, quantities and the line price and total; never unit cost, markup, margin or internal notes.
- **PDF export of the budget report** is deferred (CSV only).
- Nothing in this sprint pays an invoice; "create invoice draft" is only a flag and an event until S6.

**Settled by cto-architect, 2026-12-12 (decided by the human, 2026-12-12):**
- **Portal link lifetime:** 72 hours (`PORTAL_LINK_TTL_MINUTES=4320`) for portal invitation, sign-in and change-order links; a signed-in client opening an old link skips it via `?next=`.
- **Markup cap:** 0 to 999.99 % everywhere (S2 `PercentInput`, `NUMERIC(5,2)`); S5-005 AC3 amended to match.
- **Budget lines lock** (original and manual lines) once the project has **any** non-void cost entry, not per cost code; adjustments after that go through change orders.
- **Builder contact:** optional client-facing phone and email live in the portal settings (S5-002); the portal never shows team members' personal details.
- **Receipts** are stored in their own `cost_receipts` table, not as project files (S5-004 Context amended), so Field cannot reach them through Files.
- **One signer:** any one linked client approves; one signature per revision; no multi-signer or builder counter-signature.
- **Daily-log photos** follow S4's rule: shared exactly when their log is shared (S5-010).
- **Comments on tasks and daily logs** are added in Sprint 5 (S5-008 AC16).

## Out of scope
- Any real change-order, budget or portal behaviour (S5-002 onward).
- Team or client invitation screens, branding, report logic.
- The Invoices tab content, which belongs to S6.

## Dependencies
- **Depends on:** S1-001, S1-008, S1-010, S1-014 (slots), S0-005 (portal tree), S0-007 (permissions), S0-010 (registry); the S3 and S4 wiring tickets for the shared `projectTabs.ts` and portal tab list, so the three sprints append rather than overwrite (architect reconciles).
- **Blocks:** every other S5 ticket. Merge first.
- **Can be built in parallel with:** nothing in S5; it should land on day one.

---

## Technical approach
*(cto-architect)*

This ticket is the **Sprint 5 contract**, the S5 counterpart of S1-001/S2-001. The full ownership map, waves and the Sprint 6 interfaces are in `docs/architecture/sprint5-change-and-track-layout.md`. S5-001 is the **only S5 ticket allowed to edit frozen or other-sprint files** (`core/tenancy.py`, `core/config.py`, the module/models/jobs registries, `orgs/service.py`, S1-010 overview cards, `HomeDashboard.tsx`, `ProjectPeopleSection.tsx`, the S4 task sheet and daily-log detail (one slot mount each), the S0-007 builder guard/switcher, the ESLint config, the tenancy registry and harness, `vercel.json`). It does **not** edit the S3 collectors (`projectTabs.ts`, `app/nav.ts`, the notification event collector, the comment-target collector): it only adds new files next to them (`frame/tabs/change-orders.tab.ts`, `frame/tabs/budget.tab.ts`, `notifications/events/change_orders.py`, `notifications/events/portal.py`). Sprint 5 adds no sidebar nav entry (change orders and budget are project tabs; the portal has its own frame), so no `*.nav.ts` file. Decision records: **DR-0021** (client portal identity, proposed). Accessibility tooling is the S3 record **DR-0010** (`vitest-axe`, `@axe-core/playwright`), reused here, no new record. **Size: S → M** (it now also delivers the portal access table and dependency so the portal tabs can be built in wave 1; flag to PM).

### Data (one add-only migration `…_portal_core`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `portal_accesses` | `id`, `organization_id UUID NOT NULL FK organizations`, `contact_id UUID NOT NULL FK contacts`, `user_id UUID NOT NULL FK users`, `status varchar(10) NOT NULL` CHECK in (`invited`,`active`,`revoked`), `link_epoch int NOT NULL default 0`, `invited_at timestamptz NOT NULL`, `invited_by_user_id UUID NULL`, `last_invited_at timestamptz NOT NULL`, `first_signed_in_at NULL`, `last_signed_in_at NULL`, `revoked_at NULL`, `revoked_by_user_id NULL`, timestamps | unique `(organization_id, contact_id)`; `ix (organization_id, user_id, status)`. Never deleted (permission history) |
| `portal_branding` | `organization_id UUID PK FK organizations`, `slug varchar(40) NOT NULL`, `brand_color char(7) NULL`, `logo_id UUID NULL`, `contact_phone varchar(30) NULL`, `contact_email varchar(254) NULL`, `updated_by_user_id NULL`, timestamps | unique `(slug)` (global); CHECK `slug ~ '^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$'` |

The table is for clients only: subs use contact-scoped sessions in their own tables (S6, DR-0026), so no `audience` column. Branding columns other than `slug` are filled by S5-002.

### Backend

**1. Module packages (AC1).** Create `change_orders`, `budget`, `portal` exactly as in the layout doc: every sub-package stub has `__init__.py`, `router.py` (`router = APIRouter(tags=["<module>"])`, no prefix) and docstring-only `models.py`/`schemas.py`/`service.py` where listed. Module `router.py` files include every sub-router (frozen). `models.py` aggregators import sub-package models. `jobs.py`: `JOBS = {}` merged into `MODULE_JOBS`. Registry: three routers into `V1_MODULE_ROUTERS`, tags `change_orders` ("Change orders"), `budget` ("Budget and job costing"), `portal` ("Client portal"); `portal/public_router.py` (stub) into `PUBLIC_V1_ROUTERS`. Portal routes declare full paths under `/portal/...`, so they live at `/api/v1/portal/...` (CSRF-checked v1 router), separate from builder routes.
- **Sectioned portal router registry (frozen collector).** `portal/router.py` includes `portal/core/router.py` plus every `portal/sections/*.py` module's `ROUTER: APIRouter` (discovered with `pkgutil`, sorted by file name; a section without `ROUTER` or two sections declaring the same method and path fail at import). Each portal feature registers with one file: `overview.py`, `messages.py` [S5-008], `schedule.py`, `files.py` [S5-009], `updates.py` [S5-010], `change_orders.py` [S5-011, imports `change_orders.portal.router.router`], `access.py`, `auth.py`, `branding.py` [S5-002]. S5-001 creates the package with `__init__.py` only. **S6 adds `portal/sections/invoices.py`** (importing its `invoices/portal/router.py`) and edits nothing of S5.
- Facades (frozen; thin delegators, stubs raise `NotImplementedError` until the owning ticket lands):
  - `budget/service.py`: `create_original_budget`, `system_create_original_budget` [S5-003], `add_change_order_lines` [S5-012], `get_financial_summary` [S5-013].
  - `change_orders/service.py`: `count_pending_for_project` [S5-005, stub returns 0], `list_invoice_requests`, `mark_invoice_request_fulfilled`, `list_approved_change_orders_for_invoicing`, `get_change_order_lines_for_invoice`, `system_get_change_order_for_invoice` [S5-012].
  - `portal/service.py`: `get_org_slug` [here], `ensure_client_access`, `system_ensure_client_access`, `system_issue_client_link` [S5-002], `get_builder_contact` [S5-008].
  ```python
  async def get_org_slug(db, *, organization_id: UUID) -> str      # current slug, created on first call (ensure_org_slug); no ctx (server-resolved org)
  ```
- `change_orders/enums.py` (frozen): `ChangeOrderStatus(draft, pending, approved, declined)`, `ChangeOrderEventKind(created, sent, recipients_added, viewed, withdrawn, declined, reopened, approved, effects_applied, schedule_extended, schedule_skipped, schedule_failed, invoice_requested)`, `ScheduleEffectStatus(not_applicable, pending, applied, skipped, failed)`.
- `budget/costs/queries.py` stub: `async def project_has_active_costs(db, *, organization_id, project_id) -> bool: return False` and `async def actual_totals_by_cost_code(...) -> dict[UUID | None, Decimal]: return {}` (S5-004 implements). `change_orders/core/queries.py` stub `count_pending(db, *, organization_id, project_id) -> int` returning 0 (S5-005 implements).

**2. Change-order event contract (AC10)** in `change_orders/events.py`:
```python
CHANGE_ORDER_SENT = "change_order.sent"; CHANGE_ORDER_APPROVED = "change_order.approved"
CHANGE_ORDER_DECLINED = "change_order.declined"; CHANGE_ORDER_WITHDRAWN = "change_order.withdrawn"
class ChangeOrderEventBase(BaseModel):   # ConfigDict(frozen=True, extra="forbid")
    organization_id: UUID; project_id: UUID; change_order_id: UUID; number: str; revision: int; occurred_at: datetime
class ChangeOrderSentPayload(ChangeOrderEventBase): event: Literal["change_order.sent"]; total_price: Money; recipient_contact_ids: list[UUID]
class ChangeOrderApprovedPayload(ChangeOrderEventBase):
    event: Literal["change_order.approved"]; total_price: Money; total_cost: Money
    schedule_impact_days: int; extend_schedule: bool; extend_schedule_item_id: UUID | None; create_invoice_draft: bool
    approved_by_user_id: UUID; approved_by_contact_id: UUID; signature_id: UUID
class ChangeOrderDeclinedPayload(ChangeOrderEventBase): event: Literal["change_order.declined"]; declined_by_user_id: UUID; declined_by_contact_id: UUID; reason: str | None
class ChangeOrderWithdrawnPayload(ChangeOrderEventBase): event: Literal["change_order.withdrawn"]; previous_revision: int; reason: str | None
ChangeOrderEvent = Annotated[Union[...4 payloads], Field(discriminator="event")]
```
`change_orders/subscribers/__init__.py`: `Subscriber(name, event, phase: Literal["in_transaction","after_commit"], order, handler)`; `load_subscribers()` discovers every module in the package (pkgutil) exporting `SUBSCRIBERS: tuple[Subscriber, ...]` (duplicate names raise at import); `async dispatch_in_transaction(db, event)` runs matching in-transaction subscribers in `order` and lets exceptions propagate (the caller's transaction rolls back); `enqueue_after_commit(db, event)` registers `enqueue("change_orders.dispatch_event", {event: <json>})` with S3's `core.after_commit.defer(db, …, name=…)` (the caller finishes with `commit_and_run_deferred(db)`), and that job whose handler runs each matching after-commit subscriber in its own transaction, logs a failure, continues with the others and re-raises at the end so QStash retries (after-commit subscribers must be idempotent). No subscriber files are created here.

**3. Portal access core** (`portal/core/`):
```python
@dataclass(frozen=True, slots=True)
class PortalContext:
    tenant: TenantContext; contact_ids: frozenset[UUID]; access_ids: tuple[UUID, ...]; project_id: UUID | None
    organization_id / user_id: properties
async def get_portal_context(organization_id: UUID, principal: CurrentPrincipal, db: DbSession) -> PortalContext
async def get_portal_project_context(organization_id: UUID, project_id: UUID, principal: CurrentPrincipal, db: DbSession) -> PortalContext
CurrentPortal = Annotated[PortalContext, Depends(get_portal_context)]; CurrentPortalProject = Annotated[..., Depends(get_portal_project_context)]
```
Order of checks: anonymous 401 (from `get_principal`); `orgs.service.resolve_membership` is `None` → 404; grant lacks `portal.client` → 403 `portal_clients_only` ("This page is for your builder's clients."); no `portal_accesses` row with `status in (invited, active)` for (org, user) → 404; for the project variant, `projects.service_portal.is_client_of_project(db, tenant, project_id=…, contact_ids=…)` false (also archived/foreign) → 404. The `TenantContext` is built from the grant (role `client`). Binds org to logs.
```python
# portal/core/service.py
async def get_portal_me(db, principal) -> PortalMeOut           # GET /api/v1/portal/me
async def ensure_org_slug(db, *, organization_id: UUID) -> str  # creates portal_branding row with a generated slug if missing
async def get_org_slug(db, *, organization_id: UUID) -> str     # = ensure_org_slug; exported by the facade
async def resolve_slug(db, slug: str) -> UUID | None            # current slugs only (S5-002 adds history)
```
- `PortalMeOut{user: {name, email, has_password}, organizations: list[PortalOrgAccessOut{organization_id, slug, company_name, projects: list[PortalProjectRefOut{id, name, status}]}]}`: only orgs where the caller has a client membership, a non-revoked client access and a slug; projects via `projects.service_portal.client_project_ids`; sorted by company name, project name. Route `GET /api/v1/portal/me` (principal only) is a `GLOBAL_ROUTES` entry ("principal-scoped; lists only the caller's own portal accesses").
- Slug generation: NFKD → ASCII, lowercase, non-alphanumerics → `-`, collapse and trim dashes, cut to 40, under 3 chars → `builder`; avoid `RESERVED_SLUGS` (frozenset in `portal/core/slugs.py`: `api, app, admin, auth, portal, magic, sign-in, signin, login, logout, account, settings, help, support, www, static, assets, me, new`); insert `base`, then `base-2` … `base-50` on unique conflict (savepoint per attempt), then `base-<6 hex>`.

**4. Cross-module helpers (new files; frozen after this ticket unless noted).**
```python
# projects/service_portal.py (callers have verified the portal context; no ctx.require here, documented)
class PortalProjectOut(BaseModel): id; name; number; address: Address; status: ProjectStatus; start_date: date | None; projected_completion_date: date | None
async def client_project_ids(db, ctx, *, contact_ids: Collection[UUID]) -> list[UUID]        # non-archived, via project_clients, ctx org only
async def is_client_of_project(db, ctx, *, project_id: UUID, contact_ids: Collection[UUID]) -> bool
async def get_portal_project(db, ctx, project_id: UUID) -> PortalProjectOut                   # never contract fields
async def system_manager_user_ids(db, *, organization_id: UUID, project_id: UUID) -> list[UUID]   # team rows whose membership role is owner or project_manager, oldest team row first ("manager of record" = first)
# projects/service_contract.py (S5-012 owns after merge)
async def get_contract_value(db, ctx, project_id) -> Decimal | None                            # FINANCIALS_VIEW + require_visible_project
async def system_adjust_contract_value(...) -> ContractValueChange                              # stub: NotImplementedError
# orgs/service.py (appended)
async def system_member_user_ids(db, *, organization_id: UUID, roles: Collection[Role]) -> list[UUID]
async def system_get_org_names(db, organization_ids: Collection[UUID]) -> dict[UUID, str]
# files/service_shared_links.py (callers must have verified that the caller may see the file through their own record)
class SharedFileRef(BaseModel): id; name; extension; kind; mime_type; size_bytes; thumbnail_url: str | None
async def get_shared_file_refs(db, ctx, *, project_id: UUID, file_ids: Collection[UUID]) -> dict[UUID, SharedFileRef]   # ready, not removed, ctx org + project only
async def sign_shared_file(db, ctx, *, project_id: UUID, file_id: UUID, inline: bool = False) -> SignedLinkOut         # NotFoundError otherwise; S1-011 sign_download rules
```

**5. Builder routes refuse portal roles (AC4, DR-0021).** `core/tenancy.get_tenant_context` raises `PermissionDeniedError("This area is for your builder's team.")` (403) when the resolved grant lacks `app.access`, after membership resolution (non-members still 404). Every builder route already sits on `get_tenant_context`, so Client and Sub are refused centrally even if a route forgot its permission.

**6. Settings and notifications.** `core/config.py`: `portal_link_ttl_minutes` (`PORTAL_LINK_TTL_MINUTES`, **default 4320 = 72 hours**, portal links only; S0-009 sign-in links keep their own TTL; `.env.example` updated). Notification keys are **new files in the S3-001 collector** (no collector edit): `notifications/events/change_orders.py` exporting `EVENTS = (NotificationEvent("change_order.viewed", "A client opened a change order", …, required_any=(Perm.CHANGE_ORDERS_MANAGE, Perm.FINANCIALS_VIEW)), NotificationEvent("change_order.approved", …), NotificationEvent("change_order.declined", …), NotificationEvent("change_order.schedule_not_updated", …))` and `notifications/events/portal.py` exporting `NotificationEvent("portal.client_message", "A client sent a message", …, required_any=(Perm.PROJECTS_VIEW,))` (exact `NotificationEvent` fields as S3-001 defines them; in-app on for all, email on except `viewed`). Senders call `notifications.service.notify(db, *, organization_id, event_key, recipient_user_ids, title, body, link_path, dedupe_key=None)` (no ctx; never commits; S3 filters recipients by `required_any`).

**7. Dashboard slot route.** `dashboard/router_financial.py` (empty `APIRouter(tags=["dashboard"])`) included by `dashboard/router.py`; owned by S5-014.

### Tests infrastructure (AC2, AC8, AC9)
- **Tenancy sections:** create the empty section files listed in the layout doc (Context list plus `portal_core.py`). `portal_core.py` (filled here): resource `portal_access` (table `portal_accesses`; `no_access_path_reason` "read only through portal dependencies; isolation proven by `tests/portal/test_portal_deps.py::test_other_org_project_404`"), resource `portal_branding` (`org_column` PK; reason "slug only, read through `portal/me` and S5-002 routes"), `GLOBAL_ROUTES["GET /api/v1/portal/me"]`.
- **Registry and harness:** sections may also export `PORTAL_ROUTES: list[PortalRoute]` and `PORTAL_UNAUTHENTICATED_ROUTES: dict[str, str]` (default empty; duplicates across sections fail). `PortalRoute(route: str, proof: str, sweep_body: Callable[[ClientWorld], dict[str, Any]] | None = None)`. `TENANT_DEPENDENCIES` gains `get_portal_context` and `get_portal_project_context`, so portal routes can be `ScopedRoute`s with proofs.
- **Portal route coverage (AC9)** `tests/portal/test_portal_route_coverage.py`: every app route whose path starts with `/api/v1/portal/` or `/api/v1/public/portal/` must be in `PORTAL_ROUTES` or `PORTAL_UNAUTHENTICATED_ROUTES` (non-empty reason); every `PORTAL_ROUTES` entry must depend on `get_portal_context` or `get_portal_project_context` (both require `portal.client`); its `proof` must resolve to a test function whose source contains `assert_client_safe` (`inspect.getsource`). Self-tests: a fake route missing from the registry fails; a registered route without the portal dependency fails; a proof without the helper fails.
- **Client-visibility helper (AC8)** `tests/helpers/client_visibility.py`:
  ```python
  FORBIDDEN_KEY_PATTERNS: tuple[re.Pattern[str], ...]   # full-key, case-insensitive: budget.*, .*_budget, markup.*, .*margin.*, unit_cost, cost, cost_.*, .*_cost,
      # internal.*, .*_internal, actual.*, variance.*, profit.*, vendor.*, contract_value.*, .*invoice_request.*, create_invoice_draft, option_.*,
      # extend_schedule.*, visible_to_(client|subs), storage_key, (thumb|preview)_key, crew.*, assignee.*, decision_ip, .*user_agent
  SENTINEL_PREFIX = "ZZLEAK"
  def sentinel(label: str) -> str                      # "ZZLEAK-<label>-<8 hex>"
  def money_sentinel(n: int) -> str                    # distinct 2-decimal amounts, e.g. "9137{n:02d}4.71"
  def find_leaks(payload: Any, *, sentinels: Iterable[str], allow_keys: Collection[str] = ()) -> list[str]   # "$.items[0].unit_cost: forbidden key"
  def assert_client_safe(response_or_payload: httpx.Response | Any, *, sentinels: Iterable[str] | None = None, allow_keys: Collection[str] = ()) -> None
      # Response: JSON body (or text), every header value, and the error envelope; sentinels default to the active ClientWorld's (contextvar)
  def assert_text_client_safe(text: str, *, sentinels: Iterable[str] | None = None) -> None   # emails, rendered PDF HTML: also comma-grouped money forms and the words "markup", "margin", "unit cost", "internal note"
  ```
  `ClientSafetyError(AssertionError)` names the route (when a response is given), the JSON path and the key or sentinel.
- **Client world:** `tests/client_visibility/world.py` (`ClientWorld`: org A and B, project P and P2 in A, same-shaped project in B, client contact C1 (signed in) and C2 on P, a client of P2 only, `ids: dict[str, UUID]`, `sentinels: set[str]`, `path_params(route) -> dict`), fixture `client_world` in `tests/client_visibility/conftest.py`. Seeders are discovered from `tests/client_visibility/seeders/*.py` (`ORDER: int`, `async def seed(db, world) -> None`); seeders here: `core.py` (orgs, projects, contract value `money_sentinel`, team, clients, portal accesses), `files.py` (unshared file and folder names, shared files), `schedule.py` (unshared item titles, notes on shared items), `daily_logs.py` (unshared logs, crew, internal fields), `comments.py` (internal comments). Each later ticket adds its own seeder file (layout doc).
- **Factory** `tests/portal/factories.py`: `async make_portal_client(db, app, *, organization_id, project_ids, email=None, name="Pat Client") -> PortalClientHandle(user_id, contact_id, access_id, http: httpx.AsyncClient)`: contact (type client) through the contacts service, `project_clients` links through S1-009's service, user through `auth.service.create_user`, `orgs.service.system_add_member(role=client)`, an `active` access row, session cookies through `tests/helpers/auth.signed_in_client`.

### Frontend
- **Builder tabs (AC3, AC4).** Two new files in the S3-001 project-tab collector (the collector `projectTabs.ts` is not edited): `features/projects/frame/tabs/change-orders.tab.ts` exporting `TAB = {label: "Change orders", to: "/projects/$projectId/change-orders", order: 70, anyOf: [PERM.changeOrdersManage, PERM.financialsView]}` and `tabs/budget.tab.ts` exporting `TAB = {label: "Budget", to: "/projects/$projectId/budget", order: 75, anyOf: [PERM.financialsView]}` (orders reserved by S3; exact `TAB` type as S3-001 defines it). Thin route files with `RequirePermission`: `change-orders/index.tsx` → `features/change_orders/ChangeOrdersTab.tsx`, `change-orders/$changeOrderId.tsx` → `ChangeOrderDetailPage.tsx`, `budget.tsx` (`validateSearch`: `{view?: "report" | "lines" | "costs"}`) → `features/budget/BudgetTab.tsx`; each a `PlaceholderPage`.
- **Builder guard.** `features/orgs/builderMemberships.ts` (`me.memberships` minus `client`/`sub` roles) used by `_builder.tsx`, `select-organization.tsx` and `OrgSwitcher`; a signed-in user with no builder membership but a client membership is sent to `/portal`.
- **Dashboard slots (AC7).** Placeholders (`"Available soon"`, no digits) `features/change_orders/dashboard/ChangeOrdersCard.tsx` (`anyOf` CO manage/financials view), `features/budget/dashboard/BudgetCard.tsx` (`financials.view`), `features/change_orders/dashboard/AwaitingApprovalCard.tsx` (`anyOf` as Change orders); S1-010's `overview/cards/ChangeOrdersCard.tsx` and `BudgetCard.tsx` now render them; `HomeDashboard.tsx` renders `AwaitingApprovalCard` after the S1-014 cards. Hidden (not rendered, no query) without the permission.
- **Comment slots for tasks and daily logs (S5-008 AC16).** Stubs `features/tasks/slots/TaskCommentsSlot.tsx` and `features/daily-logs/slots/DailyLogCommentsSlot.tsx` (props `{taskId}` / `{logId}`, return `null`), each mounted with one line in the S4 task sheet and daily-log detail; S5-008 fills them.
- **People and settings slots.** `ProjectPeopleSection.tsx` renders `<ClientPortalAccessSlot projectId contactId />` (stub `features/portal-admin/ClientPortalAccessSlot.tsx`, returns `null`) in each client row; route `_builder/settings/client-portal.tsx` (`RequirePermission org.manage`) → `features/portal-admin/settings/PortalSettingsPage.tsx` placeholder, linked from the S1-001 Company settings screen.
- **Portal tree (AC5).** Routes as in the layout doc. `portal/$orgSlug.tsx` renders `PortalBrandProvider` (stub: default CSS variables) around a header with `PortalBrandSlot` (stub: plain "Client portal" text) and `<Outlet/>`. `portal/$orgSlug/projects/$projectId.tsx` renders `RequirePortalProject` then `PortalProjectFrame`:
  - `RequirePortalProject`: `usePortalMe()` (key `["portal", "me"]`; 401 → `/portal/$orgSlug/sign-in?redirect=<current>`); no organization with this slug or no such project → `PortalNotAllowed` ("You don't have access to this project"); a builder-only user (no client access) sees the same not-allowed page. Provides `usePortalOrg()` and `usePortalProjectParams()`.
  - `PortalProjectFrame`: project name heading, tab bar from `portalTabs.ts` (glob registry, seven `*.tab.ts` files: overview 10, schedule 20, updates 30, files 40, change-orders 50, invoices 60, messages 70), `<Outlet/>`; tab bar is a `nav` with `aria-label="Project sections"`, links `min-h-11`, `overflow-x-auto` inside the bar, `aria-current="page"` on the active tab.
  - Tab placeholders: `PortalPage` + "Coming soon" in each owning feature folder; the Invoices tab route is `routes/portal/$orgSlug/projects/$projectId/invoices/index.tsx` (a directory, so S6-001 can add `invoices/$invoiceId.tsx` beside it) rendering `features/portal/invoices/PortalInvoicesTab.tsx` (props `{organizationId: string; projectId: string}`) with "Invoices will appear here". From S6-001 on, `features/portal/invoices/**` belongs to S6 (it replaces the placeholder there).
  - Sign-in, magic, account and picker routes render placeholders in `features/portal/{auth,account,picker}/` (S5-002).
- **Import fence (AC6):** ESLint rule and `portalImports.test.ts` as in the layout doc; ESLint `parseFloat`/`Number(` ban extended to `features/{change_orders,budget,portal}/**`.
- **`vercel.json`:** add `{"source": "/portal/(.*)", "headers": [X-Robots-Tag: noindex, Referrer-Policy: no-referrer]}`; the header test is extended.

### Security and tenancy
- Portal routes: identity from the session; organization from the path, checked against a `client` membership and a non-revoked access; project from `project_clients`. Wrong org or project → 404; builder roles → 403; anonymous → 401.
- Builder routes: Client/Sub refused centrally (403) by `get_tenant_context`.
- Portal frontend cannot import builder feature code; portal query keys are separate.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/test_module_wiring.py` (extended): tags `change_orders`, `budget`, `portal`; `models_registry` imports the three aggregators; every portal route path starts with `/api/v1/portal/` or `/api/v1/public/portal/`; facades import; `MODULE_JOBS` unique |
| AC2 | `test_registry_coverage.py` passes with the empty sections; `tests/tenancy/test_registry_sections.py` (extended): `PORTAL_ROUTES` collected, duplicates fail, portal deps count as tenant dependencies |
| AC3, AC4 | FE `projectFrame.test.tsx` (Owner/PM/Office see both tabs; Field neither; Office sees Change orders); `s5Placeholders.test.tsx` (Field opening `/projects/<id>/budget` sees `NotAllowedPage`); `tests/core/test_tenancy.py::test_client_membership_403_on_builder_route` and `::test_non_member_still_404` |
| AC5 | FE `portalFrame.test.tsx` (seven tabs in order; Invoices text; builder-only `me` → not-allowed; 401 → sign-in redirect); `tests/portal/test_portal_deps.py` (`test_anonymous_401`, `test_builder_role_403`, `test_revoked_access_404`, `test_unlinked_project_404`, `test_other_org_project_404`, `test_archived_project_404`); `tests/portal/test_portal_me.py` (two orgs listed separately; no other contacts; `assert_client_safe`) |
| AC6 | ESLint rule fixture test; `portalImports.test.ts` fails on a planted `@/features/projects/...` import fixture |
| AC7 | FE `dashboardSlots.test.tsx` (placeholders render, no digits, hidden for Field, hook not called) |
| AC8 | `tests/helpers/test_client_visibility_self.py`: leaky test app route (nested `unit_cost`, sentinel in an error message, sentinel in a header) caught with path in the message; clean route passes; `money_sentinel` comma form caught by `assert_text_client_safe`; required keys matched by `FORBIDDEN_KEY_PATTERNS` |
| AC9 | `tests/portal/test_portal_route_coverage.py` + its self-tests |
| AC10 | `tests/change_orders/test_events.py` (each payload round-trips; amounts serialize as `"1234.50"`; extra keys rejected; discriminator); `test_subscribers.py` (discovery order, in-transaction exception propagates, after-commit failure does not stop others, duplicate name raises) |
| AC11 | FE frame tests assert `overflow-x-auto` on the tab bars and `min-h-11` links; manual 375 px check |
| AC12 | `make gen-api` committed; full S0-S4 suites green |
| helpers | `tests/projects/test_service_portal.py`, `tests/files/test_shared_links.py` (foreign project/file 404, removed file 404), `tests/portal/test_slugs.py` (generation, reserved, suffix on conflict) |

### Risks / open questions
1. Client users share the `users` table: a client who later signs up as a builder with the same email gets the S0-006 "account exists" notice and signs in with a link or a reset; acceptable (DR-0021).
2. Collector file formats (`TAB`, `NotificationEvent`) are S3-001's; if S3-001 changes them at build, these files follow.
3. The two S4 slot mounts are the only edits to S4 files; S4 must be merged first.

### Work split and order
1. backend-dev: migration, packages, facades, events, subscribers, portal core (deps, me, slug), projects/orgs/files helpers, tenancy hardening, settings, notification keys, registry/harness/coverage, helper, world and seeders, factory, tests; `make gen-api`-ready.
2. frontend-dev: `make gen-api`; builder tabs/routes/placeholders, guard, dashboard/people/settings slots, portal tree, frame, tab registry, guard, placeholders, ESLint fence, tests.
3. **Parallel with:** nothing in S5; merge on day one.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
