# S4-014: Job dashboard and home dashboard cards for schedule, tasks and daily logs

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M3 Projects (job dashboard, org dashboard), M6, M7, M8 |
| Size | M |
| Dependencies | S4-004, S4-008, S4-010, S4-012 |
| Branch | `ticket/S4-014-job-and-home-dashboard-cards` |

---

## User story
As a **project manager**, I want **each job's overview to show schedule progress, open tasks and the latest daily logs, and my home screen to show what is happening today and what is overdue**, so that **I know where every job stands the moment I open the app**.

## Context
Spec M3: the job dashboard shows "schedule progress, open tasks, recent daily logs and photos"; the org dashboard shows "today's schedule, overdue items". S1-010 and S1-014 left these as "Available soon" cards, each its own single file; S4-001 froze them for this ticket. This is an integration ticket: it calls the schedule, tasks and daily-logs services and edits only those card files plus new summary routes in those modules. No money or budget data.

## Acceptance criteria
- [ ] AC1: The job overview **Schedule card** shows overall progress as a whole percent (items' percent complete weighted by workdays, halves rounded up), the next three upcoming items (title, start, assignees) and a count of late items (end before today, below 100%) opening the Schedule tab filtered to overdue; with no items: "No schedule yet" and an "Add schedule" action for `schedule.edit` holders. A test: a 10-day item at 100% and a 30-day item at 0% show 25%; all complete shows 100%, none started 0%.
- [ ] AC2: The **Tasks card** shows open and overdue counts, the three most urgent open tasks (overdue first, then due date) with a one-tap done checkbox for users who may complete them, and a link to the Tasks tab; empty: "No open tasks".
- [ ] AC3: The **Daily logs card** shows the three most recent logs (date, author, one-line excerpt, Delay badge, photo count), a link to the Daily logs tab and a "+ Log" button for `daily_logs.manage` holders (opening the S4-012 form); empty: "No daily logs yet".
- [ ] AC4: Home **Today's schedule** lists items in progress today (start on or before and end on or after today in the organization's time zone) across projects the user can see, up to 10, items assigned to the user first, with project names. **Overdue items** shows counts of late schedule items and overdue tasks ("Mine" and "All"), the first five late items and links to filtered lists. Empty: "Nothing scheduled today", "Nothing overdue".
- [ ] AC5: Visibility: Field sees data only for projects they are on; Office sees the cards read-only (no "+ Log", no add actions; task checkboxes appear only where the user may complete the task, consistent with S4-010 AC4); Client and Sub get 403; no budget, cost, margin or contract data appears.
- [ ] AC6: Tenancy: every figure covers only the signed-in organization (two-organization test over counts, upcoming items, logs and tasks); new routes are registered in the tenant-isolation registry.
- [ ] AC7: Each card loads from its own request and fails independently with a Retry; with a project of 500 items, 1,000 tasks and 300 logs in an organization of 100 projects each card's data returns in under 500 ms and the home screen totals under 2 seconds.
- [ ] AC8: Mobile: at 375 px the cards stack in one column (home: Today's schedule, Overdue items, then the S1-014 cards; job overview: Schedule, Tasks, Daily logs after the header), the key facts are visible without scrolling and targets are 44 px.
- [ ] AC9: The other placeholder cards (change orders, invoices, budget, cash due) are untouched.

## Out of scope
- Recent photos card, weather on the dashboard, charts, card layout customization, budget, invoices and change-order cards (Sprints 5 and 6), client portal overview.

## Dependencies
- **Depends on:** S4-004 (items), S4-008 (agenda queries), S4-010 (tasks, overdue counting), S4-012 (logs); S1-010 and S1-014 (card slots).
- **Blocks:** nothing (S4-016 assertions on the overview are optional).
- **Can be built in parallel with:** S4-007, S4-009, S4-011, S4-013, S4-015. It edits only the S1-010 and S1-014 card files and new summary routes.

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/summary/**`, `tasks/summary/**`, `daily_logs/summary/**` (S4-001 stubs), `dashboard/router_plan.py`, `service_plan.py`, `schemas_plan.py` (S4-001 stubs), `tests/tenancy/sections/plan_dashboard.py`; frontend the five card files `features/projects/overview/cards/{ScheduleCard,TasksCard,DailyLogsCard}.tsx` and `features/home/{TodayScheduleCard,OverdueItemsCard}.tsx` (AC9: no other card, no layout file). No wiring edits: the routers are already registered by S4-001.

**Data / migrations:** none. Queries use existing indexes (`ix_si_dates`, `ix_si_project`, `ix_tasks_project`, `ix_tasks_user`, `ix_dl_project`).

**Backend (module, services, endpoints, permissions, jobs):**

*Schedule (`schedule/summary/service.py`; also the S5/S6 interface):*
```python
async def progress_summary(db, ctx, project_id: UUID, *, audience: Audience | None = None) -> ScheduleProgressOut
# ScheduleProgressOut{percent_complete: int, item_count: int, completed_count: int, late_count: int,
#                     next_items: list[{id, title, start_date, end_date, assignees: list[PersonOut]}] (≤3)}
async def late_items(db, ctx, *, mine: bool, limit: int) -> tuple[int, list[LateItemOut]]        # across visible projects
async def items_today(db, ctx, *, limit: int = 10) -> tuple[int, list[TodayItemOut]]
def weighted_percent(rows: Iterable[tuple[int, int]]) -> int    # pure; (percent, duration_workdays)
async def list_upcoming_assignments_for_contact(db, ctx, *, contact_id: UUID, days: int = 14) -> list[UpcomingAssignmentOut]
# S6-008 interface (no endpoint here): open schedule items assigned to the sub contact (kind 'sub') overlapping
# [org today, today + days], plus open tasks assigned to it due in that window or overdue (via tasks.service.list_tasks_for_contact);
# UpcomingAssignmentOut{kind: "schedule_item" | "task", id, project_id, project_name, title, start_date | None, end_date | None,
# due_date | None}; sorted by date then project name; visible projects only; requires schedule.view (tasks part skipped without tasks.view)
```
- `weighted_percent` (AC1): integers only: `S = Σ p·d`, `D = Σ d`; `0` when `D == 0`; else `(2·S + D) // (2·D)` (half rounded up). 10-day at 100 and 30-day at 0 → 25.
- Without an audience: one aggregate query (`SUM(percent * duration)`, `SUM(duration)`, `COUNT(*)`, `COUNT(*) FILTER (percent = 100)`, `COUNT(*) FILTER (end_date < :today AND percent < 100)`) plus one query for `next_items` = not complete and `start_date >= today`, ordered `start_date, title, id`, limit 3, assignees via `assignees.service.resolve_people`. With an audience (portals): same over items where the audience flag is true, and `next_items` without assignees (empty list).
- `items_today` (AC4): `start_date <= today <= end_date` over `visible_project_ids_select(ctx)`, ordered: assigned to the caller first (`EXISTS` on `schedule_item_assignees` with `user_id = ctx.user_id`), then `start_date`, project name, title; project names via `projects.service.get_project_refs`; returns the total count too.
- `today` always `orgs.service.org_today(db, ctx)`.

*Tasks (`tasks/summary/service.py`):* `project_task_summary(db, ctx, project_id) -> TaskSummaryOut{open_count, overdue_count, top: list[TaskOut] (≤3, overdue first then due date then newest, same order as S4-010's list)}` and `overdue_task_counts(db, ctx) -> {mine, all}` (open, `due_date < today`, visible projects; `mine` = `assignee_user_id = ctx.user_id`).

*Daily logs (`daily_logs/summary/service.py`):* `recent_logs(db, ctx, project_id, *, limit=3) -> LogSummaryOut{total_count, recent: list[LogListItemOut]}` reusing S4-012's list query and card fields (excerpt, Delay, `media_count` as photo count, author).

*Home (`dashboard/service_plan.py`)* only composes services: `today_schedule(db, ctx) -> TodayScheduleOut{today, total_count, items: list[TodayItemOut{id, project_id, project_name, title, start_date, end_date, percent_complete, assigned_to_me: bool}]}` and `overdue_overview(db, ctx) -> OverdueOverviewOut{today, late_items: {mine, all} | None, overdue_tasks: {mine, all} | None, first_late_items: list[LateItemOut] (≤5)}` (a section is `null` when the caller lacks `schedule.view` or `tasks.view`).

*Endpoints (each module's summary router, plus `dashboard/router_plan.py`; tags as the module):*
| Method, path | Response | Permission |
|---|---|---|
| `GET /api/v1/projects/{project_id}/schedule-summary` | `ScheduleProgressOut` | `SCHEDULE_VIEW` |
| `GET /api/v1/projects/{project_id}/tasks-summary` | `TaskSummaryOut` | any of `TASKS_VIEW`, `TASKS_MANAGE` |
| `GET /api/v1/projects/{project_id}/daily-logs-summary` | `LogSummaryOut` | any of `DAILY_LOGS_VIEW`, `DAILY_LOGS_MANAGE` |
| `GET /api/v1/dashboard/today-schedule` | `TodayScheduleOut` | `SCHEDULE_VIEW` |
| `GET /api/v1/dashboard/overdue` | `OverdueOverviewOut` | any of `SCHEDULE_VIEW`, `TASKS_VIEW` |
Project routes resolve the project through `require_visible_project` (Field: team projects; foreign → 404). Responses contain no money fields at all (AC5).

**Frontend (routes, screens, components, API calls):**
Each card is self-contained: its own `useQuery` (keys under the module's prefixes, e.g. `["org", orgId, "projects", projectId, "schedule", "summary"]`, so S4-004/S4-006/S4-010/S4-012 mutations that invalidate those prefixes refresh the cards), its own skeleton, and its own error state "Couldn't load this card." with a 44 px Retry (`refetch`) (AC7). Order and placement are unchanged from S1-010/S1-014 (AC8).
- `ScheduleCard`: big percent with a progress bar (`role="progressbar"`), "N items · N complete", next three items (title, start, assignee names), "N late" link to `/projects/$id/schedule?view=list&status=overdue`; empty "No schedule yet" with "Add schedule" (link to the Schedule tab, where S4-004/S4-009 offer add and template) for `schedule.edit`.
- `TasksCard`: "N open · N overdue", three tasks with a 44 px checkbox when `can_complete` (calls S4-010 `complete`, optimistic), link "All tasks"; empty "No open tasks".
- `DailyLogsCard`: three recent logs (date, author, one-line excerpt with ellipsis, Delay badge, camera icon + count), "All logs", "+ Log" (navigates to `/projects/$id/daily-logs?new=true`) for `daily_logs.manage`; empty "No daily logs yet".
- `TodayScheduleCard`: up to 10 rows (title, project name, dates, "You" marker), "See all" to `/schedule`; empty "Nothing scheduled today".
- `OverdueItemsCard`: Mine/All segmented control (44 px), late items and overdue tasks counts, first five late items, links to `/schedule?window=all&status=overdue` (plus `assignee=me` for Mine) and `/tasks` (Mine) or `/tasks?scope=everyone`; empty "Nothing overdue".
- Office (AC5): "+ Log" and "Add schedule" are hidden by permission. Checkboxes show only for holders of `tasks.manage`, so Office sees none on the card even for its own tasks (it can still complete those on the Tasks tab, per S4-010 AC4). This follows the AC as written; see risk 3.

**Security and tenancy:**
- Every query filters `organization_id = ctx.org` and visible projects; home figures come from `visible_project_ids_select(ctx)` so Field counts only their projects (AC5, AC6).
- Client/Sub lack every permission used → 403. The audience variant of `progress_summary` is for portal modules only and counts only items shared with that audience.

**Tests to write (mapped to ACs):** `backend/tests/dashboard/test_plan_cards.py`, plus module tests.
| AC | Tests |
|---|---|
| S6 interface | `tests/schedule/test_summary.py::test_upcoming_assignments_for_contact` (items and tasks in the window, other sub and other org excluded, completed excluded) |
| AC1 | `tests/schedule/test_summary.py::test_weighted_percent_table` (10d@100 + 30d@0 → 25; all 100 → 100; none → 0; empty → 0; 1d@50 + 2d@50 → 50; half-up case 1d@1 + 1d@0 → 1), `::test_next_three_and_late_count`, `::test_audience_counts_only_shared`; FE `ScheduleCard.test.tsx` empty state action for editors only |
| AC2 | `tests/tasks/test_summary.py::test_counts_and_top_three_order`; FE checkbox visibility by `can_complete` |
| AC3 | `tests/daily_logs/test_summary.py::test_recent_three_fields`; FE "+ Log" link with `new=true` for manage roles only |
| AC4 | `::test_today_items_spanning_today_org_tz`, `::test_mine_first_limit_10`, `::test_overdue_mine_all_counts_and_first_five` |
| AC5 | role matrix on all five routes (Owner/PM/Field/Office 200; Field off-team project 404 and home counts exclude it; Client/Sub 403); raw JSON contains no money-like keys (`budget`, `cost`, `margin`, `amount`, `price`, `contract`) |
| AC6 | `sections/plan_dashboard.py`: `ScopedRoute`s for the five routes with proofs `test_plan_cards_isolation.py::test_two_orgs_counts_items_logs_tasks_never_mix` and `::test_foreign_project_summary_404` |
| AC7 | `::test_perf_100_projects_500_items_1000_tasks_300_logs` (each route < 500 ms, seeded with bulk inserts); FE each card fails independently (one mocked 500 leaves others rendered, Retry refetches) |
| AC8 | FE 375 px single column and order, 44 px targets; manual phone check recorded |
| AC9 | FE snapshot of the overview and home layouts: other placeholder cards unchanged; diff touches only the five card files (review check) |

**Risks / open questions:**
1. "Upcoming" is defined as not complete and starting today or later; items already in progress are counted in Today's schedule and the late count, not in "next three". Product-manager may prefer including in-progress items.
2. The overview's percent ignores sharing; the portal uses the audience variant so clients see progress of shared items only.
3. **For product-manager:** S4-014 AC5 ("Office: no checkboxes") and S4-010 AC4 (Office completes its own assigned tasks) differ slightly. The design follows each AC on its own screen; suggest aligning S4-014 AC5 to "checkboxes only where the user may complete the task".

**Work split and order:** 1) backend-dev: summary services and routers in three modules, home composition, section, tests. 2) frontend-dev: `make gen-api`; five cards, tests. After S4-004, S4-008, S4-010 and S4-012 core merge. **Parallel with** S4-007, S4-009, S4-011, S4-013, S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
