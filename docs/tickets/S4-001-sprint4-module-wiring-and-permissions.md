# S4-001: Sprint 4 module wiring, navigation, project tabs and permission map

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | Groundwork for M6, M7, M8 |
| Size | S |
| Dependencies | S1-001, S1-008, S1-010, S1-014 (merged); S2-001 and S3-001 (nav and project-tab collectors), S3-012 (`ProjectBrief`), per the Technical approach |
| Branch | `ticket/S4-001-sprint4-module-wiring-and-permissions` |

---

## User story
As a **developer on the Sprint 4 team**, I want **the shared plumbing for Schedule, Tasks and Daily logs laid down once**, so that **several developers can build those areas at the same time without editing the same shared files**. As a **builder team member**, I want **to see Schedule and My Tasks in the navigation and Schedule, Tasks and Daily logs tabs on every project**, so that **the new screens feel like one app from the first merge**.

## Context
Sprint 4 ("Plan and build", roadmap Phase 1) adds M6 Scheduling, M7 Tasks / punch list and M8 Daily logs, plus PWA polish. Like S1-001, this ticket is the **only S4 ticket allowed to edit the frozen shared files** (API module registry, models registry, jobs registry, tenancy registry, `nav.ts`, `NavLinks`, `projectTabs.ts`, the permission map). Every later S4 ticket adds files only inside its own module, feature folder or tenancy section file. It also settles the **permission split** for scheduling, which the S0-007 map did not model finely enough (see Notes). Pure groundwork: it adds no feature beyond navigation and empty screens. Spec §4 (roles), §5 M6 to M8, §6 data model.

## Acceptance criteria
- [ ] AC1: Navigation. Given a signed-in builder-app user, when the shell renders, then the navigation also shows **Schedule** (`/schedule`, visible with `schedule.view`) and **My Tasks** (`/tasks`, visible with `tasks.view`). Owner, Project Manager, Field and Office all see both. The existing Sprint 1 entries and their visibility rules are unchanged. Client and Sub see neither (they have no builder-app access).
- [ ] AC2: Each new navigation entry opens a placeholder screen with a heading and the friendly empty state "Coming soon in this sprint", with no console errors. A user without the permission who opens the address directly sees the standard "not allowed" screen.
- [ ] AC3: Project tabs. Given a project the user can see, when its detail frame renders, then the tab bar shows Overview, Files, **Schedule**, **Tasks**, **Daily logs** in that order. Each new tab is its own placeholder screen that a later ticket can replace without editing the others. At 375 px the tab bar scrolls inside itself and the page has no horizontal scroll.
- [ ] AC4: Schedule tab frame. Given the Schedule tab, then a view switcher offers **List**, **Calendar** and **Gantt**, the selected view is kept in the address (a `view` search parameter) so it survives refresh and can be shared, and each view is a separate placeholder that a later ticket replaces. When no `view` is given, the default is List below 768 px and Gantt at 768 px and wider. An unknown `view` value falls back to the default.
- [ ] AC5: Backend modules. Given the backend starts, then module packages `schedule`, `tasks` and `daily_logs` are registered with the API (visible as tags in the OpenAPI document), their models are included in migration discovery and their background-job registries are merged with a duplicate-name check. Each package has router stubs for every area listed in the Dependencies section, so later tickets only add files inside their own area and never edit a module `router.py` created here.
- [ ] AC6: Tenancy registry. Given the tenant-isolation registry (S1-001 sections package), then empty section files exist for each S4 area: `schedule_calendar`, `schedule_items`, `schedule_dependencies`, `schedule_shift`, `schedule_views`, `schedule_templates`, `schedule_notifications`, `files_attachments`, `tasks_core`, `tasks_media`, `tasks_mine`, `daily_logs_core`, `daily_logs_media`, `assignees`, `plan_dashboard` (no weather section: manual weather has no table or route of its own, decided 2026-12-12). The registry coverage test still passes with the empty sections, and a duplicate key across sections still fails.
- [ ] AC7: Permission map. Given the permission catalogue, then three permissions are added and seeded into every organization's role map: `schedule.progress` (Owner, Project Manager, Field), `tasks.view` and `daily_logs.view` (Owner, Project Manager, Field, Office). `schedule.edit` is held by **Owner and Project Manager only**; Field no longer holds it (data migration removes it from the Field role in existing organizations). `schedule.view` (Owner, PM, Field, Office), `tasks.manage` and `daily_logs.manage` (Owner, PM, Field) are unchanged. Client and Sub hold none of these.
- [ ] AC8: Migration safety. The permission migration is idempotent (running it twice changes nothing more), adds before it removes, and is covered by a test that starts from an organization seeded with the old S0-007 map and ends with the new map. A new organization created after this ticket gets the new map directly.
- [ ] AC9: Frontend permission constants and hooks for the new permissions exist (`PERM` object, `useAnyPermission` works with them), and a Field user's role-based UI checks use `schedule.progress` for progress-only controls and `schedule.edit` for structure controls.
- [ ] AC10: Mobile navigation hook. Given the navigation items, then each item can carry a `mobilePrimary` flag (used by S4-015 for the phone bottom bar); Dashboard, Projects, Schedule and My Tasks are flagged. No visible change at 375 px except that the new entries are reachable through the existing mobile menu with 44 px targets.
- [ ] AC11: The Schedule, Tasks and Daily logs cards on the project overview (S1-010) and the Today's schedule and Overdue items cards on the home dashboard (S1-014) are **not changed** by this ticket; each remains its own single-file slot that only S4-014 may replace.

## Notes (decided by the human, 2026-12-12)
All recommended answers to this sprint's open product questions are decided; the full list is in [DR-0028](../decisions/0028-sprint2-6-product-decisions.md).
- **Who can edit the schedule:** Owner and Project Manager can create, move, resize, link, delete, share and apply templates. **Field** (superintendent) can update **% complete and notes** on any item of a project they are on, but cannot move dates or change links. **Office** is read-only on the schedule, tasks and daily logs. This narrows the S0-007 map, where Field held `schedule.edit`; the reason is that one slipped date by a field user can silently move a whole chain of trades.
- **Tasks:** Owner, PM and Field can create and edit tasks on projects they can see; Office can view, and any user can mark a task assigned to them as done.
- **Daily logs:** Owner, PM and Field post logs; a Field user edits only their own logs; Owner and PM edit any log and are the only ones who remove one.
- **Dates and units:** all "today" and overdue checks use the organization's time zone (S1-001). Weather is entered by hand (no weather service, decided 2026-12-12) in US units (°F); the market is US-first.
- **Sub assignees:** subs (contacts of type sub, S1-002) can be assigned to schedule items and tasks from this sprint; the sub portal (Sprint 6) shows them. No notification goes to subs until Sprint 6.
- **Shared by choice:** every schedule item and daily log is created **not shared** with clients or subs; nothing is shared until the builder turns it on.
- **Field loses `schedule.edit`** (decided by the human, 2026-12-12): Field keeps only `schedule.progress`.
- **"Edit any log" uses `projects.manage`** (decided by the human, 2026-12-12): Owner and PM edit and remove any daily log through that permission rather than a new one.
- **Offline** is out of scope for the PWA (v2 native apps); the app only has to be installable and fast.
- **Auto-shift rule** (decided in S4-005/S4-006): moving an item later pushes dependents later only as far as needed; moving earlier does not pull dependents earlier.
- **Project size limit:** up to 1,000 schedule items per project (the Gantt must stay smooth at 500).

## Out of scope
- Any real schedule, task or daily-log behavior (S4-003 onward).
- Changing the project overview and home dashboard cards (S4-014).
- Comments threads on tasks and logs (Sprint 3's comments module; see the sprint report for the open question).
- A custom role editor.

## Dependencies
- **Depends on:** S1-001 (module wiring pattern, tenancy sections, navigation, project frame), S1-008 and S1-010 (project frame and overview slots), S1-014 (home slots), S0-007 (permission map); S2-001, S3-001 (collectors for nav, project tabs and notification events) and S3-012 (`ProjectBrief`, which S4-001 extends) must be merged first (architect, 2026-12-12).
- **Blocks:** every other S4 ticket except S4-002 (the spike) and half A of S4-015 (installable app).
- **Router stubs to create (one per area):** schedule: `router_calendar`, `router_items`, `router_dependencies`, `router_shift`, `router_views`, `router_templates`; tasks: `router_core`, `router_media`, `router_mine`; daily_logs: `router_core`, `router_media` (manual weather has no routes, decided 2026-12-12); files: `router_attachments` (stub in the existing files module); assignees: `router_assignees` (stub in the schedule module); plan dashboard summaries: stubs inside schedule, tasks and daily_logs.
- **Can be built in parallel with:** S4-002 (spike), the attachment half of S4-011 and half A of S4-015 (PWA); none of them edit the frozen files. It should land within the first day so the rest can start.

---

## Technical approach
*(cto-architect)*

This ticket is the **Sprint 4 contract** (S4 counterpart of S1-001/S2-001). The full ownership map, waves and the S5/S6 interface list are in `docs/architecture/sprint4-plan-and-build-layout.md`. S4-001 is the **only S4 ticket that edits frozen or finished-ticket files**: `modules/registry.py`, `models_registry.py`, `core/permissions.py`, `core/storage.py`, `projects/service.py`, `files/models.py`, `files/router.py`, `dashboard/router.py`, `vercel.json`, the `NavItem` type in `src/app/nav.ts` (one optional field), `AppShell.tsx`, `UserMenu.tsx`, `perms.ts`, the CI workflow (one step). Navigation entries, project tabs and notification event keys are **new files** in the S3-001 collectors (`src/app/nav/*.nav.ts`, `features/projects/frame/tabs/*.tab.ts`, `notifications/events/<module>.py`; `docs/architecture/sprint3-win-layout.md` "Conflict-avoiding collectors"), so `projectTabs.ts` and `ProjectFrame.tsx` are not edited. After it merges the edited files are frozen again for the sprint.

**Dependency change:** needs **S2-001** (`projects.service.visible_project_ids_select`, `get_project_refs`) and **S3-001** (nav/tab/event collectors, `core/after_commit.py`, `lib/datetime.ts`, shadcn `popover`/`tabs`/`scroll-area`) merged, in addition to the listed S1 tickets.

### Data / migrations
One data-only migration `…_s4_schedule_permissions` (AC7, AC8), no tables:
```sql
WITH ins AS (
  INSERT INTO role_permissions (organization_id, role, permission)
  SELECT o.id, v.role, v.permission FROM organizations o
  CROSS JOIN (VALUES ('owner','schedule.progress'),('project_manager','schedule.progress'),('field','schedule.progress'),
                     ('owner','tasks.view'),('project_manager','tasks.view'),('field','tasks.view'),('office','tasks.view'),
                     ('owner','daily_logs.view'),('project_manager','daily_logs.view'),('field','daily_logs.view'),('office','daily_logs.view')) v(role, permission)
  ON CONFLICT DO NOTHING RETURNING organization_id),
del AS (DELETE FROM role_permissions WHERE role = 'field' AND permission = 'schedule.edit' RETURNING organization_id)
INSERT INTO audit_log (id, organization_id, actor_user_id, action, entity_type, entity_id, metadata, created_at)
SELECT gen_random_uuid(), x.organization_id, NULL, 'role_permissions.migrated', 'organization', x.organization_id,
       '{"migration": "s4_schedule_permissions", "added": [...], "removed": ["field:schedule.edit"]}'::jsonb, now()
FROM (SELECT organization_id FROM ins UNION SELECT organization_id FROM del) x;
```
Adds before it removes (one statement, CTE order), idempotent (a second run inserts and deletes nothing, so no audit rows), one audit row per organization actually changed (CLAUDE.md rule 8; column names follow the S0-007 `audit_log` model). Downgrade re-inserts `field:schedule.edit` and deletes the three new permissions. Old code running against the new rows is safe (no S4 feature exists in it).

### Backend
**1. Permissions (`core/permissions.py`).** `Perm.SCHEDULE_PROGRESS = "schedule.progress"`, `Perm.TASKS_VIEW = "tasks.view"`, `Perm.DAILY_LOGS_VIEW = "daily_logs.view"`; `DEFAULT_ROLE_PERMISSIONS` updated: Field drops `SCHEDULE_EDIT`, gains the three; Owner and PM gain all three; Office gains `TASKS_VIEW`, `DAILY_LOGS_VIEW`. Client and Sub unchanged. New organizations get the new map from the constant (AC8).

**2. Shared core file `core/people.py` (new, frozen):**
```python
class PersonKind(StrEnum): TEAM = "team"; SUB = "sub"
class PersonRefIn(BaseModel): kind: PersonKind; id: UUID          # team: user_id; sub: contact_id
class PersonOut(BaseModel): kind: PersonKind; id: UUID; name: str; role: Role | None = None; company: str | None = None; trade: str | None = None; former: bool = False
    # team: role set; sub: company/trade set; never email, phone or address
```
**3. `core/storage.py`:** the `inline=True` allowlist gains `video/mp4`, `video/webm`, `video/quicktime` (S4-011 needs inline playback; one-line change, test extended).

**4. Module packages (AC5).** Create exactly the trees in the layout doc for `schedule`, `tasks`, `daily_logs`: module `__init__.py`; module `router.py` (`APIRouter(tags=[...])`, **no prefix**, `include_router` of every sub-router in this order: schedule `calendar, assignees, items, dependencies, shift, views, templates, summary`; tasks `core, mine, media, summary`; daily_logs `core, media, summary`); module `models.py` aggregator importing each sub-package `models` that will hold tables (`schedule.calendar/items/dependencies/shift/templates`, `tasks.core`, `daily_logs.core`); `jobs.py` (`JOBS: dict[str, JobSpec] = {}`; daily_logs keeps it empty, there is no weather job); each sub-package with `__init__.py`, `router.py` (`router = APIRouter(tags=["<module>"])`), and `models.py` (docstring) where it will hold tables. `daily_logs/weather/` (manual weather, S4-013) has **no router, model or job**: S4-001 creates only `__init__.py`, `schemas.py` (`WeatherCondition`, `WeatherIn` with `extra="forbid"`, `WeatherOut`, `CONDITION_LABELS` as empty placeholders) and `service.py` (`weather_columns`, `weather_out`, `format_weather_summary` with their final signatures returning empty results), which S4-013 fills. No weather settings or environment variables exist (DR-0017 rejected 2026-12-12). Frozen module-level files:
- `schedule/enums.py`: `ScheduleColor(StrEnum)`: `blue, green, orange, red, purple, teal, yellow, gray` (`DEFAULT_COLOR = BLUE`).
- `schedule/limits.py`: `MAX_ITEMS_PER_PROJECT = 1000`, `MAX_DURATION_WORKDAYS = 365`, `MAX_LAG_WORKDAYS = 365`, `MAX_ASSIGNEES_PER_ITEM = 10`, `MAX_HOLIDAYS = 500`, `MAX_TEMPLATE_SAVE_ITEMS = 300`.
- `schedule/locks.py`: `async def lock_project_schedule(db, *, organization_id: UUID, project_id: UUID) -> None` = `SELECT pg_advisory_xact_lock(hashtextextended('schedule:' || :org || ':' || :project, 0))`.
- `tasks/enums.py`: `TaskType(todo, punch)`, `TaskPriority(low, normal, high)`, `TaskStatus(open, done)`.
- Files module: `files/models_attachments.py`, `service_attachments.py`, `schemas_attachments.py` (docstrings) and `router_attachments.py` (`router = APIRouter(tags=["files"])`); `files/models.py` gets `from app.modules.files import models_attachments as _attachments  # noqa: F401`; `files/router.py` includes `router_attachments.router`.
- Dashboard: `dashboard/router_plan.py` stub included by `dashboard/router.py`.
- `modules/registry.py`: add the three routers to `V1_MODULE_ROUTERS`, tags `schedule` ("Schedule items, links, calendar and templates"), `tasks` ("Tasks and punch items"), `daily_logs` ("Daily logs") to `MODULE_TAGS`, merge their `JOBS`. `models_registry.py` imports the three aggregators.

**5. Projects interface (appended to `projects/service.py`, used by S4-006, S4-010):**
```python
class ProjectBrief(BaseModel): id; name; number; street; city; state; postal_code; start_date; end_date  # S1-008's projected completion; archived: bool
# (if S3-012's ProjectBrief{id, number, name} already exists in projects.schemas, extend that class with these optional fields instead of adding a second one)
async def users_who_can_see_project(db, ctx, project_id: UUID, user_ids: Collection[UUID]) -> set[UUID]
async def system_users_who_can_see_project(db, *, organization_id: UUID, project_id: UUID, user_ids: Collection[UUID]) -> set[UUID]
    # members of the org whose role permissions include projects.view_all, or who have a project_team_members row
async def system_get_project_brief(db, *, organization_id: UUID, project_id: UUID) -> ProjectBrief | None
```
**6. Notification events (new files in the S3-001 collector):** `notifications/events/schedule.py` exporting `EVENTS = (NotificationEvent(key="schedule.item_assigned", label="Assigned to a schedule item", required_any=(Perm.SCHEDULE_VIEW,), …), NotificationEvent(key="schedule.dates_changed", label="Schedule dates changed", required_any=(Perm.SCHEDULE_VIEW,), …))` and `notifications/events/tasks.py` with `task.assigned` ("Assigned a task", `required_any=(Perm.TASKS_VIEW,)`); in-app and email on by default (remaining fields per S3-004's `NotificationEvent`).

**6a. Public facades (frozen; the names S5/S6 import).** `schedule/service.py`, `tasks/service.py` and `daily_logs/service.py` re-export the cross-module interface from the sub-packages (`from .items.audience import list_items_for_audience, system_list_items_for_audience`, …; full list in the layout doc "Interfaces for Sprints 5 and 6"). S4-001 creates each named function in its owning sub-package file as a stub with the **final signature** that raises `NotImplementedError`; the owning ticket replaces the body in its own file. Nobody edits a facade after this ticket. Other modules import only the facades. The schedule facade also exports `audience_items_clause` (S4-004) and `list_upcoming_assignments_for_contact` (S4-014) for Sprint 6.

**6b. CI post-build checks.** One CI step in the frontend job after `vite build`: `node scripts/postbuild-checks.mjs`, which runs every `frontend/scripts/postbuild-checks/*.mjs` (none yet; S4-008 adds `chunk-sizes.mjs`, S4-015 adds `service-worker.mjs`), so those tickets never edit the workflow.

**7. Tenancy sections (AC6).** The 15 empty files listed in the AC under `tests/tenancy/sections/` (owners in the layout doc), each exporting the four standard names.

**8. `vercel.json` (backend-dev).** Entry 2 (app policy CSP): add `media-src 'self' blob: https://*.r2.cloudflarestorage.com`, `worker-src 'self'`, `manifest-src 'self'` (values otherwise unchanged). New entries: `{"source": "/sw.js", "headers": [{"key": "Cache-Control", "value": "no-cache, no-store, must-revalidate"}]}` and `{"source": "/manifest.webmanifest", "headers": [{"key": "Content-Type", "value": "application/manifest+json"}, {"key": "Cache-Control", "value": "public, max-age=3600"}]}`. Nobody else edits `vercel.json` in Sprint 4 (S4-011 and S4-015 rely on these).

### Frontend
- `features/orgs/perms.ts`: `scheduleProgress`, `tasksView`, `dailyLogsView` (AC9).
- **Navigation (AC1, AC10):** the `NavItem` type in `src/app/nav.ts` gains `mobilePrimary?: boolean` (the only collector edit); new files `src/app/nav/schedule.nav.ts` (`{label: "Schedule", to: "/schedule", icon: CalendarDays, anyOf: [schedule.view], order: 45, mobilePrimary: true}`) and `src/app/nav/my-tasks.nav.ts` (`{label: "My Tasks", to: "/tasks", icon: ListChecks, anyOf: [tasks.view], order: 46, mobilePrimary: true}`); `mobilePrimary: true` added in `dashboard.nav.ts` and `projects.nav.ts`. Orders 45/46 come from the S3 free list (47 stays free). No visual change.
- **Project tabs (AC3):** new files `features/projects/frame/tabs/schedule.tab.ts` (`/projects/$projectId/schedule`, order 50, `anyOf: [schedule.view]`), `tasks.tab.ts` (55, `[tasks.view]`), `daily-logs.tab.ts` (60, `[daily_logs.view]`), the orders reserved by the S3 layout. The collector and `ProjectFrame.tsx` are untouched. With S2/S3 merged the full order is Overview, Files, Estimate, Proposals, Schedule, Tasks, Daily logs, Discussion; the AC's relative order (Overview, Files, Schedule, Tasks, Daily logs) holds, and Field (no estimate/proposal access) sees exactly the AC's list.
- **Routes** (thin: `RequirePermission` + feature component; placeholders use `PlaceholderPage` "Coming soon in this sprint"): the seven route files in the layout doc. Search schemas are created **complete** here so later tickets never edit route files (each route's `validateSearch` imports them; invalid values are dropped, AC4):
  - `features/schedule/frame/scheduleSearch.ts`: `{view?: "list"|"calendar"|"gantt"; group?: "phase"|"agenda"; assignee?: string /* "me" | "unassigned" | "team:<uuid>" | "sub:<uuid>" */; phase?: string; status?: "not_started"|"in_progress"|"complete"|"overdue"; q?: string; cal?: "month"|"week"; date?: string /* YYYY-MM-DD */; zoom?: "day"|"week"|"month"; item?: string /* uuid | "new" */}`.
  - `features/schedule/agenda/allJobsSearch.ts`: `{window?: "this_week"|"next_week"|"all"; project?: uuid; assignee?; phase?; status?; q?}`.
  - `features/tasks/tasksSearch.ts`: `{status?: "open"|"done"|"all"; assignee?; priority?: "low"|"normal"|"high"; type?: "todo"|"punch"; new?: "task"|"punch"; task?: uuid}`; `features/tasks/mine/myTasksSearch.ts`: `{scope?: "mine"|"everyone"; project?: uuid; punch?: boolean}`.
  - `features/daily-logs/dailyLogsSearch.ts`: `{from?: date; to?: date; author?: uuid; new?: boolean; log?: uuid}`.
- **Schedule tab frame (AC4, frozen):** `ScheduleTab.tsx` renders a toolbar (`ViewSwitcher` as a 3-segment control with `min-h-11`, a "Schedule settings" link to `/settings/schedule`, `<AddItemAction projectId/>`, `<ApplyTemplateAction projectId variant="toolbar"/>`), the selected view (`ListView`, `CalendarView`, `GanttView`, each `{projectId}`), and `<ItemSheetHost projectId/>`. `useScheduleView()` returns `search.view` if valid, else `matchMedia("(min-width: 768px)")` ? `"gantt"` : `"list"` (not written to the URL). Slots are stubs returning a `PlaceholderPage`-style block (views) or `null` (actions, host).
- **Shell slots (for S4-015):** `AppShell.tsx` renders `<OfflineNotice/>`, `<AppUpdatePrompt/>` and `<MobileBottomBar/>`; `UserMenu.tsx` renders `<InstallAppMenuItem/>`; all four stubs return `null`.

### Security and tenancy
- Permission map change is a data migration with audit rows; services keep enforcing with `ctx.require`/`has_any` (S1 rule). Placeholders hide by permission only; routes use `RequirePermission`.
- `system_users_who_can_see_project` / `system_get_project_brief` take an explicit `organization_id` from a server-side job payload and filter by it; never from request input.
- The new CSP directives only allow media from the storage origin and same-origin workers/manifest.

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC10 | FE `NavLinks.test.tsx` (extended): Owner/PM/Field/Office see Schedule and My Tasks; a user without the perms does not; `NAV_ITEMS.filter(i => i.mobilePrimary)` is Dashboard, Projects, Schedule, My Tasks; mobile Sheet rows `min-h-11` |
| AC2 | FE `s4Placeholders.test.tsx`: `/schedule`, `/tasks`, `/settings/schedule` render "Coming soon in this sprint" with no console errors; a permission-less user gets `NotAllowedPage` |
| AC3 | FE `projectFrame.test.tsx` (extended): Owner sees Schedule, Tasks, Daily logs after Files (and after Estimate/Proposals when present), before Discussion; Field sees exactly Overview, Files, Schedule, Tasks, Daily logs; tab row `overflow-x-auto` |
| AC4 | FE `ScheduleTab.test.tsx`: `?view=calendar` selects Calendar; no `view` gives List at 375 px and Gantt at 1024 px (matchMedia mock); `?view=bogus` falls back; switching writes `view` to the URL |
| AC5 | `tests/test_module_wiring.py` (extended): tags `schedule`, `tasks`, `daily_logs` in OpenAPI; `models_registry` imports the aggregators; `MODULE_JOBS` duplicate check; every sub-router included (route-table introspection of `router.routes` count per sub-package import) |
| AC6 | existing `test_registry_coverage.py` passes with the 15 empty sections; `test_registry_sections.py` discovers them; duplicate-key self-test unchanged |
| AC7 | `tests/core/test_permissions.py` (extended): exact role sets for the 7 schedule/task/log permissions; Client/Sub hold none; `test_create_org.py::test_role_permissions_seeded` uses the new map |
| AC8 | `tests/migrations/test_s4_permissions_migration.py`: seed an org with the **old** S0-007 rows, run the upgrade, assert the new map, one `role_permissions.migrated` audit row; run the SQL again, assert no change and no second audit row; downgrade restores the old map |
| AC9 | FE `perms.test.ts` (new keys exist; `useAnyPermission(PERM.scheduleProgress)` true for Field, `PERM.scheduleEdit` false) |
| AC11 | FE: S1-010/S1-014 card tests unchanged and passing (no card file touched) |
| helpers | `tests/projects/test_project_audience_users.py` (view_all role included, Field only with team row, other org's user excluded, removed member excluded); `system_get_project_brief` foreign org returns `None`; `tests/core/test_storage.py` video inline allowed, `text/html` still forced to attachment; `vercel.json` test: `/projects/1` CSP has `media-src` and `worker-src`, `/sw.js` has `no-cache`; `test_lock_project_schedule` (second transaction blocks until the first commits, with a short timeout) |

### Risks / open questions
1. **S3 names** now follow `docs/architecture/sprint3-win-layout.md` (collectors, `NotificationEvent(required_any)`, `notifications.service.notify(db, *, organization_id, …)` which never commits). If S3-001 changes them while building, rename here; the three keys are what matters.
2. **Field loses `schedule.edit`** for existing organizations. This is a product decision recorded in the ticket Notes (decided by the human, 2026-12-12); reverting is the downgrade path.
3. The "Edit any log" rule uses `projects.manage` (Owner, PM) instead of a new permission, to keep AC7's permission list unchanged; product-manager may prefer a `daily_logs.moderate` permission later.

### Work split and order
1. backend-dev: permissions + migration, `core/people.py`, storage allowlist, module packages and stubs, facades with signature stubs, registry/models wiring, projects interface, event-key files, tenancy sections, `vercel.json`, the CI post-build step, tests. Then `make gen-api`-ready (tags only).
2. frontend-dev: `make gen-api`; perms, nav, tabs, routes and search schemas, Schedule tab frame and stubs, shell slots, tests.
3. **Parallel:** S4-002 (no repo files) and S4-015 half A (its own files; merges after this). Merge this first (day 1).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
