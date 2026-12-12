# S4-008: Calendar (month and week), list/agenda view and the all-jobs Schedule screen

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling, M3 (org-wide schedule) |
| Size | M |
| Dependencies | S4-002 (accepted decision record), S4-003, S4-004 |
| Branch | `ticket/S4-008-calendar-list-agenda-and-all-jobs-schedule` |

---

## User story
As a **superintendent**, I want **a list of what is happening today and this week across all my jobs, and a month and week calendar for one job**, so that **I can plan my day from the truck with one hand**.

## Context
M6 views: "calendar (month/week), and a list/agenda view". The list replaces the plain list from S4-004 in the Schedule tab's List slot and also fills the top-level **Schedule** navigation entry (S4-001); the calendar uses the library chosen in S4-002 (FullCalendar is the planned candidate). Both are read-and-open only: dates change through the form or the Gantt so every change goes through the shift preview. List is the default schedule view on phones.

## Acceptance criteria
**List and agenda**
- [ ] AC1: Given a project, a `schedule.view` user can group the List view by **phase** (default) or **agenda**: Overdue, Today, This week, Next week, Later, Completed, with "today" in the organization's time zone. Overdue means end before today and below 100%.
- [ ] AC2: Rows show title, dates, phase, color, assignees, a percent bar and (for `schedule.edit` holders) icons for items shared with clients or subs; the percent quick control from S4-004 stays for `schedule.progress` holders.
- [ ] AC3: Filters: assignee (including "Me" and "Unassigned"), phase, status (Not started, In progress, Complete, Overdue) and title search; kept in the address; "Clear filters" when any is active.
- [ ] AC4: Given the **Schedule** navigation entry, the same agenda shows across all projects the user can see (Field: only projects they are on), defaulting to "Me, this week", with the project name linking to that project's schedule and a project filter. 500 items across 20 projects load the first page in under 1 second with "Load more", sorted by start then project name.
- [ ] AC5: An item spanning today appears under Today even if it started earlier; one that ended yesterday at 100% appears only under Completed; group counts match the rows.

**Calendar**
- [ ] AC6: In the Calendar view, Month shows each item as a colored bar across its days (title visible), weekends and holidays shaded with the holiday name, today highlighted; Week shows seven days with percent complete; Previous, Next and Today work; the chosen view and date live in the address.
- [ ] AC7: A day with more items than fit shows "+N more" opening that day's full list; clicking an item opens the item sheet (S4-004); an assignee (including "Me") and phase filter applies, kept in the address.
- [ ] AC8: Only items overlapping the visible range are requested; 500 items render a month in under 1 second in a test. The calendar is read-only for every role (no dragging or handles).
- [ ] AC9: An item spanning a month boundary or year end shows correctly in both months; a one-day item is visible; an empty month shows "Nothing scheduled this month"; the first weekday follows the browser locale; day cells and items have accessible names ("Tuesday, March 4, 2 items").

**Cross-cutting**
- [ ] AC10: Permissions and visibility: Owner, PM and Office see all projects' items (Office read-only); Field sees only assigned projects; Client and Sub get 403. Sharing icons are shown only to `schedule.edit` holders.
- [ ] AC11: Tenancy: items from another organization never appear in any list, count, calendar or filter option (phases, assignees); the all-jobs and range endpoints are registered in the tenant-isolation registry with two-organization tests.
- [ ] AC12: Mobile (field workflow): at 375 px list rows are cards with 44 px targets, Today and This week are visible without scrolling on a typical day, filters open in a bottom sheet, the calendar's week view is a vertical day list (default on phones) and its month view shows day dots with the selected day's items below; no horizontal scroll.
- [ ] AC13: Empty states: "Nothing scheduled today", "No items match these filters" with Clear, "You're not on any projects yet" (Field) or a create-project link (for `projects.manage`).

## Out of scope
- Printing, PDF export, shared links, saved filters, grouping by assignee, dragging or creating items in the calendar.
- Calendar sync to Google or Outlook (Phase 5), time-of-day scheduling, tasks and logs on the calendar (My Tasks is S4-010).

## Dependencies
- **Depends on:** S4-002 (calendar library decision), S4-003 (calendar shading), S4-004 (items), S4-001 (nav entry and frame).
- **Blocks:** S4-014 (home card reuses the agenda query).
- **Can be built in parallel with:** S4-005 to S4-007, S4-009 to S4-013, S4-015 (it owns the List and Calendar view components and the `/schedule` screen only).

---

## Technical approach
*(cto-architect)*

Calendar library per **DR-0015**: FullCalendar v7 standard plugins (day grid, list), lazy-loaded, read-only. **Owns:** `schedule/views/**`, `tests/tenancy/sections/schedule_views.py`; frontend `features/schedule/views/list/**` (replaces S4-004's plain `ListView.tsx`), `views/calendar/**`, `features/schedule/agenda/**` except `allJobsSearch.ts` (S4-001). Reuses S4-004's `PercentQuickControl`, `ScheduleEmptyState`, item sheet (`?item=`), S4-003's `useWorkCalendar`, `AssigneePicker` data.

**Data / migrations:** none (S4-004's `ix_si_dates` and `ix_si_project` indexes serve these queries).

**Backend (module, services, endpoints, permissions, jobs):**

*Shared rules (`views/service.py`, pure helpers unit-tested):*
```python
class ItemStatus(StrEnum): NOT_STARTED; IN_PROGRESS; COMPLETE; OVERDUE
class AgendaBucket(StrEnum): OVERDUE; TODAY; THIS_WEEK; NEXT_WEEK; LATER; COMPLETED
def item_status(start, end, percent, today) -> ItemStatus      # complete: 100; overdue: end < today and < 100; in_progress: start <= today or percent > 0; else not_started
def agenda_bucket(start, end, percent, today, week_start: int) -> AgendaBucket
    # COMPLETED if percent == 100; OVERDUE if end < today; TODAY if start <= today <= end;
    # THIS_WEEK if start <= end_of_week(today); NEXT_WEEK if start <= end_of_next_week; else LATER
```
`week_start` (0 = Monday … 6 = Sunday) comes from the client (browser locale, AC9) as a query parameter, default Monday. "Today" is `orgs.service.org_today(db, ctx)` (AC1, AC5). Filters (all optional, AND): `assignee` (`me` = team row for `ctx.user_id`; `unassigned` = no assignee rows; `team:<uuid>`; `sub:<uuid>`), `phase` (exact; `__none__` for "No phase"), `status` (`ItemStatus`), `q` (title `ILIKE`, escaped, ≤ 100).

*Service:*
```python
async def project_agenda(db, ctx, project_id: UUID, f: AgendaFilters, *, group: Literal["phase", "agenda"], week_start: int) -> ProjectAgendaOut
async def all_jobs_agenda(db, ctx, f: AllJobsFilters, *, week_start: int, cursor: str | None, limit: int = 50) -> AllJobsAgendaPage
async def project_range(db, ctx, project_id: UUID, *, start: date, end: date, f: AgendaFilters) -> list[RangeItemOut]
async def project_filter_options(db, ctx, project_id: UUID) -> FilterOptionsOut
async def all_jobs_filter_options(db, ctx) -> FilterOptionsOut          # projects visible to ctx, plus phases/assignees present in them
```
- `ProjectAgendaOut{today, groups: list[{key: str, label: str, count: int, items: list[AgendaItemOut]}]}`: one project (≤ 1,000 items) returned whole; groups by phase (phase order = earliest start in phase, "No phase" last) or by bucket in the bucket order above. Counts equal rows (AC5).
- `AgendaItemOut{id, project_id, project_name, title, phase, color, start_date, end_date, percent_complete, status, bucket, assignees: list[PersonOut], shared_with_client?: bool, shared_with_subs?: bool}` (sharing keys set only for `schedule.edit`, `response_model_exclude_unset`, AC2/AC10).
- **All jobs (AC4):** projects restricted by `projects.service.visible_project_ids_select(ctx)` (Field: team projects only, AC10). Default filters (applied by the frontend's defaults, not the server): `assignee=me`, `window=this_week` (= buckets OVERDUE, TODAY, THIS_WEEK). `window=next_week` adds NEXT_WEEK; `all` adds LATER (COMPLETED shown only with `status=complete`). Sort `start_date, project_name, id`, keyset cursor; `AllJobsAgendaPage{items, next_cursor, today, counts: dict[AgendaBucket, int]}` where `counts` is one grouped `COUNT` over the whole filter (so headings stay correct while paging). Query: `schedule_items` JOIN the project ids select, with `project_name` via `projects.service.get_project_refs` for the page's ids (no direct projects-table query).
- **Range (AC8):** items overlapping `[start, end]` (`start_date <= :end AND end_date >= :start`), span ≤ 62 days (422 otherwise); `RangeItemOut{id, title, color, phase, start_date, end_date, percent_complete}`.
- **Filter options (AC11):** phases and assignees present in the visible items only (`PersonOut` via `assignees.service.resolve_people`).

*Endpoints (`views/router.py`, tag `schedule`, handlers prefixed `views_`; all `SCHEDULE_VIEW`):*
| Method, path | Query | Response |
|---|---|---|
| `GET /api/v1/projects/{project_id}/schedule-agenda` | `group`, `week_start`, filters | `ProjectAgendaOut` |
| `GET /api/v1/projects/{project_id}/schedule-range` | `start`, `end`, `assignee`, `phase` | `list[RangeItemOut]` |
| `GET /api/v1/projects/{project_id}/schedule-filters` | | `FilterOptionsOut` |
| `GET /api/v1/schedule/agenda` | `window`, `project_id`, `week_start`, filters, `cursor`, `limit` (≤ 100) | `AllJobsAgendaPage` |
| `GET /api/v1/schedule/filters` | | `FilterOptionsOut` (`projects: list[{id, name}]` added) |

**Frontend (routes, screens, components, API calls):**
- `agenda/api.ts`: `useProjectAgenda`, `useAllJobsAgenda` (`useInfiniteQuery`, key `["org", orgId, "schedule", "all-jobs", params]`), `useProjectRange`, `useFilterOptions`. `week_start` from `new Intl.Locale(navigator.language).getWeekInfo?.().firstDay` (fallback: Sunday for `en-US`, else Monday).
- `agenda/AgendaList.tsx` (shared by the List view, `/schedule` and S4-014): group headings with counts (`<h3>` + list), rows as cards below 768 px and a compact table above: title, dates, phase color dot + label, assignee names, percent bar (`role="progressbar"`), project name link (all-jobs only, to `/projects/$id/schedule?view=list`), sharing icons with `aria-label` for `schedule.edit`, `PercentQuickControl` for `schedule.progress`; tapping a row opens the item sheet (`?item=`). Today and This week groups come first after Overdue, so they show without scrolling on a typical day (AC12).
- `agenda/FiltersBar.tsx` / `FiltersSheet.tsx`: assignee (Me, Unassigned, people from filter options), phase, status, search (debounced 250 ms); inline on desktop, a bottom `Sheet` with 44 px rows below 768 px; "Clear filters" when any is active; all values in the URL (`scheduleSearch.ts` / `allJobsSearch.ts`, AC3).
- `views/list/ListView.tsx` (replaces S4-004's): group toggle Phase/Agenda (`group` param), `FiltersBar`, `AgendaList`; empty states (AC13): no items → `ScheduleEmptyState`; no match → "No items match these filters" with Clear.
- `AllJobsSchedulePage.tsx` (`/schedule`): window tabs (This week, Next week, All upcoming), project filter, `AgendaList` with "Load more"; defaults `assignee=me`, `window=this_week`; empty states "Nothing scheduled today" (no rows in Today), "You're not on any projects yet" (Field with no visible projects, from filter options), create-project link for `projects.manage`.
- `views/calendar/CalendarView.tsx` (AC6–AC9, AC12): `React.lazy` chunk importing `@fullcalendar/react@7` with day-grid and list plugins (no interaction plugin: read-only for every role). `cal` (`month`/`week`) and `date` live in the URL; default `week` below 768 px, `month` above. Events from `useProjectRange` for the visible range only (`datesSet` callback updates `date` and the query). Month: `dayGridMonth`, `dayMaxEvents: true` ("+N more" opens a day list sheet), event bars colored by item color with the title; weekend and holiday cells shaded via `dayCellClassNames` using `useWorkCalendar` + `lib/workdays.ts`, holiday name rendered in `dayCellContent`; today highlighted; `firstDay` from the locale; day cells get `aria-label` "Tuesday, March 4, 2 items". Week: desktop `dayGridWeek` with percent in event content; phones `listWeek` (vertical day list). Phone month: `dayGridMonth` with `eventDisplay: "list-item"` dots and the selected day's items listed below (from the same range data). Empty month: "Nothing scheduled this month". Previous/Next/Today buttons 44 px. Filters (assignee, phase) shared with the list.
- `frontend/scripts/postbuild-checks/chunk-sizes.mjs` (created here; run after `vite build` by S4-001's CI step): reads `dist/.vite/manifest.json`, gzips the lazy chunks whose source is `views/calendar/CalendarView.tsx` (≤ 80 KB) and `views/gantt/GanttView.tsx` (≤ 60 KB, DR-0015), skips a chunk that doesn't exist yet with a notice; S4-007 relies on it without editing it. `e2e/tests/calendar-performance.spec.ts` renders 500 items in a month ≤ 1,000 ms (DR-0015).

**Security and tenancy:**
- Every query starts from items with `organization_id = ctx.org`, not deleted, and (project endpoints) `require_visible_project` or (all-jobs) `visible_project_ids_select(ctx)`; filter options are derived only from those rows, so another organization's phases and people never appear (AC11).
- Sharing flags only for `schedule.edit`; Client/Sub have no `schedule.view` (403).

**Tests to write (mapped to ACs):** `backend/tests/schedule/test_views*.py`; FE next to components.
| AC | Tests |
|---|---|
| AC1 | `test_views_rules.py` (pure): `agenda_bucket` and `item_status` tables incl. week ends for Monday and Sunday week starts; `::test_project_agenda_by_phase_and_by_bucket`; `::test_today_uses_org_timezone` (zone where UTC date differs) |
| AC2 | `::test_sharing_keys_only_for_editors_raw_json`; FE row content and percent control visibility |
| AC3 | `::test_filters_assignee_me_unassigned_team_sub_phase_status_q`; FE filters write and read the URL, Clear |
| AC4 | `::test_all_jobs_visible_projects_only_field`, `::test_default_window_this_week`, `::test_500_items_20_projects_first_page_under_1s`, `::test_sorted_start_project_name`, `::test_counts_cover_all_pages` |
| AC5 | `::test_spanning_today_in_today`, `::test_ended_yesterday_100_only_completed`, `::test_group_counts_match_rows` |
| AC6 | FE `CalendarView.test.tsx` (FullCalendar rendered with mocked range data: month bars, shading classes for weekend/holiday with name, today class, URL `cal`/`date` updates, Previous/Next/Today) |
| AC7 | FE "+N more" opens the day list; event click sets `item`; filters applied |
| AC8 | `::test_range_returns_overlapping_only`, `::test_range_over_62_days_422`; `calendar-performance.spec.ts`; FE: no interaction plugin imported (module import assertion) and no drag handles |
| AC9 | `::test_range_month_boundary_and_year_end`; FE one-day item visible, empty month text, `firstDay` from locale, cell `aria-label` |
| AC10 | role matrix (Owner/PM/Office all projects, Field assigned only, Client/Sub 403) |
| AC11 | `sections/schedule_views.py`: `ScopedRoute`s for all five routes with proofs in `test_views_isolation.py` (`::test_two_orgs_agenda_counts_and_options_never_mix`, `::test_project_routes_foreign_project_404`) |
| AC12, AC13 | FE mobile: cards 44 px, filters bottom sheet, `listWeek` default on phones, month dots + selected-day list, no horizontal scroll; empty-state texts; manual 375 px check recorded |

**Risks / open questions:**
1. FullCalendar v7 package paths changed from v6 (sub-path imports); pin the exact minor version accepted in DR-0015.
2. "This week" depends on the browser's first weekday; the server receives it explicitly, so counts stay consistent per user.

**Work split and order:** 1) backend-dev: rules, service, router, section, tests. 2) frontend-dev: `make gen-api`; agenda components, list view, all-jobs page, calendar view, perf spec, tests. Calendar part waits for DR-0015 acceptance; the list and all-jobs parts do not. **Parallel with** S4-005 to S4-007, S4-009 to S4-013, S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
