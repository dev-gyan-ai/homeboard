# Sprint 4: Plan and build, module layout and file ownership

*cto-architect, 2026-12-12. Applies to S4-001 .. S4-016. Builds on the S1-001 contract (module registry, tenancy sections, `RecordRef`/`ScopedRoute`/`ApiAction`, `core/pagination`, `RequirePermission`, merge rules for generated files and Alembic heads), the S2-001 additions (`projects.service.visible_project_ids_select / get_project_refs`) and the S3-001 collectors and services in `docs/architecture/sprint3-win-layout.md` (nav, project-tab, notification-event and comment-target collectors; `core.after_commit`; `core.richtext`; `notifications.service.notify`; `lib/datetime.ts`).*

S4-001 lays down every shared edit and every slot. After it merges, each file below belongs to exactly one ticket at a time. A file handed from one ticket to the next (marked "→") is only ever edited by tickets that are **sequential** in the waves table, never by two parallel branches.

## Build order (waves)

| Wave | Tickets (parallel inside a wave) | Needs merged |
|---|---|---|
| 0 | S4-001; S4-002 (spike, no repo files merged); S4-015 half A (merges after S4-001) | Sprints 1 to 3 (S2-001, S3-001 at least) |
| 1 | S4-003; S4-011 part A (attachments, video); S4-005 engine only (pure, against agreed types) | S4-001 |
| 2 | S4-004; S4-010; S4-012 core | S4-003 (S4-012 core also S3-002) |
| 3 | S4-005 (links, guard, engine merge); S4-008 (needs DR-0015 accepted); S4-011 part B (task photos); S4-012 media | S4-004; S4-010 for S4-011B; S4-011A for S4-012 media |
| 4 | S4-006; S4-009; S4-013; S4-014 | S4-005 (S4-006, S4-009); S4-012 (S4-013); S4-004, S4-008, S4-010, S4-012 (S4-014) |
| 5 | S4-007 (needs DR-0015 accepted); S4-015 half B | S4-006; S4-010, S4-011, S4-012 |
| 6 | S4-016 | all above |

## Backend

```
backend/app/core/people.py              # S4-001 (new core file, frozen): PersonKind, PersonRefIn, PersonOut
backend/app/core/permissions.py         # S4-001: Perm.SCHEDULE_PROGRESS, TASKS_VIEW, DAILY_LOGS_VIEW; default map; Field loses schedule.edit
backend/app/core/storage.py             # S4-001: inline allowlist adds video/mp4, video/webm, video/quicktime
backend/app/modules/registry.py         # S4-001 adds schedule, tasks, daily_logs routers, tags, jobs (frozen again)
backend/app/models_registry.py          # S4-001 imports the three aggregators (frozen again)
backend/app/modules/notifications/events/{schedule,tasks}.py   # S4-001 (new files in the S3 collector): 3 event keys
backend/app/modules/projects/service.py # S4-001 appends users_who_can_see_project, system_users_who_can_see_project, system_get_project_brief
backend/app/modules/{schedule,tasks,daily_logs}/service.py   # S4-001 (frozen facades: re-export the S5/S6 interface below; stubs with final signatures live in the owning sub-package files)
.github/workflows/<ci>.yml              # S4-001: one step `node scripts/postbuild-checks.mjs` (runs frontend/scripts/postbuild-checks/*.mjs: chunk-sizes S4-008, service-worker S4-015)
backend/app/modules/files/models.py     # S4-001 adds one import line for models_attachments
backend/app/modules/files/router.py     # S4-001 includes router_attachments
backend/app/modules/dashboard/router.py # S4-001 includes router_plan
backend/migrations/versions/…_s4_permissions.py   # S4-001 data migration

backend/app/modules/schedule/           # tag "schedule"
  __init__.py enums.py limits.py locks.py models.py router.py   # S4-001 (frozen)
  jobs.py                               # S4-001 stub -> S4-006
  calendar/   __init__ models schemas service router workdays us_holidays impact   # stubs by S4-001 -> S4-003 (impact.py -> S4-004)
  assignees/  __init__ schemas service router                                     # -> S4-003
  items/      __init__ models schemas service router audience                     # -> S4-004
  dependencies/ __init__ models schemas service router hooks                      # stubs; hooks.py created by S4-004 -> S4-005
  engine/     __init__ types plan                                                 # S4-005 (new, pure)
  shift/      __init__ models schemas service router hooks notifications          # stubs; hooks.py created by S4-004 -> S4-006
  views/      __init__ schemas service router                                     # -> S4-008
  templates/  __init__ models schemas service router layout starter/*.json        # -> S4-009
  summary/    __init__ schemas service router                                     # -> S4-014

backend/app/modules/tasks/              # tag "tasks"
  __init__.py enums.py models.py router.py    # S4-001 (frozen)
  jobs.py                                     # S4-001 stub -> S4-010
  core/  __init__ models schemas service router   # -> S4-010
  mine/  __init__ schemas service router          # -> S4-010
  media/ __init__ schemas service router          # -> S4-011
  summary/ __init__ schemas service router        # -> S4-014

backend/app/modules/daily_logs/         # tag "daily_logs"
  __init__.py models.py router.py             # S4-001 (frozen)
  jobs.py                                     # S4-001 (empty JOBS; no weather job)
  core/   __init__ models schemas service router audience rich_notes   # -> S4-012
  media/  __init__ schemas service router                             # -> S4-012
  weather/ __init__ schemas service   # stubs by S4-001 -> S4-013 (manual weather: picklist, high/low °F, precipitation yes/no, note; no router, model, job, provider or settings; DR-0017 rejected 2026-12-12)
  summary/ __init__ schemas service router                            # -> S4-014

backend/app/modules/files/
  models_attachments.py service_attachments.py schemas_attachments.py router_attachments.py   # stubs by S4-001 -> S4-011
  types.py                                    # S4-011 (adds video types)
backend/app/modules/contacts/service.py, schemas.py   # S4-003 appends list_sub_refs / get_sub_refs
backend/app/modules/dashboard/router_plan.py service_plan.py schemas_plan.py   # stub by S4-001 -> S4-014
```

Rules (in addition to S1 and S2):
- **Sub-packages of one module** may import each other's models and helpers; across modules, services only. FKs to another module's table by table name (`ForeignKey("schedule_items.id")`).
- **Schedule writes that change dates or links** (create, date change, delete, link add/remove/lag, shift apply, extend, template apply) first call `schedule.locks.lock_project_schedule(db, organization_id=…, project_id=…)` (`pg_advisory_xact_lock` on a hash of `schedule:` plus the project id), so two writers never compute plans from the same stale state.
- **Workday arithmetic** only through `schedule.calendar.workdays` (backend) and `lib/workdays.ts` (display only, DR-0018).
- **Notifications** are sent from jobs after commit (`enqueue()` after the commit, or registered with `core.after_commit.defer` in `commit=False` functions; enqueue failure is logged, never rolls back). Jobs call S3's `notifications.service.notify(organization_id=…)` with a dedupe key and commit.
- **Visibility:** schedule items and daily logs have `visible_to_client` and `visible_to_subs`, default false, only `schedule.edit` (items) or Owner/PM (logs) change them; audience reads never return notes (items), crew, flags or edit history. Attachments are visible to an audience exactly when their parent is (S4-011).
- **Permission catalogue after S4-001:** `schedule.view` (Owner, PM, Field, Office), `schedule.edit` (Owner, PM), `schedule.progress` (Owner, PM, Field), `tasks.view` (Owner, PM, Field, Office), `tasks.manage` (Owner, PM, Field), `daily_logs.view` (Owner, PM, Field, Office), `daily_logs.manage` (Owner, PM, Field). "Edit any log" uses `projects.manage` (Owner, PM).

### Tenant-isolation sections (S4-001 creates each empty; one owner each)
`schedule_calendar.py` and `assignees.py` (S4-003), `schedule_items.py` (S4-004), `schedule_dependencies.py` (S4-005), `schedule_shift.py` and `schedule_notifications.py` (S4-006), `schedule_views.py` (S4-008), `schedule_templates.py` (S4-009), `tasks_core.py` and `tasks_mine.py` (S4-010), `files_attachments.py` and `tasks_media.py` (S4-011), `daily_logs_core.py` and `daily_logs_media.py` (S4-012), `plan_dashboard.py` (S4-014). No weather section (manual weather is part of the `daily_log` row).

### Jobs
`schedule.notify_batch`, `schedule.notify_assigned` (S4-006, `schedule/jobs.py`); `tasks.notify_assigned` (S4-010, `tasks/jobs.py`). `daily_logs/jobs.py` stays empty (no weather job).

## Frontend

```
src/features/orgs/perms.ts                      # S4-001: PERM.scheduleProgress, tasksView, dailyLogsView
src/app/nav.ts                                  # S4-001: NavItem type gains mobilePrimary?: boolean (only edit; collector frozen again)
src/app/nav/{schedule,my-tasks}.nav.ts          # S4-001 (orders 45, 46); mobilePrimary also set in dashboard.nav.ts, projects.nav.ts
src/features/projects/frame/tabs/{schedule,tasks,daily-logs}.tab.ts   # S4-001 (orders 50, 55, 60, reserved by S3)
src/components/layout/AppShell.tsx, UserMenu.tsx # S4-001: render the four PWA/bottom-bar slots below (frozen again)
src/components/layout/MobileBottomBar.tsx       # S4-001 stub -> S4-015
src/components/pwa/{InstallAppMenuItem,AppUpdatePrompt,OfflineNotice}.tsx   # S4-001 stubs -> S4-015
src/components/quick-add/**                     # S4-015
src/components/gantt/**                         # S4-007 (portal-safe: no features/** or API imports)
src/lib/workdays.ts, workdays.cases.json        # S4-003 (DR-0018)

src/routes/_builder/schedule/index.tsx                       # S4-001 (thin) -> features/schedule/agenda/AllJobsSchedulePage.tsx (placeholder -> S4-008)
src/routes/_builder/tasks/index.tsx                          # S4-001 -> features/tasks/mine/MyTasksPage.tsx (-> S4-010)
src/routes/_builder/settings/schedule.tsx                    # S4-001 -> features/schedule/calendar/ScheduleSettingsPage.tsx (-> S4-003)
src/routes/_builder/settings/schedule-templates.tsx          # S4-001 -> features/schedule/templates/TemplatesPage.tsx (-> S4-009)
src/routes/_builder/projects/$projectId/schedule.tsx         # S4-001 -> features/schedule/frame/ScheduleTab.tsx (frozen frame)
src/routes/_builder/projects/$projectId/tasks.tsx            # S4-001 -> features/tasks/TasksTab.tsx (-> S4-010)
src/routes/_builder/projects/$projectId/daily-logs.tsx       # S4-001 -> features/daily-logs/DailyLogsTab.tsx (-> S4-012)

src/features/schedule/
  frame/ScheduleTab.tsx ViewSwitcher.tsx useScheduleView.ts scheduleSearch.ts   # S4-001 (frozen)
  agenda/allJobsSearch.ts                                    # S4-001 (frozen)
  views/list/ListView.tsx                                    # S4-001 stub -> S4-004 (plain list) -> S4-008 (grouped)
  views/calendar/CalendarView.tsx                            # S4-001 stub -> S4-008
  views/gantt/GanttView.tsx                                  # S4-001 stub -> S4-007
  slots/AddItemAction.tsx, slots/ItemSheetHost.tsx           # S4-001 stubs -> S4-004
  slots/ApplyTemplateAction.tsx                              # S4-001 stub -> S4-009
  calendar/**                                                # S4-003
  items/**                                                   # S4-004 (items/slots/ItemLinksSection.tsx stub -> S4-005)
  shift/useScheduleChange.tsx                                # S4-004 stub -> S4-005 (addLink) -> S4-006
  shift/ShiftPreviewDialog.tsx                               # S4-006
  dependencies/**                                            # S4-005
  agenda/** (except allJobsSearch.ts), views/list/**, views/calendar/**   # S4-008
  templates/**                                               # S4-009
src/features/people/AssigneePicker.tsx, useAssignablePeople.ts   # S4-003
src/features/tasks/tasksSearch.ts, mine/myTasksSearch.ts     # S4-001 (frozen)
src/features/tasks/** (TasksTab, core, mine)                 # S4-010; slots/TaskPhotosSection.tsx, slots/PunchToolbar.tsx, slots/TaskPhotoBadge.tsx stubs -> S4-011
src/features/tasks/media/**                                  # S4-011 (exports PunchCaptureButton, PunchSheet)
src/features/daily-logs/dailyLogsSearch.ts                   # S4-001 (frozen)
src/features/daily-logs/** (core form, list, detail)         # S4-012; weather/{WeatherFields,WeatherSummary}.tsx stubs -> S4-013
src/features/files/types.ts, FileRowMenu.tsx (remove confirm), media/FileThumb.tsx, media/FileViewer (video)  # S4-011
src/features/files/attachments/**                            # S4-011 (AttachmentStrip, useAttachmentUploads; reused by S4-012)
src/features/projects/overview/cards/{ScheduleCard,TasksCard,DailyLogsCard}.tsx   # S4-014
src/features/home/{TodayScheduleCard,OverdueItemsCard}.tsx    # S4-014
vite.config.ts, index.html, public/icons/**                  # S4-015 half A
```

### Project tabs and navigation (S3 collectors)
S4 uses the S3-001 collectors unchanged: one `*.tab.ts` file per tab (Schedule 50, Tasks 55, Daily logs 60, the orders S3 reserved; resulting order Overview 10, Files 20, Estimate 30, Proposals 40, Schedule, Tasks, Daily logs, Discussion 90) and one `*.nav.ts` file per nav item (Schedule 45, My Tasks 46; 47 stays free). Sprint 5's change orders (70) and budget (75) follow the same rule. The only collector-adjacent edit is the optional `mobilePrimary` field on the `NavItem` type (S4-001).

### Dashboard slots
No wiring change: S4-014 replaces only the S1-010 card files (`overview/cards/ScheduleCard.tsx`, `TasksCard.tsx`, `DailyLogsCard.tsx`) and the S1-014 files (`home/TodayScheduleCard.tsx`, `home/OverdueItemsCard.tsx`). S5 keeps its own card folders (S5-001 AC7).

### Query keys
`["org", orgId, "schedule", "calendar"]`, `["org", orgId, "schedule", "assignable", q]`, `["org", orgId, "projects", projectId, "schedule", ...]` (items, links, agenda, range, filters, summary), `["org", orgId, "schedule", "all-jobs", params]`, `["org", orgId, "schedule-templates", ...]`, `["org", orgId, "projects", projectId, "tasks", ...]`, `["org", orgId, "my-tasks", params]`, `["org", orgId, "projects", projectId, "daily-logs", ...]`, `["org", orgId, "dashboard", "today-schedule" | "overdue"]`. Schedule mutations invalidate `["org", orgId, "projects", projectId, "schedule"]` and `["org", orgId, "schedule", "all-jobs"]`.

## Generated and shared files
Merge rules from S1-001 apply unchanged (regenerate `schema.d.ts` and `routeTree.gen.ts` on conflict; one Alembic head, rebase `down_revision`). `vercel.json`: only S4-001 edits it in Sprint 4 (CSP `media-src`, `worker-src`, `manifest-src`; `/sw.js` and manifest entries).

## S3 names used by S4 (from `sprint3-win-layout.md`)
- Event keys: `notifications/events/schedule.py` and `tasks.py` exporting `EVENTS = (NotificationEvent(key, label, description, required_any, …),)`; keys `schedule.item_assigned`, `schedule.dates_changed`, `task.assigned`.
- `notifications.service.notify(db, *, organization_id, event_key, recipient_user_ids, title, body, link_path, dedupe_key=None, payload=None) -> NotifyResult`: no `TenantContext`, never commits, filters to members holding the event's `required_any`. S4 jobs call it and commit. No per-event email button label (S3's generic button).
- After-commit work: `core.after_commit.defer(db, fn, name=…)` + `commit_and_run_deferred(db)`; S4 uses it for enqueues from `commit=False` service functions (`system_extend_item`).
- Rich text: `core.richtext.RichTextIn`, `sanitize_doc`, `is_empty`, `to_plain_text`; frontend `components/richtext/RichTextEditor` / `RichTextView`. Daily-log notes add a stricter subset pass (S4-012); the editor's reduced toolbar is the remaining gap (fallback in S4-012).
- `lib/datetime.ts`: `formatDateTime`, `formatDate`, `useOrgTimeZone`. shadcn `popover`, `tabs`, `scroll-area` from S3-001.
- Comment targets for `task` and `daily_log` are **not** added in Sprint 4; Sprint 5 adds `comments/targets/task.py` and `daily_log.py` (one file each), resolving targets with `tasks.service.get_task_refs` and `daily_logs.service.get_log_refs`.

## Interfaces for Sprints 5 and 6
All take `db: AsyncSession` first and `ctx: TenantContext` second unless marked `system_` (`system_` functions take an `organization_id` that must come from a server-resolved record, never a request body). "Audience" functions check organization scope and the audience flags only; **the caller** (portal module) must first check that the client or sub belongs to the project (same contract as S1-012's audience functions). `Audience` is `app.modules.files.sharing.Audience` (`client`, `sub`). **Import path:** other modules import only the facades `app.modules.schedule.service`, `app.modules.tasks.service`, `app.modules.daily_logs.service` (S4-001, frozen); the sub-package named in brackets owns the implementation. Functions with `commit=False` that queue notifications use `core.after_commit.defer`, so the caller finishes with `commit_and_run_deferred(db)`.

```python
# schedule.service  <- items/audience.py  [S4-004]
async def list_items_for_audience(db, ctx, *, project_id: UUID, audience: Audience,
                                  sub_contact_id: UUID | None = None) -> list[AudienceScheduleItemOut]
async def system_list_items_for_audience(db, *, organization_id: UUID, project_id: UUID, audience: Audience,
                                         sub_contact_id: UUID | None = None) -> list[AudienceScheduleItemOut]
    # client: visible_to_client; sub: visible_to_subs AND assigned to sub_contact_id (required for sub)
    # AudienceScheduleItemOut{id, project_id, title, phase, color, start_date, end_date, duration_workdays,
    #                         percent_complete, dates_changed_at}  -- never notes, assignees, flags
async def list_items_for_sub(db, ctx, *, sub_contact_id: UUID, from_date: date,
                             to_date: date | None = None) -> list[AudienceScheduleItemOut]   # across the org's projects (S6-010)

# schedule.service  <- items/service.py  [S4-004]
async def list_item_refs(db, ctx, project_id: UUID) -> list[ScheduleItemRef]          # picker (S5-006)
async def get_item_refs(db, ctx, item_ids: Collection[UUID]) -> dict[UUID, ScheduleItemRef]
async def require_item_in_project(db, ctx, *, item_id: UUID, project_id: UUID) -> ScheduleItemRef   # NotFoundError otherwise
async def system_get_item_ref(db, *, organization_id: UUID, item_id: UUID) -> ScheduleItemRef | None   # S5-012
    # ScheduleItemRef{id, project_id, title, start_date, end_date, duration_workdays, percent_complete,
    #                 visible_to_client}

# schedule.service  <- shift/service.py  [S4-006]
async def extend_item(db, ctx, item_id: UUID, *, workdays: int, reason: str, source: tuple[str, UUID],
                      commit: bool = True) -> ExtendResult                                 # schedule.edit
async def system_extend_item(db, *, organization_id: UUID, project_id: UUID, item_id: UUID, workdays: int,
                             reason: str, source: tuple[str, UUID], actor_user_id: UUID | None = None,
                             commit: bool = False) -> ExtendResult                         # S5-012
    # ExtendResult{status: "extended" | "skipped_completed" | "skipped_zero" | "already_applied",
    #              batch_id: UUID | None, moved: list[ItemDateChange{id, title, old_start, old_end, new_start, new_end}],
    #              beyond_projected_completion: bool}
    # Lengthens the item by N workdays (org work week and holidays) and auto-shifts dependents with the S4-005
    # engine in the same transaction (no preview); idempotent per `source` ("change_order:<id>"); one audit entry
    # `schedule.item_extended {reason, source, moved}` and one schedule_change_batches row (kind "extend");
    # the grouped "dates changed" notification is deferred until the caller commits; NotFoundError for a
    # missing/deleted/foreign/other-project item; never changes project dates.

# schedule.service  <- calendar/service.py  [S4-003]
async def get_work_calendar(db, ctx) -> WorkCalendar
async def system_get_work_calendar(db, *, organization_id: UUID) -> WorkCalendar

# schedule.service  <- summary/service.py  [S4-014]
async def progress_summary(db, ctx, project_id: UUID, *, audience: Audience | None = None) -> ScheduleProgressOut
    # ScheduleProgressOut{percent_complete: int, item_count, completed_count, late_count, next_items: list[...] (≤3)};
    # with an audience only items visible to it are counted and returned (next_items without assignees)

# daily_logs.service  <- core/audience.py  [S4-012]
async def list_logs_for_audience(db, ctx, *, project_id: UUID, audience: Audience,
                                 cursor: str | None = None, limit: int = 20) -> CursorPage[AudienceLogOut]
async def get_log_for_audience(db, ctx, *, log_id: UUID, audience: Audience) -> AudienceLogOut   # NotFoundError unless shared
async def system_list_logs_for_audience(db, *, organization_id: UUID, project_id: UUID, audience: Audience,
                                        cursor: str | None = None, limit: int = 20) -> CursorPage[AudienceLogOut]
    # AudienceLogOut{id, project_id, log_date, author_short_name, notes (sanitized doc), notes_text, work_completed,
    #   weather_summary: str | None (from the manual weather fields, e.g. "Rain, 54/41 °F, precipitation"), has_delays, delay_reason,
    #   photos: list[{file_id, caption: None (reserved; captions not in S4), kind: "image"|"video", taken_at}],
    #   media: list[AudienceAttachmentOut]}; newest day first; never crew, flags, edit history
async def get_log_refs(db, ctx, ids: Sequence[UUID]) -> dict[UUID, DailyLogRef]   # comment target resolution (S5)

# tasks.service  <- core/service.py  [S4-010]
async def get_task_refs(db, ctx, ids: Sequence[UUID]) -> dict[UUID, TaskRef]        # comment target resolution (S5)

# files.service_attachments  [S4-011] (files module, no facade)
class AttachmentParent(StrEnum): TASK = "task"; DAILY_LOG = "daily_log"   # S5-006 adds CHANGE_ORDER (+ CHECK migration)
async def attach_files(db, ctx, *, parent: AttachmentParent, parent_id: UUID, project_id: UUID,
                       file_ids: Sequence[UUID], max_per_parent: int, allowed_kinds: frozenset[FileKind],
                       allow_own_pending: bool = False, commit: bool = True) -> list[AttachmentOut]
async def detach_file(db, ctx, *, parent, parent_id: UUID, file_id: UUID, commit: bool = True) -> None
async def list_attachments(db, ctx, *, parent, parent_ids: Sequence[UUID]) -> dict[UUID, list[AttachmentOut]]
async def count_attachments(db, ctx, *, parent, parent_ids: Sequence[UUID]) -> dict[UUID, int]
async def list_attachments_for_audience(db, ctx, *, parent, shared_parent_ids: Sequence[UUID],
                                        audience: Audience) -> dict[UUID, list[AudienceAttachmentOut]]
    # role permissions are the calling module's job; these check org, project and file state only

# schedule.service  <- templates/service.py  [S4-009]
class StarterTemplateKey(StrEnum): HOME_BUILD = "starter.home_build"; REMODEL = "starter.kitchen_bath_remodel"; SPECIALTY = "starter.specialty_trade"
STARTER_KEY_BY_PACK: Mapping[PackId, StarterTemplateKey]   # home_builder, remodeler, specialty (S2-011 PackId)
async def seed_starter_templates(db, ctx, *, keys: Collection[StarterTemplateKey] | None = None,
                                 commit: bool = True) -> StarterSeedResult                 # org.manage or schedule.edit
async def system_seed_starter_templates(db, *, organization_id: UUID,
                                        keys: Collection[StarterTemplateKey] | None = None,
                                        commit: bool = True) -> StarterSeedResult
    # idempotent by seed key (deleted seeds are not recreated); StarterSeedResult{added: list[key], skipped: list[key]}

# tasks.service  <- core/service.py  [S4-010]  (S6-010 builds its sub-facing functions on these)
async def system_set_task_done(db, *, organization_id: UUID, task_id: UUID, done: bool,
                               actor_user_id: UUID | None = None, actor_contact_id: UUID | None = None,
                               commit: bool = True) -> TaskOut      # idempotent; records completed_by_*
async def list_tasks_for_contact(db, ctx, *, contact_id: UUID, include_done_since: datetime | None = None,
                                 cursor: str | None = None, limit: int = 50) -> TaskPage
```

**Sprint 6 additions:**
- `schedule.service.list_upcoming_assignments_for_contact(db, ctx, *, contact_id: UUID, days: int = 14) -> list[UpcomingAssignmentOut]` [S4-014, `summary/service.py`]: schedule items and tasks assigned to the sub contact in the next `days` (tasks also when overdue); for S6-008.
- `schedule.service.audience_items_clause(*, organization_id, audience, sub_contact_id=None) -> ColumnElement[bool]` [S4-004, `items/audience.py`]: the single visibility predicate for schedule items; every S4 audience read uses it and S6 must too.
- `service_sub.py` files inside `schedule/`, `tasks/` and `files/` belong to **S6-010** (new files; no S4 ticket creates or edits them). They call the facades and `audience_items_clause`, never re-implement the rule.
- `STARTER_KEY_BY_PACK` (S4-009) maps `home_builder → starter.home_build`, `remodeler → starter.kitchen_bath_remodel`, `specialty → starter.specialty_trade`; S6-015 calls `system_seed_starter_templates(db, organization_id=…, keys=[STARTER_KEY_BY_PACK[pack]])`.

**Sub assignment data (S6):** `schedule_item_assignees(kind='sub', contact_id)`, `tasks.assignee_contact_id` and `tasks.completed_by_contact_id`, `daily_log_crew(kind='sub', contact_id)`; `schedule_items.dates_changed_at` drives the S6-010 "Dates changed" tag. No notification is sent to subs in Sprint 4.

**Frontend reuse:** `components/gantt/GanttChart` with `interactive={false}` (portals), `lib/workdays.ts`, `features/people/AssigneePicker` (builder only).
