# S4-004: Schedule items: create, edit, assign, share and update progress

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling |
| Size | M |
| Dependencies | S4-001, S4-003, S1-008 |
| Branch | `ticket/S4-004-schedule-items-data-and-api` |

---

## User story
As a **project manager**, I want **to add schedule items to a project with dates, assignees, a phase and a color**, so that **everyone knows who is doing what and when**. As a **superintendent**, I want **to update an item's percent complete from my phone**, so that **the office sees real progress**.

## Context
M6 schedule items: title, start, duration in workdays and end, assignees (team members and subs), phase, color, % complete, notes, visibility flags (spec §5 and §6). This is the first schedule vertical slice: data, API, the item form and a plain list in the Schedule tab's List slot (S4-008 later replaces it with grouping and filters). Dependencies and auto-shift come in S4-005 and S4-006; in this ticket a date change is applied directly. Flags `visible_to_client` and `visible_to_subs` default to **not shared**; the portals (Sprints 5 and 6) read through the audience interface defined here.

## Acceptance criteria
- [ ] AC1: Given a user with `schedule.edit` on a project they can see, when they create an item with a title (1 to 120 characters), a start date and a duration of 1 to 365 workdays, then it is saved with an **end date computed from the workday calendar** (S4-003) and shown in the Schedule tab's List view.
- [ ] AC2: Optional fields: phase (free text up to 60 characters, suggestions from phases already used in the project), color (one of eight named colors, default blue), percent complete (whole number 0 to 100, default 0), notes (up to 2,000 characters), assignees (up to 10, team members and sub contacts from S4-003).
- [ ] AC3: Given a start that is a weekend or holiday, then the item starts on the **next workday**, and the response and screen say so ("Moved to Monday, Mar 3 because Mar 1 is not a workday"); the end date is recalculated.
- [ ] AC4: Validation: empty or over-long title, duration 0 or over 365, percent outside 0 to 100 or fractional, invalid date, color outside the palette, more than 10 or duplicate assignees, or an assignee not assignable in this organization are rejected with field-level errors in the standard envelope. A project holds at most 1,000 items; the 1,001st is rejected with a clear message.
- [ ] AC5: Editing: `schedule.edit` holders can change any field; changing start or duration recalculates the end and is applied directly in this ticket. Deleting an item asks for confirmation and removes it (and, once S4-005 exists, its links, without moving other items).
- [ ] AC6: Progress for the field: a user with `schedule.progress` (Owner, PM, Field) on a project they are on can change **only** percent complete and notes of any item, with a one-tap control in steps 0, 25, 50, 75, 100 in the list and exact entry in the item sheet. A Field user changing any other field gets 403 and nothing changes.
- [ ] AC7: Sharing flags default to false; only `schedule.edit` holders can change them and see them; the form explains in plain words what each will do once portals exist.
- [ ] AC8: Permissions: Owner and PM create, edit, delete; Field updates progress and reads; Office reads (`schedule.view`); Client and Sub get 403. A Field user can read items only for projects they are on (404 otherwise).
- [ ] AC9: Tenancy: items, projects or assignees of another organization return 404 or are rejected, never saved; new tables are registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC10: Audience interface for portals: a service function returns items for the client audience or a sub audience (for a sub: flagged **and** assigned to that sub), never including notes or the other audience's flags. Tests prove an unshared item is never returned, a client-only item is not returned to subs (and the reverse), a sub never receives another sub's item, and notes are absent.
- [ ] AC11: Listing: items sorted by start date then creation order, assignees as names and kinds, paging that handles 1,000 items; 500 items return in under 500 ms in a test. Responses never contain budget, cost or contract fields.
- [ ] AC12: Mobile (field workflow): at 375 px the form is a full-screen sheet with native date pickers, 44 px targets and Save within thumb reach; the list shows cards with title, dates, assignees and the percent control.
- [ ] AC13: Empty state: "No schedule yet. Add your first item or apply a template." with both actions (template action appears when S4-009 lands).

## Notes (assumptions the human can override)
- Notes for subs are a separate field, added in Sprint 6 if needed; audience reads (client and sub) exclude the internal notes.

## Out of scope
- Dependencies, auto-shift, Gantt, calendar, filtered agenda, templates (S4-005 to S4-009).
- Milestones with zero duration, recurring items, resource leveling, baselines, critical path.
- Notifications (S4-006), moving items between projects.

## Dependencies
- **Depends on:** S4-001 (module, Schedule tab frame, permissions), S4-003 (assignable people, calendar), S1-008 (project visibility).
- **Blocks:** S4-005, S4-006, S4-007, S4-008, S4-009, S4-010 (optional task link), S4-014.
- **Can be built in parallel with:** S4-002, S4-011, S4-012, S4-013, S4-015. Not in parallel with S4-005 (same module files).

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/items/**`, `schedule/calendar/impact.py` (from S4-003's stub), `tests/tenancy/sections/schedule_items.py`; creates the hand-off stubs `schedule/dependencies/hooks.py` (→ S4-005) and `schedule/shift/hooks.py` (→ S4-006). Frontend: `features/schedule/items/**`, the S4-001 slots `views/list/ListView.tsx` (plain list; S4-008 replaces it), `slots/AddItemAction.tsx`, `slots/ItemSheetHost.tsx`, and creates `shift/useScheduleChange.tsx` (stub → S4-005 → S4-006) and `items/slots/ItemLinksSection.tsx` (stub → S4-005).

**Data / migrations:** one add-only migration `…_schedule_items`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `schedule_items` | `id`, `organization_id UUID NOT NULL FK organizations`, `project_id UUID NOT NULL FK projects`, `title varchar(120) NOT NULL`, `phase varchar(60) NULL`, `color varchar(10) NOT NULL default 'blue'`, `start_date date NOT NULL`, `duration_workdays smallint NOT NULL`, `end_date date NOT NULL`, `percent_complete smallint NOT NULL default 0`, `notes varchar(2000) NULL`, `visible_to_client bool NOT NULL default false`, `visible_to_subs bool NOT NULL default false`, `version int NOT NULL default 1`, `dates_changed_at timestamptz NULL`, `source_template_id UUID NULL` (no FK; S4-009), `created_by_user_id UUID NOT NULL`, `updated_by_user_id UUID NULL`, timestamps, `deleted_at timestamptz NULL` | CHECK `color IN (8 names)`, `duration_workdays BETWEEN 1 AND 365`, `percent_complete BETWEEN 0 AND 100`, `end_date >= start_date`, `length(btrim(title)) >= 1`; `ix_si_project (organization_id, project_id, start_date, created_at, id) WHERE deleted_at IS NULL`; `ix_si_dates (organization_id, end_date, start_date) WHERE deleted_at IS NULL` (agenda, overdue, today) |
| `schedule_item_assignees` | `id`, `organization_id UUID NOT NULL`, `item_id UUID NOT NULL FK schedule_items ON DELETE CASCADE`, `kind varchar(4) NOT NULL`, `user_id UUID NULL FK users`, `contact_id UUID NULL FK contacts`, `added_by_user_id UUID NULL`, `created_at` | CHECK `(kind='team' AND user_id IS NOT NULL AND contact_id IS NULL) OR (kind='sub' AND contact_id IS NOT NULL AND user_id IS NULL)`; unique `(item_id, user_id)` WHERE user_id IS NOT NULL; unique `(item_id, contact_id)` WHERE contact_id IS NOT NULL; `ix (organization_id, user_id)`; `ix (organization_id, contact_id)` (S6 sub portal) |
Items are **soft-deleted** (`deleted_at`, tech-stack §5); `end_date` is stored (computed by the service from the calendar) so range queries are index-only. `version` increments on every update (optimistic concurrency, S4-006 plan signatures). `dates_changed_at` is set whenever start or end changes after creation (S6-010 "Dates changed" tag).

**Backend (module, services, endpoints, permissions, jobs):**

*Schemas (`items/schemas.py`):*
```python
class ItemCreate(BaseModel): title: str (1..120, trimmed); start_date: date; duration_workdays: int (1..365, strict int);
    phase: str | None (≤60, trimmed, "" -> None); color: ScheduleColor = BLUE; percent_complete: int (0..100, strict int) = 0;
    notes: str | None (≤2000); assignees: list[PersonRefIn] (≤10) = []; visible_to_client: bool = False; visible_to_subs: bool = False
class ItemUpdate(BaseModel): same fields, all optional (PATCH via model_fields_set); base_version: int | None = None
class LinkRefOut(BaseModel): link_id: UUID; item_id: UUID; title: str; lag_workdays: int
class ItemOut(BaseModel): id; project_id; title; phase; color; start_date; duration_workdays; end_date; percent_complete; notes;
    assignees: list[PersonOut]; predecessors: list[LinkRefOut]; successors: list[LinkRefOut]; version; created_at; updated_at;
    visible_to_client: bool; visible_to_subs: bool   # set only when ctx.has(SCHEDULE_EDIT); routes use response_model_exclude_unset
class ItemWriteOut(BaseModel): item: ItemOut; start_snapped_from: date | None   # AC3: the requested non-workday start
class ItemPage(CursorPage[ItemOut]); class ScheduleItemRef(BaseModel): id; project_id; title; start_date; end_date; duration_workdays; percent_complete; visible_to_client
```
*Service (`items/service.py`):*
```python
async def create_item(db, ctx, project_id: UUID, data: ItemCreate) -> ItemWriteOut      # SCHEDULE_EDIT
async def update_item(db, ctx, item_id: UUID, data: ItemUpdate) -> ItemWriteOut        # see permission rule below
async def delete_item(db, ctx, item_id: UUID) -> None                                    # SCHEDULE_EDIT; soft delete
async def get_item(db, ctx, item_id: UUID) -> ItemOut                                    # SCHEDULE_VIEW
async def list_items(db, ctx, project_id: UUID, *, cursor: str | None, limit: int = 1000) -> ItemPage   # SCHEDULE_VIEW
async def list_phases(db, ctx, project_id: UUID) -> list[str]                            # distinct non-null, sorted case-insensitively
# interfaces (other S4 tickets, S5, S6)
async def list_item_refs(db, ctx, project_id) -> list[ScheduleItemRef]
async def get_item_refs(db, ctx, item_ids: Collection[UUID]) -> dict[UUID, ScheduleItemRef]   # visible projects only, not deleted
async def require_item_in_project(db, ctx, *, item_id: UUID, project_id: UUID) -> ScheduleItemRef
async def system_get_item_ref(db, *, organization_id: UUID, item_id: UUID) -> ScheduleItemRef | None   # S5-012; not deleted; filtered by organization_id
async def load_project_items(db, ctx, project_id: UUID) -> list[ScheduleItem]               # for the engine (S4-005/S4-006); caller holds the schedule lock
async def create_items_bulk(db, ctx, project_id: UUID, specs: Sequence[NewItemSpec], *, source_template_id: UUID | None, commit: bool = False) -> list[UUID]   # S4-009; no hooks, no notifications
async def apply_date_changes(db, ctx, changes: Sequence[ItemDateChange], *, actor_user_id: UUID | None) -> None   # S4-006 shift apply; sets dates, end, version+1, dates_changed_at; no commit
async def count_items(db, ctx, project_id) -> int
```
Rules:
- Every service resolves the project with `projects.service.require_visible_project` (Field only on team projects; foreign/archived → 404) and filters `organization_id = ctx.organization_id`.
- **Dates (AC1, AC3):** `cal = calendar.service.get_work_calendar(db, ctx)`; `start = cal.next_workday(requested)`; `start_snapped_from = requested if start != requested else None`; `end = cal.end_date(start, duration)`.
- **Permission on update (AC6):** if `data.model_fields_set - {"percent_complete", "notes", "base_version"}` is empty → `ctx.has_any(SCHEDULE_EDIT, SCHEDULE_PROGRESS)`, else `ctx.require(SCHEDULE_EDIT)` (403, nothing changes). Sharing flags are part of the "else" branch (AC7).
- **Cap (AC4):** create and bulk create take `schedule.locks.lock_project_schedule` then `count_items`; over 1,000 → 422 `too_many_items` ("A project can have at most 1,000 schedule items.").
- **Assignees (AC2, AC4):** max 10, duplicates rejected; `assignees.service.validate_assignable(db, ctx, refs, field="body.assignees")`; on update the list is **replaced**; added team user ids are computed for notifications.
- **Optimistic concurrency:** `base_version` mismatch → 409 `item_stale` ("This item changed. Reload and try again.").
- **Hooks (hand-off stubs created here):**
  - `dependencies/hooks.py` (→ S4-005): `links_for_items(db, ctx, item_ids) -> dict[UUID, tuple[list[LinkRefOut], list[LinkRefOut]]]` (stub `{}`), `guard_date_change(db, ctx, *, item, new_start, new_duration) -> None` (stub no-op; called inside `update_item` under the schedule lock before writing new dates), `on_item_deleted(db, ctx, *, item_id) -> None` (stub no-op; called inside `delete_item`).
  - `shift/hooks.py` (→ S4-006): `@dataclass(frozen=True) class ItemCommitted: organization_id; project_id; item_id; actor_user_id; kind: Literal["created", "updated"]; old_dates: tuple[date, date] | None; new_dates: tuple[date, date]; added_team_user_ids: tuple[UUID, ...]` and `async def after_item_committed(db, ctx, event: ItemCommitted) -> None` (stub no-op; called **after** commit by create/update).
- `list_items` builds each page with three batched queries (items, assignees, `resolve_people`) plus one `links_for_items` call, so 500 items stay under 500 ms (AC11). `limit` 1..1000 (`ScheduleLimitParam`), keyset cursor `(start_date, created_at, id)`.
- `calendar/impact.py: count_items_off_calendar(db, *, organization_id, calendar)` implemented: `SELECT count(*) FROM schedule_items WHERE organization_id = :org AND deleted_at IS NULL AND ((EXTRACT(ISODOW FROM start_date)::int - 1) <> ALL(:workdays) OR start_date = ANY(:holidays) OR (EXTRACT(ISODOW FROM end_date)::int - 1) <> ALL(:workdays) OR end_date = ANY(:holidays))`.

*Audience (`items/audience.py`, AC10; for S5/S6):*
```python
class AudienceScheduleItemOut(BaseModel): id; project_id; title; phase; color; start_date; end_date; duration_workdays; percent_complete; dates_changed_at
async def list_items_for_audience(db, ctx, *, project_id: UUID, audience: Audience, sub_contact_id: UUID | None = None) -> list[AudienceScheduleItemOut]
async def list_items_for_sub(db, ctx, *, sub_contact_id: UUID, from_date: date, to_date: date | None = None) -> list[AudienceScheduleItemOut]
async def system_list_items_for_audience(db, *, organization_id: UUID, project_id: UUID, audience: Audience, sub_contact_id: UUID | None = None) -> list[AudienceScheduleItemOut]
```
All exported through the `schedule/service.py` facade (S4-001), the only import path for S5/S6. The visibility rule lives in **one** pure function that every audience read (and S6-010's `service_sub.py`) uses: `def audience_items_clause(*, organization_id: UUID, audience: Audience, sub_contact_id: UUID | None = None) -> ColumnElement[bool]` (organization, not deleted, flag, and for subs the assignee `EXISTS`). Client: `visible_to_client`; sub: `visible_to_subs AND EXISTS(assignee row kind='sub' AND contact_id = :sub)` (`ValueError` if `sub_contact_id` is missing). Never notes, assignees or flags (the schema has no such fields). Ordered by start date, title, id. Org-scoped by `ctx.organization_id`; **the portal caller checks project membership** (docstring; same contract as S1-012).

*Endpoints (`items/router.py`, tag `schedule`, handler names prefixed `items_`):*
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/schedule-items` | `cursor`, `limit` (≤ 1000, default 1000) | `ItemPage` | `SCHEDULE_VIEW` |
| `POST /api/v1/projects/{project_id}/schedule-items` | `ItemCreate` | 201 `ItemWriteOut` | `SCHEDULE_EDIT` |
| `GET /api/v1/schedule-items/{id}` | | `ItemOut` | `SCHEDULE_VIEW` |
| `PATCH /api/v1/schedule-items/{id}` | `ItemUpdate` | `ItemWriteOut` | `require_any_permission(SCHEDULE_EDIT, SCHEDULE_PROGRESS)` + service rule |
| `DELETE /api/v1/schedule-items/{id}` | | 204 | `SCHEDULE_EDIT` |
| `GET /api/v1/projects/{project_id}/schedule-phases` | | `list[str]` | `SCHEDULE_VIEW` |
All `ItemOut` routes use `response_model_exclude_unset=True` (flags absent for non-editors). No budget, cost or contract field exists on these schemas (AC11).

**Frontend (routes, screens, components, API calls):**
- `items/api.ts`: `useScheduleItems(projectId)` (`GET …/schedule-items?limit=1000`, key `["org", orgId, "projects", projectId, "schedule", "items"]`), `useScheduleItem(id)`, `usePhases(projectId)`, mutations `useCreateItem`, `usePatchItem` (optimistic for percent), `useDeleteItem`; all invalidate `["org", orgId, "projects", projectId, "schedule"]` and `["org", orgId, "schedule", "all-jobs"]`.
- `shift/useScheduleChange.tsx` (stub here): `useScheduleChange(projectId): {saveItem(itemId, patch: ItemUpdate): Promise<SaveOutcome>; moveItem(itemId, change: {start_date?: string; duration_workdays?: number}): Promise<SaveOutcome>; addLink(input): Promise<SaveOutcome>; changeLag(linkId, lag): Promise<SaveOutcome>; dialog: ReactNode}` with `SaveOutcome = {status: "saved"} | {status: "cancelled"} | {status: "rejected"; message: string; earliestStart?: string} | {status: "error"; message: string}`. The stub's `saveItem`/`moveItem` call PATCH; `addLink`/`changeLag` return `{status: "error", message: "Not available yet"}`; `dialog` is `null`. Every caller renders `dialog`. S4-005 then S4-006 replace the implementation, never the signature.
- `items/ItemSheet.tsx` (AC1–AC7, AC12): RHF + Zod mirroring `ItemCreate`; full-screen `Sheet` below 768 px, side panel above; fields: title, start (`<input type="date">`), duration (numeric input with −/+ 44 px steppers), a live "Ends Tue, Mar 4" line and the "Moved to Monday, Mar 3 because Mar 1 is not a workday" notice computed with `lib/workdays.ts` (display only; the server's `start_snapped_from` is shown after save), phase (input + `<datalist>` from `usePhases`), color (8 swatches, `radio-group`, each with a text label for non-color meaning), percent (0–100 integer input), notes, `AssigneePicker mode="multiple" max={10}`, and for `schedule.edit` holders a "Sharing" section with two switches and plain-words help ("When the client portal opens, your client will see this item's title and dates. Notes stay private." / same for subs assigned to it). Field (progress only): every field read-only except percent and notes. `<ItemLinksSection itemId projectId/>` slot (stub `null` → S4-005). Delete with `alert-dialog`. Save sticky at the bottom (thumb reach). Saves go through `useScheduleChange(projectId).saveItem`; server `details` mapped with `applyServerErrors`.
- `slots/ItemSheetHost.tsx`: opens `ItemSheet` when `search.item` is a uuid (edit) or `"new"` (create); closing removes `item` from the URL (so notification links `/projects/{id}/schedule?item={itemId}` open the sheet, S4-006 AC15).
- `slots/AddItemAction.tsx`: "Add item" button (sets `item=new`) for `schedule.edit`.
- `views/list/ListView.tsx` (plain, AC11–AC13): cards below 768 px, table above (title, dates, phase color dot + label, assignee names, percent); `items/PercentQuickControl.tsx` (segmented 0/25/50/75/100, 44 px, `aria-label="Set progress to 50%"`) for `schedule.progress` holders (reused by S4-008); `items/ScheduleEmptyState.tsx`: "No schedule yet. Add your first item or apply a template." with Add item and `<ApplyTemplateAction projectId variant="empty"/>` (reused by S4-008).

**Security and tenancy:**
- Project visibility via `require_visible_project`; every item lookup is `id = :id AND organization_id = :org AND deleted_at IS NULL` + visible project, so foreign or invisible ids are 404; permission checks run before lookups on writes (403 first).
- Assignees validated by S4-003's single gate; another org's people are rejected (422), never saved.
- Flags only visible to and changeable by `schedule.edit`; audience reads exclude notes, assignees and flags by schema.

**Tests to write (mapped to ACs):** `backend/tests/schedule/`.
| AC | Tests |
|---|---|
| AC1 | `test_items_api.py::test_create_computes_end_from_calendar` (holiday in range), appears in list |
| AC2 | `::test_optional_fields_saved`, `::test_defaults_blue_0_unshared`; `::test_list_phases_distinct_sorted` |
| AC3 | `::test_weekend_start_snaps_to_monday_and_reports_requested`, `::test_holiday_start_snaps` |
| AC4 | `test_items_validation.py` parametrized: empty/121-char title, duration 0/366/1.5/"3", percent -1/101/50.5, bad date, bad color, 11 assignees, duplicate assignee, other org's sub → 422 with field; `::test_1001st_item_rejected` (bulk-insert 1,000 via factory) |
| AC5 | `::test_update_dates_recomputes_end`, `::test_delete_soft_and_404_after`, `::test_on_item_deleted_hook_called` |
| AC6 | `test_items_permissions.py::test_field_can_patch_percent_and_notes_only`, `::test_field_patch_title_403_nothing_changed`, `::test_field_not_on_project_404`; FE `ItemSheet.test.tsx` Field read-only fields |
| AC7 | `::test_flags_absent_for_field_and_office_raw_json`, `::test_field_cannot_set_flags_403`; FE sharing section only for `schedule.edit` |
| AC8 | role matrix (Owner/PM CRUD, Field progress + read, Office read, Client/Sub 403, non-member 404); service-level `PermissionDeniedError` test |
| AC9 | `sections/schedule_items.py`: resource `schedule_item` (get `GET /api/v1/schedule-items/{id}`, list via `RecordRef(path_params={"project_id"})`, update PATCH `{"title": "x"}`, delete); `ScopedRoute` for the create POST and phases GET, proofs in `test_items_isolation.py` (`::test_create_in_foreign_project_404`, `::test_foreign_assignee_rejected_not_saved`) |
| AC10 | `test_items_audience.py`: unshared never returned; client-only not to sub and sub-only not to client; sub gets only items assigned to them (two subs); no `notes`/`assignees`/flag keys in `model_dump`; `list_items_for_sub` spans projects; missing `sub_contact_id` raises; `system_list_items_for_audience` and `system_get_item_ref` return nothing for another `organization_id` |
| AC11 | `::test_sorted_start_then_created`, `::test_cursor_over_1000`, `::test_500_items_under_500ms` (factory bulk insert, timed call), `::test_no_money_keys` |
| AC12, AC13 | FE `ListView.test.tsx` (cards at 375 px, percent control calls PATCH), `ScheduleEmptyState.test.tsx`; manual 375 px check recorded |
| S4-003 AC6 | `test_calendar_impact.py::test_counts_items_on_new_non_workdays` (real count) |

**Risks / open questions:**
1. Until S4-005 lands, date changes apply directly with no link checks (as the ticket says). The hook stubs make the hand-off explicit.
2. Items are soft-deleted; tasks linked to a deleted item show no link (S4-010 reads refs, which exclude deleted items).

**Work split and order:** 1) backend-dev: migration, models, schemas, service, audience, router, impact SQL, hook stubs, section, tests. 2) frontend-dev: `make gen-api`; api hooks, `useScheduleChange` stub, ItemSheet, host, add action, list, percent control, empty state, tests. **Parallel with** S4-010, S4-012 core, S4-011 part A, S4-002, S4-015 half A. **Not** with S4-005 (it takes over hook files).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
