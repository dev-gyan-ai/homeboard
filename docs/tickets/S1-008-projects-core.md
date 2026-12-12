# S1-008: Projects: create, edit, list and access

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M3 Projects |
| Size | M |
| Dependencies | S1-001 |
| Branch | `ticket/S1-008-projects-core` |

---

## User story
As a **project manager**, I want **to create a project with its address, contract details and dates and to see all my projects in a list**, so that **every job has one home that the schedule, files, logs and invoices can attach to**.

## Context
MVP spec M3 fields: name, number, address, clients, team members, contract type (fixed price or cost-plus), contract value, start date and projected completion, status (Pre-construction, In progress, Warranty, Closed). This ticket delivers the project record, the list and who may see which project (spec §4: Field sees assigned projects only). Team and client assignment screens are S1-009; the dashboard is S1-010; files are S1-011 onward. Converting a lead to a project is Sprint 3. In this sprint a project is created manually. The contract value is a financial figure: Field users never see it, and clients never see budgets (portal arrives in Sprint 5).

## Acceptance criteria
- [ ] AC1: Given a user with `projects.manage`, when they create a project with a name (required), optional project number, address (street, city, state, postal code), contract type (Fixed price or Cost-plus), contract value, start date and projected completion date, then the project is saved with status Pre-construction and appears in the project list.
- [ ] AC2: Project number: when left blank, the next number for the organization is assigned automatically (for example `P-0001`, then `P-0002`), and two simultaneous creations never get the same number. A number typed by the user must be unique within the organization (422 naming the field if not); the same number may exist in another organization.
- [ ] AC3: Money and dates: contract value has at most 2 decimal places, is not negative, is stored as `NUMERIC(14,2)` and returned as a string with 2 decimals; a projected completion date earlier than the start date is rejected with a field error; a name over 120 characters or empty is rejected.
- [ ] AC4: Contract value changes (set, edit) write an audit-log entry with the old and new values and the actor, because it is a financial figure.
- [ ] AC5: Given projects in several statuses, when the user opens the list, then it shows name, number, address, status and (to roles allowed to see money) contract value; it can filter by status (default: not Closed) and search by name, number or address, with pagination. An "Open in maps" link on the address opens the address in a map service (no embedded map in this ticket).
- [ ] AC6: Status can be changed to any of Pre-construction, In progress, Warranty, Closed by users with `projects.manage`; each change is recorded with who and when. Closed projects are hidden from the default list but remain readable.
- [ ] AC7: Archiving a project removes it from lists but is a soft delete; nothing is hard-deleted.
- [ ] AC8: Access rules: Owner, Office and Project Manager see all projects (`projects.view_all`); a Field user sees only projects they are a team member of (`projects.view_assigned`) and the creator of a project is added to its team automatically; opening a project the user cannot see returns 404 (not 403). Only Owner and Project Manager can create, edit, change status or archive; Office, Field get 403 on those actions.
- [ ] AC9: Field users never receive the contract value, contract type's amount or any other financial field: the field is absent from the API response and the screen for roles without `financials.view`.
- [ ] AC10: Tenancy: another organization cannot list, read, update, change status or archive these projects (404). The new tables (project, project team membership) are registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC11: Other S1 tickets can fetch a project the current user may see, and check that the user can see it, through a projects service interface (used by files and the dashboard).
- [ ] AC12: Mobile: the list becomes cards at 375 px, the create form is a single column with 44 px targets, and date inputs use the phone's native pickers.
- [ ] AC13: Empty state: with no projects the list shows "Create your first project"; for a Field user with no assignments it says "You haven't been added to any projects yet."

## Out of scope
- Assigning or changing team members and clients (S1-009).
- Job dashboard content (S1-010), files (S1-011 onward).
- Convert lead to project (Sprint 3), project templates, project copy.
- Embedded map and geocoding, project photo or cover image.
- Plan-based project limits (Sprint 6 billing).

## Dependencies
- **Depends on:** S1-001 (module wiring, project detail frame, team directory).
- **Blocks:** S1-009, S1-010, S1-011 (files need a project to attach to), S1-014.
- **Can be built in parallel with:** S1-002, S1-003 and the leads track; S1-011 can start once the projects service interface (AC11) is agreed in the design. It owns only the projects module and the project list/create/edit screens plus the Overview tab frame from S1-001.

---

## Technical approach
*(cto-architect)*

Builds on the S1-001 contract (module `app/modules/projects/`, `core/pagination.py`, `require_any_permission`, tenancy sections, project frame).

### Data (one add-only migration `…_projects`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `projects` | `id` (uuid7), `organization_id UUID NOT NULL FK organizations`, `number varchar(20) NOT NULL`, `name varchar(120) NOT NULL`, `street varchar(200) NULL`, `city varchar(100) NULL`, `state varchar(50) NULL`, `postal_code varchar(20) NULL`, `contract_type varchar(20) NULL` CHECK in (`fixed_price`,`cost_plus`), `contract_value NUMERIC(14,2) NULL` CHECK `>= 0`, `start_date date NULL`, `projected_completion_date date NULL`, `status varchar(20) NOT NULL default 'pre_construction'` CHECK in (`pre_construction`,`in_progress`,`warranty`,`closed`), `status_changed_at timestamptz NOT NULL default now()`, `status_changed_by_user_id UUID NULL`, `created_by_user_id UUID NOT NULL`, `updated_by_user_id UUID NULL`, `search_text text GENERATED ALWAYS AS (lower(name || ' ' || number || ' ' || coalesce(street,'') || ' ' || coalesce(city,'') || ' ' || coalesce(state,'') || ' ' || coalesce(postal_code,''))) STORED`, timestamps, `deleted_at NULL` (archive) | CHECK `projected_completion_date >= start_date` (when both set); `uq` unique index `(organization_id, lower(number))` (archived rows included, so a number is never reused); `ix (organization_id, status, deleted_at)`; GIN `gin_trgm_ops` on `search_text` |
| `project_team_members` | `id`, `organization_id`, `project_id UUID NOT NULL FK projects`, `user_id UUID NOT NULL FK users`, `added_by_user_id UUID NULL`, `created_at` | unique `(organization_id, project_id, user_id)`; `ix (organization_id, user_id)` (Field visibility lookups) |
| `project_number_sequences` | `organization_id UUID PK FK organizations`, `last_value int NOT NULL` | PK is led by `organization_id` |

- Spec §6 has one polymorphic `ProjectMember` table. We split it into `project_team_members` (here) and `project_clients` (S1-009, FK to contacts): two simple FKs instead of a nullable either/or pair, and S1-008 doesn't wait for the contacts table. Subs get their own link in M14.
- `lead_id` is deferred to Sprint 3 (lead to project conversion) to avoid a cross-track FK now.

### Backend (`app/modules/projects/`: `models.py`, `schemas.py`, `service.py`, `router.py`; plus stubs `service_people.py`)
**Schemas.**
- `Address{street, city, state, postal_code}` (all optional, trimmed, max lengths as columns).
- `ProjectCreate{name: str 1..120 trimmed, number: str | None (1..20, trimmed, pattern [A-Za-z0-9-_/. ]), address: Address | None, contract_type: ContractType | None, contract_value: MoneyInput | None (S1-001 strict input type: string only, ≤ 2 decimals, not negative), start_date: date | None, projected_completion_date: date | None}`; model validator: completion before start gives the field error on `projected_completion_date`.
- `ProjectUpdate`: same fields, all optional (PATCH semantics with `exclude_unset`); `number` change allowed with the same uniqueness rule.
- `ProjectStatusChange{status: ProjectStatus}`.
- `ProjectOut{id, number, name, address: Address, contract_type, contract_value: Money | None (omitted when not allowed, see below), start_date, projected_completion_date, status, status_changed_at, created_at, people: ProjectPeopleSummary}`; `ProjectPeopleSummary{team: list[PersonRef{id, name}], client_names: list[str]}` (filled by the `service_people` hook below); `ProjectPage(CursorPage[ProjectOut])`.
- **Financial field (AC9):** `contract_value` is set on the model only when `ctx.has(Perm.FINANCIALS_VIEW)`; routes returning `ProjectOut` use `response_model_exclude_unset=True`, so the key is **absent** for Field. Every other field is always set explicitly.

**Service (public interface for other modules, AC11):**
```python
async def create_project(db, ctx, data: ProjectCreate) -> ProjectOut                    # PROJECTS_MANAGE
async def update_project(db, ctx, project_id, data: ProjectUpdate) -> ProjectOut        # PROJECTS_MANAGE
async def change_status(db, ctx, project_id, status: ProjectStatus) -> ProjectOut       # PROJECTS_MANAGE
async def archive_project(db, ctx, project_id) -> None                                  # PROJECTS_MANAGE, sets deleted_at
async def get_project(db, ctx, project_id) -> ProjectOut                                # visible or NotFoundError
async def list_projects(db, ctx, *, statuses: set[ProjectStatus] | None, q: str | None, cursor, limit) -> ProjectPage
# used by other modules
async def require_visible_project(db, ctx, project_id) -> ProjectRef                    # NotFoundError if missing, archived, other org or not visible
def visible_projects_clause(ctx) -> ColumnElement[bool]                                 # SQL predicate on Project for cross-project queries
async def list_active_jobs(db, ctx, *, limit: int = 10) -> list[ProjectOut]            # status in_progress, start_date desc nulls last (S1-014)
async def org_has_projects(db, ctx) -> bool                                             # any non-archived project in the org (S1-014)
async def is_team_member(db, ctx, project_id, user_id) -> bool
async def add_team_member_rows(db, ctx, project_id, user_ids) -> list[UUID]             # insert-if-absent; used by S1-009; no permission logic here
async def remove_team_member_row(db, ctx, project_id, user_id) -> bool
async def list_team_user_ids(db, ctx, project_id, *, lock: bool = False) -> list[UUID]  # lock=True takes FOR UPDATE (S1-009 last-manager rule)
```
`ProjectRef{id, name, number, status}`.
- **Visibility rule** (`visible_projects_clause`): `organization_id = ctx.org AND deleted_at IS NULL AND (ctx.has(VIEW_ALL) OR EXISTS (team row for ctx.user_id))`. A context with neither view permission gets `false()`. Closed projects are visible (just filtered out of the default list).
- **Numbering (AC2):** if `number` is blank: `INSERT INTO project_number_sequences (organization_id, last_value) VALUES (:org, 1) ON CONFLICT (organization_id) DO UPDATE SET last_value = project_number_sequences.last_value + 1 RETURNING last_value`, format `P-%04d`; if that number is already taken (a user typed it), take the next one (bounded loop of 50, then `ConflictError`). The upsert serializes concurrent creators per org. A user-typed duplicate is caught as `IntegrityError` on the unique index and turned into 422 `BusinessRuleError` with `details=[{field: "body.number", code: "number_taken", message: "Project number P-0007 is already used."}]`.
- **Create** inserts the project and a team row for the creator (AC8), with `created_by_user_id`, in one transaction.
- **Audit (AC4, AC6):** `audit.service.record(...)` in the same transaction: `project.contract_value_changed {from: "…"|null, to: "…"|null}` whenever the value is set at create or changes on update (strings, never floats); `project.status_changed {from, to}` on status change (plus `status_changed_at/by` columns for display); `project.archived`.
- **List (AC5):** default statuses = all except `closed`; `q` matches `search_text ILIKE '%' || lower(q) || '%'` (trigram index); order `created_at DESC, id DESC`; keyset cursor `(created_at, id)`.
- **People hook:** `service_people.py` (created here as a stub, owned by S1-009 afterwards) exposes `async def summaries_for(db, ctx, project_ids: Sequence[UUID]) -> dict[UUID, ProjectPeopleSummary]`. The stub returns team names (team rows + `orgs.service.get_display_names`) and empty `client_names`. `get_project`, `list_projects` and `list_active_jobs` call it once per page.

**Endpoints** (`router.py`, tag `projects`; CSRF from S1-001):
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects` | `status` (repeatable), `q`, `cursor`, `limit` | `ProjectPage` | `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)` |
| `POST /api/v1/projects` | `ProjectCreate` | 201 `ProjectOut` | `PROJECTS_MANAGE` |
| `GET /api/v1/projects/{id}` | | `ProjectOut` | any view |
| `PATCH /api/v1/projects/{id}` | `ProjectUpdate` | `ProjectOut` | `PROJECTS_MANAGE` |
| `POST /api/v1/projects/{id}/status` | `ProjectStatusChange` | `ProjectOut` | `PROJECTS_MANAGE` |
| `DELETE /api/v1/projects/{id}` | | 204 (archive) | `PROJECTS_MANAGE` |
Path params are named `id` here (the harness fills `{id}`). Unknown, foreign, archived or not-assigned projects all give 404.

**Tenancy registry:** new `tests/tenancy/sections/projects_core.py`: resource `project` (table `projects`; api list (reads `items`)/get/update (`PATCH`, body `{"name": "Changed"}`)/delete, `actions=(ApiAction("POST /api/v1/projects/{id}/status", lambda: {"status": "in_progress"}),)`; service get/list); `project_number_sequences` (`no_access_path_reason="internal counter, never returned"`); `ScopedRoute` for `POST /api/v1/projects` (proof: created row has the caller's org, body cannot set `organization_id`). New `sections/projects_people.py` registers `project_team_members` with `no_access_path_reason="reachable only through its project until S1-009 adds routes"` (S1-009 then owns that file).

### Frontend
- `features/projects/api.ts`: query/mutation hooks over the generated client; keys `["org", orgId, "projects", "list", params]`, `["org", orgId, "projects", id]`; mutations invalidate `["org", orgId, "projects"]`.
- `routes/_builder/projects/index.tsx` gets `validateSearch` (Zod): `{status?: ProjectStatus[], q?: string, new?: boolean}`; `new=true` opens the create dialog (used by S1-014's getting-started link), and filters live in the URL.
- `ProjectsPage.tsx` (replaces placeholder): search input, status filter (chips; default "not Closed"), "New project" button (only with `projects.manage`), `useInfiniteQuery` with "Load more". Desktop: TanStack Table (name, number, address with "Open in maps", status badge, contract value via `formatMoney` only if the key is present, `ProjectPeopleCell`). Below `md`: cards with the same facts. Empty states (AC13) via `EmptyState`; Field variant text when the user lacks `projects.view_all`.
- `ProjectFormDialog.tsx` (create and edit; full-screen Sheet below `md`): React Hook Form + Zod mirroring the API; `contract_value` input `inputMode="decimal"`, kept as a string, validated with S1-001's `moneyInputSchema`; `<input type="date">` for native pickers; contract fields hidden without `financials.view`; server `details` mapped with `applyServerErrors`.
- `ProjectStatusControl.tsx` (select of 4 statuses, read-only badge without `projects.manage`), `ProjectActionsMenu.tsx` (Edit, Archive with confirm). Both are reused by S1-010.
- `frame/ProjectFrameHeader.tsx` (S1-001 stub, now owned here): name, number, status badge; 404 shows "Project not found" with a link to `/projects`.
- `overview/ProjectOverview.tsx` (stub until S1-010): basic facts + `ProjectStatusControl` + `ProjectActionsMenu` + `<ProjectPeopleSection projectId/>`.
- Slots created here as stubs, owned by S1-009: `people/ProjectPeopleCell.tsx` (`{project: ProjectOut}`, renders team names), `people/ProjectPeopleSection.tsx` (`{projectId}`, renders nothing).
- `lib/maps.ts` `mapsUrl(address): string | null` = `https://www.google.com/maps/search/?api=1&query=<encoded one-line address>` (opens the map app on phones); null when the address is empty.

### Security and tenancy
- Org from `TenantContext` only; every query uses `visible_projects_clause` or `organization_id` + id. Foreign and invisible projects are 404; permission failures on writes are 403 (permission is checked before lookup).
- Contract value: omitted for roles without `financials.view`, audited on change, `NUMERIC(14,2)`/`Money` string.
- `ctx.require` in each write service; `require_visible_project` is the single check other modules use.

### Tests to write (`backend/tests/projects/`, FE next to components)
| AC | Tests |
|---|---|
| AC1 | `test_projects_api.py::test_create_minimal_and_full` (status `pre_construction`, appears in list) |
| AC2 | `test_numbering.py::test_auto_numbers_sequential`, `::test_concurrent_creates_unique` (two sessions, `asyncio.gather`), `::test_skips_user_taken_number`, `::test_typed_duplicate_422_names_field`, `::test_same_number_other_org_ok` |
| AC3 | `::test_contract_value_rules` (3 decimals, negative, float JSON number rejected; returned `"1000.00"`), `::test_completion_before_start_422`, `::test_name_empty_and_121_chars_422` |
| AC4 | `test_projects_audit.py` (set at create, change, unchanged value writes nothing; values are strings) |
| AC5 | `::test_list_default_excludes_closed`, `::test_status_filter`, `::test_search_name_number_address`, `::test_cursor_pagination`; FE `mapsUrl.test.ts` |
| AC6 | `::test_status_change_recorded` (audit row + `status_changed_by`), closed still readable by id |
| AC7 | `::test_archive_soft_deletes` (row remains with `deleted_at`, 404 afterwards, hidden from list) |
| AC8 | `test_projects_access.py`: Owner/Office/PM see all; Field sees only team projects; creator on team; Field get of other project 404; Office and Field writes 403 |
| AC9 | `::test_field_response_has_no_contract_value_key` (raw JSON for get and list); FE form hides money fields for Field |
| AC10 | registry entries + `test_isolation.py[project-*]`; proofs in `test_projects_isolation.py` |
| AC11 | `test_projects_interface.py` (`require_visible_project` for each case; `visible_projects_clause` with Field ctx) |
| AC12, AC13 | FE `ProjectsPage.test.tsx` (cards at mobile width via matchMedia mock, empty states both variants); manual 375 px check recorded |

### Risks and open questions
- Auto numbers skip values when a creation fails after the counter increments (acceptable; gaps are normal).
- "Office sees all projects but cannot edit" follows the S0-007 permission map; flag if PM wants Office to edit.

### Work split and order
1. backend-dev: migration, models, schemas, service, `service_people` stub, router, registry sections, tests.
2. frontend-dev (after `make gen-api`): hooks, list, form, status/actions, frame header, overview stub, people slot stubs, tests.

**Parallel with:** S1-002..S1-007 (leads track; no shared files). S1-011 may start against the AC11 interface above (`require_visible_project`) but merges after this ticket. Not parallel with S1-009/S1-010 (they need its tables and slots).

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev, 2026-12-12).** Built as designed on top of S1-001 (`d1e90fd`). Not committed.

- **Migration** `backend/migrations/versions/20261212_195284c450dc_projects_core.py` (revision `195284c450dc`, `down_revision = 60fe6178a92d`; autogenerated, then tidied). Add-only: `projects`, `project_team_members`, `project_number_sequences` with the design's columns, CHECKs (`contract_type`, `contract_value >= 0`, `status`, `completion_after_start`), the unique expression index `uq_projects_organization_id_lower_number (organization_id, lower(number))` (archived rows included), `ix_projects_organization_id_status_deleted_at`, the GIN `gin_trgm_ops` index on the generated `search_text`, `uq_project_team_members_organization_id_project_id_user_id` and `ix_project_team_members_organization_id_user_id`. Downgrade drops them.
- **Models** (`app/modules/projects/models.py`): `Project` (`eager_defaults=True`, so INSERT/UPDATE ... RETURNING loads `created_at`, `updated_at`, `search_text` and nothing lazy-loads under asyncio), `ProjectTeamMember`, `ProjectNumberSequence`, enums `ProjectStatus`, `ContractType`.
- **Schemas** (`schemas.py`): `Address`, `ProjectCreate`, `ProjectUpdate`, `ProjectStatusChange`, `PersonRef`, `ProjectPeopleSummary`, `ProjectOut`, `ProjectPage(CursorPage[ProjectOut])`, `ProjectRef`. Text is trimmed and control characters are rejected (422, not a 500 from Postgres). Error codes: `name_required`, `name_too_long`, `number_required`, `number_too_long`, `number_invalid`, `text_invalid`, `completion_before_start` (field `body.projected_completion_date`), the `MoneyInput` codes for `contract_value`.
- **Service** (`service.py`): the AC11 interface exactly as designed: `create_project`, `update_project`, `change_status`, `archive_project`, `get_project`, `list_projects`, `require_visible_project`, `visible_projects_clause`, `list_active_jobs`, `org_has_projects`, `is_team_member`, `add_team_member_rows`, `remove_team_member_row`, `list_team_user_ids(lock=)`. Writes lock the row (`SELECT ... FOR UPDATE`) so audit rows carry the true old value. Numbering: the counter upsert from the design, a pre-check that skips user-typed numbers, and the insert in a savepoint so a unique-index race (typed vs auto) is caught; a typed duplicate is 422 `number_taken` on `body.number`. Audit actions: `project.contract_value_changed {from, to}` (strings or null), `project.status_changed {from, to}`, `project.archived {number}`, all with actor, IP and user agent.
- **People hook** `service_people.py` (stub, S1-009 owns it next): `summaries_for(db, ctx, project_ids)` returns team names (team rows + `orgs.service.get_display_names`, sorted by name; an unresolvable id shows "Former teammate") and empty `client_names`.
- **Router** (`router.py`, existing sub-router includes kept): the six endpoints from the design; every `ProjectOut` route uses `response_model_exclude_unset=True`.
- **Tenancy registry:** `tests/tenancy/sections/projects_core.py` (resource `project`: service get/list/update/delete + actions `change_status` and `require_visible_project`; API list/get/update/delete + `POST /projects/{id}/status`; resource `project_number_sequence` with `id_column="organization_id"` and a no-access reason; `ScopedRoute` for `POST /api/v1/projects`). `tests/tenancy/sections/projects_people.py` registers `project_team_members` with the design's no-access reason (S1-009 owns that file next). The sample-row factories live in the section files, so `tests/tenancy/adapters.py` is unchanged.
- **No shared files changed** (`main.py`, `models_registry.py`, `modules/registry.py`, `core/*` untouched).
- **Deviation 1 (small addition):** setting or changing `contract_value` (create or PATCH) also needs `financials.view`; without it the service returns 403. All default roles that hold `projects.manage` (Owner, PM) have `financials.view`, so nothing changes for them. This only stops a future custom role from writing a figure it can't read.
- **Deviation 2 (small addition):** write services take optional keyword-only `ip` and `user_agent` for the audit rows. The documented positional signatures are unchanged.
- **Deviation 3 (PATCH detail the design left open):** in `ProjectUpdate`, `name` and `number` can't be cleared (`null` or blank gives 422 `name_required` / `number_required`); `address` replaces all four parts (`null` clears them). A completion date before the start date is also checked against the **stored** date on PATCH (422 on `body.projected_completion_date`), with the DB CHECK as a backstop. Setting the current status again is a no-op (no audit row).
- `add_team_member_rows` and `remove_team_member_row` take `commit: bool = True` (Sprint 1 cross-module convention). `add_team_member_rows` raises `NotFoundError` for a missing, archived or foreign project. `org_has_projects` needs `app.access`; `get_project` and `list_projects` need a project view permission (403 otherwise); `require_visible_project` and `visible_projects_clause` never raise 403 (no view permission is a 404 or `false()`).

**Frontend (frontend-dev, 2026-12-12).** Built on top of the backend commit `20fd9d4`. Not committed.

- **API client** regenerated (`npm run gen:api`); only the generated client is used. `schema.d.ts` and `routeTree.gen.ts` were not hand-edited (no route files were added, so the route tree is unchanged).
- **Dependency:** added `@tanstack/react-table` (`^9.3.1`, the tech stack's table library, named in the design) with `npm install` in the container. `package.json` and `package-lock.json` changed. v9 API: `tableFeatures`, `createColumnHelper`, `useTable`, `table.FlexRender`; the column arrays are at module scope.
- `features/projects/api.ts`: `projectKeys` (`["org", orgId, "projects", "list", params]` and `["org", orgId, "projects", id]`), `useProjectsList` (infinite, `cursorPageParams`, 25 per page), `useProject`, `useCreateProject`, `useUpdateProject`, `useChangeProjectStatus`, `useArchiveProject`. Writes store the returned project, then invalidate `["org", orgId, "projects"]`; archive removes the detail query. Every call sends the org header and goes through `unwrap`/`unwrapJson`, so success is decided by `response.ok`.
- `options.ts` (status and contract-type labels, `DEFAULT_STATUSES`, `contractValueOf`, which checks the **key** with `in`); `search.ts` (`parseProjectsSearch`, the route's `validateSearch`: `status[]`, `q` of up to 100 characters, `new`; malformed values are dropped, not errors); `form.ts` (Zod schema whose messages match the backend's, request bodies, server code to plain wording, focus on the first error).
- `ProjectsPage.tsx` replaces the placeholder: search (debounced 300 ms, in the URL), status chips (`aria-pressed`; default not Closed; the last chip can't be turned off), "New project" only with `projects.manage`, "Load more", loading, error and empty states. `ProjectsList.tsx`: TanStack Table from `md` up, cards below (`lib/useMediaQuery.ts`; falls back to cards without `matchMedia`). The contract value column only exists with `financials.view`, and each value is shown only when the key is present (otherwise "—").
- `ProjectFormDialog.tsx` (create and edit): a full-screen single-column sheet below `md` and a centred dialog above, 44 px fields and buttons, `type="date"` inputs, `inputMode="decimal"` for the contract value, which stays a string from input to request body. Contract fields render only with `financials.view`. Edit sends only the fields that differ from the values the form opened with (a changed address part sends all four parts); create leaves blanks out. Errors: 422 field codes mapped to plain wording (`number_taken`, `completion_before_start`, `money_*`, `string_too_long`, ...), 403 (also refreshes the role), 404 on edit, 409 (numbering), 429 and a generic failure. The dialog stays open and no success toast appears on any failure.
- `ProjectStatusControl.tsx` (native select with `projects.manage`, otherwise a read-only badge; errors shown inline, the select keeps the saved status), `ProjectActionsMenu.tsx` (Edit, Archive with confirm), `ProjectStatusBadge.tsx` (word plus AA-contrast colours), `ProjectAddress.tsx` (one-line address plus "Open in maps", a 44 px link that opens a new tab with `noopener noreferrer`).
- `frame/ProjectFrameHeader.tsx`: name, number and status badge; a 404 shows "Project not found" with "Back to projects"; other errors offer Try again. `overview/ProjectOverview.tsx` (stub until S1-010): facts (number, address, dates, contract type and value only when the key is present), status control, actions and the people slot. On an error it renders nothing, because the header already explains it.
- Slots for S1-009: `people/ProjectPeopleCell.tsx` (team names, "No team yet") and `people/ProjectPeopleSection.tsx` (renders nothing).
- `lib/maps.ts` (`mapsUrl`, `addressOneLine`), `lib/dates.ts` (`formatDate`, formatted in UTC so a calendar date never shifts a day), `test/projects.ts` (fixtures, `withoutMoney`, `setViewport`).
- Updated S1-001 tests in files this ticket now owns or that asserted the old placeholder: `frame/projectFrame.test.tsx` (stubs the project and expects its name as the h1) and `app/placeholders.test.tsx` (dropped the `/projects` placeholder row; the Field test now stubs an empty list).
- **Deviation 1:** `ProjectActionsMenu` shows two buttons (Edit, Archive) instead of a dropdown menu. That means fewer taps one-handed and it has the same name and props for S1-010.
- **Deviation 2:** the "full-screen Sheet below `md`" is the existing `Dialog` restyled responsively (one component, one focus trap), not a separate `Sheet`. The dialog's small corner X is hidden; Cancel (44 px) and Escape close it.
- **Deviation 3 (AC13 wording):** Office (sees every project but can't create) gets "No projects yet. The owner or a project manager can create the first one." rather than a "Create your first project" invitation it can't act on. When the default list is empty, a one-item probe for Closed projects decides between "No open projects" (with "Show closed projects") and the first-project message, so an org with only closed projects isn't told it has none.
- **Not built:** a status-history display. `status_changed_at` is in the API, but no screen in this ticket needs it.
- **No API gaps found.**

**Review round 1 fixes (2026-12-12).** Not committed.

- **B1 (blocking):** `service.py` gets `_cursor_datetime()`, used by `_parse_cursor`: it parses the cursor timestamp, requires an offset and converts it to UTC **inside** the `try`, catching `ValueError` and `OverflowError`, so `["0001-01-01T00:00:00+14:00", uuid]` and `["9999-12-31T23:59:59-14:00", uuid]` are 422 `invalid_cursor` instead of a 500 from asyncpg. After conversion every value is in years 1–9999 UTC, inside Postgres's `timestamptz` range; year 0, year 10000, `infinity`, non-strings and naive values are rejected. The helper stays in the projects module (`core/pagination.py` is untouched; another ticket changes it), and its docstring tells later keyset lists to reuse the pattern (A7 stays a follow-up for a shared core helper).
- **A1 (orchestrator decision):** `contract_type` is not a financial figure; only `contract_value` is. The API is unchanged. The Overview shows the contract type to every role that can see the project (Field included). The create/edit form shows the contract type to everyone with `projects.manage` and sends it regardless of `financials.view`; the contract value field and its body key stay gated by `financials.view`.
- **A2:** long unbroken words no longer overflow at 375 px: `min-w-0` plus `[overflow-wrap:anywhere]` on the name link text (`ProjectsList.tsx`, the link is also `min-w-0 max-w-full`), the address line (`ProjectAddress.tsx`, also `max-w-full`), team names (`ProjectPeopleCell.tsx`), the Overview `Fact` value and the project header `h1`. Verified in a real browser by the new Playwright spec `e2e/tests/projects.spec.ts` (desktop and 375×812 mobile projects).
- **A3:** `add_team_member_rows` now adds only current builder-side members of `ctx`'s organization (`orgs.service.list_team_members`); any other id (another organization's user, a Client or Sub, an unknown id) is ignored and not in the returned list. Callers still validate picked people with `get_team_member` for a proper error.
- **A4:** bidi embedding/override and isolate controls (U+202A–U+202E, U+2066–U+2069) are rejected like other control characters (422 `text_invalid` on name and address parts, `number_invalid` on the number, `search_invalid` on `q`). The frontend's `hasControlChars` mirrors it.
- **A5:** `test_cursor_pagination` now gives the rows explicit, distinct `created_at` values that disagree with id order, plus one tie, so both halves of the `(created_at, id)` keyset comparison are exercised across page boundaries.
- **A6 (accepted by the orchestrator):** the Office empty-state wording stays ("No projects yet. The owner or a project manager can create the first one."), because Office can't create projects (frontend Deviation 3).
- **A7:** left as a follow-up (a shared datetime-cursor helper in `core/pagination.py`, in a later core-owning ticket).
- **E2E fix found on the way:** `e2e/tests/sprint1-shell.spec.ts` still expected the S1-001 "Coming soon" placeholder on `/projects` and on a fake project id, which this ticket replaced. It now checks the real Projects page (heading, "Create your first project", no sideways scroll) and leaves the project screens to `projects.spec.ts`.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (backend-dev, 2026-12-12), all run in Docker from the worktree (compose project `hb-s1008`):**
- `ruff check .`: all checks passed. `ruff format --check .`: 188 files already formatted.
- `mypy app`: no issues in 89 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 14 source files.
- `pytest` (full): **938 passed, 0 skipped** (was 853 passed and 1 skipped on S1-001's head; the action-isolation parametrization now has cases). `pytest tests/projects`: 74 passed. The two concurrency tests passed 10 out of 10 repeated runs.
- Alembic: single head `195284c450dc`; on the dev DB, `upgrade head`, `downgrade -1` (to `60fe6178a92d`), `upgrade head` all succeed. `tests/test_migrations.py` (base to head round trip) passes.
- OpenAPI: operation ids `projects_list_projects`, `projects_create_project`, `projects_get_project`, `projects_update_project`, `projects_change_project_status`, `projects_archive_project`.

| AC | Tests (`backend/tests/projects/`) |
|---|---|
| AC1 | `test_projects_api.py::test_create_minimal_and_full` |
| AC2 | `test_numbering.py::test_auto_numbers_sequential`, `::test_concurrent_creates_unique` (6 creates on separate connections), `::test_concurrent_typed_duplicates_one_wins`, `::test_skips_user_taken_number`, `::test_typed_duplicate_422_names_field` (incl. case-insensitive and PATCH renumber), `::test_archived_numbers_are_not_reused`, `::test_same_number_other_org_ok` |
| AC3 | `test_projects_api.py::test_contract_value_rules` (3 decimals, negative, JSON number, exponent, 13 digits, Arabic-Indic digits, empty, bool), `::test_contract_value_returned_with_two_decimals`, `::test_completion_before_start_422` (create and PATCH against stored dates), `::test_name_empty_and_121_chars_422` (incl. NUL and tab), `::test_name_120_chars_ok`, `::test_bad_inputs_are_422_not_500`, `::test_blank_address_parts_stored_as_null`, `::test_update_fields_and_patch_semantics` |
| AC4 | `test_projects_audit.py::test_set_at_create_is_audited`, `::test_change_is_audited_and_unchanged_writes_nothing`, `::test_rejected_change_writes_no_audit` |
| AC5 | `test_projects_api.py::test_list_default_excludes_closed`, `::test_status_filter`, `::test_search_name_number_address` (wildcards are literal, 101 chars and NUL are 422), `::test_cursor_pagination` (bad cursor 422 `invalid_cursor`, limit 101 is 422) |
| AC6 | `test_projects_api.py::test_status_change_recorded` (audit row, `status_changed_by_user_id`, same status writes nothing, closed hidden from the default list but readable) |
| AC7 | `test_projects_api.py::test_archive_soft_deletes` |
| AC8 | `test_projects_access.py::test_view_all_roles_see_every_project` (Owner, PM, Office), `::test_field_sees_only_team_projects` (404, not 403), `::test_field_with_no_assignments_gets_empty_list`, `::test_creator_added_to_team`, `::test_office_and_field_writes_403` (API and service), `::test_write_permission_checked_before_lookup`, `::test_portal_roles_get_403`, `::test_anonymous_401`, `::test_create_and_patch_require_csrf` |
| AC9 | `test_projects_access.py::test_field_response_has_no_contract_value_key` (raw JSON for get and list), `::test_status_change_response_hides_money_for_roles_without_financials` |
| AC10 | `tests/tenancy/test_isolation.py[project-{get,list,update,delete}-{service,api}]`, `[project-action0-service]`, `[project-action1-service]`, `[project-action0-api]`; `test_projects_isolation.py::test_create_is_scoped_to_callers_org` (ScopedRoute proof), `::test_other_org_cannot_reach_projects`, `::test_team_rows_are_org_scoped`; registry coverage tests |
| AC11 | `test_projects_interface.py::test_require_visible_project_cases`, `::test_visible_projects_clause_with_field_ctx`, `::test_list_active_jobs_and_org_has_projects`, `::test_team_row_helpers`, `::test_other_org_ctx_cannot_see` |
| AC12, AC13 | Frontend (not part of this backend build) |

**Frontend (frontend-dev, 2026-12-12), all run in Docker from the worktree (compose project `hb-s1008`):**
- `npm test`: **413 passed in 42 files** (was 332 in 35 on the backend commit; 4 S1-001 tests that asserted the placeholders were rewritten, and the S1-001 `/projects` placeholder row was dropped because the screen is no longer a placeholder). `src/features/projects`: 81 passed, twice in a row.
- `npm run lint`: clean (`--max-warnings=0`). `npm run typecheck`: clean. `npm run format:check`: all files formatted. `npm run check:api`: "API client is up to date". `vite build` succeeds.
- **375 px check: not done in a browser** (no browser in this session). Covered instead by class assertions in the tests (cards below `md`, `h-11` and `min-h-11` targets, single-column grids, full-screen sheet) and by layout review: every row uses `min-w-0` and `break-words`, chips wrap, and only the desktop table scrolls sideways inside its own container.

| AC | Tests (`frontend/src/`) |
|---|---|
| AC1 | `features/projects/ProjectFormDialog.test.tsx` "sends every field, money as the typed string, and closes with a success" (exact POST body; list refetched), "a name alone is enough", "Cancel closes the dialog"; `overview/ProjectOverview.test.tsx` edit: "opens prefilled and sends only the changed fields", "clearing the contract value sends null; a changed city sends the whole address", "saving with no changes just closes", "a 404 while saving" |
| AC2 | `ProjectFormDialog.test.tsx` "a blank number is left for the server to assign", "sends a typed project number", "a taken number (422 number_taken) is shown on the number field in plain words"; `ProjectOverview.test.tsx` "an existing number can't be cleared"; `form.test.ts` number rules |
| AC3 | `form.test.ts` name 1..120, number pattern and length, address lengths, control characters, contract value (3 decimals, negative, comma, exponent; kept as a string), completion before start; server codes mapped to plain words; `ProjectFormDialog.test.tsx` client validation with focus on the first invalid field, server field codes never show raw validator text |
| AC4 | Backend only. The edit form sends `contract_value` only when it changed, so an untouched value writes no audit row (`form.test.ts` update bodies) |
| AC5 | `ProjectsPage.test.tsx` columns (name link, number, address, "Open in maps" with `target=_blank rel=noopener noreferrer`, status, `$125,000.50`, team), default request has no `status` (server default not Closed) and Closed is off, status chips through the URL, URL filters on open, debounced search (one request), Load more with the cursor, a failed Load more keeps loaded rows, loading and error with Try again (empty-body 502); `lib/maps.test.ts`; `search.test.ts` |
| AC6 | `ProjectOverview.test.tsx` "a manager changes the status" (POST body, header badge updates), failed change keeps the old status and shows no success, 403 wording, Office and Field see a read-only badge |
| AC7 | `ProjectOverview.test.tsx` archive asks first then returns to `/projects`, Cancel archives nothing, a failed archive stays put with an error |
| AC8 | `ProjectsPage.test.tsx` New project only for Owner and PM, `?new=true` ignored for Office; `ProjectOverview.test.tsx` no Edit/Archive/status select for Office and Field; `frame/projectFrame.test.tsx` 404 shows "Project not found" with "Back to projects" |
| AC9 | `ProjectsPage.test.tsx` Field: no Contract value column and no `$` (table and cards), a missing key shows "—"; `ProjectOverview.test.tsx` Field sees no contract type or value; `ProjectFormDialog.test.tsx` a role with `projects.manage` but no `financials.view` gets no contract fields and sends none; `form.test.ts` bodies never carry contract fields without the permission |
| AC12 | `ProjectsPage.test.tsx` cards below `md` with 44 px links, cards when `matchMedia` is missing; `ProjectFormDialog.test.tsx` "is one column of 44 px fields with native date pickers and a decimal keypad" (full-screen sheet below `md`) |
| AC13 | `ProjectsPage.test.tsx` Owner "Create your first project" opens the dialog, Field "You haven't been added to any projects yet.", Office "No projects yet", only-closed projects offer "Show closed projects", no search matches offer "Clear filters" |

**Review round 1 fixes (2026-12-12), all run in Docker from the worktree (compose project `hb-s1008`):**
- Backend: `ruff check .` clean; `ruff format --check .` 188 files already formatted; `mypy app` no issues (89 files); `mypy --explicit-package-bases -p tests.tenancy` no issues (14 files); `pytest` (full) **948 passed** (was 938).
- Frontend: `npm test` **413 passed / 42 files**; `npm run lint`, `npm run typecheck`, `npm run format:check` clean; `npm run check:api` "API client is up to date" (no API change). E2E `npm run typecheck` clean.
- E2E (after clearing `rl:local:*` in Redis): `playwright test tests/projects.spec.ts` **2 passed** (desktop-chromium and mobile-chromium 375×812). With the A2 class fix reverted, the mobile run fails (the page scrolls 996 px sideways), so the spec catches the bug. The whole suite with `--workers 1`: **6 passed** (projects, signup-create-org, sprint1-shell on both projects). With the default 6 workers, `signup-create-org` can time out at 5 s on a cold Vite dev server on this Windows host; it passes on a rerun or serially. Note: the worktree's `web` container had to be restarted once because Vite served a stale pre-bundled dependency (504 "Outdated Optimize Dep").

| Finding | Tests |
|---|---|
| B1 | `test_projects_api.py::test_cursor_pagination` through the real route: `["0001-01-01T00:00:00+14:00", uuid]`, `["9999-12-31T23:59:59-14:00", uuid]`, `+00:01` at year 1, no offset, year 10000, year 0, a negative year, `infinity`, `""`, a number and null as the timestamp, and a non-UUID id are all 422 `invalid_cursor` |
| A1 | `overview/ProjectOverview.test.tsx` "Field sees the contract type but never the contract value (AC9)"; `ProjectFormDialog.test.tsx` "a role that manages projects but can't see money gets no contract value" (selects Cost-plus; POST body `{name, contract_type}`); `form.test.ts` create and update bodies without `financials.view` carry `contract_type` but never `contract_value` |
| A2 | `e2e/tests/projects.spec.ts`: sign up, create a project with a 120-character unbroken name and a 200-character unbroken street; no horizontal overflow in the create sheet, on the list (cards at 375 px, table on desktop) or on the project page (page scroll width, element bounds, and text spilling out of `li`/`dd`/`h1`/`a`) |
| A3 | `test_projects_interface.py::test_team_rows_only_take_org_teammates` (another org's user, a Client, a Sub and an unknown id are ignored; only the Field teammate is added; `people.team` unchanged) |
| A4 | `test_projects_api.py::test_bidi_controls_rejected[U+202A..U+2069]` (9 characters × name, number, street, city, state, postal code on create and PATCH, plus `q`; nothing saved); `form.test.ts` "rejects control characters like the API does" |
| A5 | `test_projects_api.py::test_cursor_pagination` (distinct `created_at` out of id order, plus a tie broken by id, across 2-row pages) |

---

## Review
*(code-reviewer)*

**Round 1 (code-reviewer, 2026-12-12): CHANGES REQUESTED.** [Review file](../reviews/S1-008-review-1.md). 1 blocking finding and 7 advisories.
- **B1:** a crafted list cursor whose timestamp overflows when converted to UTC (`["0001-01-01T00:00:00+14:00", uuid]`) gives a 500 instead of 422 `invalid_cursor` (`service.py` `_parse_cursor`). Fix: convert to UTC inside the `try`, catch `OverflowError`, and add a test.
- Advisories: `contract_type` is returned to Field while the UI hides it (PM to decide whether it's financial); long unbroken tokens overflow the cards at 375 px, and no browser check was done; `add_team_member_rows` trusts `user_ids`; bidi control characters are accepted; the cursor test never varies `created_at`; the Office empty-state wording needs PM sign-off; a shared datetime-cursor helper in core.
- Checks: backend 938 passed, ruff and mypy clean, single Alembic head; frontend 413 passed, lint, typecheck and `check:api` clean.

**Round 2 (code-reviewer, 2026-12-12): APPROVE.** [Review file](../reviews/S1-008-review-2.md). 0 blocking findings and 4 new advisories.
- B1 is closed: crafted cursor timestamps (both overflow cases, ±23:59:59.999999 offsets at year 1 and year 9999, `+24:00`, `NaN`, non-strings, wrong arity) all give 422 `invalid_cursor` through the real route, never a 500. A2–A5 are verified. A1 is done as the orchestrator decided: `contract_value` is still never shown or sent without `financials.view`. The `sprint1-shell.spec.ts` change isn't a weakening.
- Advisories: A8 `add_team_member_rows` loads the whole directory with names just to filter ids (S1-009 can narrow the query); A9 S1-011 should re-add a 375 px check for the Files tab; A10 the Build notes still say "Not committed"; A11 an observation only (lenient `fromisoformat` forms give a harmless 200).
- Checks: backend ruff, format and mypy clean, 948 passed; frontend 413 passed, lint, typecheck and `check:api` clean; Playwright `projects.spec.ts` and `sprint1-shell.spec.ts` 4 passed (desktop and 375×812).
