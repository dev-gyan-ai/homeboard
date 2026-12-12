# S4-003: Workday calendar (work week and holidays) and assignable people

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling (workdays), M6/M7 (assignees) |
| Size | M |
| Dependencies | S4-001, S1-001, S1-002 |
| Branch | `ticket/S4-003-workday-calendar-and-assignable-people` |

---

## User story
As a **project manager**, I want **to say which days we work and which dates are holidays, and to pick a teammate or subcontractor from one list when I assign work**, so that **durations skip days nobody works and the right person gets the work**.

## Context
Two small pieces of shared groundwork that every later schedule, task and log ticket uses, both in the schedule module. (1) M6 "Workdays: org-level work week and holiday list": durations are counted in **workdays**, so one shared calendar with unit-tested arithmetic is needed; defaults over configuration (Monday to Friday, no holidays, one-click US federal holidays). (2) M6/M7 assign work to "team members and/or subs" (`ScheduleAssignee(user_id | contact_id)`). Team members come from the S1-001 directory; subs are contacts of type sub (S1-002), but Contacts is hidden from Field users (`contacts.manage`) while Field users create tasks and logs, so a read-only **assignable people** list without contact details is needed. A sub is always referenced by contact id so the sub portal (Sprint 6) can find their work.

## Acceptance criteria
**Workday calendar**
- [ ] AC1: Given a new or existing organization, its work week defaults to Monday to Friday with no holidays, without anyone visiting settings.
- [ ] AC2: Given a user with `schedule.edit`, when they open Schedule settings, then they can toggle each weekday as a workday (saving with none on is rejected with a field error) and save.
- [ ] AC3: Holidays: adding a date with a name (1 to 60 characters) lists it sorted by date; a duplicate date is rejected with a clear message; removal asks for confirmation; up to 500 holidays.
- [ ] AC4: "Add US federal holidays" for a chosen year adds the standard holidays with observed dates (Saturday observed Friday, Sunday observed Monday), skips dates already listed, and running it twice for the same year adds nothing the second time.
- [ ] AC5: Pure, unit-tested functions `next_workday`, `add_workdays(date, n)`, `count_workdays(start, end)` and `end_date(start, duration)` skip non-workdays and holidays: duration 1 ends the same day; Friday start with duration 3 ends Tuesday (Monday to Friday); a Monday holiday moves that end to Wednesday; correct across month ends, year ends and 29 February; correct for a Tuesday to Saturday week and a seven-day week with holidays.
- [ ] AC6: Changing the calendar never moves existing schedule items; the save response and screen state how many existing items now start or end on a non-workday (zero shows no warning).
- [ ] AC7: Permissions: every user with `schedule.view` can read the calendar; only `schedule.edit` holders (Owner, PM) change it; Field and Office get 403 on change; Client and Sub get 403; a non-member gets 404. Changes are written to the audit log.
- [ ] AC8: Empty state: no holidays shows "No holidays added" with the federal-holidays button.

**Assignable people**
- [ ] AC9: Given a user with `schedule.edit`, `schedule.progress`, `tasks.manage` or `daily_logs.manage`, when they ask for assignable people, then the list returns every active team member (id, name, role) and every non-archived sub contact (id, display name, company, trade), tagged `team` or `sub`, sorted by name within each kind, team first. It supports a search (name or company, case-insensitive, partial) and pages beyond 100 subs.
- [ ] AC10: The response never contains email, phone, address or notes (raw body has no `@`), never clients, vendors or archived contacts, never another organization's people. Office, Client and Sub get 403; a non-member 404; anonymous 401.
- [ ] AC11: A validation helper tells another module whether picked people are assignable in the caller's organization; another organization's member, a client or vendor contact, or an archived sub is rejected, never silently dropped.
- [ ] AC12: A reusable picker supports multiple choice (schedule items, up to 10) and single choice (tasks), shows team and subs in separate groups with a "Sub" badge and trade, and returns kind and id. At 375 px it is a full-screen sheet with search focused, 44 px rows, removable chips and a "Done" action.
- [ ] AC13: Empty states: no subs shows only the team group with "Add subcontractors in Contacts" (link only for users with `contacts.manage`); no search match shows "No one found".

**Cross-cutting**
- [ ] AC14: Tenancy: another organization cannot read or change this organization's work week or holidays or see its people; new tables and routes are registered in the tenant-isolation registry (sections `schedule_calendar` and `assignees`) with get, list, update and delete isolation tests.
- [ ] AC15: Mobile: the settings screen is usable at 375 px with 44 px weekday toggles and holiday rows and the phone's native date picker.

## Out of scope
- Per-project calendars, half days, working hours, regional holiday sets, automatic rescheduling when the calendar changes.
- Creating or editing subs (Contacts, S1-002; sub directory is Sprint 6), notifying subs, assigning clients.

## Dependencies
- **Depends on:** S4-001 (module, tenancy sections, permissions), S1-001 (organization time zone, team directory), S1-002 (contacts service).
- **Blocks:** S4-004, S4-005, S4-006, S4-008, S4-009, S4-010 (assignee), S4-012 (crew).
- **Can be built in parallel with:** S4-002, S4-011 (attachments part), S4-013 and S4-015. S4-005's engine may start against this ticket's agreed function signatures and merges after it.

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/calendar/**`, `schedule/assignees/**`, `tests/tenancy/sections/schedule_calendar.py`, `assignees.py`, `backend/tests/schedule/workday_cases.json`, appends to `contacts/service.py` and `contacts/schemas.py`; frontend `features/schedule/calendar/**`, `features/people/**`, `lib/workdays.ts`, `lib/workdays.cases.json`, `tools/check-workday-cases.sh` (backend-dev). Creates `schedule/calendar/impact.py` as a stub handed to S4-004. Implements **DR-0018** (display-only browser mirror).

**Data / migrations:** one add-only migration `…_schedule_calendar`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `schedule_calendars` | `organization_id UUID PK FK organizations`, `workdays smallint[] NOT NULL default '{0,1,2,3,4}'` (0 = Monday … 6 = Sunday), `updated_by_user_id UUID NULL`, timestamps | CHECK `cardinality(workdays) BETWEEN 1 AND 7 AND workdays <@ '{0,1,2,3,4,5,6}'` |
| `schedule_holidays` | `id`, `organization_id UUID NOT NULL FK`, `holiday_date date NOT NULL`, `name varchar(60) NOT NULL`, `created_by_user_id UUID NULL`, `created_at` | unique `(organization_id, holiday_date)`; CHECK `length(btrim(name)) BETWEEN 1 AND 60` |
No row in `schedule_calendars` means the default (AC1): readers return Monday to Friday; the first save upserts. No backfill needed.

**Backend (module, services, endpoints, permissions, jobs):**

*Pure workday functions (`calendar/workdays.py`, AC5), no DB:*
```python
@dataclass(frozen=True, slots=True)
class WorkCalendar:
    workdays: frozenset[int]          # date.weekday() values
    holidays: frozenset[date]
    def is_workday(self, d: date) -> bool
    def next_workday(self, d: date) -> date            # d if it is a workday, else the first workday after it (inclusive)
    def workday_after(self, d: date) -> date           # first workday strictly after d
    def add_workdays(self, d: date, n: int) -> date    # from next_workday(d), move n >= 0 workdays forward
    def end_date(self, start: date, duration: int) -> date      # add_workdays(start, duration - 1); duration >= 1
    def count_workdays(self, start: date, end: date) -> int     # inclusive; 0 when end < start
    def workdays_between(self, a: date, b: date) -> int         # signed count of workdays d with a < d <= b (b >= a), negative mirror otherwise
DEFAULT_CALENDAR = WorkCalendar(frozenset({0, 1, 2, 3, 4}), frozenset())
```
Algorithm: whole-week jumps (`n // len(workdays)` weeks) then single steps, then re-add one workday per holiday found in the covered range (sorted holiday tuple + `bisect`), repeated until stable; cost is O(n/7 + holidays in range), so the S4-005 performance targets hold. `ValueError` for `n < 0` or `duration < 1`. Golden cases (`backend/tests/schedule/workday_cases.json`) include every AC5 example (duration 1 same day; Friday + 3 → Tuesday; Monday holiday → Wednesday; month and year ends; 29 Feb 2028; Tuesday–Saturday week; seven-day week with holidays; several consecutive holidays). `tools/check-workday-cases.sh` (pre-commit hook and CI) fails if the frontend copy differs byte for byte.

*US federal holidays (`calendar/us_holidays.py`, pure):* `def us_federal_holidays(year: int) -> list[tuple[date, str]]` for 2000..2100: New Year's Day, Martin Luther King Jr. Day (3rd Mon Jan), Washington's Birthday (3rd Mon Feb), Memorial Day (last Mon May), Juneteenth (Jun 19), Independence Day, Labor Day (1st Mon Sep), Columbus Day (2nd Mon Oct), Veterans Day (Nov 11), Thanksgiving (4th Thu Nov), Christmas. Observed rule: Saturday → Friday, Sunday → Monday, name suffixed " (observed)". Returned dates are those **observed within the chosen year** (so New Year's Day of year+1 observed on 31 December is included; that of the chosen year observed on 31 December of the previous year is not).

*Service (`calendar/service.py`):*
```python
async def get_work_calendar(db, ctx) -> WorkCalendar                       # interface; tenant-scoped, no role check (callers enforce)
async def system_get_work_calendar(db, *, organization_id: UUID) -> WorkCalendar
async def get_calendar_settings(db, ctx) -> CalendarSettingsOut            # SCHEDULE_VIEW
async def update_work_week(db, ctx, data: WorkWeekIn) -> CalendarSaveOut   # SCHEDULE_EDIT
async def add_holiday(db, ctx, data: HolidayIn) -> CalendarSaveOut         # SCHEDULE_EDIT
async def remove_holiday(db, ctx, holiday_id: UUID) -> CalendarSaveOut     # SCHEDULE_EDIT
async def add_us_federal_holidays(db, ctx, year: int) -> FederalHolidaysOut   # SCHEDULE_EDIT
```
Schemas: `WorkWeekIn{workdays: list[int]}` (unique values 0..6, at least one, else 422 field `body.workdays` "Choose at least one workday."); `HolidayIn{date, name 1..60 trimmed}`; `HolidayOut{id, date, name}`; `CalendarSettingsOut{workdays, holidays: list[HolidayOut] (sorted by date)}`; `CalendarSaveOut{settings: CalendarSettingsOut, off_calendar_item_count: int}`; `FederalHolidaysOut{settings, added: int, skipped: int, off_calendar_item_count}`.
- Duplicate date: `IntegrityError` → 422 `holiday_exists` on `body.date` ("Mar 3, 2027 is already a holiday."); 501st → 422 `too_many_holidays`. Federal add uses `INSERT … ON CONFLICT (organization_id, holiday_date) DO NOTHING` and also stops at 500 (AC4 idempotent).
- **AC6:** every write computes `off_calendar_item_count` by calling `calendar/impact.py: async def count_items_off_calendar(db, *, organization_id: UUID, calendar: WorkCalendar) -> int`. This ticket creates `impact.py` returning `0`; **S4-004 owns it** afterwards and implements the SQL over `schedule_items`. No item is ever moved.
- Audit (AC7): `schedule.work_week_changed {from, to}`, `schedule.holiday_added {date, name}`, `schedule.holiday_removed {date, name}`, `schedule.federal_holidays_added {year, added}`.

*Assignable people (`assignees/`, AC9 to AC11).* New contacts interface (appended to `contacts/service.py`; contacts are never queried directly by schedule):
```python
class SubRef(BaseModel): id: UUID; display_name: str; company: str | None; trade: str | None; archived: bool
class SubRefPage(CursorPage[SubRef])
async def list_sub_refs(db, ctx, *, q: str | None, cursor: str | None, limit: int = 100) -> SubRefPage   # APP_ACCESS; type='sub', not archived; search on name/company; order sort_name, id
async def get_sub_refs(db, ctx, ids: Collection[UUID]) -> dict[UUID, SubRef]                          # APP_ACCESS; includes archived; other types and foreign ids absent
```
Assignees service:
```python
async def list_assignable(db, ctx, *, q: str | None, cursor: str | None, limit: int = 100) -> AssignablePeopleOut
    # has_any(SCHEDULE_EDIT, SCHEDULE_PROGRESS, TASKS_MANAGE, DAILY_LOGS_MANAGE)
async def validate_assignable(db, ctx, people: Sequence[PersonRefIn], *, field: str) -> None
    # BusinessRuleError(code="not_assignable", details=[{field: f"{field}.{i}", message}]) for: user not an active team member
    # of ctx's org (incl. other orgs' users), contact missing/other org/not type sub/archived; duplicates -> code "duplicate_person"
async def resolve_people(db, ctx, people: Sequence[PersonRefIn]) -> dict[tuple[PersonKind, UUID], PersonOut]
    # display names for stored refs; removed teammates -> "Former teammate" (former=True); archived subs keep their name
```
`AssignablePeopleOut{team: list[PersonOut], subs: list[PersonOut], next_cursor: str | None}`. First page: whole team (from `orgs.service.list_team_members`, filtered by `q` case-insensitively, sorted by name) plus the first subs page; pages with a cursor return only `subs`. Team entries set `role`; sub entries set `company` and `trade` (the picker shows a "Sub" badge plus trade). No email, phone, address or notes are ever selected (AC10).

*Endpoints (tag `schedule`; handler names prefixed `calendar_` / `assignees_`):*
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/schedule/calendar` | | `CalendarSettingsOut` | `SCHEDULE_VIEW` |
| `PUT /api/v1/schedule/calendar/work-week` | `WorkWeekIn` | `CalendarSaveOut` | `SCHEDULE_EDIT` |
| `POST /api/v1/schedule/calendar/holidays` | `HolidayIn` | 201 `CalendarSaveOut` | `SCHEDULE_EDIT` |
| `DELETE /api/v1/schedule/calendar/holidays/{id}` | | `CalendarSaveOut` | `SCHEDULE_EDIT` |
| `POST /api/v1/schedule/calendar/holidays/us-federal` | `{year: int 2000..2100}` | `FederalHolidaysOut` | `SCHEDULE_EDIT` |
| `GET /api/v1/schedule/assignable-people` | `q` (≤ 100), `cursor`, `limit` (≤ 100) | `AssignablePeopleOut` | `require_any_permission(SCHEDULE_EDIT, SCHEDULE_PROGRESS, TASKS_MANAGE, DAILY_LOGS_MANAGE)` |

**Frontend (routes, screens, components, API calls):**
- `lib/workdays.ts` (DR-0018): `type WorkCalendar = {workdays: ReadonlySet<number>; holidays: ReadonlySet<string>}` (ISO date strings, weekday 0 = Monday), same functions as the backend in camelCase, date-only arithmetic on `YYYY-MM-DD` strings via date-fns (`parseISO`, `addDays`), no time zones. `toWorkCalendar(settings: CalendarSettingsOut)`.
- `features/schedule/calendar/useWorkCalendar.ts` (key `["org", orgId, "schedule", "calendar"]`, `staleTime` 10 min) used by S4-004/S4-007/S4-008.
- `ScheduleSettingsPage.tsx` (replaces the placeholder at `/settings/schedule`): weekday toggles (seven 44 px toggle buttons, `aria-pressed`, Save; read-only for users without `schedule.edit`), holiday list (date via `Intl.DateTimeFormat`, name, Remove with `alert-dialog`), add form (`<input type="date">` + name), "Add US federal holidays" (year select: this and next year) showing "Added N, skipped M"; after each save, a warning when `off_calendar_item_count > 0` ("N schedule items now start or end on a non-workday. They were not moved."). Empty state (AC8) "No holidays added" with the federal button. Link "Schedule templates" to `/settings/schedule-templates` for `schedule.edit`.
- `features/people/useAssignablePeople.ts` (`useInfiniteQuery`, key `["org", orgId, "schedule", "assignable", q]`, debounced 250 ms) and `features/people/AssigneePicker.tsx` (AC12, AC13): props `{mode: "single" | "multiple"; max?: number (default 10); value: PersonRefIn[]; onChange(v: PersonRefIn[]); label: string; selectedPeople?: PersonOut[] /* names for chips */}`. Desktop: a popover with search input and two labelled groups (`role="listbox"`, options 44 px, "Sub" badge + trade); below 768 px: a full-screen `Sheet` with search focused, sticky "Done", chips with remove buttons (`aria-label="Remove <name>"`). Empty states: no subs → team group only plus "Add subcontractors in Contacts" (a link only with `contacts.manage`); no match → "No one found". Same no-combobox-library pattern as S1-002's `ContactPicker`.

**Security and tenancy:**
- All reads/writes filter `organization_id = ctx.organization_id`; holiday ids of another org → 404. Calendar change requires `schedule.edit` in route and service; reads `schedule.view`.
- Assignable list exposes ids, names, company and trade only; `validate_assignable` is the single gate every S4 module uses before storing a person (AC11), and it rejects rather than drops.
- `get_work_calendar` takes no role check because every caller (items, engine, views, templates, summaries) has already enforced its own permission; documented in the docstring.

**Tests to write (mapped to ACs):** backend in `backend/tests/schedule/`.
| AC | Tests |
|---|---|
| AC1 | `test_calendar_api.py::test_default_mon_fri_without_row`; `system_get_work_calendar` for a new org |
| AC2 | `::test_update_work_week`, `::test_empty_work_week_422_field`; FE `ScheduleSettingsPage.test.tsx` toggles and read-only for Field |
| AC3 | `::test_add_holiday_sorted`, `::test_duplicate_date_422_message`, `::test_name_length`, `::test_500_limit`; FE remove confirm |
| AC4 | `test_us_holidays.py` (2026 and 2027 lists exact; July 4 on Saturday observed Friday; on Sunday observed Monday; New Year's of next year observed Dec 31 included); `::test_federal_twice_adds_nothing`, `::test_skips_existing_date` |
| AC5 | `test_workdays.py` runs every case in `workday_cases.json` plus targeted tests; FE `workdays.test.ts` runs the copied file; `tools/check-workday-cases.sh` in CI |
| AC6 | `::test_save_returns_off_calendar_count` (stub monkeypatched to 3, UI warning test); real count test is in S4-004 |
| AC7 | `test_calendar_permissions.py`: Field and Office 403 on all writes, read 200; Client/Sub 403; non-member 404; audit rows for each write |
| AC8 | FE empty-state test |
| AC9 | `test_assignable.py::test_team_then_subs_sorted`, `::test_search_partial_case_insensitive_name_and_company`, `::test_subs_paginate_beyond_100` (150 subs) |
| AC10 | `::test_no_contact_details_raw_body` (no `@`, no phone digits from fixtures), `::test_excludes_clients_vendors_archived_other_org`, `::test_office_client_sub_403`, `::test_non_member_404`, `::test_anonymous_401` |
| AC11 | `test_validate_assignable.py` (foreign user, other org's sub, client, vendor, archived sub, removed member, duplicate → each 422 with the index field; valid mix passes); `contacts/test_sub_refs.py` |
| AC12, AC13 | FE `AssigneePicker.test.tsx` (multiple max 10, single, groups, Sub badge, chip removal, keyboard, full-screen sheet below 768 px, empty states, Contacts link only with `contacts.manage`) |
| AC14 | `sections/schedule_calendar.py`: resource `schedule_holiday` (table `schedule_holidays`; service list/delete; api delete `DELETE /api/v1/schedule/calendar/holidays/{id}`); `schedule_calendars` resource with service get/update; `ScopedRoute`s for `GET /api/v1/schedule/calendar`, the PUT, the holiday POST and the federal POST, proofs in `tests/schedule/test_calendar_isolation.py` (`::test_read_shows_only_own_holidays`, `::test_org_a_writes_never_change_b`); `sections/assignees.py`: `ScopedRoute("GET /api/v1/schedule/assignable-people", proof="tests/schedule/test_assignable.py::test_never_lists_other_org_people")` |
| AC15 | FE mobile tests (44 px toggles and rows, `type="date"` inputs); manual 375 px check recorded |

**Risks / open questions:**
1. Holidays are organization-wide; regional or per-project calendars are out of scope (ticket).
2. The browser mirror (DR-0018) must stay equal to the backend; the case file check and both test suites are the guard.

**Work split and order:** 1) backend-dev: migration, workdays + golden file + check script, US holidays, calendar service/routes, `impact.py` stub, contacts interface, assignees service/route, sections, tests. 2) frontend-dev: `make gen-api`; `lib/workdays.ts` + copied cases, `useWorkCalendar`, settings page, assignee picker, tests. **Parallel with** S4-002, S4-011 part A, S4-015 half A and the pure engine part of S4-005 (which codes against the `WorkCalendar` signature above).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
