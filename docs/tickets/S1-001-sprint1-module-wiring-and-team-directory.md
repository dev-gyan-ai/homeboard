# S1-001: Sprint 1 module wiring, navigation placeholders and team directory

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | Groundwork for M2, M3, M9 |
| Size | S |
| Dependencies | S0-007, S0-010 (merged) |
| Branch | `ticket/S1-001-sprint1-module-wiring-and-team-directory` |

---

## User story
As a **developer on the Sprint 1 team**, I want **the shared plumbing for the new Leads, Contacts, Projects and Files areas laid down once**, so that **four developers can build those areas at the same time without editing the same shared files**. As a **builder team member**, I want **to see Leads, Contacts and Projects in the navigation and pick a teammate by name**, so that **the new screens feel like one app from the first merge**.

## Context
Sprint 1 ("Sell", roadmap Phase 1) adds M2 Leads/CRM, M3 Projects and M9 Files. Every one of those tickets would otherwise edit the same shared places: the API router list, the model registry, the tenant-isolation registry, the sidebar and the route tree. This groundwork ticket does that shared editing **once, up front**, and is the only S1 ticket allowed to touch those shared files. It also adds the one cross-cutting read that several S1 tickets need: a list of the organization's team members for pickers (lead salesperson, project team). Spec §4 (roles) and §6 (data model). This is pure groundwork; it adds no user-visible feature beyond navigation.

## Acceptance criteria
- [ ] AC1: Given a signed-in builder-app user, when the shell renders, then the navigation shows entries for Dashboard, Leads, Contacts and Projects. Leads is shown only to roles with `leads.manage`, Contacts only to roles with `contacts.manage`, Projects to roles with `projects.view_all` or `projects.view_assigned`. A Field user sees Dashboard and Projects only.
- [ ] AC2: Given each new navigation entry, when opened, then a placeholder screen with a heading and a friendly empty state ("Coming soon in this sprint") renders, with no console errors. A user without the permission who opens the address directly sees the standard "not allowed" screen, not the placeholder.
- [ ] AC3: Given the project area, when a project detail address is opened, then a project-detail frame with two tabs, Overview and Files, exists, and each tab is its own placeholder screen that a later ticket can replace without editing the other.
- [ ] AC4: Given the backend, when it starts, then empty module packages for contacts, leads, projects and files are registered with the API (visible as tags in the OpenAPI document), with their models included in migration discovery, so a later ticket adds files only inside its own module.
- [ ] AC5: Given the tenant-isolation registry (S0-010), when a later ticket adds a table or route, then it appends to its own per-module registry section, so two S1 tickets never edit the same lines. The registry coverage test still passes with the new empty sections.
- [ ] AC6: Team directory: given an organization with several members, when a user with app access asks for the team list, then it returns each active member's id, display name and role, sorted by name. It never returns email addresses, password data or members of any other organization.
- [ ] AC7: Permissions and tenancy for the directory: a Client or Sub role gets 403; a user who is not a member of the organization gets 404; an anonymous request gets 401. A tenant-isolation test (organization A cannot see organization B's members) is registered.
- [ ] AC8: Mobile: at 375 px the new navigation entries are reachable through the mobile navigation pattern from S0-005, tap targets are at least 44 px, and there is no horizontal scroll.
- [ ] AC9: Edge cases: an organization with only one member returns a list of one; a removed member is not listed.
- [ ] AC10: Organization time zone on creation: when an organization is created, the browser's IANA time zone (for example `America/Chicago`) is sent and stored on the organization. If it is missing or not a valid IANA name, `America/New_York` is stored and creation still succeeds. Organizations that already exist get `America/New_York`.
- [ ] AC11: Owner-only time zone setting: an Owner can view and change the organization's time zone from a small "Company" settings screen, choosing from a searchable list of valid IANA zones; an invalid value is rejected with a field error. Project Manager, Office, Field, Client and Sub get 403 on the change (they can read the zone name through the current-organization data). The change is written to the audit log. Another organization's time zone cannot be read or changed (404), and the setting is covered by the existing organization isolation tests.
- [ ] AC12: The organization's time zone is available to other modules through a service interface, so "today" and date counts (S1-005, S1-010, S1-014) are computed in it. A test shows the same instant gives different local dates for two organizations in different zones.

## Notes (assumptions the human can override)
- Team list returns names and roles only, never emails.
- No new-lead notification until Sprint 3 (M15).
- Project addresses use an "Open in maps" link only.
- A file or folder is shared with a client or sub only if it and all its parent folders are shared (S1-012).
- Public lead form is on by default (S1-006); no lead-to-project conversion in Sprint 1 (Sprint 3); file limits are 100 MB per file, 20 per batch, executables blocked (S1-011).

## Out of scope
- Any real Leads, Contacts, Projects or Files behavior (S1-002 onward).
- Team management screens, invitations, role changes (Phase 1 M1 later).
- Showing member email addresses.

## Dependencies
- **Depends on:** S0-007 (roles, permissions, `TenantContext`), S0-010 (registry), S0-005 (shell). All of Sprint 0 is expected to be done.
- **Blocks:** every other S1 ticket (they build on this wiring). Merge this first.
- **Can be built in parallel with:** nothing in S1; it should land within the first day so everything else can start.

---

## Technical approach
*(cto-architect)*

This ticket is the **Sprint 1 contract**. It is the only S1 ticket that edits shared files (`main.py`, `models_registry.py`, the jobs registry, the tenancy registry and harness, `NavLinks`, the project-detail frame). Every later S1 ticket only adds or edits files inside its own module or feature folder, as listed in "Ownership map" below. Assumes all of Sprint 0 (S0-004..S0-011 designs) is merged; names below follow those designs.

### Data
No new tables and no migration. One read convention: the organization's time zone lives in `organizations.settings["timezone"]` (IANA name). It is not set anywhere yet; readers fall back to `DEFAULT_ORG_TIMEZONE = "America/New_York"` (open question 1).

### Backend

**1. Module packages (AC4).** Create these packages, each with `__init__.py`, `models.py` (docstring only), `schemas.py`, `service.py`, `router.py` and `jobs.py` (`JOBS: dict[str, JobSpec] = {}`):

| Package | `router.py` (created here; **no prefix**, the module owns full paths like `/contacts/...`, as `orgs` does) | Stubs created here (empty `router = APIRouter()`), included by the module `router.py` |
|---|---|---|
| `app/modules/contacts/` | `APIRouter(tags=["contacts"])` | none |
| `app/modules/leads/` | `APIRouter(tags=["leads"])` | `leads/lead_forms/__init__.py` and `leads/lead_forms/public_router.py` (`APIRouter(tags=["public"])`), needed now because `registry.py` imports it. S1-003 creates the other leads sub-packages (`activity/`, `lead_forms/router.py`, `lead_forms/models.py`) and owns `leads/router.py` (it includes those sub-routers), per `docs/architecture/sprint1-leads-contacts-layout.md` |
| `app/modules/projects/` | `APIRouter(tags=["projects"])` | `router_people.py` (S1-009), `router_overview.py` (S1-010) |
| `app/modules/files/` | `APIRouter(tags=["files"])` | `router_folders.py` (S1-012), `router_media.py` (S1-013) |
| `app/modules/dashboard/` | `APIRouter(tags=["dashboard"])` | none (S1-014 uses paths under `/dashboard/...`) |

- S1-001 includes every module router **without a prefix**; each module declares its own path prefix in its routes. Sub-routers declare their tag as the module tag. Because operation IDs are `{tag}_{function_name}`, **route function names must be unique within a module** (prefix area handlers, e.g. `folders_create`).
- Rule: a module with more model files imports them from its own `models.py`, so `models_registry.py` never changes again in S1.

**2. `app/modules/registry.py` (new, the one router/jobs/tags list):**
```python
V1_MODULE_ROUTERS: tuple[APIRouter, ...]      # contacts, leads, projects, files, dashboard (+ the S0 orgs/auth routers keep their current wiring)
PUBLIC_V1_ROUTERS: tuple[APIRouter, ...]      # (leads.lead_forms.public_router.router,)
MODULE_TAGS: list[dict[str, str]]             # [{"name": "contacts", "description": "..."}, ... one per module, plus "public"]
MODULE_JOBS: dict[str, JobSpec]               # merged from every module's jobs.JOBS; duplicate name -> RuntimeError at import
```
- `main.py`: `FastAPI(..., openapi_tags=MODULE_TAGS)` (empty routers do not create tags, so this is what makes AC4 visible); include each `V1_MODULE_ROUTERS` entry into the existing `v1` router (which carries the S0-006 CSRF dependency); add `v1_public = APIRouter(prefix="/v1/public")` **without** the CSRF dependency, include each `PUBLIC_V1_ROUTERS` entry into it without a further prefix, and include it into `api`. So a public route declared as `/lead-forms/{public_key}` is served at `/api/v1/public/lead-forms/{public_key}`. Public routes take no cookies and no `TenantContext`; they are listed in `GLOBAL_ROUTES` with a reason. S1-006 only fills `public_router.py` and never edits `main.py`.
- `app/jobs/registry.py`: `JOBS = {**AUTH_JOBS, **MODULE_JOBS}` with the same duplicate check. Job names are `<module>.<verb>` (e.g. `files.generate_media`). Handlers live in the module (`app/modules/<m>/jobs.py`), use the S0-006 `JobSpec(payload_model, handler)` shape, and call that module's service with explicit `organization_id` in the payload (system functions, documented exception to "ctx first").
- `app/models_registry.py`: import `app.modules.{contacts,leads,projects,files,dashboard}.models`.

**3. Shared core helpers (added here so no S1 ticket edits `core/`):**
- `core/money.py`: `MoneyInput`, a strict request-only type built on the S0-004 `Money`: accepts **only** a JSON string matching `^\d{1,12}(\.\d{1,2})?$` (rejects numbers, ints, negatives, a third decimal and exponents; no rounding), returns a `Decimal` quantized to 2 places. Messages: "Enter an amount like 1250.00", "Amount can't be negative", "Use at most 2 decimal places". Responses keep using `Money`. (Signed amounts, e.g. credits, get their own type when a ticket needs one.)
- `core/permissions.py`: `require_any_permission(*perms: Perm) -> Any` (built on `get_tenant_context`, raises `PermissionDeniedError` if the context has none of them) and `TenantContext.has_any(*perms) -> bool`.
- `core/pagination.py`:
  ```python
  class CursorPage(BaseModel, Generic[T]): items: list[T]; next_cursor: str | None
  def encode_cursor(values: Sequence[str | int | UUID | date | datetime | None]) -> str   # base64url(JSON)
  def decode_cursor(cursor: str | None, *, arity: int) -> list[Any] | None             # bad cursor -> BusinessRuleError code "invalid_cursor"
  CursorParam = Annotated[str | None, Query(max_length=500)]; LimitParam = Annotated[int, Query(ge=1, le=100)] (default 50)
  ```
  Endpoints declare a named subclass (`class ProjectPage(CursorPage[ProjectOut])`) so OpenAPI names stay clean. Keyset pagination only (no OFFSET).
- `core/localtime.py`: `local_date(at: datetime, tz: ZoneInfo) -> date`. Uses stdlib `zoneinfo`; the `tzdata` package is added as a runtime dependency (DR-0004, proposed) because slim/Vercel images may lack system tz data.

**4. Team directory and org helpers (orgs module, AC6/AC7/AC9).** Final names: `orgs.service.list_team_members(db, ctx)` for the picker list and `orgs.service.get_team_member(db, ctx, user_id)` for validating one picked user (salesperson, follow-up assignee, project team).
```python
# app/modules/orgs/service.py
async def list_team_members(db, ctx) -> list[TeamMemberOut]                 # ctx.require(APP_ACCESS)
async def get_team_member(db, ctx, user_id: UUID) -> TeamMemberOut | None   # for validating pickers (salesperson, assignee, project team)
async def get_display_names(db, ctx, user_ids: Collection[UUID]) -> dict[UUID, str]   # any user id stored on this org's rows, incl. former members
async def get_org_timezone(db, ctx) -> ZoneInfo                              # settings["timezone"] if valid, else DEFAULT_ORG_TIMEZONE
async def org_today(db, ctx, *, now: datetime | None = None) -> date
# app/modules/auth/service.py (new, called only by orgs)
async def get_user_names(db, user_ids: Collection[UUID]) -> dict[UUID, str]
```
- `TeamMemberOut{id: UUID (membership id), user_id: UUID, name: str, role: Role}`. `name` is `users.name`, or "Unnamed teammate" when empty. **No email**, ever.
- Members = rows in `memberships` for `ctx.organization_id` whose role is one of owner, project_manager, field, office (client and sub roles are never "team"). Removed members have no membership row (S0-007 hard-deletes), so they drop out. Sorted by `lower(name), id`. No pagination (bounded by team size).
- Endpoint: `GET /api/v1/organizations/current/members` (orgs router, tag `orgs`), dependency `require_permission(Perm.APP_ACCESS)`, response `list[TeamMemberOut]`. Anonymous 401, non-member 404 (from `get_tenant_context`), Client/Sub 403.

### Tenancy registry and harness changes (AC5, AC7)
Turn `backend/tests/tenancy/registry.py` into an aggregator over a sections package, and extend the harness so the S1 shapes (create routes, nested paths, aggregates) can be registered without weakening it.
```
backend/tests/tenancy/sections/__init__.py
backend/tests/tenancy/sections/core.py     # every S0 entry moves here unchanged, plus the team route (below)
```
- `registry.py` auto-discovers every module in `sections/` (`pkgutil.iter_modules`), and concatenates each section's `RESOURCES: list[TenantResource]`, `GLOBAL_TABLES: dict[str, str]`, `GLOBAL_ROUTES: dict[str, str]`, `SCOPED_ROUTES: list[ScopedRoute]`. Duplicate keys across sections fail the coverage test. **A later ticket adds a new file `sections/<module>_<area>.py`; it never edits `registry.py` or another ticket's section.** Section files used in S1 (one file per ticket area, each exporting the four standard names): `contacts.py` (S1-002), `leads_core.py` (S1-003), `leads_activity.py` (S1-005), `leads_public_form.py` (S1-006), `leads_form_settings.py` (S1-007) (these replace the `LEADS_CORE`/`LEADS_ACTIVITY`/... named lists in the leads layout doc, with the same ownership), `projects_core.py`, `projects_people.py`, `projects_overview.py`, `files_core.py`, `files_folders.py`, `files_media.py`, `dashboard.py`.
- Harness extensions (`harness.py`, `registry.py` types):
  1. `create` may return `UUID` **or** `RecordRef(id: UUID, path_params: dict[str, UUID])`. Route templates are filled from `{"id": id, **path_params}`, so nested routes like `GET /api/v1/projects/{project_id}/files` can be registered as a resource op.
  2. For a `list` op whose template has path parameters, A's call with B's parent IDs may return **404** (as well as 200 with no B UUIDs). The positive control still requires A's own record in A's own list.
  3. `ScopedRoute(route: str, proof: str)`: a tenant route that is not a get/list/update/delete of one resource (create, complete, link, aggregate). Coverage accepts it only if `route_uses_tenant_context` is true and `proof` (a pytest node id such as `tests/files/test_files_isolation.py::test_upload_intent_foreign_project_404`) resolves to an existing test function (import + `getattr`). The proof test must show A's user acting on B's IDs gets 404 and B's rows are unchanged.
  4. Several `TenantResource` entries may share one table (e.g. `project` and `project_overview`).
  5. **Paginated lists:** the `list` check reads items from a top-level JSON array **or** from `body["items"]` (the `CursorPage` shape); at the service layer, from a sequence or from `.items`. The raw-text "no B UUIDs" check is unchanged.
  6. **Action routes:** `ApiOps.actions: tuple[ApiAction, ...]` and `ServiceOps.actions` likewise, where `ApiAction(route: str, body: Callable[[], dict[str, Any]] | None = None)`, e.g. `ApiAction("POST /api/v1/projects/{id}/status", lambda: {"status": "in_progress"})`, `ApiAction("POST /api/v1/lead-forms/{id}/rotate-key")`, `ApiAction("GET /api/v1/files/{id}/download-link")`. For each action the harness runs A's client on B's record (expects 404, B's row snapshot unchanged, B's UUIDs absent from the body) and a positive control on A's record (expects 2xx). Ids look like `project-action0-api`. Use actions for any `{id}`-addressed route; keep `ScopedRoute` for creates and aggregates that have no single target record.
- Team route entry in `sections/core.py`: the existing `memberships` resource gets `api=ApiOps(list="GET /api/v1/organizations/current/members")` (item `id` is the membership id, so the harness positive control works).
- Test conventions for S1 (put in `.github/CONTRIBUTING.md`): module fixtures and factories live in `tests/<module>/conftest.py` and `tests/<module>/factories.py`; nobody edits `tests/conftest.py` or `tests/factories.py` in S1.

### Frontend
**Navigation (AC1, AC8).** `src/app/nav.ts` exports `NAV_ITEMS: readonly NavItem[]` where `NavItem = {label; to; icon: LucideIcon; anyOf: readonly Perm[] | null}`:

| Label | to | anyOf |
|---|---|---|
| Dashboard | `/` | null (any builder user) |
| Leads | `/leads` | `leads.manage` |
| Contacts | `/contacts` | `contacts.manage` |
| Projects | `/projects` | `projects.view_all`, `projects.view_assigned` |

`components/layout/NavLinks.tsx` renders `NAV_ITEMS` filtered by `useAnyPermission` (desktop sidebar and mobile Sheet both use it; rows `min-h-11`). The DEV-only portal preview links stay. Module sub-navigation (e.g. Leads list/board/follow-ups/form settings) lives inside the module's own pages, not in `NAV_ITEMS`.

**Shared pieces (new):** `features/orgs/perms.ts` (`PERM` const object mirroring `core/permissions.Perm` values, `type Perm`); `useAnyPermission(...perms)` next to S0-007's `usePermission`; `components/RequirePermission.tsx` (`anyOf`, renders children or `NotAllowedPage`); `components/NotAllowedPage.tsx` ("You don't have access to this page", link home); `components/PlaceholderPage.tsx` (heading + "Coming soon in this sprint"); `components/EmptyState.tsx` (icon, title, text, optional action); `lib/money.ts` `formatMoney(value: string): string` (groups digits by string manipulation, never parses to a float; `"1234.50"` -> `"$1,234.50"`, `"-5.00"` -> `"-$5.00"`) and `moneyInputSchema` (Zod mirror of `MoneyInput`); all S1 screens use these (no per-feature formatters); `lib/pagination.ts`: `cursorPageParams` (`initialPageParam: undefined`, `getNextPageParam: (last: {next_cursor: string | null}) => last.next_cursor ?? undefined`) and `flattenPages<T>(data): T[]`, for `useInfiniteQuery` over any `CursorPage`; `components/LoadMoreButton.tsx`; **shadcn components added once here** (run in the `web` container): `badge`, `dialog`, `alert-dialog`, `textarea`, `checkbox`, `switch`, `skeleton`, `table`, `separator`, `dropdown-menu` and `label` if not already present (S0 added `button`, `input`, `card`, `sonner`, `sheet`, `alert`). Native `<select>` is the S1 picker pattern (no `cmdk`/combobox dependency). A ticket that needs another shadcn component adds it in its own PR (identical CLI output if two do); `features/team/useTeamMembers.ts` (query key `["org", orgId, "team"]`, `staleTime` 5 min) and `features/team/TeamMemberSelect.tsx` (native `<select>`, 44 px, props `{value: string | null; onChange; label; allowEmpty?}`), for S1-003/S1-005/S1-009 pickers.

**Routes (AC2, AC3).** Thin route files that render a feature component; the feature component is what later tickets replace.

| Route file | Renders (placeholder created here) | Later owner |
|---|---|---|
| `routes/_builder/leads/index.tsx` | `RequirePermission(leads.manage)` > `features/leads/LeadsPage.tsx` | leads track |
| `routes/_builder/contacts/index.tsx` | `RequirePermission(contacts.manage)` > `features/contacts/ContactsPage.tsx` | S1-002 |
| `routes/_builder/projects/index.tsx` | `RequirePermission(view_all, view_assigned)` > `features/projects/ProjectsPage.tsx` | S1-008 |
| `routes/_builder/projects/$projectId.tsx` (layout) | `RequirePermission(view_all, view_assigned)` > `features/projects/frame/ProjectFrame.tsx`: `<ProjectFrameHeader projectId/>`, tab bar from `projectTabs.ts`, `<Outlet/>` | frame: frozen; `ProjectFrameHeader.tsx`: S1-008; `projectTabs.ts`: later sprints append tabs |
| `routes/_builder/projects/$projectId/index.tsx` | Overview tab: `features/projects/overview/ProjectOverview.tsx` (`{projectId}`) | S1-008 stub, then S1-010 |
| `routes/_builder/projects/$projectId/files.tsx` | Files tab: `features/files/FilesTab.tsx` (`{projectId}`) | S1-011 (route search params too) |

- `projectTabs.ts`: `[{label: "Overview", to: "/projects/$projectId", exact: true}, {label: "Files", to: "/projects/$projectId/files"}]`. The tab bar is a horizontally scrollable row of links (`min-h-11`, `overflow-x-auto` inside the bar only, so the page has no horizontal scroll at 375 px).
- New public pages (S1-006's hosted form) are new route files outside `_builder` (no shell, no auth guard); nothing here needs to change for them.

### `vercel.json` headers (backend-dev; prepares per-ticket entries)
Split the S0-011 catch-all header rule into three entries so S1-006 and S1-013 each edit a different entry:
1. `{"source": "/(.*)", ...}`: the headers that apply everywhere: `Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `Permissions-Policy` (values unchanged).
2. `{"source": "/((?!f/).*)", ...}`: the **app policy**, `X-Frame-Options: DENY` and the S0-011 `Content-Security-Policy` unchanged. Only S1-013 may edit this entry in S1 (CSP, if the PDF viewer needs it).
3. No `/f/(.*)` entry yet: S1-006 adds its own entry (its CSP with `frame-ancestors *`, no `X-Frame-Options`). Since entry 2 excludes `/f/`, nothing needs to be overridden.

The `/api/(.*)` and `/assets/(.*)` cache entries stay as they are. Test: `tools/` or a backend test that parses `vercel.json` and checks entry 2's regex excludes `/f/x` and matches `/`, `/projects/1`, `/api/v1/x`.

### Ownership map and merge rules (for every S1 ticket)
- **Frozen after S1-001** (edit only through a new ticket): `main.py`, `app/modules/registry.py`, `app/jobs/registry.py`, `models_registry.py`, existing `core/*` files (S1-011 adds the new `core/storage.py`), `tests/tenancy/registry.py` and `harness.py`, `tests/conftest.py`, `tests/factories.py`, `nav.ts`, `NavLinks.tsx`, `ProjectFrame.tsx`, `lib/money.ts`, `lib/pagination.ts`. `vercel.json`: S1-006 adds entry 3, S1-013 may edit entry 2, nobody else in S1.
- **shadcn `components/ui/*`:** two branches adding the same component produce identical files; if they differ, keep the newer CLI output.
- **Generated files** (`frontend/src/api/schema.d.ts`, `frontend/src/routeTree.gen.ts`): never hand-merge. On conflict, take `main`'s version, then `make gen-api` and `docker compose run --rm web npm run build` (the router plugin regenerates the tree), and commit the result.
- **Alembic:** several S1 tickets add migrations in parallel. Before merging, rebase on `main`; if `alembic heads` shows two heads, set your migration's `down_revision` to `main`'s head (no merge revisions). The S0-004 single-head test enforces this.
- **Cross-module calls** only through the service functions named in each ticket's design; FKs to another module's table are declared by table name (`ForeignKey("projects.id")`), never by importing its model.

### Security and tenancy
- Team directory: tenant-scoped by `ctx.organization_id`, `app.access` required, response has no email or credential data; outsiders 404, Client/Sub 403.
- Placeholder screens hide by permission (UI only); every S1 endpoint enforces with `require_permission`/`require_any_permission` **and** `ctx.require` in its service.
- The public router mount has no CSRF and no tenant dependency by design; the harness forces each public route into `GLOBAL_ROUTES` with a reason.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | FE `NavLinks.test.tsx`: Owner sees 4 entries; Field sees Dashboard + Projects only; Office sees Dashboard, Contacts, Projects |
| AC2 | FE `placeholders.test.tsx`: each route renders its heading and "Coming soon in this sprint", no console errors (S0-005 setup fails on `console.error`); Field opening `/leads` and `/contacts` sees `NotAllowedPage` |
| AC3 | FE `projectFrame.test.tsx`: `/projects/<uuid>` shows tabs Overview and Files with Overview active; `/projects/<uuid>/files` shows the Files placeholder |
| AC4 | `tests/test_module_wiring.py`: OpenAPI `tags` contains contacts, leads, projects, files, dashboard; every `PUBLIC_V1_ROUTERS` route path starts with `/api/v1/public/` and has no CSRF dependency; `MODULE_JOBS` duplicate names raise; `models_registry` imports each module |
| AC5 | `tests/tenancy/test_registry_sections.py`: a fake extra section is discovered; duplicate keys across sections fail; `ScopedRoute` with a missing proof function fails; `RecordRef` path params fill templates; nested list 404 accepted; `{items: [...]}` list shape read; `ApiAction` leak caught by the self-test probe (a leaky `POST /probe/{id}/touch`) and the scoped variant passes; existing `test_registry_coverage.py` passes |
| shared helpers | `tests/core/test_money_input.py` (`"10"`, `"10.5"`, `"10.50"` OK; `10`, `10.5` JSON numbers, `"-1"`, `"1.005"`, `"1e3"`, 13 integer digits rejected with the messages above); `tests/core/test_pagination.py` (round trip, bad cursor 422); FE `money.test.ts`, `pagination.test.ts`; `vercel.json` header test |
| AC6 | `tests/orgs/test_team_directory.py::test_lists_members_sorted_without_email` (raw body has no `@`), `::test_excludes_client_and_sub_roles` |
| AC7 | `::test_client_and_sub_403`, `::test_non_member_404`, `::test_anonymous_401`; isolation via registry (`memberships-list-api`) |
| AC8 | FE `NavLinks.test.tsx` mobile Sheet contains the same entries with `min-h-11`; manual 375 px check recorded |
| AC9 | `::test_single_member_org`, `::test_removed_member_not_listed`; `tests/orgs/test_org_time.py` (fallback zone, invalid zone falls back, `org_today` across UTC midnight) |

### Risks and open questions
1. **Organization time zone** is needed by S1-005, S1-010, S1-013, S1-014 but no screen sets it. Default `America/New_York` until M1 org settings. Suggest PM adds "capture the browser time zone at organization creation" to a Sprint 1 or M1 ticket.
2. Aligned with `docs/architecture/sprint1-leads-contacts-layout.md` (public router slot, prefix-less module routers, `list_team_members`, merge rules). One correction to that doc: the leads registry is four section **files** (`leads_core.py`, `leads_activity.py`, `leads_public_form.py`, `leads_form_settings.py`) rather than four named lists in one file, and leads screens use `lib/money.ts` instead of a `features/leads/formatMoney.ts` copy.
3. S0-005..S0-010 are designed but not yet built; names here follow their designs and may need small renames at build time.

### Work split and order
1. backend-dev: module packages, `modules/registry.py`, `main.py`, jobs registry, `models_registry`, core helpers, orgs/auth service additions and endpoint, tenancy sections and harness extensions, tests. Then `make gen-api`-ready.
2. frontend-dev: `make gen-api`; nav, shared components, perms, team hook/select, routes and placeholders, tests.
3. Merge within day 1. **Can be built in parallel with:** nothing (every S1 ticket builds on it).

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev, 2026-12-12).** Built as designed, plus AC10-AC12 (org time zone), which the design predates. Committed as `35453c3` (originally `f30664b`, before the rebase onto main).

- **Module packages (AC4):** `app/modules/{contacts,leads,projects,files,dashboard}/` with `__init__`, `models` (docstring), `schemas`, `service`, `router` (`APIRouter(tags=[<module>])`, no prefix), `jobs` (`JOBS = {}`). Stubs: `leads/lead_forms/{__init__,public_router}.py` (tag `public`), `projects/router_{people,overview}.py`, `files/router_{folders,media}.py`, already included by their module router. `leads/router.py` is created here as an empty router (S1-003 owns it afterwards).
- **`app/modules/registry.py`:** `V1_MODULE_ROUTERS`, `PUBLIC_V1_ROUTERS`, `MODULE_TAGS`, `MODULE_JOBS` and `merge_jobs` (a duplicate name raises `RuntimeError` at import). `main.py`: `openapi_tags=MODULE_TAGS`; module routers go into the CSRF-protected `v1`; new `v1_public` (`/api/v1/public`, no CSRF, included before `v1`). `app/jobs/registry.py`: `JOBS = merge_jobs(AUTH_JOBS, MODULE_JOBS)`. `JobSpec` moved to `app/core/jobs.py` (re-exported from `app.jobs.registry`), so module `jobs.py` files don't import the registry that imports them. `models_registry.py` imports the five new modules.
- **Core helpers:** `core/money.MoneyInput` (string only, `^[0-9]{1,12}(\.[0-9]{1,2})?$`, ASCII digits, no rounding, the three messages from the design as `money_invalid` / `money_negative` / `money_too_precise`); `core/pagination.py` (`CursorPage[T]` with PEP 695 syntax, `encode_cursor`, `decode_cursor` -> `InvalidCursorError` code `invalid_cursor` (422), `CursorParam` max 500, `LimitParam` 1..100, `DEFAULT_LIMIT = 50`); `core/localtime.py` (`DEFAULT_ORG_TIMEZONE`, `valid_timezones`, `is_valid_timezone` (a pure set lookup, so user input never reaches the file system), `zone`, `local_date`, which rejects naive datetimes); `require_any_permission(*perms)` plus `TenantContext.has_any` / `require_any`. `tzdata` added to the runtime dependencies (DR-0004) and `uv.lock`.
- **Team directory (AC6, AC7, AC9):** `GET /api/v1/organizations/current/members` (`require_permission(APP_ACCESS)`, so Client and Sub get 403, non-members 404, anonymous 401). `orgs.service.list_team_members`, `get_team_member(db, ctx, user_id)` and `get_display_names` (requires app or portal access; names only); `auth.service.get_user_names`, imported lazily because `auth.service` imports `orgs.service`. Roles: owner, project_manager, field, office. Sorted by `(casefold(name), membership id)`. An empty name shows as "Unnamed teammate".
- **Org time zone (AC10-AC12):** stored in `organizations.settings["timezone"]`, the key the design names. `POST /organizations` takes an optional `timezone`; anything missing, wrong-typed or unknown stores `America/New_York`, and creation still succeeds. The `org.created` audit row records the zone. `CurrentOrganizationOut.timezone` is readable by every member. `PUT /api/v1/organizations/current/timezone` (`require_permission(ORG_MANAGE)`, Owner-only by default; the service checks again) locks the row (`FOR UPDATE`), keeps the other settings keys, writes audit `org.timezone_changed` `{from, to}` with IP and user agent, and does nothing (and writes no audit row) when the zone is unchanged. An invalid zone returns 422 `validation_error` with detail `{field: "body.timezone", code: "timezone_invalid"}`. `orgs.service.get_org_timezone(db, ctx) -> ZoneInfo` (falls back when the stored value is missing or unknown) and `org_today(db, ctx, *, now=None)`.
- **Migration** `20261212_60fe6178a92d_org_timezone_backfill.py` (generated with autogenerate, which found no schema diff, then filled in): a data step that sets `timezone = America/New_York` wherever `settings->>'timezone' IS NULL`. Downgrade is a deliberate no-op (it can't tell the default from an Owner's choice; older code ignores the key). Its `down_revision` is `a517af8c8781` and must be rebased onto main's head before merge.
- **Tenancy registry (AC5):** `tests/tenancy/spec.py` holds the types (`TenantResource`, `ServiceOps`/`ApiOps` with `actions`, `ApiAction`, `RecordRef`, `ScopedRoute`). `registry.py` auto-discovers `tests/tenancy/sections/*.py` and merges them; duplicates and missing names go into `SECTION_PROBLEMS`, which the coverage test asserts is empty. Every S0 entry moved unchanged to `sections/core.py`, which also gains `organization` service/API `update` (time zone) and `membership` service/API `list` (team). Harness extensions 1-6 are as designed: `RecordRef` template filling; a nested list may answer B's parent with 404 (a 200 must contain no B ids, parent ids included); list items are read from an array or `{items}`, and at the service layer from a sequence or `.items`; `ScopedRoute` must use the tenant context, and its `proof` must import and `getattr` to a test function; resources may share a table if they agree on the org and id columns; action cases are named `<name>-action<n>-<layer>`. Also new: a route that two resources' `ApiOps` both register is now a coverage problem. The positive control for an API list now looks for A's id among the item `id`s instead of anywhere in the raw text (stricter). `.github/CONTRIBUTING.md` is updated (sections, scoped routes, S1 module and test conventions).
- **Changed S0 assertions (behavior change from AC10/AC11, not weakened):** `test_create_org.py` now expects `settings == {"timezone": "America/New_York"}` and the request fields `{name, timezone}`; `test_activate.py::test_current_org_shape` now includes `timezone`. Two self-test expected messages now mention `SCOPED_ROUTES`.
- **Deviation 1 (time-zone storage and migration):** the design said "no migration" and "not set anywhere yet". AC10/AC11 (added after the design) require storing the zone at creation, a backfill and a change endpoint, so the zone lives in the design's `settings["timezone"]` key, with an add-only data migration and no new column. No new table.
- **Deviation 2 (`vercel.json` header split):** not done. S0-011 is deferred and `vercel.json` has no header rules on main, so there is nothing to split. S1-006 and S1-013 should add their entries when S0-011 lands, or S0-011 should create the three-entry layout.
- **Deviation 3 (small additions):** `TenantContext.require_any`, `InvalidCursorError`, `merge_jobs`, `get_display_names`, and `get_org_timezone` require app or portal access (the design gave no permission rule for these helpers).
- **Local only (not committed):** a worktree-local `.env.compose-local.yml` and `COMPOSE_FILE` in `.env` tag the API image `builders-api:hb-s1001`, so this worktree's `tzdata` rebuild doesn't replace another worktree's image.

**Frontend (frontend-dev, 2026-12-12).** Built as designed, plus the AC10/AC11 screens. Committed as `127fcb2` (originally `54e751d`, before the rebase onto main).

- **API client:** `make gen-api` regenerated `schema.d.ts` (`orgs_list_team_members`, `orgs_update_timezone`, `CreateOrganizationRequest.timezone`, `CurrentOrganizationOut.timezone`, `TeamMemberOut`). `check:api` reports it is up to date. `routeTree.gen.ts` was regenerated by the router plugin (`vite build`); neither file was hand-edited.
- **Navigation (AC1, AC8):** `src/app/nav.ts` holds `NAV_ITEMS` (Dashboard `/`, Leads, Contacts, Projects, with the `anyOf` from the design) and `SETTINGS_NAV_ITEMS` (Company). `NavLinks.tsx` renders both, filtered through `hasAnyPermission`, in the desktop sidebar and the mobile sheet (rows `min-h-11`, with icons); the DEV-only portal preview links stay.
- **Permissions:** `features/orgs/perms.ts` holds `PERM` (typed against the existing `Permission` union, so a typo fails typecheck), `type Perm` and `hasAnyPermission`. `features/orgs/hooks.ts` gains `usePermissions()` and `useAnyPermission(...perms)`; `usePermission` now uses the same helper.
- **Shared components:** `RequirePermission` (`anyOf`, non-empty tuple), `NotAllowedPage` ("You don't have access to this page", a link to the dashboard, rendered inside the shell), `PlaceholderPage` (heading plus "Coming soon in this sprint"; `level={2}` for tabs), `EmptyState`, `LoadMoreButton`. `lib/money.ts` provides `formatMoney` (string-only grouping; anything that isn't a plain decimal with at most 2 places comes back unchanged), `moneyInputSchema` (a Zod mirror of `MoneyInput` with the same three messages), `moneyInputError` and `moneyMessage(code)`. `lib/pagination.ts` provides `cursorPageParams`, `flattenPages` and `CursorPageShape`.
- **shadcn components:** `badge`, `dialog`, `alert-dialog`, `textarea`, `checkbox`, `switch`, `skeleton`, `table` and `separator` were added with the CLI in the `web` container (`label` and `dropdown-menu` already existed). **CLI defect, fixed by hand:** the current CLI writes `import { cn } from "cn"` and adds an unrelated npm package named `cn`. I pointed the imports back to `@/lib/utils` and uninstalled `cn`. The new components import the unified `radix-ui` package, which is now a dependency. Later tickets that run the CLI must make the same fix; otherwise keep these files.
- **Team directory:** `features/team/useTeamMembers.ts` (query key `["org", orgId, "team"]`, `staleTime` 5 min, `X-Organization-Id` header) and `TeamMemberSelect.tsx` (native `<select>`, `h-11`, value = `user_id`, props `{value, onChange, label, allowEmpty?, emptyLabel?, id?, error?, disabled?}`). The select handles loading (disabled, "Loading team…"), errors (an alert with a retry button), an empty team ("No teammates yet.") and a stored user who has left the team (shown as "Former teammate", so saving never drops the value).
- **Routes and placeholders (AC2, AC3):** the route files from the design table. Each is thin and wraps its feature component in `RequirePermission`: `features/leads/LeadsPage`, `features/contacts/ContactsPage`, `features/projects/ProjectsPage`, `features/projects/frame/{ProjectFrame,ProjectFrameHeader,projectTabs}`, `features/projects/overview/ProjectOverview` and `features/files/FilesTab`. The tab bar is a `<nav aria-label="Project sections">` whose list scrolls sideways on its own (`overflow-x-auto`); its links are `min-h-11` and the active one gets `aria-current="page"`.
- **Org time zone (AC10, AC11):**
  - `useCreateOrganization` sends `timezone` from `Intl.DateTimeFormat().resolvedOptions().timeZone`. If the browser reports no zone, or reading it throws, the field is left out and the server stores its default.
  - New route `/settings/company` (`features/orgs/CompanySettingsPage.tsx`), open to every builder user. With `org.manage` it shows `TimeZoneForm`: a search box narrows a native `<select>` of `Intl.supportedValuesOf("timeZone")` plus `UTC`, labelled with the current GMT offset. The current choice always stays in the list, and a stored zone this browser doesn't list (an alias) is still selectable. Save is disabled until the value changes and while saving.
  - On success the response replaces the `["org", orgId, "current"]` cache and a "Time zone saved." toast shows.
  - Errors: a 422 on `body.timezone` shows "Choose a time zone from the list." inline (`aria-invalid`, `aria-describedby`, focus moves to the select), never the raw text. A 403 shows "Only the company owner can change the time zone." and refreshes the current org. A 429 shows the wait time. Anything else, including an empty-body 5xx, shows "We couldn't save the time zone. Please try again.", and no success toast appears.
  - Without `org.manage`, the zone is shown read-only with "Only the company owner can change this."
- **Deviation 1 (Dashboard label):** AC1 names the entry "Dashboard", so the nav label and the `/` heading changed from "Home" to "Dashboard". The 20 test assertions that looked for the "Home" heading or link (unit tests and `e2e/tests/signup-create-org.spec.ts`) were renamed. This is a rename, not a weakened check.
- **Deviation 2 (Company link placement):** the design's `NAV_ITEMS` predates AC11. "Company" sits in a separate "Settings" group under the four areas, so the main-area list still matches AC1 exactly (a Field user sees Dashboard and Projects there).
- **Deviation 3 (test helpers):** `test/orgs.ts` gains `ROLE_PERMISSIONS` (mirrors `DEFAULT_ROLE_PERMISSIONS`) and `signedInAs(role, timezone?)`. `test/render.tsx` and `currentOrg()` now include `timezone` (a required field). New `test/timezone.ts` provides `stubBrowserTimeZone`.
- **Not built:** an org-local date display helper. The design assigns none to the frontend, and no S1-001 screen shows dates. S1-005, S1-010 and S1-014 get "today" from the server (AC12).

**Review round 1 fixes (backend-dev, 2026-12-12).** Backend, tests and docs only. No frontend, endpoint, schema or migration changes. Committed as `875c653` (originally `4eca91a`, before the rebase onto main).
- **B1 (nested mixed-parent IDOR):** `tests/tenancy/harness.py` `_api_by_id_isolation` (used by API get, update, delete and actions) keeps the existing B-on-B negative case, then calls the route with **every mix of A's and B's path values** for templates with two or more parameters that differ between the orgs (new `_mixed_path_values` and `_record_values`). Examples: A's `parent_id` with B's `id`, and B's `parent_id` with A's `id`; with three parameters, all six mixes. Each mix must be a 404 `not_found` that echoes no B id, and B's row must be unchanged after it. Messages name the mix, e.g. "the mixed-organization path (parent_id from A, id from B) must be 404 for A, got 200". This is generic over parameter names, so it also covers templates whose record id isn't a path parameter (S1-009's `/projects/{project_id}/team/{user_id}`). Single-parameter and `id_header` routes are unchanged. No existing check was weakened. The plain B case and the positive control run exactly as before, and the existing self-test messages still match. Self-tests in `test_registry_sections.py` add routes mounted only on the isolation world's app: `mixed` (checks A's parent, then loads the child by id alone; a GET, a 200-returning mutation, and a mutation that commits by id and *then* answers 404), and `reverse` (scopes the child to the org but ignores the parent in the path). Each one now raises `IsolationViolation`, the leak is shown to be real (A gets B's row and B's `organization_id`; B's row was written), and the scoped nested route still passes. A unit test covers the mix generator: no mixes for one parameter, two for two parameters, six for three, and a value both orgs share is never varied. Docs: `harness.py` and `spec.py` docstrings, `.github/CONTRIBUTING.md` (look the child up under the parent and org, never by id alone).
- **B2 (flaky concurrency test):** `tests/orgs/test_org_time.py::test_concurrent_changes_serialize_and_audit_the_true_previous_zone` no longer sorts by `created_at` (the transaction start time). It rebuilds the chain from the `from`/`to` metadata: exactly one row starts from `America/New_York` (two would mean a lost update), the other row's `from` equals the first row's `to`, its `to` is the stored zone, and the two targets are Tokyo and Paris. The service is unchanged.
- **A1 (`get_display_names` org-scoped):** `orgs.service.get_display_names(db, ctx, user_ids)` (same signature) now returns a name only for a user tied to `ctx.organization_id`: a current membership of any role, or, for the remaining ids, a user this org's audit trail names, either as the actor of one of its rows or as the user in a `membership.removed` row. The audit part is the new `audit.service.users_seen_in_organization(db, organization_id, user_ids)`, so orgs never reads the audit model (layering). Its query runs only when some ids aren't current members.
  - **Deviation:** the orchestrator asked for "a membership in ctx's org" only. Memberships are hard-deleted on removal, so that rule alone would drop former members' names. That breaks AC9 (`test_removed_member_not_listed`) and the S1-003, S1-005 and S1-009 designs, which rely on former members still resolving. The audit tie keeps those names working and still hides every user the org never had. This is the reviewer's suggested option.
  - Tests: `tests/orgs/test_team_directory.py::test_display_names_are_org_scoped` and `::test_display_names_of_member_removed_from_another_org_stay_hidden`.
- **A3:** the `app/core/pagination.py` module docstring states that cursor values are sort bounds inside org-scoped queries only, never lookup ids. Also added as a line in CONTRIBUTING's Sprint 1 conventions, together with the `get_display_names` rule.
- **A4:** added a "Follow-up from S1-001" line to the Build notes of `docs/tickets/S0-011-vercel-deployment-previews-staging.md` describing the three-entry header layout. Its status is unchanged.
- **A2, A5, A6:** left as noted in the review (A2 needs a migration in a later ticket; A5 is a later frontend chore; A6 is a reviewer-checklist item).
- **Note:** the reviewer's probe file (`test_mixed_parent_probe.py`) was no longer in the scratch directory, so the self-test routes were rebuilt from the review's description: "checks `parent_id` against `ctx.organization_id`, then `select(probe).where(probe.c.id == id)`".

**Rebase onto main (orchestrator, 2026-12-12).** Rebased the three commits from `e29036c` onto `main` @ `d778344` (S0-008 Google sign-in plus its docs commit). Conflict resolutions:
- `tests/tenancy/registry.py`: kept S1-001's section loader; S0-008's entries moved into `tests/tenancy/sections/core.py` (`auth_identities` in `GLOBAL_TABLES`; the six `oidc`/`sign-in-methods`/`identities`/`password` routes in `GLOBAL_ROUTES`; the updated `/auth/config` reason). The coverage tests stay fail-closed (unchanged code; they pass with the new routes and table registered once).
- `app/modules/auth/service.py`: both kept (S0-008's `_lock_user_row` / `_current_password_hash` and locking, S1-001's `get_user_names`). `app/main.py`: both kept (`auth_identity_router` plus the module registry routers).
- `frontend/src/components/layout/NavLinks.tsx`: S1-001's data-driven nav; S0-008's "Account settings" link is now an entry in `SETTINGS_NAV_ITEMS` (`app/nav.ts`, every user). `schema.d.ts` and `routeTree.gen.ts` taken from main, then regenerated (`npm run gen:api`; the dev server rebuilt the route tree).
- Alembic: `60fe6178a92d` (org time zone backfill) now revises `8a94a792477f` (auth_identities); `tests/orgs/test_org_time.py` downgrades to `8a94a792477f` before re-running the backfill.
- Review-2 advisories: A1 invariant documented in the `audit.service.record` and `users_seen_in_organization` docstrings; A4 Build notes corrected (the "Nothing committed" lines now name the commits). A2 and A3 stay open as accepted follow-ups.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (backend-dev, 2026-12-12), all run in Docker from the worktree:**
- `ruff check .`: all checks passed. `ruff format --check .`: 163 files already formatted.
- `mypy app`: no issues in 85 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 12 source files.
- `pytest`: **699 passed, 1 skipped**. The skip is `test_tenant_action_isolation`, whose parameter set stays empty until a ticket registers an action route. Before this ticket: 505 passed.
- Tenancy suite: new cases `organization-update-service`, `organization-update-api`, `membership-list-service` and `membership-list-api` all pass, as does `test_sections_merge_without_duplicates`.
- `alembic heads` shows a single head, `60fe6178a92d`. On the dev DB, `alembic upgrade head`, then `downgrade -1` (to `a517af8c8781`), then `upgrade head` all succeed. `test_migrations.py` (base to head round trip) passes. `test_org_time.py::test_backfill_migration_sets_default_only_where_missing` runs the real data step.

| AC | Tests |
|---|---|
| AC4 | `tests/test_module_wiring.py` (14): OpenAPI tags, router tags with no prefix, unique operation ids, package layout, `models_registry` imports, sub-router stubs, public route under `/api/v1/public` with no CSRF or tenant dependency (served without a CSRF token), duplicate job names raise, merged job registry |
| AC5 | `tests/tenancy/test_registry_sections.py` (27): section discovery, duplicates across sections, missing names, `RecordRef` nested templates, nested list 404 accepted or leak caught, `{items}` pages (API and service), scoped and leaky `ApiAction` and service actions, `ScopedRoute` proof and tenant checks, two resources on one route, shared tables; `test_registry_coverage.py` |
| AC6 | `tests/orgs/test_team_directory.py::test_lists_members_sorted_without_email`, `::test_excludes_client_and_sub_roles`, `::test_get_team_member_returns_one` |
| AC7 | `::test_client_and_sub_403` (API and service), `::test_non_member_404`, `::test_anonymous_401`, `::test_other_org_members_never_listed`, `::test_bad_org_header_is_404_not_500`; isolation case `membership-list-api` |
| AC9 | `::test_single_member_org`, `::test_removed_member_not_listed`, `::test_display_names_empty_and_unnamed` |
| AC10 | `tests/orgs/test_org_time.py::test_create_stores_browser_zone`, `::test_create_falls_back_to_default_zone` (15 bad inputs), `::test_create_without_zone_field`, `::test_create_audit_records_zone`, `::test_backfill_migration_sets_default_only_where_missing` |
| AC11 | `::test_owner_changes_zone_and_it_is_audited`, `::test_same_zone_is_a_no_op_without_audit`, `::test_other_settings_keys_are_kept`, `::test_invalid_zone_is_a_field_error`, `::test_wrong_types_are_422`, `::test_service_rejects_invalid_zone`, `::test_non_owner_roles_get_403_but_can_read` (PM, Office, Field, Client, Sub), `::test_another_orgs_zone_cannot_be_read_or_changed`, `::test_anonymous_401`, `::test_change_requires_csrf`, `::test_concurrent_changes_serialize_and_audit_the_true_previous_zone`; isolation cases `organization-update-*` |
| AC12 | `::test_same_instant_gives_different_local_dates`, `::test_org_today_across_utc_midnight`, `::test_org_today_defaults_to_now`, `::test_missing_or_unknown_stored_zone_falls_back`, `::test_portal_members_can_read_zone_but_need_membership`; `tests/core/test_localtime.py` |
| Shared helpers | `tests/core/test_money_input.py` (also through a real route), `tests/core/test_pagination.py` (round trip, bad cursors, 422 through a route, OpenAPI page name), `tests/core/test_permissions_any.py` |

**Frontend (frontend-dev, 2026-12-12), all run in Docker from the worktree:**
- `npm test`: **276 passed** in 32 files (before this ticket: 180 in 25 files).
- `npm run lint`: clean with `--max-warnings=0`. `npm run typecheck`: clean. `npm run format:check`: clean.
- `npm run check:api`: "API client is up to date".
- `pytest -q` (backend, re-run once): 699 passed, 1 skipped.
- Playwright (`docker compose --profile e2e run --rm playwright`): 4 passed (2 specs × desktop and mobile-chromium at 375 px). The first run against a cold dev server timed out on first page loads (including the existing spec's sign-up heading), so `sprint1-shell.spec.ts` sets a 60 s test timeout. The second run passed. e2e typecheck is clean.
- 375 px: checked in the `mobile-chromium` project, not by hand. `/settings/company`, `/leads`, `/contacts`, `/projects`, `/projects/<id>` and `/projects/<id>/files` have `scrollWidth - clientWidth <= 0`. All five mobile-sheet links measure at least 44 px tall.

| AC | Tests |
|---|---|
| AC1 | `components/layout/NavLinks.test.tsx`: Owner and PM see the 4 areas; Office sees Dashboard, Contacts, Projects; Field sees Dashboard, Projects; `projects.view_assigned` alone shows Projects; `NAV_ITEMS` order and addresses; active entry has `aria-current`; Company link for every role |
| AC2 | `app/placeholders.test.tsx`: `/leads`, `/contacts`, `/projects` show the h1 and "Coming soon in this sprint" (the setup fails on any console error); Field on `/leads` and `/contacts`, and Office on `/leads`, see `NotAllowedPage`; no project permission blocks `/projects/<id>` (no tab bar); Field can open `/projects` |
| AC3 | `features/projects/frame/projectFrame.test.tsx`: `/projects/<id>` shows Overview then Files, Overview active, Overview placeholder; `/projects/<id>/files` shows the Files placeholder with Files active; clicking a tab switches the content inside the frame; `PROJECT_TABS` contents |
| AC6 (frontend) | `features/team/TeamMemberSelect.test.tsx`: hook key `["org", orgId, "team"]` and org header; an empty-body 502 is an error; options read "name (role)" and the value is `user_id`; empty choice reports null; a former teammate stays selected; loading, error with retry, and empty states |
| AC8 | `NavLinks.test.tsx`: the mobile sheet has the same entries, all `min-h-11`; navigating from the sheet closes it. `projectFrame.test.tsx`: tabs are `min-h-11` and only the tab list scrolls sideways. `e2e/tests/sprint1-shell.spec.ts`: 375 px with no overflow and 44 px links |
| AC10 | `features/orgs/CreateCompanyForm.test.tsx`: sends `America/Chicago` and `Europe/Berlin` from a stubbed browser zone; leaves `timezone` out when the browser reports none or Intl throws, and creation still succeeds. e2e: a browser in `America/Chicago` creates a company whose settings show `America/Chicago` |
| AC11 | `features/orgs/CompanySettings.test.tsx`: Owner sees the current zone, and Save is disabled until it changes; the list holds 300+ IANA zones including UTC; search narrows the list but keeps the current choice, with a count and a no-match message; save sends the PUT with the org and CSRF headers, shows a toast and updates the cache; a 422 `timezone_invalid` shows plain inline text with focus and `aria-invalid`; 403, 500 and empty-body 502 show alerts and never call `toast.success`; 429 shows the wait time; an alias zone stays selectable; PM, Office and Field see read-only text and no select or Save. e2e: the Owner saves `America/Denver`, and it persists across a reload |
| Shared helpers | `lib/money.test.ts` (formatting incl. negatives, -0.00, 16+ digit amounts and pass-through of invalid input; `moneyInputSchema` accepts and rejects exactly like `MoneyInput`, with the same messages; JSON numbers rejected; code mapping); `lib/pagination.test.ts`; `app/placeholders.test.tsx` (`EmptyState`, `LoadMoreButton`) |

**Review round 1 fixes (backend-dev, 2026-12-12), all run in Docker from the worktree (compose project `hb-s1001`), mirroring `.github/workflows/ci.yml`:**
- `ruff check .`: all checks passed. `ruff format --check .`: 163 files already formatted.
- `mypy app`: no issues in 85 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 12 source files.
- `pytest` (full): **707 passed, 1 skipped** (was 699; +6 harness self-tests, +2 display-name tests). The skip is the same empty `test_tenant_action_isolation` parametrization. `pytest tests/tenancy`: 110 passed, 1 skipped. `pytest tests/orgs`: 112 passed.
- B2 stability: `test_concurrent_changes_serialize_and_audit_the_true_previous_zone` repeated **20 times** in one `api` container: **20 passed, 0 failed** (before the fix the reviewer saw 3 failures in 15 runs).
- Frontend (unchanged): `npm test` **276 passed** in 32 files; `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run check:api` reports "API client is up to date".
- No migration changes (single head `60fe6178a92d`, as before).

| Finding | Tests |
|---|---|
| B1 | `tests/tenancy/test_registry_sections.py::test_mixed_parent_idor_is_caught`, `::test_mixed_parent_mutation_is_caught`, `::test_mixed_parent_write_behind_a_404_is_caught`, `::test_reverse_mix_is_caught`, `::test_scoped_nested_route_passes_the_mixed_cases`, `::test_mixed_path_values_cover_every_mix`; the existing `::test_record_ref_fills_nested_templates` and the whole isolation suite still pass |
| B2 | `tests/orgs/test_org_time.py::test_concurrent_changes_serialize_and_audit_the_true_previous_zone` (20/20) |
| A1 | `tests/orgs/test_team_directory.py::test_display_names_are_org_scoped`, `::test_display_names_of_member_removed_from_another_org_stay_hidden`, and the existing `::test_removed_member_not_listed` (a former member's name still resolves) |

**Rebase onto main (orchestrator, 2026-12-12), all in Docker from the worktree (compose project `hb-s1001`, `api` image rebuilt for authlib), mirroring `.github/workflows/ci.yml`:**
- `ruff check .` clean; `ruff format --check .` 177 files formatted; `mypy app` clean (88 files); `mypy --explicit-package-bases -p tests.tenancy` clean (12 files).
- `pytest` (full): **853 passed, 1 skipped** (707 S1-001 + S0-008's suite; same empty action parametrization skip).
- Alembic: single head `60fe6178a92d`; `upgrade head`, `downgrade -1`, `upgrade head` clean on the dev database.
- Web: `npm test` **332 passed** in 35 files; `lint`, `typecheck`, `format:check` clean; `check:api` "API client is up to date".
- E2E: `lint-e2e` (typecheck) clean; `docker compose --profile e2e run --rm playwright` (rate-limit keys cleared first): **4 passed** (sign-up/create-org and the Sprint 1 shell, desktop and mobile Chromium).

---

## Review
*(code-reviewer)*

**code-reviewer, round 1 (2026-12-12): CHANGES REQUESTED.** Full review: [docs/reviews/S1-001-review-1.md](../reviews/S1-001-review-1.md). 2 blocking, 6 advisory.
- **B1:** `tests/tenancy/harness.py:702-713`: nested by-id isolation fills every path parameter from B's `RecordRef`, so a route that checks the parent but loads the child by `id` alone (A's parent + B's id) passes the harness. A read-only probe confirmed a 200 with B's row while `assert_api_isolation` passed. Fix: add the mixed-parent negative case plus a leaky self-test (the harness is frozen after this ticket).
- **B2:** `tests/orgs/test_org_time.py:386-397`: the race test sorts audit rows by `created_at` (transaction start), so it flaked 3 out of 15 times. Fix: rebuild the chain from the `from`/`to` metadata.
- Verified sound: the coverage harness is otherwise still fail-closed (stricter list positive control); team-directory scoping and permissions; Owner-only, locked, audited time-zone change; the backward-compatible data migration; `MoneyInput`/`formatMoney` (strings only, no rounding); `invalid_cursor` 422; no stray `cn` package. All four deviations are acceptable. Checks: backend 699 passed / 1 skipped, ruff, mypy and single Alembic head clean; web 276 passed, lint and typecheck clean.

**code-reviewer, round 2 (2026-12-12): APPROVE.** Full review: [docs/reviews/S1-001-review-2.md](../reviews/S1-001-review-2.md). 0 blocking, 4 advisory.
- B1 fixed: nested by-id routes (get, update, delete, actions) are now also called with every A/B mix of the path values, and each mix must be a 404 with no B ids echoed and B's row unchanged. The four leaky self-tests fail when the check is disabled (mutation probe in a read-only scratch copy). No existing check was weakened.
- B2 fixed: the race test rebuilds the chain from `from`/`to`, and passed 20 out of 20 runs in Docker.
- The A1 deviation is sound: names resolve only for current members or for users this org's own audit trail names. Every org-scoped audit row names the acting member, and `membership.removed` takes its user from an org-scoped membership, so the tie can't be forged today (advisory: document that invariant).
- Advisories: document the audit-actor invariant; optionally check that A's row is unchanged on reverse mixes; keep an eye on the cost of the audit fallback query; "Nothing committed" in the Build notes is stale.
- Checks: ruff, format, mypy (app and tests.tenancy) clean; `pytest` 707 passed, 1 skipped.
