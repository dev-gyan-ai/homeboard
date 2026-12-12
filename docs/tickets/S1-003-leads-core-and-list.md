# S1-003: Leads: create, edit and filterable list

| Field | Value |
|---|---|
| Status | in-progress |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM |
| Size | M |
| Dependencies | S1-001, S1-002 |
| Branch | `ticket/S1-003-leads-core-and-list` |

---

## User story
As a **project manager**, I want **to record a lead with its contact, address, source, project type, value, confidence and status, and to find leads in a filterable list**, so that **no prospect gets lost in my texts and spreadsheets**.

## Context
MVP spec M2: lead fields (contacts, address, source, project type, estimated value, confidence %, projected sale date, salesperson, status) and a list view with filters. Statuses are New, Contacted, Estimating, Proposal Sent, Won, Lost. This ticket delivers the lead record and the list; the Kanban board is S1-004, the activity log S1-005 and the public form S1-006. Converting a lead to a project is Sprint 3 (roadmap), not here. Leads are internal: never visible to clients or subs. Money is `NUMERIC(14,2)`, strings in JSON.

## Acceptance criteria
- [ ] AC1: Given a user with `leads.manage`, when they create a lead with at least one contact (chosen from existing contacts or created inline with a name), then the lead is saved with status New and appears in the list. Fields: title (defaults to the primary contact's name), one or more contacts with one marked primary, address, source, project type, estimated value, confidence (0 to 100), projected sale date, salesperson (a team member from the S1-001 directory), notes.
- [ ] AC2: Source is chosen from a fixed list (Website form, Referral, Repeat client, Home show, Online ad, Yard sign, Other); project type from a fixed list (New build, Remodel, Addition, Kitchen, Bath, Roofing, Other). An invalid value returns 422 with the field named.
- [ ] AC3: Money and number rules: estimated value accepts at most 2 decimal places, is not negative and is at most 12 digits before the decimal point; it is stored and returned as a string with 2 decimals (for example `"25000.50"`, and `"1000"` is returned as `"1000.00"`); values with 3 decimals are rejected with 422. Confidence outside 0 to 100 or not a whole number is rejected.
- [ ] AC4: Given leads in several statuses, when the user opens the list view, then they can filter by status (multiple), source, salesperson and project type, search by title, contact name, email or address, and sort by created date, estimated value or projected sale date. The list is paginated and the total estimated value of the filtered open leads (not Won or Lost) is shown as a 2-decimal amount.
- [ ] AC5: Given a lead, when the user changes its status to any other status (including Won or Lost), then it is saved. When moved to Lost, an optional lost reason (free text, up to 500) can be recorded. No project is created on Won in this sprint.
- [ ] AC6: Given a lead, when the user edits fields or changes contacts, then changes persist; when the user archives it, then it disappears from lists but is not hard-deleted.
- [ ] AC7: Each status change and each edit records who and when on the lead (visible as "updated by" in the lead detail); the status-change history is available to S1-005 through a service interface.
- [ ] AC8: Permissions: Owner and Project Manager (`leads.manage`) can do everything. Office, Field, Client and Sub get 403 on every leads endpoint, and Leads is hidden from their navigation. The salesperson picker offers only members of the same organization.
- [ ] AC9: Tenancy: another organization cannot list, read, update or archive these leads (404); a lead cannot reference a contact or salesperson from another organization (404 or 422, never saved). The new tables (lead and its contact links) are registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC10: Other S1 tickets can create and read leads through a leads service interface (create with contact data and source, list by status, move status), not through the leads tables.
- [ ] AC11: Mobile: the list becomes cards at 375 px, filters sit in a collapsible panel, and the create/edit form is a single column with 44 px targets.
- [ ] AC12: Empty state: with no leads, the list shows an "Add your first lead" prompt; filters with no match show "No leads match these filters" and a "Clear filters" action.

## Out of scope
- Kanban board (S1-004), activity log and follow-up reminders (S1-005), public form (S1-006).
- Convert to project and carrying the estimate over (Sprint 3).
- Lead assignment rules, round-robin, email drip campaigns (v2), CSV import (Phase 4).
- Email notification to the salesperson on a new lead (M15, Sprint 3).

## Dependencies
- **Depends on:** S1-001 (wiring, team directory), S1-002 (contacts service).
- **Blocks:** S1-004, S1-005, S1-006, S1-014.
- **Can be built in parallel with:** S1-008, S1-009, S1-010 (projects track) and S1-011, S1-012, S1-013 (files track). It touches only the leads module and the Leads screens.

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint1-leads-contacts-layout.md`. Besides the lead record and list, this ticket lays down the **empty slots** that S1-004, S1-005, S1-006 and S1-007 fill, so those four can be built in parallel. It never edits a slot file after creating it.

**Data / migrations:** one add-only migration, `…_leads`.

`leads`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `title` | `varchar(200) NOT NULL` |
| `status` | `varchar(20) NOT NULL default 'new'`, CHECK in (`new`,`contacted`,`estimating`,`proposal_sent`,`won`,`lost`) |
| `source` | `varchar(30) NULL`, CHECK in (`website_form`,`referral`,`repeat_client`,`home_show`,`online_ad`,`yard_sign`,`other`) |
| `project_type` | `varchar(30) NULL`, CHECK in (`new_build`,`remodel`,`addition`,`kitchen`,`bath`,`roofing`,`other`) |
| `address` | `varchar(300) NULL` (single free-text line; projects get structured address later) |
| `estimated_value` | `NUMERIC(14,2) NULL`, `CHECK (estimated_value >= 0)` |
| `confidence` | `smallint NULL`, `CHECK (confidence BETWEEN 0 AND 100)` |
| `projected_sale_date` | `date NULL` |
| `salesperson_user_id` | UUID NULL FK `users.id` |
| `notes` | `varchar(5000) NULL` |
| `lost_reason` | `varchar(500) NULL` (cleared when the lead leaves Lost; kept in history) |
| `origin` | `varchar(20) NOT NULL default 'user'`, CHECK in (`user`,`public_form`) |
| `acknowledged_at` | `timestamptz NULL`. Set to `now()` on user-created leads and on any status change or open of the detail; NULL for public-form leads until opened or moved. Serves S1-004 AC5 and S1-006 AC9 |
| `created_by_user_id`, `updated_by_user_id` | UUID NULL FK `users.id` |
| `created_at`, `updated_at`, `deleted_at` | timestamps; `deleted_at` = archived |
| `search_text` | generated STORED `lower(title \|\| ' ' \|\| coalesce(address,''))` |

Indexes: `ix_leads_org_status_created (organization_id, status, created_at DESC, id) WHERE deleted_at IS NULL`; `ix_leads_org_salesperson (organization_id, salesperson_user_id)`; `ix_leads_search_trgm` GIN `(search_text gin_trgm_ops)`.

`lead_contacts`: `id` UUID PK; `organization_id` NOT NULL FK; `lead_id` NOT NULL FK `leads.id`; `contact_id` NOT NULL FK `contacts.id`; `is_primary bool NOT NULL`; `position smallint NOT NULL`. Constraints: `uq_lead_contacts_lead_contact (lead_id, contact_id)`; partial unique `(lead_id) WHERE is_primary`; `ix (organization_id, contact_id)` (registry rule and "leads for contact" later). Rows are replaced as a set; no soft delete (they are links, not records).

`lead_status_changes` (append-only): `id`; `organization_id` NOT NULL FK; `lead_id` NOT NULL FK; `from_status varchar(20) NULL` (NULL = creation); `to_status varchar(20) NOT NULL`; `lost_reason varchar(500) NULL`; `changed_by_user_id UUID NULL` FK users; `origin varchar(20) NOT NULL` (`user`/`public_form`); `changed_at timestamptz NOT NULL default now()`. Index `(organization_id, lead_id, changed_at)`.

No audit-log writes: leads are not financial records (estimated value is a sales estimate) nor signatures or permissions; `lead_status_changes` plus `updated_by` give the who-and-when of AC7.

**Backend (module, services, endpoints, permissions, jobs):** module `app/modules/leads/`. Layout and stubs per the architecture note:
- `models.py` (replaces the S1-001 docstring-only file: `Lead`, `LeadContact`, `LeadStatusChange`, plus the two sub-package model imports at the bottom), `options.py` (`LeadStatus`, `LeadSource`, `ProjectType` StrEnums + `OPEN_STATUSES = {new, contacted, estimating, proposal_sent}`), `schemas.py`, `service.py`, `router.py`.
- Stubs created here and then left alone: `activity/{__init__,models,router}.py` and `lead_forms/{models,router}.py` (docstring-only models, empty `APIRouter(tags=["leads"])`). `lead_forms/__init__.py` and `lead_forms/public_router.py` already exist from S1-001 (mounted at `/api/v1/public`); this ticket doesn't touch them.
- `router.py`: `router = APIRouter(tags=["leads"])` (S1-001 includes it without a prefix); `router.include_router(activity_router)`, `router.include_router(lead_forms_router)` **first**, then this ticket's routes with explicit `/leads…` paths.
- Registry: new section file `backend/tests/tenancy/sections/leads_core.py` (S1-001 auto-discovers it). S1-005, S1-006 and S1-007 add their own section files.

*Money input (AC3):* `estimated_value` uses S1-001's shared `core.money.MoneyInput` (JSON string only, `^\d{1,12}(\.\d{1,2})?$`, no rounding; rejects numbers, negatives, a third decimal and exponents). Output uses the S0-004 `Money` type (`"1000"` → `"1000.00"`). No module-local money type.

*Schemas*
- `LeadContactIn{contact_id: UUID | None, new_contact: NewContactIn | None, is_primary: bool}` with exactly one of `contact_id`/`new_contact`; `NewContactIn{name: str 1..120, email: EmailStr | None, phone: str ≤40 | None}`.
- `LeadCreate{title: str ≤200 | None, contacts: list[LeadContactIn] (1..10, exactly one primary), address ≤300?, source: LeadSource?, project_type: ProjectType?, estimated_value: MoneyInput?, confidence: Annotated[int, Field(ge=0, le=100, strict=True)]?, projected_sale_date: date?, salesperson_user_id: UUID?, notes ≤5000?}`. Invalid enums give 422 naming the field (AC2).
- `LeadUpdate`: same fields, all optional, without status; `contacts` when present replaces the whole set.
- `LeadStatusChangeIn{status: LeadStatus, lost_reason: str ≤500 | None}` (`lost_reason` ignored unless `status == lost`).
- `PersonRef{id, display_name}`; `LeadContactOut{contact_id, display_name, type, email, phone, is_primary, archived}`.
- `LeadOut{id, title, status, source, project_type, address, estimated_value: Money | None, confidence, projected_sale_date, salesperson: PersonRef | None, notes, lost_reason, origin, is_unseen: bool, contacts: list[LeadContactOut], created_at, created_by: PersonRef | None, updated_at, updated_by: PersonRef | None}`. `is_unseen = acknowledged_at IS NULL`. Every `PersonRef.display_name` (salesperson, created_by, updated_by, changed_by) comes from S1-001's `orgs.service.get_display_names(db, ctx, user_ids)`, which also resolves former members.
- `LeadListItem{id, title, status, source, project_type, address, estimated_value, confidence, projected_sale_date, salesperson, primary_contact: LeadContactOut | None, is_unseen, created_at}`.
- `class LeadPage(CursorPage[LeadListItem])` (S1-001 `core/pagination`) with the extra fields `total_count: int, estimated_value_total: Money, open_estimated_value_total: Money`. Totals cover **all** rows matching the filters (not just the page); `open_…` only statuses in `OPEN_STATUSES` (AC4). `estimated_value_total` is what S1-004 shows in column headers.
- `LeadStatusChangeOut{id, from_status, to_status, lost_reason, changed_by: PersonRef | None, origin, changed_at}`.

*Service (`service.py`).* Endpoint and interface functions call `ctx.require(Perm.LEADS_MANAGE)`.
```python
async def list_leads(db, ctx, f: LeadFilters, *, cursor: str | None, limit: int = 50) -> LeadPage
async def get_lead(db, ctx, lead_id: UUID) -> LeadOut                       # archived -> NotFoundError
async def create_lead(db, ctx, data: LeadCreate) -> LeadOut
async def update_lead(db, ctx, lead_id: UUID, data: LeadUpdate) -> LeadOut
async def change_status(db, ctx, lead_id: UUID, data: LeadStatusChangeIn) -> LeadOut
async def archive_lead(db, ctx, lead_id: UUID) -> None
async def acknowledge_lead(db, ctx, lead_id: UUID) -> None                    # sets acknowledged_at if NULL
async def list_status_history(db, ctx, lead_id: UUID) -> list[LeadStatusChangeOut]   # AC7, for S1-005
async def get_lead_brief(db, ctx, lead_id: UUID) -> LeadBrief                 # LeadBrief{id, title, status, salesperson_user_id}; archived/foreign -> NotFoundError; for S1-005
async def get_lead_briefs(db, ctx, ids: Collection[UUID]) -> dict[UUID, LeadBrief]   # non-archived only; foreign ids absent; for S1-005 lists
async def system_create_inbound_lead(db, *, organization_id: UUID, contact_id: UUID, title: str, address: str | None,
                                     project_type: ProjectType | None, notes: str | None, commit: bool = True) -> UUID   # S1-006 only
```
- `LeadFilters{statuses: list[LeadStatus], source?, salesperson_user_id?, project_type?, q?, sort: Literal["created_at","estimated_value","projected_sale_date"] = "created_at", order: Literal["asc","desc"] = "desc"}`.
- **create/update:** validate contacts through `contacts.service.assert_contacts_linkable` (foreign gives 404, archived gives 422; on update, contacts already linked are allowed even if archived since); inline `new_contact` items through `contacts.service.create_linked_contact(..., type="client", commit=False)`; salesperson through `orgs.service.get_team_member(db, ctx, user_id)` (S1-001; `None` gives 422 `invalid_salesperson`, field `body.salesperson_user_id`, never saved; `salesperson_user_id` is the **user** id, i.e. `TeamMemberOut.user_id`). `title` defaults to the primary contact's `display_name`. Insert the lead, the links and a `lead_status_changes` row (`from_status NULL → new`, `origin='user'`, `changed_by=ctx.user_id`), set `acknowledged_at=now()`, `created_by`/`updated_by`, then **one** commit.
- **change_status (AC5):** `SELECT … FOR UPDATE`; same status is a no-op (no history row). Otherwise update `status`, `lost_reason` (set when `lost`, else NULL), `acknowledged_at = coalesce(acknowledged_at, now())`, `updated_by`; insert a history row. Any transition is allowed; Won creates nothing.
- **list:** filters on `organization_id`, `deleted_at IS NULL` and the given filters. `q` (1..100, LIKE-escaped) matches `search_text` **or** `id IN (SELECT lead_id FROM lead_contacts WHERE organization_id=:org AND contact_id = ANY(:ids))` where `ids = contacts.service.search_contact_ids(db, ctx, q)`, so leads never query contact tables (layering). Keyset pagination on `(sort_expr, id)`; nullable sort columns use a sentinel (`coalesce(estimated_value, -1)`, `coalesce(projected_sale_date, '0001-01-01')`) so null rows sort last on desc and first on asc consistently; cursor via S1-001 `encode_cursor([sort_value, id])` / `decode_cursor(cursor, arity=2)`; router params `CursorParam` and `LimitParam` (1..100, default 50). Totals come from one aggregate query with the same filters: `count(*)`, `coalesce(sum(estimated_value),0)`, `coalesce(sum(estimated_value) FILTER (WHERE status IN open),0)`, all NUMERIC in SQL. Enrichment per page: one `contacts.service.get_contact_summaries` call and one `orgs.service.get_display_names` call.
- **system_create_inbound_lead:** the documented no-user function. Inserts the lead (`status=new`, `source=website_form`, `origin=public_form`, `acknowledged_at=NULL`, `created_by=NULL`), one primary `lead_contacts` row and a history row (`origin=public_form`, `changed_by=NULL`). `organization_id` must come from a server-resolved record (S1-006's form row).

*Endpoints* (`tags=["leads"]`, all `require_permission(Perm.LEADS_MANAGE)`):

| Method and path | Request | Response | Function name |
|---|---|---|---|
| `GET /api/v1/leads` | query `status` (repeatable), `source`, `salesperson_id`, `project_type`, `q`, `sort`, `order`, `cursor`, `limit` | 200 `LeadPage` | `list_leads` |
| `POST /api/v1/leads` | `LeadCreate` | 201 `LeadOut`; 404 foreign contact; 422 | `create_lead` |
| `GET /api/v1/leads/{lead_id}` | — | 200 `LeadOut`; 404 | `get_lead` |
| `PATCH /api/v1/leads/{lead_id}` | `LeadUpdate` | 200 `LeadOut` | `update_lead` |
| `POST /api/v1/leads/{lead_id}/status` | `LeadStatusChangeIn` | 200 `LeadOut` | `change_lead_status` |
| `POST /api/v1/leads/{lead_id}/acknowledge` | — | 204 | `acknowledge_lead` |
| `DELETE /api/v1/leads/{lead_id}` | — | 204 (archive) | `archive_lead` |

**Frontend (routes, screens, components, API calls):**
- Routes. `/leads` keeps the S1-001 route file `routes/_builder/leads/index.tsx` (`RequirePermission(leads.manage)` > `LeadsPage`); this ticket replaces the feature component `features/leads/LeadsPage.tsx` (the list). New thin route files, each `RequirePermission anyOf={[PERM.leadsManage]}` > a feature component: `new.tsx` > `LeadCreatePage`, `$leadId/index.tsx` > `LeadDetail`, `$leadId/edit.tsx` > `LeadEditPage`, and for later tickets `board.tsx` > `features/leads/board/BoardPage.tsx`, `follow-ups.tsx` > `features/leads/activity/FollowUpsDuePage.tsx`, `website-form.tsx` > `features/leads/form-settings/LeadFormSettingsPage.tsx`. Those three feature components are created here as S1-001 `PlaceholderPage` stubs; S1-004, S1-005 and S1-007 replace the **component**, never the route file.
- `src/features/leads/`:
  - `options.ts`: status order and labels, source and project-type labels, typed as `Record<components["schemas"]["LeadStatus"], string>` etc. (also imported by S1-006's public form).
  - Money: S1-001's `lib/money.ts` (`formatMoney` for display, `moneyInputSchema` in the form). No local formatter.
  - `viewPreference.ts`: `getLeadsPrefs()/setLeadsPrefs()` in `localStorage["bm.leads.prefs.<userId>.<orgId>"]` = `{ view: "list" | "board"; salespersonId?; source?; projectType? }`. `LeadsPage` redirects (`navigate({ to: "/leads/board", replace: true })` on mount) when `view === "board"` and the user didn't just click the List tab (the tab link carries `?view=list`), and applies stored filters when the URL has none (S1-004 AC6). Filters live in the URL, parsed with Zod inside `LeadsPage` (the S1-001 route file is not edited).
  - `LeadsSubNav.tsx`: tabs List · Board · Follow-ups · Website form (links to the routes above), shown on the four area pages; scrolls inside itself at 375 px.
  - `queries.ts`: `leadsInfiniteQuery(filters)` (key `["org", orgId, "leads", "list", filters]`, S1-001 `cursorPageParams` / `flattenPages`, `LoadMoreButton`), `leadQuery(id)` (`["org", orgId, "leads", id]`); mutations `useCreateLead`, `useUpdateLead`, `useChangeLeadStatus`, `useArchiveLead`, `useAcknowledgeLead`. Every mutation invalidates the `["org", orgId, "leads"]` prefix, which also refreshes the S1-004 board and S1-005 timeline. Calls: the seven endpoints above, plus S1-001's `useTeamMembers` for the salesperson filter and picker.
  - `LeadFilters.tsx` (status multi-select as a group of shadcn `checkbox`es; source, salesperson (`TeamMemberSelect`, value = `user_id`) and project type as native `<select>`s; search debounced 250 ms; bound to URL search params; below `md` the panel is hidden behind a "Filters" toggle button with `aria-expanded`), `LeadList.tsx` (table at `md+`, cards below; footer "Open pipeline: $X" from `open_estimated_value_total`), `LeadCard.tsx` (renders `<LeadCardBadgeSlot leadId={…} />`).
  - `LeadForm.tsx` (RHF + Zod; value field as text with `inputMode="decimal"` validated by `moneyInputSchema`; confidence integer 0..100; salesperson `TeamMemberSelect` pre-filled with the current user; contacts section built on S1-002's `ContactPicker`, a native radio input per row for "Primary", add/remove rows, inline new contact with name, email, phone).
  - `LeadDetail.tsx`: header with title, status as a native `<select>` (moving to Lost opens `LostReasonDialog`, reason optional), fields, contacts (archived ones labelled), "Updated by <name>, <time>", Edit and Archive actions. On mount, if `is_unseen`, calls `useAcknowledgeLead`.
  - **Slots (stubs that return `null`; owned by S1-005 after this ticket):** `slots/LeadFollowUpSlot.tsx` (props `{ lead: LeadOut }`, rendered under the header), `slots/LeadTimelineSlot.tsx` (props `{ leadId: string }`, rendered as the last section of the detail page: **this is the empty slot S1-005's timeline panel plugs into**), `slots/LeadCardBadgeSlot.tsx` (props `{ leadId: string }`).
  - Empty states (AC12) with S1-001 `EmptyState`: no leads gives "Add your first lead"; filters with no match give "No leads match these filters" and "Clear filters".
  - `LeadsSubNav.tsx` is a row of links (not shadcn tabs), `min-h-11`, `overflow-x-auto` inside the row only.
- shadcn components: all from S1-001 (`dialog`, `alert-dialog`, `badge`, `textarea`, `checkbox`, `table`, `label`). Pickers are native `<select>`.

**Security and tenancy:**
- Organization only from `TenantContext`; every query filters `organization_id`; foreign or archived lead IDs give 404.
- Contact and salesperson references are validated through the contacts service and the team directory, scoped to the caller's org (AC9); the DB FKs alone are not trusted for tenancy.
- `leads.manage` enforced in the route and in every service function. Leads are internal: no portal path; nothing visible to clients or subs.
- Money as `NUMERIC(14,2)`, `Decimal`, strings in JSON; totals summed in SQL; the frontend never does float arithmetic on money.
- `system_create_inbound_lead` has no `ctx`; it is called only by S1-006 with an org taken from the form row.

**Tests to write (mapped to ACs):** backend under `backend/tests/leads/`.

| AC | Tests |
|---|---|
| AC1 | `test_leads_api.py::test_create_with_existing_contact`, `::test_create_with_inline_contact` (contact row created, one transaction), `::test_title_defaults_to_primary_contact`, `::test_exactly_one_primary` (0 or 2 primaries give 422); FE `LeadForm.test.tsx` |
| AC2 | `::test_invalid_enums` (bad source and bad project type give 422 with `details[0].field` `body.source` / `body.project_type`) |
| AC3 | `test_leads_api.py::test_estimated_value_rules` (API level, since the unit tests of `MoneyInput` live in S1-001: `"25000.50"` ok; `"1000"` returns `"1000.00"`; `"1.005"`, `"-1"`, JSON number `1.5`, `"1234567890123"` give 422 with field `body.estimated_value`); `::test_confidence` (`-1`, `101`, `50.5`, `"50"` rejected; `0`, `100` ok) |
| AC4 | `test_leads_list.py`: each filter alone and combined (multi-status), search hits title, address, contact name and contact email, each sort both directions with nulls, cursor pages complete with no duplicates, totals cover all pages, `open_estimated_value_total` excludes won/lost, exact decimals (`0.10 + 0.20 == "0.30"`); FE `LeadFilters.test.tsx` (URL params round-trip), `LeadList.test.tsx` (footer total shown via `formatMoney`) |
| AC5 | `::test_status_any_transition_and_lost_reason` (lost with reason saved; leaving lost clears `lost_reason`, history keeps it; same status adds no history row; won creates no project) |
| AC6 | `::test_update_and_replace_contacts`; `::test_archive_hides_keeps_row` |
| AC7 | `::test_updated_by_and_history` (`updated_by` set after edit; `list_status_history` returns creation and each change with user and time) |
| AC8 | `test_leads_permissions.py`: Owner and PM 200; Office, Field, Client, Sub 403 on all seven routes; service call with an Office ctx raises; salesperson from another org gives 422 and nothing saved; FE route guard test |
| AC9 | section file `tests/tenancy/sections/leads_core.py`: `lead` resource (`ServiceOps` list/get/update/delete=archive plus `actions` for `change_status`/`acknowledge_lead`; `ApiOps(list="GET /api/v1/leads", get=…, update=("PATCH /api/v1/leads/{id}", …), delete="DELETE /api/v1/leads/{id}", actions=(ApiAction("POST /api/v1/leads/{id}/status", lambda: {"status": "contacted"}), ApiAction("POST /api/v1/leads/{id}/acknowledge")))`); `lead_contact` resource (table `lead_contacts`; `create` returns `RecordRef(id=link_id, path_params={"lead_id": …})`; service ops via `get_lead` on the parent); `lead_status_change` resource (service `list` via `list_status_history` of the parent through `RecordRef`; append-only, no update/delete); `SCOPED_ROUTES = [ScopedRoute("POST /api/v1/leads", proof="tests/leads/test_leads_api.py::test_foreign_contact_rejected")]` (A creating a lead with B's contact or B's salesperson: 404/422, nothing saved, B unchanged) |
| AC10 | `test_leads_interface.py`: `create_lead`, `list_leads(statuses=[…])`, `change_status`, `system_create_inbound_lead` (origin, NULL author, `is_unseen` true, `commit=False` rolls back) |
| AC11 | FE `LeadList.test.tsx` (cards below md; "Filters" toggle with `aria-expanded`); manual 375 px check recorded |
| AC12 | FE empty-state tests; "Clear filters" resets the URL params |
| Slots | FE `LeadDetail.test.tsx` renders with the stub slots (no errors) |

**Risks / open questions:**
- `acknowledged_at` and the `/acknowledge` endpoint exist to serve S1-004 AC5 and S1-006 AC9; placing them here avoids a second migration on `leads` from a parallel branch.
- Search on contact name runs one extra contacts query (capped at 500 ids); fine at MVP scale.

**Parallel build:** can be built in parallel with S1-008, S1-009 (after S1-002), S1-010, S1-011, S1-012, S1-013. Not with S1-002 (needs its service and `ContactPicker`) and not with S1-004..S1-007 (they fill this ticket's slots).

**Work split and order:**
1. backend-dev: migration, models, stubs, service, router, `sections/leads_core.py`, tests.
2. frontend-dev: `make gen-api`; `LeadsPage` and the new route files, the three placeholder page components, the three slot stubs, `viewPreference.ts`, `LeadsSubNav`, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev, 2026-12-12).** Built as designed on `ticket/S1-003-leads-core-and-list` (based on S1-001 `d1e90fd`). Not committed.

- **Module `app/modules/leads/`:** `options.py` (`LeadStatus`, `LeadSource`, `ProjectType`, `LeadOrigin` StrEnums, `OPEN_STATUSES`), `models.py` (`Lead`, `LeadContact`, `LeadStatusChange`, then the two sub-package model imports at the bottom; `eager_defaults` so server-set columns come back with RETURNING), `schemas.py`, `service.py`, `router.py` (includes `activity.router` and `lead_forms.router` first, then the seven `/leads…` routes). Slot stubs created and left for later tickets: `activity/{__init__,models,router}.py`, `lead_forms/{models,router}.py`.
- **Migration** `migrations/versions/20261212_bf61fe995742_leads.py` (autogenerated, then trimmed): `leads`, `lead_contacts`, `lead_status_changes` with the CHECKs, the partial status/created index, the salesperson index, the trigram GIN index on the generated `search_text`, the `(lead_id, contact_id)` unique, the partial unique "one primary per lead" and `(organization_id, contact_id)` index. `alembic check` reports no drift. Upgrade, `downgrade -2`, upgrade are clean.
- **Service:** every context function calls `ctx.require(Perm.LEADS_MANAGE)`. Create validates the salesperson (`orgs.get_team_member`) and contacts (`contacts.assert_contacts_linkable`) before any write, creates inline contacts with `create_linked_contact(..., type="client", commit=False)`, and commits lead, links and the creation history row once (rollback on any error). `update_lead`, `change_status` and `archive_lead` load the row `FOR UPDATE`; contact replacement runs a Core `DELETE` before inserting the new set, so keeping a contact never trips the unique constraint. `acknowledge_lead` is one `UPDATE … WHERE acknowledged_at IS NULL` that leaves `updated_at`/`updated_by` untouched (opening is not an edit). The list uses keyset pagination on `(sort_expr, id)` with the design's sentinels, one totals query (`count`, `sum`, `sum FILTER (open)` in NUMERIC), one `get_contact_summaries` and one `get_display_names` call per page. Contact search goes only through `contacts.search_contact_ids`.
- **Interface for other tickets (AC10, AC7):** `create_lead`, `list_leads(db, ctx, LeadFilters(statuses=[…]))`, `change_status`, `list_status_history`, `get_lead_brief`, `get_lead_briefs`, `acknowledge_lead`, `system_create_inbound_lead(..., commit=False)`.
- **Errors:** foreign or archived lead, foreign contact: 404 `not_found`. Archived contact: 422 (from the contacts service). Salesperson not on the team (other org, Client/Sub member, unknown id): 422 `validation_error` with detail `{field: "body.salesperson_user_id", code: "invalid_salesperson"}`. Bad cursor: 422 `invalid_cursor`.
- **Tenancy registry:** `tests/tenancy/sections/leads_core.py`: `lead` (service list/get/update/delete plus 5 actions: change_status, acknowledge, history, brief, briefs; API list/get/update/delete plus the status and acknowledge actions), `lead_contact` (service list/get/update/delete through the parent lead), `lead_status_change` (service list/get; append-only), and the `POST /api/v1/leads` scoped route with proof `tests/leads/test_leads_api.py::test_foreign_contact_rejected`.
- **Deviation 1 (S1-002 contacts stand-in, dropped at merge):** S1-002 is not on this branch, so the branch carries a minimal stand-in of exactly the documented contacts interface, every piece marked `# S1-002 provides this; replaced at merge`:
  - `backend/app/modules/contacts/models.py` (`Contact`, only the columns the interface reads), `schemas.py` (`ContactType`, `ContactSummary`), `service.py` (`get_contact_summaries`, `search_contact_ids`, `assert_contacts_linkable`, `create_linked_contact`, `ContactArchivedError` code `contact_archived`);
  - `backend/migrations/versions/20261212_e5c0a7ac7001_contacts_stub_for_s1003.py` (creates `contacts`; down_revision `60fe6178a92d`);
  - `backend/tests/tenancy/sections/contacts.py` (registers the stub table with a `no_access_path_reason`).
  On rebase onto S1-002: take S1-002's versions of the five files, delete the stub migration, and set the leads migration's `down_revision` to S1-002's contacts revision. The leads tests archive a contact with plain SQL (`UPDATE contacts SET deleted_at = now()`, `tests/leads/leadkit.py::archive_contact`), which works against S1-002's table too. Interface readings I chose: `assert_contacts_linkable` is called only with ids **not already linked** (the "already linked stay allowed even if archived" rule); the archived error is asserted only as a 422, so S1-002's exact code is free.
- **Deviation 2 (small additions):** `q` that is blank after trimming means "no search" (the design said 1..100; an empty box from the SPA shouldn't be a 422); `q` with control characters is a 422 (a NUL would otherwise be a 500). Text inputs reject control characters (multi-line `notes` and `lost_reason` allow newline and tab). Duplicate `contact_id`s in one request are a 422 on `body.contacts` (the unique constraint would otherwise be a 500). `contacts: null` on PATCH is a 422 (leaving it out keeps the set). A salesperson who has left the team may stay on a lead when other fields are edited (re-sending the same id is accepted); picking them anew is a 422. An unresolvable person shows as `display_name: "Former teammate"`.
- **Deviation 3:** `LeadFilters` is a frozen dataclass (not a Pydantic model): the router validates each query parameter, so constructing it can never raise a 500.
- **After the rebase onto S1-002 (backend-dev, 2026-12-12):** the contacts stub is gone (S1-002 real module, migration `c0a7a1c70001`). Two changes. (1) Test data only: `tests/leads/test_leads_list.py` used `bob@builder.test`, which S1-002's email validation (correctly) rejects as a special-use domain; now `bob@buildco.example.com`. (2) `create_linked_contact` validation errors carry the contacts interface's own field paths (`email`, `name`, `phone`, no `body.` prefix); `leads.service._resolve_contacts` re-maps them to `body.contacts.<i>.new_contact.<field>` (`::test_contacts_interface_errors_point_at_the_lead_request`). S1-002's interface otherwise matches its documented one.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (backend-dev, 2026-12-12), all in Docker from the worktree (compose project `hb-s1003`):**
- `ruff check .`: all checks passed. `ruff format --check .`: 192 files already formatted.
- `mypy app`: no issues in 94 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 14 source files.
- `pytest` (full): **1051 passed**, 0 failed, 0 skipped (853 before this ticket). The empty action parametrization that S1-001 skipped now runs (7 lead action cases). 3 warnings are the existing Sentry `send_default_pii` deprecation.
- `pytest tests/leads tests/tenancy`: 308 passed. New isolation cases, all passing: `lead-{get,list,update,delete}-{service,api}`, `lead-action0..4-service`, `lead-action0..1-api`, `lead_contact-{get,list,update,delete}-service`, `lead_status_change-{get,list}-service`.
- Concurrency: `test_concurrent_status_changes_serialize` run 11 times in a row: 11 passed.
- Alembic: single head `bf61fe995742` (leads), which revises `e5c0a7ac7001` (contacts stub), which revises `60fe6178a92d`. `upgrade head`, `downgrade -2`, `upgrade head` are clean; `alembic check` reports no new operations; `test_migrations.py` (base to head round trip) passes.
- OpenAPI: operationIds `leads_list_leads`, `leads_create_lead`, `leads_get_lead`, `leads_update_lead`, `leads_change_lead_status`, `leads_acknowledge_lead`, `leads_archive_lead`; schemas `LeadPage`, `LeadOut`, `LeadListItem`, `LeadCreate`, `LeadUpdate`, `LeadContactIn`, `NewContactIn`, `LeadContactOut`, `LeadStatusChangeIn`, `PersonRef`. Money fields are strings (`MoneyInput` pattern on input, `Money` on output).

| AC | Tests (backend) |
|---|---|
| AC1 | `tests/leads/test_leads_api.py::test_create_with_existing_contact`, `::test_create_with_inline_contact`, `::test_inline_contact_rolls_back_with_a_failed_lead`, `::test_title_defaults_to_primary_contact`, `::test_exactly_one_primary` (none, 0, 2, 11), `::test_contact_item_validation`, `::test_duplicate_contact_rejected`, `::test_archived_contact_cannot_be_linked` |
| AC2 | `::test_invalid_enums` (`body.source` / `body.project_type`), `::test_every_listed_option_is_accepted` |
| AC3 | `::test_estimated_value_accepted` (`"1000"` gives `"1000.00"`, max 12 digits), `::test_estimated_value_rules` (`"1.005"`, `"-1"`, `1.5`, `1000`, 13 digits, exponent, blank, Arabic-Indic digits, NaN, Infinity, `true`, 400 digits: 422 on `body.estimated_value`), `::test_confidence`, `::test_text_and_type_edge_cases_are_422`, `::test_malformed_ids_and_bodies_are_4xx` |
| AC4 | `tests/leads/test_leads_list.py`: `::test_each_filter_alone_and_combined`, `::test_search` (title, address, contact name, contact email, literal `%`/`_`, case, blank), `::test_sort_with_nulls`, `::test_sort_by_created_at`, `::test_cursor_pages_are_complete_without_duplicates` (3 sorts x 2 orders), `::test_totals_cover_filtered_leads_and_open_excludes_won_and_lost` (`0.10 + 0.20 == "0.30"`), `::test_list_item_shape`, `::test_bad_query_params_are_422`, `::test_bad_cursor_is_422`, `::test_valid_foreign_looking_cursor_is_only_a_bound` |
| AC5 | `test_leads_api.py::test_status_any_transition_and_lost_reason`, `::test_won_creates_nothing`, `::test_concurrent_status_changes_serialize` |
| AC6 | `::test_update_and_replace_contacts`, `::test_archived_contact_already_linked_stays_allowed`, `::test_archive_hides_keeps_row` |
| AC7 | `::test_updated_by_and_history`; `test_leads_interface.py::test_history_of_archived_or_foreign_lead_is_not_found` |
| AC8 | `tests/leads/test_leads_permissions.py::test_owner_and_pm_reach_every_route`, `::test_other_roles_get_403_on_every_route` (Office, Field, Client, Sub x 7 routes), `::test_non_member_gets_404_and_anonymous_401`, `::test_service_requires_leads_manage` (10 functions x 4 roles), `::test_salesperson_must_be_a_teammate`, `::test_former_salesperson_is_kept_on_unrelated_edits` |
| AC9 | `tests/tenancy/sections/leads_core.py` cases above; `test_leads_api.py::test_foreign_contact_rejected` (scoped-route proof) |
| AC10 | `tests/leads/test_leads_interface.py::test_create_list_and_move_through_the_service`, `::test_briefs`, `::test_system_create_inbound_lead`, `::test_status_change_acknowledges_an_unseen_lead`, `::test_system_create_without_commit_rolls_back`; `test_leads_list.py::test_service_list_by_status` |

**After the rebase onto S1-002 (backend-dev, 2026-12-12):** `pytest tests/leads` 178 passed; full `pytest` **1122 passed**, 0 failed (3 existing Sentry deprecation warnings); `ruff check`, `ruff format --check` (198 files), `mypy app` (94 files), `mypy -p tests.tenancy` (14 files) clean; `alembic heads` = `bf61fe995742` only.

---

## Review
*(code-reviewer)*
