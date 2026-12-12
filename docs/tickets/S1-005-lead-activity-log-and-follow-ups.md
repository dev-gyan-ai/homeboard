# S1-005: Lead activity log and follow-up reminders

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM |
| Size | M |
| Dependencies | S1-003 |
| Branch | `ticket/S1-005-lead-activity-log-and-follow-ups` |

---

## User story
As a **project manager**, I want **to log notes, calls and emails on a lead and set a follow-up date that reminds me**, so that **every prospect gets a timely reply and I remember what was said**.

## Context
MVP spec M2: "Activity log on each lead: notes, calls and emails logged manually, with follow-up date reminders." Logging is manual (no email sync). Reminders in this sprint are in-app only: a "Follow-ups due" list. Email and in-app bell notifications arrive with M15 in Sprint 3, so they are out of scope here. The activity log is internal and never visible to clients or subs.

## Acceptance criteria
- [ ] AC1: Given a lead detail, when a user adds an activity of type Note, Call or Email with text (1 to 2000 characters) and an optional date and time (default now), then it appears at the top of the lead's activity timeline with the author's name and time.
- [ ] AC2: Given the timeline, then it also shows system entries for lead creation and every status change (from S1-003 history) in date order, mixed with manual entries, and system entries cannot be edited or deleted.
- [ ] AC3: Given a manual entry, when its author or an Owner edits or removes it, then the change is saved; other Project Managers cannot edit someone else's entry (403). Removal is a soft delete and the removal is recorded.
- [ ] AC4: Given a lead, when the user sets a follow-up date (today or later) with an optional short note and assigns it to a team member (default: the lead's salesperson), then the lead shows "Follow up on <date>". A past date is rejected with a clear error. Setting a new follow-up replaces the old one; the user can mark it done or clear it, and the completion is added to the timeline.
- [ ] AC5: Given leads with follow-up dates, when a user opens the "Follow-ups due" list, then it shows open follow-ups assigned to them (or all, with a toggle for Owner and Project Manager) grouped as Overdue, Today and Upcoming (next 7 days), sorted by date, each linking to the lead. "Today" and "overdue" are computed in the organization's time zone (S1-001), not UTC or the browser's: a follow-up dated today is Today until local midnight in that zone, with a test for a zone far from UTC.
- [ ] AC6: Given a lead with an overdue follow-up, then the lead's card in the list shows an "Overdue" badge. (The board in S1-004 may read the same field; this ticket does not edit the board.)
- [ ] AC7: Won and Lost leads cannot receive a new follow-up, but can still receive notes.
- [ ] AC8: Permissions: Owner and Project Manager (`leads.manage`) can add and read activities and follow-ups; Office, Field, Client and Sub get 403.
- [ ] AC9: Tenancy: another organization cannot read, add to, edit or delete another organization's activities or follow-ups (404); a follow-up cannot be assigned to a user outside the organization. The new table(s) are registered in the tenant-isolation registry with isolation tests for get, list, update and delete.
- [ ] AC10: Other S1 tickets can read the count of due and overdue follow-ups through a leads service interface (used by S1-014).
- [ ] AC11: Mobile: the timeline and an "Add note" form work at 375 px with the composer pinned to the bottom, 44 px targets, and quick-pick buttons for Note, Call and Email.
- [ ] AC12: Empty states: a lead with no manual activity shows "No notes yet" plus system entries; with no follow-ups the "Follow-ups due" list says "Nothing due".

## Out of scope
- Reading or sending real email, call recording, calendar sync.
- Email, SMS or push reminders and the notification bell (M15, Sprint 3).
- Attachments on activities, @mentions, templates.
- Comments with client or sub visibility (M15).

## Dependencies
- **Depends on:** S1-003 (leads, status history).
- **Blocks:** S1-014 (dashboard shows follow-ups due).
- **Can be built in parallel with:** S1-004, S1-006, S1-007, and the projects and files tracks. It owns its own module section and its own "Follow-ups due" screen and adds a timeline panel to the lead detail (the one file it shares with S1-003; S1-003 should leave a clearly named empty slot for it).

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint1-leads-contacts-layout.md`. This ticket fills the S1-003 stubs `leads/activity/*`, the frontend slots `LeadTimelineSlot.tsx`, `LeadFollowUpSlot.tsx`, `LeadCardBadgeSlot.tsx`, the placeholder component `features/leads/activity/FollowUpsDuePage.tsx` (the route file `routes/_builder/leads/follow-ups.tsx` stays untouched), and adds its own registry section file `backend/tests/tenancy/sections/leads_activity.py`. It does not edit any other S1-003 file.

**"Today" (AC4, AC5): the organization's local date, computed on the server.** Every rule that needs "today" calls S1-001's `orgs.service.org_today(db, ctx, now=now)`, which uses the org's time zone (`organizations.settings["timezone"]`, falling back to `DEFAULT_ORG_TIMEZONE`; the product manager is adding the field to organizations). No endpoint takes a `today` parameter. Service functions that depend on the date accept an optional `now: datetime | None = None` (passed through to `org_today`) so tests can cross UTC midnight deterministically. The UI never computes "today" itself: the server returns `org_today` where the UI needs it (the date picker's minimum) and a precomputed `bucket` on each follow-up.

**Data / migrations:** one add-only migration, `…_lead_activity`.

`lead_activities`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `lead_id` | UUID NOT NULL FK `leads.id` |
| `kind` | `varchar(30) NOT NULL`, CHECK in (`note`,`call`,`email`,`follow_up_completed`) (the last is a system entry) |
| `body` | `varchar(2000) NOT NULL` |
| `occurred_at` | `timestamptz NOT NULL` |
| `author_user_id` | UUID NOT NULL FK `users.id` |
| `edited_at` | `timestamptz NULL` |
| `deleted_at`, `deleted_by_user_id` | NULL (soft delete; the removal is recorded and shown as a tombstone) |
| `created_at`, `updated_at` | timestamps |

Index `(organization_id, lead_id, occurred_at DESC)`.

`lead_follow_ups`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `lead_id` | UUID NOT NULL FK `leads.id` |
| `due_on` | `date NOT NULL` |
| `note` | `varchar(200) NULL` |
| `assignee_user_id` | UUID NOT NULL FK `users.id` |
| `status` | `varchar(12) NOT NULL default 'open'`, CHECK in (`open`,`done`,`cleared`,`replaced`) |
| `created_by_user_id` | UUID NOT NULL FK users |
| `closed_at`, `closed_by_user_id` | NULL |
| `created_at`, `updated_at` | timestamps |

Indexes: partial unique `uq_lead_follow_ups_open (organization_id, lead_id) WHERE status = 'open'` (one open follow-up per lead); `ix (organization_id, assignee_user_id, due_on) WHERE status = 'open'`; `ix (organization_id, due_on) WHERE status = 'open'`. Rows are never hard-deleted.

**Backend (module, services, endpoints, permissions, jobs):** sub-package `app/modules/leads/activity/` (`models.py`, `schemas.py`, `service.py`, `router.py`), included by S1-003's `leads/router.py`. No jobs or cron (in-app reminders only). Lead data comes only through S1-003's service functions `get_lead_brief`, `get_lead_briefs` and `list_status_history`. People: names via `orgs.service.get_display_names(db, ctx, ids)` (includes former members), assignee validation via `orgs.service.get_team_member(db, ctx, user_id)`, today via `orgs.service.org_today` (all S1-001).

*Schemas*
- `ActivityKind = Literal["note","call","email"]` (user-creatable).
- `ActivityCreate{kind, body: str (strip, 1..2000), occurred_at: AwareDatetime | None}` (default now).
- `ActivityUpdate{kind?, body?, occurred_at?}`.
- `ActivityOut{id, lead_id, kind, body, occurred_at, author: PersonRef, edited_at, can_edit: bool}`.
- `TimelineEntry{id, type: Literal["note","call","email","follow_up_completed","status_change","created","removed"], body: str | None, occurred_at, author: PersonRef | None, origin: Literal["user","public_form"], from_status, to_status, lost_reason, can_edit: bool}`. `created` and `status_change` come from `list_status_history` (`from_status` NULL means created; `author` NULL plus `origin = public_form` renders "Website form"). `removed` is the tombstone of a deleted manual entry ("Note removed by X", body NULL). System entries always have `can_edit = false` (AC2).
- `FollowUpSet{due_on: date, note: str ≤200 | None, assignee_user_id: UUID | None}`.
- `FollowUpOut{id, lead_id, lead_title, lead_status, due_on, note, assignee: PersonRef, bucket: Literal["overdue","today","upcoming","later"], status}` (`bucket` computed against the org's today).
- `LeadFollowUpState{follow_up: FollowUpOut | None, org_today: date}` (`org_today` feeds the date picker's `min`).
- `FollowUpCounts{overdue: int, due_today: int}`.

*Service (`activity/service.py`)*: every function calls `ctx.require(Perm.LEADS_MANAGE)` and loads the lead through `get_lead_brief` (foreign or archived gives 404).
```python
async def list_timeline(db, ctx, lead_id: UUID) -> list[TimelineEntry]            # newest first, max 500
async def add_activity(db, ctx, lead_id: UUID, data: ActivityCreate) -> ActivityOut
async def get_activity(db, ctx, activity_id: UUID) -> ActivityOut
async def update_activity(db, ctx, activity_id: UUID, data: ActivityUpdate) -> ActivityOut
async def remove_activity(db, ctx, activity_id: UUID) -> None
async def get_lead_follow_up(db, ctx, lead_id: UUID, *, now: datetime | None = None) -> LeadFollowUpState
async def set_follow_up(db, ctx, lead_id: UUID, data: FollowUpSet, *, now: datetime | None = None) -> FollowUpOut
async def get_follow_up(db, ctx, follow_up_id: UUID, *, now: datetime | None = None) -> FollowUpOut
async def complete_follow_up(db, ctx, follow_up_id: UUID) -> None
async def clear_follow_up(db, ctx, follow_up_id: UUID) -> None
async def list_follow_ups_due(db, ctx, *, scope: Literal["mine","all"], now: datetime | None = None) -> list[FollowUpOut]
async def count_follow_ups_due(db, ctx, *, scope: Literal["mine","all"] = "mine", now: datetime | None = None) -> FollowUpCounts   # AC10, for S1-014
```
`today = await orgs.service.org_today(db, ctx, now=now)` inside each of these; routers never pass `now`.

Rules:
- **Edit and remove (AC3):** load with `WHERE id=:id AND organization_id=:org AND deleted_at IS NULL` (missing gives 404 **before** any 403). Only `kind IN (note, call, email)` are editable (`follow_up_completed` gives 403 "System entries can't be changed"). Allowed when `author_user_id == ctx.user_id` or `ctx.role == Role.OWNER`; otherwise `PermissionDeniedError`. Edit sets `edited_at`; remove sets `deleted_at` and `deleted_by_user_id`.
- **set_follow_up (AC4, AC7):** reject when the lead status is `won` or `lost` (422 `lead_closed`, "Closed leads can't get a follow-up.") and when `due_on < today` (422 `due_in_past`, field `body.due_on`). Assignee defaults to the lead's salesperson, else `ctx.user_id`; it must be a current team member (`get_team_member` returns a member; otherwise 422 `invalid_assignee`, field `body.assignee_user_id`). In one transaction: lock the lead's open follow-up `FOR UPDATE`, set it to `replaced`, insert the new open row, commit. The partial unique index guards concurrent sets (an `IntegrityError` is retried once).
- **complete_follow_up:** open only (otherwise 422 `follow_up_closed`); set `done`, `closed_at/by`, and insert a `lead_activities` row `kind=follow_up_completed`, body "Follow-up done (due <date>)" + the note, author `ctx.user_id`. Allowed on Won/Lost leads (closing old reminders). **clear_follow_up:** set `cleared`; no timeline entry.
- **Buckets:** `overdue` `due_on < today`; `today` `= today`; `upcoming` `today < due_on ≤ today + 7`; `later` beyond. `list_follow_ups_due` returns open rows with `due_on ≤ today + 7` (overdue, today, upcoming) of non-archived leads, sorted `due_on, created_at`; `scope="mine"` filters `assignee_user_id = ctx.user_id`. Lead titles and statuses come from one batched call to S1-003's `get_lead_briefs(db, ctx, ids)`; rows whose lead is absent (archived) are dropped.
- `count_follow_ups_due` returns `overdue` and `due_today` counts for the same filter, open rows on non-archived leads only.
- Notes can still be added to Won and Lost leads (AC7); only follow-ups are blocked.

*Endpoints* (`router = APIRouter(tags=["leads"])`, all `require_permission(Perm.LEADS_MANAGE)`):

| Method and path | Request | Response | Function name |
|---|---|---|---|
| `GET /api/v1/leads/{lead_id}/timeline` | — | 200 `list[TimelineEntry]` | `list_lead_timeline` |
| `POST /api/v1/leads/{lead_id}/activities` | `ActivityCreate` | 201 `ActivityOut` | `add_lead_activity` |
| `GET /api/v1/lead-activities/{activity_id}` | — | 200 `ActivityOut` | `get_lead_activity` |
| `PATCH /api/v1/lead-activities/{activity_id}` | `ActivityUpdate` | 200 `ActivityOut`; 403; 404 | `update_lead_activity` |
| `DELETE /api/v1/lead-activities/{activity_id}` | — | 204; 403; 404 | `remove_lead_activity` |
| `GET /api/v1/leads/{lead_id}/follow-up` | — | 200 `LeadFollowUpState` | `get_lead_follow_up` |
| `PUT /api/v1/leads/{lead_id}/follow-up` | `FollowUpSet` | 200 `FollowUpOut`; 422 | `set_lead_follow_up` |
| `GET /api/v1/lead-follow-ups` | query `scope=mine\|all` (default `mine`) | 200 `list[FollowUpOut]` (flat; the UI groups by `bucket`) | `list_follow_ups_due` |
| `GET /api/v1/lead-follow-ups/{follow_up_id}` | — | 200 `FollowUpOut` | `get_follow_up` |
| `POST /api/v1/lead-follow-ups/{follow_up_id}/complete` | — | 204 | `complete_follow_up` |
| `DELETE /api/v1/lead-follow-ups/{follow_up_id}` | — | 204 (clear) | `clear_follow_up` |

`scope=all` is available to every caller with `leads.manage` (that is exactly Owner and PM, matching AC5's toggle).

**Frontend (routes, screens, components, API calls):**
- `src/features/leads/activity/`:
  - No client-side "today": buckets come from the server and the date picker's minimum from `LeadFollowUpState.org_today`.
  - `queries.ts`: `timelineQuery(leadId)` key `["org", orgId, "leads", leadId, "timeline"]`; `leadFollowUpQuery(leadId)` `["org", orgId, "leads", leadId, "follow-up"]`; `followUpsDueQuery(scope)` `["org", orgId, "leads", "follow-ups", scope]`. All under the S1-003 `leads` prefix, so lead status changes refresh them. Mutations invalidate `["org", orgId, "leads"]`.
  - `LeadTimeline.tsx`: list newest first, icon per type, author and relative time, "edited" marker, tombstones; Edit and Remove (with `alert-dialog`) only when `can_edit`. Empty state: "No notes yet" above the system entries (AC12).
  - `ActivityComposer.tsx`: quick-pick toggle buttons Note / Call / Email (44 px), textarea (1..2000 with counter), optional `datetime-local` "When" (default now). Below `md` it is `sticky bottom-0` with safe-area padding (AC11).
  - `FollowUpControl.tsx`: shows "Follow up on <date>" (plus assignee and note) or "No follow-up"; "Set follow-up" opens a dialog with a native `date` input (`min = org_today`), note, assignee via S1-001 `TeamMemberSelect` (value = `user_id`; default salesperson, else me); "Mark done" and "Clear". Disabled with an explanation on Won/Lost leads.
  - `OverdueBadge.tsx`: reads `followUpsDueQuery("all")` (one shared cached request per screen), shows "Overdue" when the lead has an `overdue` row.
  - `FollowUpsDuePage.tsx` (replaces the S1-003 `PlaceholderPage` stub; the route file is untouched): groups Overdue / Today / Upcoming, sorted by date, each row links to `/leads/$leadId`; "Mine / Everyone" toggle (two `aria-pressed` buttons); "Nothing due" via S1-001 `EmptyState` (AC12).
- Slot files (replace the S1-003 stubs): `slots/LeadTimelineSlot.tsx` renders `<ActivityComposer/>` + `<LeadTimeline/>`; `slots/LeadFollowUpSlot.tsx` renders `<FollowUpControl lead/>`; `slots/LeadCardBadgeSlot.tsx` renders `<OverdueBadge leadId/>` (this also lights up the S1-004 board card without editing it).
- shadcn components: from S1-001 (`dialog`, `alert-dialog`, `textarea`, `badge`).

**Security and tenancy:**
- Every query filters `organization_id = ctx.organization_id`; lead access goes through S1-003's org-scoped `get_lead_brief`, so a foreign `lead_id` gives 404; foreign activity and follow-up IDs give 404 before any author check (AC9).
- Assignees are validated against the caller's team directory; IDs from another org give 422 and nothing is saved.
- `leads.manage` in the route and in each service function; the author-or-Owner rule in the service (AC3).
- Activities are internal; no portal path reads them.
- "Today" is computed on the server from the org's time zone; the client can't influence it.

**Tests to write (mapped to ACs):** backend under `backend/tests/leads/activity/`.

| AC | Tests |
|---|---|
| AC1 | `test_activities.py::test_add_each_kind` (body 1 and 2000 ok; 0 and 2001 give 422; default `occurred_at` ≈ now; appears first in the timeline with author); FE `ActivityComposer.test.tsx` |
| AC2 | `test_timeline.py::test_mixes_system_and_manual_in_order` (creation, two status changes, notes interleaved by time; system entries `can_edit=false`; public-form creation has NULL author and origin `public_form`) |
| AC3 | `::test_author_can_edit_and_remove`, `::test_owner_can_edit_others`, `::test_other_pm_403` (PATCH and DELETE), `::test_removed_is_soft_and_tombstoned` (row keeps `deleted_at`/`deleted_by`; timeline shows `removed`), `::test_system_entry_not_editable` |
| AC4 | `test_follow_ups.py`: set org-today ok; org-yesterday gives 422 `due_in_past` (org time zone `America/Los_Angeles`, `now` = 2026-12-12T06:00Z, so org today is 2026-12-11: due 2026-12-11 ok, 2026-12-10 rejected); replace marks the old one `replaced` (exactly one open); default assignee is the salesperson, else the caller; mark done adds a `follow_up_completed` entry; clear; concurrent set (two sessions) leaves one open row |
| AC5 | `::test_due_list_buckets_and_scope` (overdue, today, upcoming ≤7 days, later excluded; sorted; `mine` vs `all`); `::test_buckets_use_org_local_day` (same rows, same `now` near UTC midnight: an org in `Pacific/Auckland` and one in `America/Los_Angeles` get different buckets; an org without a time zone uses `DEFAULT_ORG_TIMEZONE`); `GET /api/v1/leads/{id}/follow-up` returns `org_today`; FE `FollowUpsDuePage.test.tsx` (groups, toggle, links) |
| AC6 | FE `OverdueBadge.test.tsx` (badge only for overdue leads); `LeadCard` render with the filled slot |
| AC7 | `::test_closed_lead_no_follow_up_but_notes_ok` (won and lost give 422 `lead_closed`; note 201) |
| AC8 | `test_activity_permissions.py`: Office, Field, Client, Sub get 403 on every route; service call with an Office ctx raises |
| AC9 | section file `tests/tenancy/sections/leads_activity.py`: `lead_activity` resource (`create` returns `RecordRef(id=activity_id, path_params={"lead_id": …})`; API `list="GET /api/v1/leads/{lead_id}/timeline"` (A with B's lead id: 404 accepted), `get`/`update`/`delete` on `/api/v1/lead-activities/{id}`); `lead_follow_up` resource (`RecordRef` with `lead_id`; API `list="GET /api/v1/lead-follow-ups"`, `get="GET /api/v1/lead-follow-ups/{id}"`, `delete="DELETE /api/v1/lead-follow-ups/{id}"`, `actions=(ApiAction("POST /api/v1/lead-follow-ups/{id}/complete"),)`, plus `ApiAction("GET /api/v1/leads/{lead_id}/follow-up")`); `SCOPED_ROUTES`: `POST /api/v1/leads/{lead_id}/activities` (proof `tests/leads/activity/test_activities.py::test_activity_on_foreign_lead_404`) and `PUT /api/v1/leads/{lead_id}/follow-up` (proof `tests/leads/activity/test_follow_ups.py::test_follow_up_on_foreign_lead_404`); `::test_assignee_from_other_org_rejected` |
| AC10 | `test_follow_up_counts.py` (counts match the list; `scope`; archived leads excluded; uses the org's today) |
| AC11 | FE composer sticky class below md and quick-pick buttons; manual 375 px check recorded |
| AC12 | FE empty states ("No notes yet", "Nothing due") |

**Risks / open questions:**
1. **Org time zone:** until the product manager's time-zone field is populated, every org uses `DEFAULT_ORG_TIMEZONE` (`America/New_York`) from S1-001, so builders in other zones see the day flip at the wrong hour. No change to this ticket is needed when the field lands (`org_today` reads it).
2. Archived-lead filtering happens after the follow-up query (via `get_lead_briefs`), so `count_follow_ups_due` must use the same rule: it fetches open rows' `lead_id`s and counts only those returned by `get_lead_briefs`. Fine at MVP volumes.
3. The timeline is capped at 500 entries without pagination; enough for MVP.

**Parallel build:** can be built in parallel with S1-004, S1-006, S1-007 and the projects and files tracks. It touches only `leads/activity/*` (backend and frontend), its migration, `sections/leads_activity.py` and the three slot files. Needs S1-003 merged (and S1-001's `org_today`). Blocks S1-014 (`count_follow_ups_due`).

**Work split and order:**
1. backend-dev: migration, models, service, router, registry section file, tests.
2. frontend-dev: `make gen-api`; activity feature (including `FollowUpsDuePage`), the three slots, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
