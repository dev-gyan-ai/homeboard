# S4-010: Tasks and punch items: create, assign, complete, and My Tasks across jobs

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M7 Tasks / punch list |
| Size | M |
| Dependencies | S4-001, S4-003, S1-008, Sprint 3 notification service |
| Branch | `ticket/S4-010-tasks-and-my-tasks` |

---

## User story
As a **superintendent or project manager**, I want **to add a task to a job, give it to someone with a due date, tick it off, and see everything assigned to me across all jobs**, so that **small jobs don't get lost between calls and texts**.

## Context
M7: task = title, description, project, assignee (user or sub), due date, priority, status (open or done), photo attachments, optional link to a schedule item; the same model with `type = punch` for the punch list; "My Tasks" view for every user (subs through a magic link in Sprint 6). This ticket delivers the task record, the project's Tasks tab, assignment notifications and the cross-project My Tasks screen (navigation entry from S4-001). Photos and "punch item from a photo" are S4-011. Tasks are internal: no client visibility. Dates use the organization's time zone.

## Acceptance criteria
**Tasks on a project**
- [ ] AC1: Given a user with `tasks.manage` on a project they can see, when they type a title (1 to 120 characters) in the quick-add box at the top of the Tasks tab and press Enter, then an open to-do is created at the top with priority Normal, no assignee and no due date, and the box keeps focus so several tasks can be entered in a row.
- [ ] AC2: The full form adds a description (up to 2,000 characters), one assignee (team member or sub, S4-003), a due date, priority (Low, Normal, High), type (To-do or Punch) and an optional link to one schedule item of the same project (its title and dates shown on the task). Deleting the linked item keeps the task and clears the link.
- [ ] AC3: Validation: empty or over-long title or description, invalid priority, type or date, an assignee who is not assignable, and a schedule item from another project or organization are rejected with field-level errors; past due dates are allowed and show as overdue.
- [ ] AC4: A one-tap 44 px checkbox marks a task done recording who and when; unchecking reopens it. Done tasks sit in a collapsed "Done" group with a count. Any user, whatever their role, can mark a task assigned to them done or reopen it.
- [ ] AC5: An open task due before today in the organization's time zone shows "Overdue" (including near UTC midnight when the dates differ); due today shows "Due today".
- [ ] AC6: List: overdue first, then by due date (no date last), then newest; filters for status, assignee (including "Me"), priority and type; counts of open and overdue at the top; paging for 1,000 tasks. `tasks.manage` holders can edit any task and remove one after confirmation (soft removal).
- [ ] AC7: Notifications: a team member assigned (on create or reassign) gets one in-app and one email notification (event type "Assigned a task", per-user preference) with project, task, due date and link; self-assignment sends nothing; subs get none until Sprint 6; delivery is queued and a failure never blocks saving.

**My Tasks**
- [ ] AC8: Given a user with `tasks.view`, My Tasks lists their open tasks across all projects they can see, grouped Overdue, Due today, This week, Later and No due date, with title, project, due date, priority and a 44 px checkbox. Completing moves the task to "Done recently" (last 7 days, collapsed) with a 5-second Undo.
- [ ] AC9: A project filter and "Punch items only" toggle narrow the list; a scope switch "Mine / Everyone's" (default Mine) shows all open tasks on the projects the user can see (Field: assigned projects only) with the assignee named; rows are read-only for users without `tasks.manage`. A Field user never sees tasks of projects they are not on, even if assigned. Tasks assigned to a sub or nobody never appear under Mine.
- [ ] AC10: Performance: 1,000 tasks in an organization return the first page in under 500 ms with "Load more". Counts in group headings match the rows.

**Permissions, tenancy, mobile**
- [ ] AC11: Permissions: Owner, PM and Field (`tasks.manage`) create, edit and remove on projects they can see (Field: assigned projects only, 404 otherwise); Office (`tasks.view`) reads only, apart from completing their own; Client and Sub get 403. A task's project cannot be changed.
- [ ] AC12: Tenancy: tasks, assignees and schedule items of another organization return 404 and are never saved or listed; new tables and the My Tasks route are registered in the tenant-isolation registry with get, list, update and delete isolation tests and a two-organization list test.
- [ ] AC13: Mobile (field workflow): at 375 px both screens show cards, quick-add sits within reach, the form is a full-screen sheet with native date picker, completing a task is one-handed, targets are 44 px and there is no horizontal scroll.
- [ ] AC14: Empty states: "No tasks yet. Add one above."; "No tasks match these filters" with Clear; "Nothing assigned to you. Nice."; "No open tasks"; a Field user with no projects sees "You haven't been added to any projects yet."

## Out of scope
- Photos and punch from a photo (S4-011), subtasks, checklists, recurrence, time tracking, reminders, nav number badges.
- Comments threads (Sprint 3's comments module; see sprint open questions), sub access (Sprint 6), client visibility.

## Dependencies
- **Depends on:** S4-001 (module, tabs, nav, permissions), S4-003 (assignee picker), S1-008 (project visibility), Sprint 3 notification service. The optional schedule link calls the schedule item service (S4-004); build against that interface and merge after S4-004.
- **Blocks:** S4-011, S4-014, S4-015, S4-016.
- **Can be built in parallel with:** S4-002 to S4-009, S4-012, S4-013 (different modules).

---

## Technical approach
*(cto-architect)*

**Owns:** `tasks/core/**`, `tasks/mine/**`, `tasks/jobs.py`, `tests/tenancy/sections/tasks_core.py`, `tasks_mine.py`; frontend `features/tasks/**` except `media/**` (S4-011), replacing the S4-001 placeholders `TasksTab.tsx` and `mine/MyTasksPage.tsx`, and creating slot stubs `features/tasks/slots/TaskPhotosSection.tsx`, `TaskPhotoBadge.tsx`, `PunchToolbar.tsx` (→ S4-011). **Dependency change:** needs S3-004 (notifications), S4-004 (schedule item refs) and S4-011 part A (`count_attachments`) merged before it merges; it can be built against their interfaces.

**Data / migrations:** one add-only migration `…_tasks`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `tasks` | `id`, `organization_id UUID NOT NULL FK`, `project_id UUID NOT NULL FK projects`, `type varchar(5) NOT NULL default 'todo'`, `title varchar(120) NOT NULL`, `description varchar(2000) NULL`, `assignee_kind varchar(4) NULL`, `assignee_user_id UUID NULL FK users`, `assignee_contact_id UUID NULL FK contacts`, `due_date date NULL`, `priority varchar(6) NOT NULL default 'normal'`, `status varchar(4) NOT NULL default 'open'`, `completed_at timestamptz NULL`, `completed_by_user_id UUID NULL`, `completed_by_contact_id UUID NULL` (S6 sub completion), `schedule_item_id UUID NULL FK schedule_items`, `created_by_user_id UUID NOT NULL`, `updated_by_user_id UUID NULL`, timestamps, `deleted_at`, `deleted_by_user_id UUID NULL` | CHECKs on `type`, `priority`, `status`; assignee consistency (`kind NULL` ⇒ both ids NULL; `team` ⇒ user only; `sub` ⇒ contact only); `(status = 'done') = (completed_at IS NOT NULL)`; `ix_tasks_project (organization_id, project_id, status, (COALESCE(due_date, '9999-12-31')), created_at DESC, id) WHERE deleted_at IS NULL`; `ix_tasks_user (organization_id, assignee_user_id, status) WHERE deleted_at IS NULL`; `ix_tasks_contact (organization_id, assignee_contact_id, status) WHERE deleted_at IS NULL`; `ix (organization_id, schedule_item_id)` |
Tasks are internal (no visibility flags). Soft removal (AC6). `schedule_item_id` is kept when the item is soft-deleted; the link is resolved at read time through `get_item_refs`, which excludes deleted items, so the task shows no link and a later save clears the stale id (AC2).

**Backend (module, services, endpoints, permissions, jobs):**

*Schemas (`core/schemas.py`):* `TaskCreate{title 1..120 trimmed, description ≤2000, type: TaskType = todo, priority: TaskPriority = normal, due_date: date | None, assignee: PersonRefIn | None, schedule_item_id: UUID | None}`; `TaskUpdate` (all optional; no `project_id` field at all, AC11); `TaskOut{id, project_id, project_name, type, title, description, priority, status, due_date, due_state: "overdue" | "due_today" | None, assignee: PersonOut | None, schedule_item: {id, title, start_date, end_date} | None, completed_at, completed_by_name, photo_count: int, can_edit: bool, can_complete: bool, created_at, updated_at}`; `TaskPage(CursorPage[TaskOut]){counts: {open, overdue, done, punch_open, punch_done}}`.

*Service (`core/service.py`):*
```python
async def create_task(db, ctx, project_id: UUID, data: TaskCreate) -> TaskOut           # TASKS_MANAGE
async def update_task(db, ctx, task_id: UUID, data: TaskUpdate) -> TaskOut              # TASKS_MANAGE
async def remove_task(db, ctx, task_id: UUID) -> None                                    # TASKS_MANAGE; soft
async def get_task(db, ctx, task_id: UUID) -> TaskOut                                    # has_any(TASKS_VIEW, TASKS_MANAGE)
async def list_project_tasks(db, ctx, project_id: UUID, f: TaskFilters, *, cursor, limit=50) -> TaskPage
async def set_done(db, ctx, task_id: UUID, *, done: bool) -> TaskOut                     # TASKS_MANAGE, or assignee_user_id == ctx.user_id (any builder role with tasks.view)
async def system_set_task_done(db, *, organization_id, task_id, done, actor_user_id=None, actor_contact_id=None, commit=True) -> TaskOut   # S6; idempotent
async def list_tasks_for_contact(db, ctx, *, contact_id, include_done_since=None, cursor=None, limit=50) -> TaskPage                       # S6 read primitive
async def get_task_refs(db, ctx, ids) -> dict[UUID, TaskRef]                              # S4-011/S4-014
```
- Every function resolves the project via `projects.service.require_visible_project` (Field: team projects only; foreign → 404); permission checks run before lookups on writes (403 first).
- **Validation (AC3):** assignee through `assignees.service.validate_assignable(..., field="body.assignee")`; `schedule_item_id` through `schedule.items.service.require_item_in_project(item_id=…, project_id=…)` (other project or org → 422 `invalid_schedule_item` on `body.schedule_item_id`, never saved); past due dates allowed.
- **Due state (AC5):** `today = orgs.service.org_today(db, ctx)`; `overdue` when open and `due_date < today`; `due_today` when equal.
- **List (AC6):** filters `status` (default open), `assignee` (`me`, `unassigned`, `team:<id>`, `sub:<id>`), `priority`, `type`; order `COALESCE(due_date, '9999-12-31') ASC, created_at DESC, id DESC` (overdue sort first automatically), keyset cursor on those three; `counts` from one grouped query over the project (ignoring paging). 1,000 tasks page in one indexed query.
- `photo_count` comes from S4-011 part A's `files.service_attachments.count_attachments(db, ctx, parent=TASK, parent_ids=…)` (one batched call per page; part A merges in wave 1, before this ticket).
- **Done (AC4):** sets `status`, `completed_at = now()`, `completed_by_user_id`; reopening clears them. `can_complete` in `TaskOut` = `TASKS_MANAGE` or assignee is the caller.
- **Notifications (AC7):** after commit, when the team assignee is new (create or reassign) and not the actor → `enqueue("tasks.notify_assigned", {organization_id, task_id, user_id, event_id: uuid7()})`; `tasks/jobs.py` handler (system function filtered by the payload org) checks the user still can see the project (`projects.service.system_users_who_can_see_project`) and calls S3's `notifications.service.notify(db, organization_id=…, event_key="task.assigned", recipient_user_ids=[user_id], title=f"You were assigned: {title}", body=f"{project} · Due {date or 'no date'}", link_path=f"/projects/{p}/tasks?task={id}", dedupe_key=f"task.assigned:{event_id}")`, then commits. Sub assignees: nothing sent. Enqueue failure is logged, never blocks the save.

*My Tasks (`mine/service.py`, AC8–AC10):*
```python
async def my_tasks(db, ctx, f: MyTasksFilters, *, cursor, limit=50) -> MyTasksPage    # has_any(TASKS_VIEW, TASKS_MANAGE)
```
`scope=mine` (default): `assignee_user_id = ctx.user_id` (sub-assigned and unassigned never appear); `scope=everyone`: all open tasks; both restricted to `projects.service.visible_project_ids_select(ctx)` (a Field user assigned on a project they are not on sees nothing from it, AC9). Filters `project_id`, `punch_only`. Each item carries `bucket` (`overdue`, `due_today`, `this_week` (through the end of the ISO week, Sunday), `later`, `no_due_date`); `MyTasksPage{items, next_cursor, counts: dict[bucket, int], done_recently: list[TaskOut]}` where `done_recently` = tasks completed by or assigned to the caller in the last 7 days (max 50, newest first).

*Endpoints (tag `tasks`; handlers prefixed `tasks_` / `mine_`):*
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/tasks` | filters, `cursor`, `limit` | `TaskPage` | `require_any_permission(TASKS_VIEW, TASKS_MANAGE)` |
| `POST /api/v1/projects/{project_id}/tasks` | `TaskCreate` | 201 `TaskOut` | `TASKS_MANAGE` |
| `GET /api/v1/tasks/{id}` | | `TaskOut` | any of the two |
| `PATCH /api/v1/tasks/{id}` | `TaskUpdate` | `TaskOut` | `TASKS_MANAGE` |
| `DELETE /api/v1/tasks/{id}` | | 204 | `TASKS_MANAGE` |
| `POST /api/v1/tasks/{id}/complete` | | `TaskOut` | any of the two + service rule |
| `POST /api/v1/tasks/{id}/reopen` | | `TaskOut` | any of the two + service rule |
| `GET /api/v1/my-tasks` | `scope`, `project_id`, `punch_only`, `cursor`, `limit` | `MyTasksPage` | any of the two |

**Frontend (routes, screens, components, API calls):**
- `api.ts`: hooks with keys `["org", orgId, "projects", projectId, "tasks", params]`, `["org", orgId, "my-tasks", params]`; complete/reopen optimistic (move between groups), invalidate both prefixes.
- `TasksTab.tsx`: `QuickAddTask` at the top (input, `enterKeyHint="done"`, Enter creates and keeps focus, AC1; focused when `search.new === "task"`), counts "N open · N overdue", `PunchToolbar` slot (`{projectId, punchOnly, onPunchOnlyChange, counts}`; stub returns `null` until S4-011), filters (status, assignee with Me, priority, type) in the URL (`tasksSearch.ts`), list of `TaskRow` cards (44 px checkbox, title, due badge "Overdue"/"Due today", assignee, priority, schedule link chip, `<TaskPhotoBadge task/>` slot), collapsed "Done (N)" group, Load more. Row tap opens `TaskSheet` (`?task=<id>`): full form (description, `AssigneePicker mode="single"`, due date native picker, priority, type, schedule item `<select>` from `list_item_refs` via `GET …/schedule-items` refs, read-only for users without `tasks.manage`), `<TaskPhotosSection taskId projectId/>` slot, Remove with confirm. Full-screen sheet below 768 px, Save in thumb reach (AC13).
- `mine/MyTasksPage.tsx` (`/tasks`): groups Overdue, Due today, This week, Later, No due date with counts; project filter and "Punch items only" toggle; scope switch "Mine / Everyone's" (assignee named in Everyone's; rows read-only without `tasks.manage` except own checkbox); completing shows a 5-second "Undo" toast (`sonner`) calling reopen; "Done recently" collapsed.
- Empty states (AC14): "No tasks yet. Add one above."; "No tasks match these filters" + Clear; "Nothing assigned to you. Nice."; "No open tasks"; Field with no projects (from `GET /projects` empty) "You haven't been added to any projects yet."

**Security and tenancy:**
- Org from `TenantContext`; tasks, projects, assignees and schedule items of another organization 404 or 422 and are never saved or listed; Field limited to team projects on every route; Office reads and completes only their own (AC11).
- Notification jobs filter by payload `organization_id` and re-check project visibility; only team members are notified.

**Tests to write (mapped to ACs):** `backend/tests/tasks/`.
| AC | Tests |
|---|---|
| AC1 | `test_tasks_api.py::test_quick_create_defaults`; FE `QuickAddTask.test.tsx` (Enter creates, keeps focus, three in a row) |
| AC2 | `::test_full_form_fields`, `::test_deleted_schedule_item_link_hidden_task_kept` |
| AC3 | parametrized 422s (title, description, priority, type, date, non-assignable person, foreign/other-project schedule item); `::test_past_due_allowed_overdue` |
| AC4 | `::test_complete_records_who_when`, `::test_reopen_clears`, `::test_office_completes_own_assigned_task`, `::test_office_cannot_complete_others_403`; FE Done group count |
| AC5 | `::test_overdue_and_due_today_org_timezone` (org zone where UTC date is already tomorrow) |
| AC6 | `::test_sort_overdue_then_due_then_newest_nulls_last`, `::test_filters`, `::test_counts`, `::test_cursor_1000`, `::test_soft_remove` |
| AC7 | `test_task_notifications.py`: assign → one in-app + one email; self-assign nothing; reassign to same nothing; sub nothing (Mailpit); enqueue failure doesn't block; retry no duplicate |
| AC8 | `test_my_tasks.py::test_groups_and_counts`, `::test_done_recently_7_days`; FE undo toast |
| AC9 | `::test_project_filter_and_punch_only`, `::test_scope_everyone_visible_projects`, `::test_field_assigned_on_invisible_project_hidden`, `::test_sub_and_unassigned_never_in_mine` |
| AC10 | `::test_1000_tasks_first_page_under_500ms`, counts match rows |
| AC11 | role matrix (Owner/PM/Field write on visible; Field 404 off-team; Office read + own complete; Client/Sub 403); `TaskUpdate` has no `project_id` (schema test) |
| AC12 | `sections/tasks_core.py`: resource `task` (get, list via `RecordRef(project_id)`, update PATCH `{"title": "x"}`, delete, `actions=(ApiAction("POST /api/v1/tasks/{id}/complete"), ApiAction("POST /api/v1/tasks/{id}/reopen"))`), `ScopedRoute` for create (proof `test_tasks_isolation.py::test_create_with_foreign_assignee_or_item_rejected`); `sections/tasks_mine.py`: `ScopedRoute("GET /api/v1/my-tasks", proof="tests/tasks/test_tasks_isolation.py::test_two_orgs_my_tasks_never_mix")` |
| AC13, AC14 | FE mobile cards, 44 px checkbox, full-screen sheet, empty-state texts; manual 375 px check recorded |

**Risks / open questions:**
1. Comments on tasks are out of scope here; Sprint 5 adds them as one file `comments/targets/task.py` against S3's comment-target collector, resolving the target with `tasks.service.get_task_refs` (visible project, not removed). Nothing in S4 blocks that.
2. "This week" in My Tasks uses the ISO week (Monday to Sunday) on the server; the schedule agenda (S4-008) uses the browser's first weekday. Product-manager may want one rule; recommendation: pass `week_start` here too (cheap) if that matters.

**Work split and order:** 1) backend-dev: migration, schemas, core and mine services, jobs, routers, sections, tests. 2) frontend-dev: `make gen-api`; Tasks tab, sheet, My Tasks, slot stubs, tests. **Parallel with** S4-004 to S4-009, S4-012, S4-013 (different modules).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
