# S6-010: Sub portal content: my schedule, my tasks and photos, shared files

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M14 Sub/vendor access, M7 Tasks, M9 Files |
| Size | M |
| Dependencies | S6-009, S4 (schedule items, tasks), S1-011, S1-012, S1-013 |
| Branch | `ticket/S6-010-sub-portal-schedule-tasks-and-files` |

---

## User story
As a **subcontractor**, I want **to see when and where I am expected to work, see my tasks and mark them done with a photo, and open the plans my builder shared with subs**, so that **I show up on the right day, the builder knows when work is complete, and I work from current drawings**.

## Context
MVP spec M14: "their schedule items across this builder's jobs, their tasks (mark complete and upload photos), and shared files"; M7: "subs see their tasks through a magic link". A sub sees an item or task only when it is assigned to them (and, for schedule items and files, flagged visible to subs); nothing else (spec §4, CLAUDE.md rule 7). Three screens inside the sub portal shell (S6-009) built from separate files: **Part A** schedule, **Part B** tasks and photos, **Part C** files; the three can be split between developers after the shared sub-session dependency is agreed. Photos go directly from the browser to storage (CLAUDE.md rule 6) using the S1-011 upload pattern through a sub-scoped upload permission; downloads use short-lived presigned links. Interfaces assumed (architect reconciles): S4 service to list schedule items for an assignee contact filtered by `visible_to_subs` with project name and address, dates and notes; S4 service to list a sub's tasks and complete one on behalf of the sub contact (recording who completed it); S1-011 upload intent and completion applied to a task attachment with limits (images only here: JPEG, PNG, HEIC, up to 25 MB each, 10 per task per upload); S1-012/S1-011 file service functions that list shared files for subs of a project and create a download link, which already apply the visibility rule (a file or folder is shared only if it and all its parent folders are shared).

## Acceptance criteria

### Part A: my schedule
- [ ] AC1: Given a signed-in sub, when they open "My schedule", then they see upcoming items assigned to them (and visible to subs) across all of this builder's projects, grouped by day (agenda) and starting today, each with title, project name and address (tap to open in maps), start and end dates, and the sub's own name as assignee, and nothing else (no notes field exists for subs in the MVP). A toggle shows past items from the last 30 days.
- [ ] AC2: Items not assigned to this sub, or assigned but with `visible_to_subs` off, are never in any response (raw JSON check); an item that becomes hidden or reassigned disappears on the next load.
- [ ] AC3: When the builder moves an item (auto-shift in S4), then the sub's schedule shows the new dates on next load, with a "Dates changed" tag on items whose dates changed in the last 7 days.
- [ ] AC4: What the sub does not see: contract values, budget, client names and phone numbers, other subs' items or names, any item notes, internal notes, project financials. A test inspects the raw JSON.
- [ ] AC5: Dates are shown in the organization's time zone, workday-aware ranges as in S4 (a 3-day item shows its start and end dates); an item with no end shows a single day.
- [ ] AC6: Empty state: "Nothing scheduled for you right now" with the builder's contact; error state with retry; loading skeleton.
- [ ] AC7: Permissions: only a sub session for that contact can read; a builder user token on a sub endpoint gets 403; a session revoked (S6-009 AC5) gets 401; another sub's id or another organization's id gets 404.
- [ ] AC8: Mobile: single column, 44 px targets, usable one-handed at 375 px, readable in sunlight (contrast WCAG AA); no horizontal scroll.
- [ ] AC9: Performance: 200 items across 20 projects load in under 1 second in the test environment.

### Part B: my tasks, mark complete, photos
- [ ] AC10: Given a signed-in sub, when they open "My tasks", then they see open tasks and punch items assigned to them across this builder's projects, with title, description, project name, address, due date, priority and any photos already attached, overdue first then by due date; a "Done" filter shows completed tasks of the last 30 days.
- [ ] AC11: Given an open task, when the sub marks it complete, then the task becomes done with "completed by {sub company}" and the time, the builder's task view and activity show it, and the project manager is notified (`notify()`). The sub can reopen a task they completed within 24 hours; after that only the builder can.
- [ ] AC12: Idempotency: marking complete twice (double tap, retry) records one completion and one notification.
- [ ] AC13: Photos: given a task, when the sub taps "Add photos" on a phone, then the camera or gallery opens, the images upload directly to storage with progress, and each appears on the task for the sub and the builder. Wrong type, over-size or over-count files show a clear error per file and the others still upload; a failed upload can be retried.
- [ ] AC14: Photo visibility: photos from a sub are internal to the builder team by default (not visible to clients) and visible to that sub; the builder can change client visibility in the task or files area. A sub cannot see photos added by other subs or by the builder unless flagged visible to subs on that task.
- [ ] AC15: A sub sees only tasks assigned to their contact; tasks assigned to others, internal tasks, and tasks of other organizations are never in a response (raw JSON check). A sub cannot create or delete tasks, change assignee, due date or description.
- [ ] AC16: Revoked or expired sessions get 401 and cannot upload; upload links issued to a sub are short-lived and bound to that task and organization (a link for task A cannot write to task B).
- [ ] AC17: Permissions and tenancy: builder users call the builder endpoints, not these; Field cannot use sub endpoints; another sub or organization gets 404; storage keys follow the organization and project path convention; new routes registered as scoped routes with proof tests.
- [ ] AC18: Audit: task completion and reopen by a sub, and photo additions, are in the activity record with the sub contact as actor.
- [ ] AC19: Mobile: the whole flow is one-handed at 375 px, 44 px targets, large "Mark done" control, camera capture works on iOS and Android browsers; works on a slow connection with visible progress and no lost task state.
- [ ] AC20: Empty state: "No tasks for you right now"; loading and error states.

### Part C: files shared with subs
- [ ] AC21: Given a signed-in sub, when they open "Files", then they see their jobs (projects where they have assigned, sub-visible items or tasks) and, inside each, the folders and files shared with subs, with name, type, size, date, and image or PDF preview as supported by S1-013.
- [ ] AC22: A file is listed only if it and all its parent folders are marked visible to subs. A file that is later unshared (or whose parent folder is unshared) disappears and its download link stops working at the next request or on expiry (at most 5 minutes).
- [ ] AC23: Download: tapping a file gets a time-limited link bound to that file and the sub's organization; the link for one file cannot be used for another; links are not logged with tokens.
- [ ] AC24: A sub never sees files of projects they are not assigned to, files not shared with subs, files shared only with clients, or any other organization's files (raw JSON and direct-id tests give 404).
- [ ] AC25: Read-only: a sub cannot upload here (photo uploads are on tasks, Part B), rename, move or delete.
- [ ] AC26: Revoked or expired sessions get 401 for lists and downloads.
- [ ] AC27: Empty state: "No files have been shared with you yet"; large lists paginate; loading and error states.
- [ ] AC28: Mobile: usable one-handed at 375 px with 44 px rows; PDFs open in the in-app viewer or the phone's viewer; no horizontal scroll.
- [ ] AC29: Registered as scoped routes with proof tests in the isolation registry.
- [ ] AC30: Project membership for files: file and folder listings and download links check that the viewer belongs to the project before calling `files.sharing.list_files_for_audience` / `get_download_link_for_audience` (those S1-012 functions do not check it themselves); tenant-isolation test with a sub of project A requesting project B gets 404. *(Added 2026-12-12 from the S1-012 review.)*

## Out of scope
- Accepting or declining assignments, requesting date changes, calendar sync or ICS export, Gantt view, push or SMS notifications.
- Creating tasks, comments or chat with the builder, photo markup, video upload, offline mode (Phase 6), sign-off or lien waivers.
- Uploading or versioning of files by subs, comments on files, offline caching, zip download.

## Dependencies
- **Depends on:** S6-009 (session and shell), S4 schedule items and tasks with assignees and `visible_to_subs`, S1-011 (upload), S1-012 (visibility flags), S1-013 (previews, soft).
- **Blocks:** S6-017 (optional sub scenario).
- **Can be built in parallel with:** the invoices track, Stripe tracks, billing track. Parts A, B, C can be split between developers if file ownership is agreed.

---

## Technical approach
*(cto-architect)*

Built on DR-0026: every route is under `/api/v1/sub/{organization_id}/…` and depends on `get_sub_context` (S6-009), which gives `SubContext(organization_id, contact_id, access_id, session_id)` and **no** `TenantContext`. S4/S1 audience functions take a `TenantContext`, so this ticket adds **system variants keyed by `(organization_id, contact_id)`** in new files inside the owning modules (layering: `sub_portal` calls their services, never their models). Owns `sub_portal/content/**`, `tasks/service_sub.py`, `files/service_sub.py`, `projects/service_sub.py`, extends `schedule/service_sub.py` (created by S6-008 with `system_upcoming_assignment_counts`), the `project_files` migration, FE `features/sub-portal/{schedule,tasks,files}/**`, section `sub_portal_content.py`, `tests/sub_portal/test_sub_route_walk.py`. Full review (client and sub visibility, file storage, public-ish sessions), opus. Parts A, B, C can go to separate developers after the backend `service_sub.py` signatures below are merged in one small first commit.

### Data / migrations
Migration `…_sub_uploads` (backward-compatible; old code always writes a user id):
- `project_files.uploaded_by_user_id` -> **nullable** (S1-011 made it NOT NULL); add `project_files.uploaded_by_contact_id UUID NULL FK contacts`; `CHECK (uploaded_by_user_id IS NOT NULL OR uploaded_by_contact_id IS NOT NULL)` added `NOT VALID` then `VALIDATE`; `ix (organization_id, uploaded_by_contact_id) WHERE uploaded_by_contact_id IS NOT NULL`.
- `file_attachments.attached_by_contact_id UUID NULL` (who attached, for the activity view).
- No other tables: task completion already has `tasks.completed_by_contact_id` (S4-010); "dates changed" uses `schedule_items.dates_changed_at` (S4-004).

### Backend
**System variants (new files; each filters every query by `organization_id` and the contact):**
```python
# projects/service_sub.py
async def system_get_project_cards(db, *, organization_id, project_ids: Collection[UUID]) -> dict[UUID, SubProjectCard]   # {id, name, address_line, maps_url}; never contract, client or financial fields
# schedule/service_sub.py  (WHERE clause is always S4-004 schedule.service.audience_items_clause(organization_id=…, audience=Audience.SUB, sub_contact_id=contact_id);
#                           the rule is never re-implemented; S4 files are not edited)
async def system_list_items_for_sub(db, *, organization_id, contact_id, from_date: date, to_date: date | None) -> list[AudienceScheduleItemOut]
async def system_project_ids_for_sub(db, *, organization_id, contact_id) -> set[UUID]
# tasks/service_sub.py  (same filter as S4-010 list_tasks_for_contact: assignee_contact_id = contact, not deleted; completion via S4 system_set_task_done)
async def system_list_tasks_for_sub(db, *, organization_id, contact_id, status: Literal["open","done"], done_since: datetime | None, cursor, limit=50) -> list[SubTaskRow]
async def system_get_task_for_sub(db, *, organization_id, contact_id, task_id, for_update=False) -> SubTaskRow   # NotFoundError unless assignee_contact_id == contact and not deleted
async def system_project_ids_for_contact(db, *, organization_id, contact_id) -> set[UUID]
# files/service_sub.py
async def system_create_sub_photo_uploads(db, *, organization_id, project_id, task_id, contact_id, files: Sequence[UploadSpec]) -> list[SubUploadResult]
async def system_complete_sub_photo_upload(db, *, organization_id, task_id, contact_id, file_id) -> SubPhotoOut
async def system_list_task_photos_for_sub(db, *, organization_id, contact_id, task_ids: Sequence[UUID]) -> dict[UUID, list[SubPhotoOut]]
async def system_list_shared_for_sub(db, *, organization_id, project_id, folder_id: UUID | None, cursor, limit=50) -> SubFolderListing
async def system_get_download_link_for_sub(db, *, organization_id, project_ids: Collection[UUID], file_id) -> SignedLinkOut
```

**Part A, schedule (`sub_portal/content/service.py`):**
`get_my_schedule(db, sub, *, include_past: bool) -> SubScheduleOut`: `today = orgs.system_org_today(organization_id)`; items from `today` on (with `include_past`, from `today - 30`); one item query plus one batched `system_get_project_cards` call (AC9: 200 items over 20 projects in two queries). `SubScheduleItemOut{id, title, project: SubProjectCard, start_date, end_date (null when single-day), dates_changed_recently: bool (dates_changed_at >= now - 7 days)}` (AC1 as updated: no notes and no phase; the sub's own name shown as assignee comes from `GET /sub/{org}/me`, so no assignee field is returned), sorted by start date, title, id; the browser groups by day. Dates are plain `date`s in the organization's calendar (AC5).

**Part B, tasks and photos:**
```python
async def list_my_tasks(db, sub, *, status: Literal["open","done"], cursor, limit) -> SubTaskPage
async def complete_task(db, sub, task_id) -> SubTaskOut
async def reopen_task(db, sub, task_id) -> SubTaskOut
async def create_photo_uploads(db, sub, task_id, data: SubPhotoUploadsIn) -> SubPhotoUploadsOut
async def complete_photo_upload(db, sub, task_id, file_id) -> SubPhotoOut
```
- `SubTaskOut{id, title, description, type, priority, due_date, due_state, status, project: SubProjectCard, completed_at, completed_by_me: bool, can_reopen: bool, photos: list[SubPhotoOut]}`; open tasks ordered overdue first then due date (S4 order), done = completed in the last 30 days, newest first. No assignee, creator, schedule-item notes or other people's names.
- **Complete (AC11, AC12):** `system_get_task_for_sub(for_update=True)`; already done -> return it unchanged (no second notification); else S4 `tasks.service.system_set_task_done(organization_id, task_id, done=True, actor_contact_id=contact_id, commit=False)`; audit `task.completed_by_sub {task_id, actor_contact_id}`; commit; then `notify("task.completed_by_sub", recipients = projects.system_list_team_user_ids(project) ∩ orgs.system_user_ids_with_permission(TASKS_MANAGE) ∪ {task creator}, title f"{company} completed: {title}", link f"/projects/{p}/tasks?task={id}", dedupe_key f"task.completed_by_sub:{task_id}:{completed_at.isoformat()}", email_action_label="Open task")`.
- **Reopen:** only when `completed_by_contact_id == contact_id` and `completed_at > now - 24h` (else 409 `reopen_not_allowed` "Ask your builder to reopen it"); audit `task.reopened_by_sub`.
- **Photos (AC13, AC16):** `SubPhotoUploadsIn{files: list[{name ≤ 200, size_bytes, content_type}] 1..10}`. Per file: allowed types JPEG, PNG, HEIC/HEIF only, `size_bytes <= 25 MB`; failures are returned per file (`{name, error: "file_type_not_allowed" | "file_too_large"}`) and the rest proceed. Task photo total stays within the S4-011 limit of 10 per task (excess files get `too_many_attachments`). For each accepted file: a `project_files` row (`pending`, `kind image`, `uploaded_by_contact_id`, `visible_to_client = false`, `visible_to_subs = false`, folder = the project's "Photos" system folder if S1-012 has one, else unfiled), storage key from the S1-011 key builder (`org/{org}/project/{project}/files/{file_id}/…`), a `file_attachments` row (parent task, `attached_by_contact_id`) and `storage.presign_put(key, content_type, ttl_s=900)`. The presigned URL writes exactly that new key, which belongs to that file and that task only, so a link for task A cannot write to task B. Complete: file must be `pending`, of this task and `uploaded_by_contact_id == contact_id`; `head_object` size and type plus the S4-011 magic-number check (mismatch -> removed, 422); mark ready; S1-013 `after_upload_committed` hook for thumbnails; audit `task.photo_added_by_sub {task_id, file_id}`.
- **Photo visibility (AC14):** a sub sees attachments of its own tasks where `uploaded_by_contact_id = contact_id` **or** the file's `visible_to_subs` is on (the builder's "share with subs" flag in the files area); never other uploads. Client visibility stays off until the builder changes it (existing S1-012 file sharing control).

**Part C, files:** `list_my_projects(db, sub) -> list[SubProjectCard]` = `schedule.system_project_ids_for_sub ∪ tasks.system_project_ids_for_contact` (non-deleted projects only). `list_shared(db, sub, project_id, *, folder_id, cursor, limit) -> SubFolderListing{folders: [{id, name}], files: [{id, name, kind, mime_type, size_bytes, created_at, thumbnail_url}], next_cursor}`: project must be in the sub's set (else 404), using S1-012 `sharing.visible_to_audience(Audience.SUB)` / `folder_visible_to_audience` (file and all ancestors shared). `get_download_link(db, sub, file_id, *, inline: bool) -> SignedLinkOut` re-checks project set and the sharing predicate on **every** call (unshared -> 404 at the next request), `presign_get(ttl_s=300)` so an already issued link dies within 5 minutes (AC22). Links and keys are never logged.

**Endpoints** (router `sub_portal/content/router.py`, prefix `/sub/{organization_id}`, tag `sub_portal`, dependency `get_sub_context`; unsafe methods CSRF-checked; all routes are in the reviewed read-only allowlist prefix `sub` from S6-001):

| Method and path | Body / query | Response |
|---|---|---|
| `GET /api/v1/sub/{org}/schedule` | `include_past?` | `SubScheduleOut` |
| `GET /api/v1/sub/{org}/tasks` | `status=open|done`, `cursor?`, `limit?` | `SubTaskPage` |
| `POST /api/v1/sub/{org}/tasks/{task_id}/complete` | | `SubTaskOut` |
| `POST /api/v1/sub/{org}/tasks/{task_id}/reopen` | | `SubTaskOut`; 409 |
| `POST /api/v1/sub/{org}/tasks/{task_id}/photos/uploads` | `SubPhotoUploadsIn` | `SubPhotoUploadsOut` |
| `POST /api/v1/sub/{org}/tasks/{task_id}/photos/{file_id}/complete` | | `SubPhotoOut`; 422 |
| `GET /api/v1/sub/{org}/projects` | | `list[SubProjectCard]` |
| `GET /api/v1/sub/{org}/projects/{project_id}/files` | `folder_id?`, `cursor?`, `limit?` | `SubFolderListing` |
| `GET /api/v1/sub/{org}/files/{file_id}/link` | `inline?` | `SignedLinkOut` |

**Sub-visibility guard (rule 7):** `sub_portal/content/safety.py` `assert_sub_safe(model: type[BaseModel])` walks response schemas and fails on forbidden field names (`internal_notes`, `notes`, `budget`, `cost*`, `price*`, `amount*`, `contract*`, `margin*`, `client*`, `assignee*`, `created_by*`, `phone` other than the builder's, `email` other than the builder's); a registry `SUB_ROUTES` lists every sub route with its response model; a test fails if a sub route is missing from it.

### Frontend
`features/sub-portal/` inside the S6-009 shell (queries `["sub", orgId, …]`; a 401 `sub_access_revoked` uses the shell's handler):
- `schedule/MySchedulePage.tsx`: agenda grouped by day from today, "Show past 30 days" toggle, cards with title, project, address as a maps link (`https://maps.google.com/?q=` from `maps_url`), date or range, "Assigned to {your name}" (from `/me`), "Dates changed" text tag; skeleton, error with retry, empty "Nothing scheduled for you right now" plus builder contact from `/me`.
- `tasks/MyTasksPage.tsx`: Open/Done segmented filter, overdue first; `TaskCard` with a large "Mark done" button (full width, 48 px), "Reopen" within 24 hours, photo strip. `tasks/AddPhotosButton.tsx`: `<input type="file" accept="image/jpeg,image/png,image/heic,image/heif" capture="environment" multiple>` (gallery or camera on iOS and Android), per-file client pre-check, uploads with `XMLHttpRequest` progress to the presigned URL (the only non-generated request, to storage not `/api`, as in S1-011), per-file error and Retry; completing a task never waits for uploads. Optimistic "done" state rolled back on error.
- `files/SubFilesPage.tsx`: job list, then folders and files (44 px rows, size and date), "Load more"; tapping a file fetches `link` and opens it (`inline=true` for images and PDFs, so the phone viewer opens); empty "No files have been shared with you yet".
- All screens 375 px single column, no horizontal scroll, WCAG AA contrast.

### Security and tenancy
- `get_sub_context` binds organization and contact; every system variant filters `organization_id` **and** the contact (assignee or project set); foreign or other-sub ids are 404 (AC7, AC15, AC17, AC24). Builder sessions get 403 on sub routes; revoked or expired sessions 401 (AC7, AC16, AC26).
- Subs cannot create, delete, reassign or edit tasks (no such routes), cannot upload outside task photos, cannot rename, move or delete files (AC15, AC25).
- Upload links: 15 minutes, one new key per file, bound to the file row that is bound to the task and organization (AC16). Download links: 5 minutes, one key (AC23).
- Storage keys follow the S1-011 `org/{org}/project/{project}/…` convention (AC17).

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC3, AC5 | `tests/sub_portal/test_schedule.py` (assigned and sub-visible only via `audience_items_clause`; response keys exactly id, title, project, start_date, end_date, dates_changed_recently (no notes); past toggle; dates-changed flag within 7 days after an S4 shift; single-day end null; org time zone `today`) |
| AC2, AC4 | `::test_hidden_or_reassigned_disappears`; **route walk** `test_sub_route_walk.py`: seed sentinels (budget, contract value, client name and phone, internal notes, other sub's name, hidden item title, client-only file name) and call every GET in `SUB_ROUTES`; none appears in raw JSON; `assert_sub_safe` over all response models |
| AC6, AC20, AC27 | FE `MySchedulePage.test.tsx`, `MyTasksPage.test.tsx`, `SubFilesPage.test.tsx` (empty, error, loading) |
| AC7, AC16, AC26 | `test_sub_content_auth.py` (no cookie 401; builder session 403; revoked 401 on list, complete, upload, link) |
| AC8, AC19, AC28 | FE tests at 375 px (no horizontal overflow, 44/48 px targets, `capture` attribute present); manual phone check recorded in Build notes |
| AC9 | `::test_200_items_20_projects_under_1s` (query count ≤ 3) |
| AC10 | `test_tasks.py::test_open_overdue_first`, `::test_done_last_30_days` |
| AC11, AC12, AC18 | `::test_complete_records_contact_notifies_once` (double call, one notification, audit with actor contact), `::test_reopen_within_24h_only_own` |
| AC13 | `test_task_photos.py` (per-file errors, others upload; 10-per-task limit; complete verifies size and magic bytes; retry after failure) |
| AC14 | `::test_sub_sees_own_and_sub_shared_photos_only`, `::test_sub_photo_not_client_visible` |
| AC15, AC17, AC24 | `test_sub_content_isolation.py` (other sub's task 404; other org 404; internal team task never listed; direct ids 404) |
| AC21, AC22, AC23, AC25 | `test_sub_files.py` (projects from items or tasks; file shown only if it and all parent folders are shared; unshare -> list and link 404 next request; link TTL 300 s; no write routes exist) |
| AC29 | section `sub_portal_content.py` (`ScopedRoute`s for every route with proofs from the isolation tests above; `project_files.uploaded_by_contact_id` covered by the S1 files resource) |

### Risks / open questions
1. AC1 now has no sub notes (product-manager), consistent with S4-004 AC10; no notes key exists in any sub response (route-walk test).
2. S4 provides `audience_items_clause`, `list_tasks_for_contact` and `system_set_task_done(actor_contact_id=)`; the `service_sub.py` wrappers exist only because sub requests have no `TenantContext`, and they reuse those, never copies of the rule.
3. **S1-011 gap:** `uploaded_by_user_id` NOT NULL; relaxed here (add-only, safe).
4. Task photo limit: S4-011 caps a task at 10 photos in total, so a sub may be refused if the builder already attached 10; the message says so.

### Work split and order
1. backend-dev (opus): migration and the four `service_sub.py` files first (one commit), then Parts A, B, C services, routes, route walk, section, tests.
2. frontend-dev: `make gen-api`; schedule, tasks and photos, files screens, tests.
3. After S6-009 (wave 2); parallel with the invoice and billing tracks.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
