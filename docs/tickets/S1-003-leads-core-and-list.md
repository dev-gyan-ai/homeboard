# S1-003: Leads: create, edit and filterable list

| Field | Value |
|---|---|
| Status | done |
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

**Backend (backend-dev, 2026-12-12).** Built as designed on `ticket/S1-003-leads-core-and-list` (first based on S1-001 `d1e90fd`, now rebased onto `main` `6d5a30a`, which includes S1-002). Committed as `8a19b63` and `c7fe0b3`.

- **Module `app/modules/leads/`:** `options.py` (`LeadStatus`, `LeadSource`, `ProjectType`, `LeadOrigin` StrEnums, `OPEN_STATUSES`), `models.py` (`Lead`, `LeadContact`, `LeadStatusChange`, then the two sub-package model imports at the bottom; `eager_defaults` so server-set columns come back with RETURNING), `schemas.py`, `service.py`, `router.py` (includes `activity.router` and `lead_forms.router` first, then the seven `/leads…` routes). Slot stubs created and left for later tickets: `activity/{__init__,models,router}.py`, `lead_forms/{models,router}.py`.
- **Migration** `migrations/versions/20261212_bf61fe995742_leads.py` (autogenerated, then trimmed): `leads`, `lead_contacts`, `lead_status_changes` with the CHECKs, the partial status/created index, the salesperson index, the trigram GIN index on the generated `search_text`, the `(lead_id, contact_id)` unique, the partial unique "one primary per lead" and `(organization_id, contact_id)` index. `alembic check` reports no drift. Upgrade, `downgrade -2`, upgrade are clean.
- **Service:** every context function calls `ctx.require(Perm.LEADS_MANAGE)`. Create validates the salesperson (`orgs.get_team_member`) and contacts (`contacts.assert_contacts_linkable`) before any write, creates inline contacts with `create_linked_contact(..., type="client", commit=False)`, and commits lead, links and the creation history row once (rollback on any error). `update_lead`, `change_status` and `archive_lead` load the row `FOR UPDATE`; contact replacement runs a Core `DELETE` before inserting the new set, so keeping a contact never trips the unique constraint. `acknowledge_lead` is one `UPDATE … WHERE acknowledged_at IS NULL` that leaves `updated_at`/`updated_by` untouched (opening is not an edit). The list uses keyset pagination on `(sort_expr, id)` with the design's sentinels, one totals query (`count`, `sum`, `sum FILTER (open)` in NUMERIC), one `get_contact_summaries` and one `get_display_names` call per page. Contact search goes only through `contacts.search_contact_ids`.
- **Interface for other tickets (AC10, AC7):** `create_lead`, `list_leads(db, ctx, LeadFilters(statuses=[…]))`, `change_status`, `list_status_history`, `get_lead_brief`, `get_lead_briefs`, `acknowledge_lead`, `system_create_inbound_lead(..., commit=False)`.
- **Errors:** foreign or archived lead, foreign contact: 404 `not_found`. Archived contact: 422 (from the contacts service). Salesperson not on the team (other org, Client/Sub member, unknown id): 422 `validation_error` with detail `{field: "body.salesperson_user_id", code: "invalid_salesperson"}`. Bad cursor: 422 `invalid_cursor`.
- **Tenancy registry:** `tests/tenancy/sections/leads_core.py`: `lead` (service list/get/update/delete plus 5 actions: change_status, acknowledge, history, brief, briefs; API list/get/update/delete plus the status and acknowledge actions), `lead_contact` (service list/get/update/delete through the parent lead), `lead_status_change` (service list/get; append-only), and the `POST /api/v1/leads` scoped route with proof `tests/leads/test_leads_api.py::test_foreign_contact_rejected`.
- **Deviation 1 (historical; resolved by the rebase onto S1-002):** before S1-002 merged, the branch carried a minimal stand-in of exactly the documented contacts interface, every piece marked `# S1-002 provides this; replaced at merge`:
  - `backend/app/modules/contacts/models.py` (`Contact`, only the columns the interface reads), `schemas.py` (`ContactType`, `ContactSummary`), `service.py` (`get_contact_summaries`, `search_contact_ids`, `assert_contacts_linkable`, `create_linked_contact`, `ContactArchivedError` code `contact_archived`);
  - `backend/migrations/versions/20261212_e5c0a7ac7001_contacts_stub_for_s1003.py` (creates `contacts`; down_revision `60fe6178a92d`);
  - `backend/tests/tenancy/sections/contacts.py` (registers the stub table with a `no_access_path_reason`).
  All of this is gone now: the branch uses S1-002's real contacts module, there is no stub migration, and the leads migration `bf61fe995742` revises S1-002's `c0a7a1c70001`. The leads tests archive a contact with plain SQL (`UPDATE contacts SET deleted_at = now()`, `tests/leads/leadkit.py::archive_contact`), which works against S1-002's table too. Interface readings I chose: `assert_contacts_linkable` is called only with ids **not already linked** (the "already linked stay allowed even if archived" rule); the archived error is asserted only as a 422, so S1-002's exact code is free.
- **Deviation 2 (small additions):** `q` that is blank after trimming means "no search" (the design said 1..100; an empty box from the SPA shouldn't be a 422); `q` with control characters is a 422 (a NUL would otherwise be a 500). Text inputs reject control characters (multi-line `notes` and `lost_reason` allow newline and tab). Duplicate `contact_id`s in one request are a 422 on `body.contacts` (the unique constraint would otherwise be a 500). `contacts: null` on PATCH is a 422 (leaving it out keeps the set). A salesperson who has left the team may stay on a lead when other fields are edited (re-sending the same id is accepted); picking them anew is a 422. An unresolvable person shows as `display_name: "Former teammate"`.
- **Deviation 3:** `LeadFilters` is a frozen dataclass (not a Pydantic model): the router validates each query parameter, so constructing it can never raise a 500.
- **After the rebase onto S1-002 (backend-dev, 2026-12-12):** the contacts stub is gone (S1-002 real module, migration `c0a7a1c70001`). Two changes. (1) Test data only: `tests/leads/test_leads_list.py` used `bob@builder.test`, which S1-002's email validation (correctly) rejects as a special-use domain; now `bob@buildco.example.com`. (2) `create_linked_contact` validation errors carry the contacts interface's own field paths (`email`, `name`, `phone`, no `body.` prefix); `leads.service._resolve_contacts` re-maps them to `body.contacts.<i>.new_contact.<field>` (`::test_contacts_interface_errors_point_at_the_lead_request`). S1-002's interface otherwise matches its documented one.

**Frontend (frontend-dev, 2026-12-12).** Built as designed on the same branch (after the backend's rebase onto S1-002). Committed as `428cbb9`.

- **API client:** `npm run gen:api` regenerated `schema.d.ts` (the seven `leads_*` operations and the `Lead*` schemas); `routeTree.gen.ts` was regenerated by the router plugin. Neither was hand-edited. `check:api` reports it is up to date.
- **Routes (thin, `RequirePermission anyOf={[PERM.LEADS_MANAGE]}` around a feature component):** `routes/_builder/leads/new.tsx` > `LeadCreatePage`, `$leadId/index.tsx` > `LeadDetail`, `$leadId/edit.tsx` > `LeadEditPage`, `board.tsx` > `board/BoardPage`, `follow-ups.tsx` > `activity/FollowUpsDuePage`, `website-form.tsx` > `form-settings/LeadFormSettingsPage`. The S1-001 route file `leads/index.tsx` is untouched; its component `features/leads/LeadsPage.tsx` is replaced.
- **`features/leads/`:**
  - `options.ts`: statuses (pipeline order), sources, project types, their labels (typed `Record<components["schemas"][…], string>`), `OPEN_LEAD_STATUSES`, sort options.
  - `filters.ts`: Zod parse of the URL params (`status[]`, `source`, `salespersonId`, `projectType`, `q`, `sort`, `order`, `view`). Invalid values are dropped, and a single `status` is accepted. Defaults are left out of the URL. The param names match S1-004's design (`salespersonId`, `source`, `projectType`).
  - `viewPreference.ts`: `getLeadsPrefs(userId, orgId)` / `setLeadsPrefs(userId, orgId, prefs)` on `localStorage["bm.leads.prefs.<userId>.<orgId>"]`, Zod-validated on read. Unreadable or blocked storage gives null. It holds only the view, option values and a teammate id.
  - `queries.ts`: `leadKeys` (`["org", orgId, "leads", …]`), `leadsInfiniteQuery` (S1-001 `cursorPageParams`), `leadQuery`, plus `useCreateLead`, `useUpdateLead`, `useChangeLeadStatus`, `useArchiveLead` and `useAcknowledgeLead`. Every mutation invalidates the `["org", orgId, "leads"]` prefix. Archive invalidates with `refetchType: "none"`, so the open detail isn't refetched into a 404 before the page navigates away. All calls go through the generated client and `unwrap`/`unwrapJson`, so success means `response.ok`.
  - `LeadsPage` (AC4, AC11, AC12): sticky header with "Add lead", `LeadsSubNav`, `LeadFilters`, then `LeadList` and `LoadMoreButton`. Loading shows skeletons, errors show a retry, and there are two empty states: "No leads yet" with an "Add your first lead" link, and "No leads match these filters" with "Clear filters", which keeps the sort. List data uses `keepPreviousData`, so changing a filter doesn't flash.
  - Startup (S1-004 AC6 groundwork): a stored `view: "board"` redirects to `/leads/board` (replace) unless the URL has `?view=list` (which the List tab carries). Stored filters are applied when the URL has none, and the unfiltered list is never requested first. The page then writes `view: "list"` and the current salesperson, source and project type.
  - `LeadFilters`: search is debounced 250 ms (refs keep re-renders from restarting the timer). Status is a group of shadcn checkboxes on 44 px label rows. Source and project type are native selects, salesperson is `TeamMemberSelect` ("Anyone"), and sort is one native select with six sort/order choices. Below `md` the panel hides behind a "Filters (n)" button with `aria-expanded`/`aria-controls`.
  - `LeadList` / `LeadCard`: cards below `md`, a table from `md`. Each shows title link (44 px), status badge, an unseen "New" badge (`is_unseen && status == new`), `<LeadCardBadgeSlot>`, contact, value via `formatMoney`, confidence, sale date and salesperson. The footer shows the count and "Open pipeline: $X" from `open_estimated_value_total`; totals come only from the API, never summed in the browser.
  - `LeadForm` (AC1 to AC3, AC6): RHF + Zod (`schemas.ts`) mirroring the backend.
    - Money is checked with S1-001 `moneyInputError` and sent as the typed string. Confidence must be a whole number 0 to 100. Text limits match, and control characters are rejected (line breaks are allowed in notes).
    - Contacts: 1 to 10 rows. Each row is S1-002's `ContactPicker` (existing, or "Create '<name>'" giving `new_contact`); new rows get optional email and phone. A native radio marks the "Primary contact", removing the primary makes the first row primary, and duplicates are caught.
    - The salesperson starts as the current user. The title hint says a blank title uses the primary contact's name.
    - Server 422s map to plain wording, never the raw validator text: `body.<field>`, `body.contacts` (`primary_contact`, `duplicate_contact`, count), `body.contacts.<i>` and `body.contacts.<i>.new_contact.{name,email,phone}`, `invalid_salesperson` and the money codes. Focus moves to the first field with an error.
    - Non-field failures show a form alert: `contact_archived`, 404, 403, 429 and empty-body 5xx. A failed save never shows the success toast.
  - `LeadCreatePage` posts and opens the new lead. `LeadEditPage` loads a fresh copy and sends **only changed fields** (`changedFields`; `contacts` is all or nothing). With no changes it sends nothing and says "No changes to save."
  - `LeadDetail` (AC5 to AC7): title, unseen badge, status as a native select, `<LeadFollowUpSlot lead>`, then fields (money via `formatMoney`, calendar date with no zone shift, lost reason when Lost), contacts (Primary and Archived badges, tap-to-call and tap-to-email links, a contact link only with `contacts.manage`), and "Created by …" / "Updated by …" in the org's time zone. A null author reads "the website form" for public-form leads. Then Edit, Archive (alert dialog), and `<LeadTimelineSlot leadId>` as the last section.
    - Choosing Lost opens `LostReasonDialog` (optional, 500-character limit with a counter, Cancel sends nothing).
    - A failed status change shows an error and the select stays on the saved status.
    - An unseen lead is acknowledged once per visit on open.
  - Slots `slots/LeadFollowUpSlot.tsx`, `LeadTimelineSlot.tsx`, `LeadCardBadgeSlot.tsx` render `null`. Each is typed as `(props: {...}) => ReactNode`, so the props contract is fixed without an unused parameter. `board/BoardPage`, `activity/FollowUpsDuePage` and `form-settings/LeadFormSettingsPage` are `PlaceholderPage` stubs under `LeadsSubNav`.
  - `LeadsSubNav`: links List (`/leads?view=list`), Board, Follow-ups and Website form, each `min-h-11`; the row scrolls sideways on its own.
  - `format.ts`: `formatCalendarDate` and `formatTimestamp`. They are feature-local; S1-001 has no shared date helper.
- **Mobile (AC11):** checked in Chromium at 375 px through Playwright: list with cards, the Filters panel open, the create form with two contacts and a 42-character name, and the detail page. There is no horizontal overflow, controls are `h-11`/`min-h-11`, and long names wrap (`min-w-0`, `[overflow-wrap:anywhere]`).
- **Existing tests touched:**
  - `src/app/placeholders.test.tsx`: dropped the `/leads` "coming soon" row (the screen is real now). The Office and Field not-allowed rows stay.
  - `e2e/tests/sprint1-shell.spec.ts`: `/leads` and `/contacts` (the latter real since S1-002, whose change missed this spec) now check heading and no overflow instead of "Coming soon". The placeholder loop keeps the project screens.
- **Deviations:**
  1. The spec's `LeadForm.test.tsx`, `LeadFilters.test.tsx` and `LeadList.test.tsx` are organised by screen instead: `LeadsPage.test.tsx` (list, filters, empty states, prefs, tabs, permissions), `LeadForm.test.tsx` (create and edit), `LeadDetail.test.tsx`, and `helpers.test.ts` (options, URL params, prefs, schema rules, server-error mapping, dates).
  2. Sort is one combined select ("Newest first", "Highest estimated value", …) rather than separate sort and order controls; it's one tap on a phone.
  3. The search box stays visible on phones; only status, source, salesperson, project type and sort are behind "Filters".
  4. A new lead opens its detail page after saving (the list is one tap away). AC1's "appears in the list" is covered by the e2e.
- **Local environment fix (no code change):** this worktree's dev DB was still at the S1-002 contacts stub schema. After the rebase the leads revision id was unchanged, so `alembic current` said head, but `contacts` lacked `trade`, and `POST /leads` with an inline contact was a 500. Both tables held 0 rows. I ran `alembic downgrade c0a7a1c70001`, dropped the empty stub `contacts`, ran `alembic stamp 60fe6178a92d` and `upgrade head`; `alembic check` is clean. Other worktrees that ran the stub migration need the same.
- **API gaps:** none blocking. Note for later: `ContactPicker` needs `contacts.manage`. Owner and PM (the only `leads.manage` roles) both hold it; a future custom role with `leads.manage` but not `contacts.manage` couldn't search contacts.

**Review round 1 fixes (2026-12-12, on `428cbb9`, rebased onto `main` `6d5a30a`). Committed as `d6ff9ba`.**
- **B1 (cursor 500s):** `leads.service._parse_cursor` now accepts only the exact formats `_sort_value` writes: `estimated_value` must fullmatch `-?[0-9]{1,12}\.[0-9]{2}` or be the sentinel `-1`, be finite, under 10^12 and unchanged by quantizing to cents; `projected_sale_date` must be `YYYY-MM-DD`; `created_at` must be an ISO timestamp ending in `+00:00` (asyncpg always returns UTC), and it is converted with `astimezone(UTC)` inside the `try` with a year range 1..9998. `ValueError`, `OverflowError` and `InvalidOperation` all become `InvalidCursorError` (422 `invalid_cursor`). `app/core/pagination.py` is unchanged (other tickets edit core); the docstring says later list modules should copy this pattern until core grows typed cursor parsers.
- **B2 (totals 500 at $1T or more):** new response-only `MoneyTotal` in `leads/schemas.py` (a `Decimal` serialized as a 2-decimal string, never a float, with no 12-digit bound; OpenAPI `{"type": "string", "format": "decimal", "pattern": "^-?[0-9]+\.[0-9]{2}$"}`). `LeadPage.estimated_value_total` and `open_estimated_value_total` use it. `core.money.Money` is unchanged. It lives in leads to avoid editing `core/money.py` alongside other tickets; its docstring says to move it next to `Money` when a second module needs aggregate totals. `schema.d.ts` still types both totals as `string`.
- **A1 (search cap):** the contacts interface offers no subquery (only `search_contact_ids`, which returns at most 500 ids), and the contacts module wasn't touched, so the cap stays and is documented in the `GET /api/v1/leads` description (OpenAPI, so `schema.d.ts` was regenerated) and in `_filter_conditions`. A structlog warning `lead_search_contact_cap_reached` is logged when the cap is hit. Title and address matches are unaffected. A complete fix needs a contacts-owned subquery or system function (follow-up for the contacts owner).
- **A2 (frontend `q` with control characters):** `filters.ts` drops a URL `q` that contains a control character (reusing `hasControlChars`: C0, DEL, C1), so it means "no search" and the list loads.
- **A3 (inbound lead org check):** `system_create_inbound_lead` now checks, before any write, that the contact belongs to `organization_id` through `contacts.get_contact_summaries`, called with a private read-only context (`_system_read_context`: only `app.access`, nil user, session and membership ids; it never reaches a write or an audit row). Foreign or unknown contact: `NotFoundError`, nothing written. Contacts has no system read function yet; a `contacts.system_*` check would be cleaner later.
- **A4:** the Build notes and Test evidence lines that described the pre-rebase state (stub migration chain, "Not committed", pre-rebase counts) are corrected or marked as pre-rebase; current counts are below.
- **A5 (projected sale date):** `projected_sale_date` is now `SaleDate`: a `YYYY-MM-DD` string (or a Python `date`, not a `datetime`). Datetime strings give 422 `date_only`; dates outside 2000-01-01..2100-12-31 give 422 `date_out_of_range`, both on `body.projected_sale_date`. The frontend form checks the same range (`SALE_DATE_MIN`/`SALE_DATE_MAX`, also as `min`/`max` on the date input); its message is "Enter a date between 2000-01-01 and 2100-12-31."

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (backend-dev, 2026-12-12), all in Docker from the worktree (compose project `hb-s1003`):**
- `ruff check .`: all checks passed. `ruff format --check .`: 192 files already formatted.
- `mypy app`: no issues in 94 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 14 source files.
- `pytest` (full, before the rebase): **1051 passed**, 0 failed, 0 skipped (853 before this ticket). The empty action parametrization that S1-001 skipped now runs (7 lead action cases). 3 warnings are the existing Sentry `send_default_pii` deprecation.
- `pytest tests/leads tests/tenancy`: 308 passed. New isolation cases, all passing: `lead-{get,list,update,delete}-{service,api}`, `lead-action0..4-service`, `lead-action0..1-api`, `lead_contact-{get,list,update,delete}-service`, `lead_status_change-{get,list}-service`.
- Concurrency: `test_concurrent_status_changes_serialize` run 11 times in a row: 11 passed.
- Alembic (current, after the rebase): single head `bf61fe995742` (leads), which revises S1-008's `195284c450dc` (projects) after the rebase onto S1-008 (`d4ca39b`); no stub migration remains. `upgrade head`, `downgrade -2`, `upgrade head` are clean; `alembic check` reports no new operations; `test_migrations.py` (base to head round trip) passes.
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

**Frontend (frontend-dev, 2026-12-12), all in Docker from the worktree (compose project `hb-s1003`):**
- `npm test` (before the rebase onto S1-002): **430 passed** in 44 files (365 before, minus the removed `/leads` placeholder row, plus 66 new: `LeadsPage.test.tsx` 25, `LeadForm.test.tsx` 15, `LeadDetail.test.tsx` 12, `helpers.test.ts` 14). `setup.ts` fails any test that logs `console.error`/`warn`, so every render also proves a clean console.
- `npm run lint`, `npm run typecheck`, `npm run format:check`: clean. `npm run check:api`: "API client is up to date". `e2e` `npm run typecheck`: clean.
- Playwright `npx playwright test tests/leads.spec.ts` (after clearing `rl:local:*`): **2 passed** (desktop-chromium, mobile-chromium 375 px). `tests/sprint1-shell.spec.ts` (updated): 2 passed. The first runs on a cold dev server failed because Vite optimised `radix-ui` mid-test (a forced reload) and because of the stale dev DB above. Neither was a code defect. The leads spec uses a 15 s expect timeout for cold-loading screens; the assertions are unchanged.

| AC | Tests (frontend) |
|---|---|
| AC1 | `LeadForm.test.tsx`: "creates a lead with an inline contact; money stays a string; status is not sent" (full POST body, salesperson pre-filled with the current user, opens the new lead), "links an existing contact and a new one, with the chosen one as primary", "removing the primary contact makes the first remaining one primary", "checks a new contact's email and phone"; `helpers.test.ts` "needs 1 to 10 contacts, each picked once, with a valid primary"; e2e `leads.spec.ts` (inline contact, title defaults to its name, status New, appears in the list) |
| AC2 | `helpers.test.ts` "lists the fixed statuses, sources and project types with their labels", "maps every field path" (`body.project_type`); `LeadForm.test.tsx` "maps server field errors…" (`body.source` gives "Choose a source from the list.") |
| AC3 | `helpers.test.ts` "accepts money up to 12 digits and 2 decimals, as a string", "accepts confidence 0 to 100 as a whole number only"; `LeadForm.test.tsx` "validates before sending…" (`1.005`, `-1`, 13 digits, `50.5`, `101`; no request) and "maps server field errors…" (`money_too_precise`); `LeadDetail.test.tsx` shows `"1000.00"` as `$1,000.00`; e2e `25000.5` displayed `$25,000.50` |
| AC4 | `LeadsPage.test.tsx`: "shows cards below md, a table from md, and the open pipeline total from the API", "filters by several statuses, source, salesperson and project type, and keeps them in the URL", "reads filters and sort from the URL (round trip) and ignores invalid values", "sorts by estimated value and projected sale date", "searches after a short pause with one request", "loads the next page", error and retry; `helpers.test.ts` URL round trip; e2e filters, search and open-pipeline total (Lost leaves it at `$0.00`) |
| AC5 | `LeadDetail.test.tsx`: "changes the status to any other status", "moving to Lost asks for an optional reason and saves it", "Lost without a reason sends null; Cancel sends nothing", "a reason over 500 characters is caught before sending", "a failed status change shows an error, keeps the saved status and no success toast"; e2e Lost with a reason |
| AC6 | `LeadForm.test.tsx` (Edit): "starts from the lead and sends only the changed fields", "changing contacts sends the whole set" (archived contact labelled), "saving without changes sends nothing", "a failed save keeps the form open with a plain error", "an archived or foreign lead shows Lead not found"; `LeadDetail.test.tsx` "archives after confirmation and returns to the list", "a failed archive stays on the lead with an error"; e2e edit |
| AC7 | `LeadDetail.test.tsx` "shows the fields, contacts, money as 2 decimals and who updated it" ("Updated by Sam Seller, Dec 2, 2026, 11:30 AM" in the org zone); "acknowledges an unseen lead once when opened" ("Created by the website form") |
| AC8 | `LeadsPage.test.tsx` "Office and Field opening %s see the not-allowed screen and make no leads request" (all 7 leads routes), "Project Manager can open the list"; existing `NavLinks.test.tsx` and `placeholders.test.tsx` (Leads hidden from and blocked for Office and Field); salesperson picker is S1-001 `TeamMemberSelect` (same-org team endpoint) |
| AC11 | `LeadsPage.test.tsx` "puts the filters behind a Filters toggle on phones" (`aria-expanded`, `md:hidden`, 44 px rows), cards `md:hidden` / table `hidden md:block`; `LeadForm.test.tsx` "is one column with 44 px controls"; e2e mobile project at 375 px with `scrollWidth - clientWidth <= 0` on the list, filters, form, detail and edit; manual 375 px screenshots checked |
| AC12 | `LeadsPage.test.tsx` "prompts to add the first lead when there are none", "says no leads match and Clear filters resets the URL params"; e2e empty list and "Clear filters" |
| Slots / prefs | `LeadDetail.test.tsx` "renders with the stub slots and no console errors"; `LeadsPage.test.tsx` "%s shows its placeholder under the Leads tabs" (board, follow-ups, website form; List links to `/leads?view=list`), "goes to the remembered board unless the List tab was chosen", "applies the remembered filters when the URL has none, and remembers new ones", "ignores unreadable stored preferences"; `helpers.test.ts` prefs storage |

**Review round 1 fixes (2026-12-12), all in Docker from the worktree (compose project `hb-s1003`), mirroring `.github/workflows/ci.yml`:**
- Backend: `ruff check .` passed; `ruff format --check .` 199 files formatted; `mypy app` clean (94 files); `mypy --explicit-package-bases -p tests.tenancy` clean (14 files); full `pytest` **1219 passed**, 0 failed (3 existing Sentry warnings; 1179 at review). `pytest tests/leads`: 218 passed.
- Frontend: `npm test` **442 passed** in 45 files (439 at review); `npm run lint`, `typecheck`, `format:check` clean; `npm run gen:api` regenerated `schema.d.ts` (only the list description changed), then `check:api` reported "API client is up to date".
- Reviewer probes (`test_probe_s1003.py`, mounted read-only): every cursor and totals probe now gives 200 or 422 (the B1 inputs give 422 `invalid_cursor`; the totals probe gives 200). 18 of 19 passed. The one failure, `test_probe_lost_reason_on_non_lost`, fails inside the test client, which can't JSON-encode a lone surrogate (`UnicodeEncodeError`), before any request is sent. That isn't a server path.
- Not re-run: Playwright (no change to e2e or screen layout).

| Finding | Tests |
|---|---|
| B1 | `test_leads_list.py::test_bad_cursor_is_422`, now through the real route in **both orders**, adding `"0001-01-01T00:00:00+05:00"`, `"9999-12-31T23:59:59-05:00"`, `+01:00`, space separator, `Z` suffix, `"1E-100000"`, `"0E-100000"`, `"1E-20"`, `"999999999999.999"`, `"1000000000000.00"`, `NaN`, `-NaN`, `sNaN`, `Infinity`, `-Infinity`, `"10"`, `"10.5"`, `" 10.00"`, Arabic-Indic digits, `"20270101"`, `"2027-W01-1"`; `::test_cursor_formats_the_server_writes_are_accepted` (sentinels `-1` and `0001-01-01`, max value, with and without microseconds, edge years; 200 in both orders) |
| B2 | `test_leads_list.py::test_totals_above_one_value_bound` (two `"999999999999.99"` leads give 200 and totals `"1999999999999.98"`) |
| A2 | `helpers.test.ts` "treats a search with control characters as no search (review A2)"; `LeadsPage.test.tsx` "ignores a search with control characters in the URL instead of failing (review A2)" (`?q=%01`: no `q` sent, list loads, no error) |
| A3 | `test_leads_interface.py::test_system_create_inbound_lead_rejects_another_orgs_contact` (another org's contact and an unknown id: `NotFoundError`, no lead, link or history rows in either org) |
| A5 | `test_leads_api.py::test_text_and_type_edge_cases_are_422` (adds `"2026-12-12T00:00:00"`, `…Z`, `1999-12-31`, `2101-01-01`, `0001-01-01`, `+10000-01-01`, the integer `20270101`); `::test_projected_sale_date_range_edges_and_errors` (2000-01-01 and 2100-12-31 accepted; `date_only` and `date_out_of_range` codes on create and PATCH; the PATCH leaves the lead unchanged); `helpers.test.ts` "accepts a projected sale date from 2000 to 2100 only, like the API (review A5)" |

---

## Review
*(code-reviewer)*

**Round 1 (code-reviewer, 2026-12-12): CHANGES REQUESTED.** 2 blocking, 5 advisory. Full review: [docs/reviews/S1-003-review-1.md](../reviews/S1-003-review-1.md).
- B1: crafted list cursors still 500 (`created_at` with an offset past the datetime range, tiny-exponent decimals like `1E-100000`, and `999999999999.999` overflowing `NUMERIC(14,2)`); `_parse_cursor` must accept only what `encode_cursor` emits and catch `OverflowError`.
- B2: `LeadPage` totals are typed `Money` (bounded below 10^12), so a filtered total of $1T or more (for example two valid $999,999,999,999.99 leads) makes `GET /api/v1/leads` 500 for the whole org; totals need an unbounded output money type plus a test.
- Checks: backend pytest 1179 passed; frontend 439 passed; Playwright leads 2/2 and shell 2/2 (the shell spec run on its own; it fails at the rate-limited company sign-up when run right after the leads spec).

**Round 2 (code-reviewer, 2026-12-12): APPROVE.** 0 blocking, 3 advisory. Full review: [docs/reviews/S1-003-review-2.md](../reviews/S1-003-review-2.md). Reviewed at `d4ca39b` on `main` `a8138a4`.
- B1 closed: `_parse_cursor` accepts only the formats the server writes. The round-1 inputs and 31 more edge cursors give 422 in both orders (never 500), and a real cursor walk over every sort returns every lead once.
- B2 closed: `MoneyTotal` is output-only, accepts `Decimal`/`int` only (never float), and serializes as a 2-decimal string. Three max-value leads total `"2999999999999.97"`.
- A1 accepted as documented. A2 and A5 closed. A3 closed, and the synthetic read-only `TenantContext` is judged safe (see A6). The rebase resolution in `placeholders.test.tsx` and `sprint1-shell.spec.ts` loses no coverage.
- Advisory: A6 replace `_system_read_context` with a contacts `system_*` read function, at the latest in S1-006 (its only caller); A7 update the ticket for the rebase onto S1-008 (`down_revision 195284c450dc`, "Not committed", counts); A8 optional canonical-UUID check in cursors.
- Checks: pytest 1314 passed; ruff and mypy clean; single Alembic head; web 523 passed, lint, typecheck and `check:api` clean; Playwright 9/10 with the one `projects.spec.ts` timeout passing 2/2 on rerun (flake, outside this ticket).
