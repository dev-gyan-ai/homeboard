# S4-011: File attachments and video support, task photos and "Punch item from a photo"

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M9 Files (extension), M7 Tasks / punch list |
| Size | M |
| Dependencies | S1-011, S1-013, S4-001, S4-010 |
| Branch | `ticket/S4-011-file-attachments-video-and-task-photos` |

---

## User story
As a **superintendent walking a house**, I want **to snap a photo of a defect and have a punch item created with it in two taps, and to attach photos to any task**, so that **I capture every item on the walk-through and the right person fixes it**.

## Context
M7: "photo attachments" and punch items "created from a photo on mobile". S1-011 left attachments to later sprints through its files service interface. This ticket adds the **generic attach interface** in the files module (also used by daily logs in S4-012; change orders and portals later) and **video** types (MP4, MOV, WebM), then uses it for task photos and the punch flow. **Visibility rule for the portals:** a file attached to a record is visible to a client or sub **exactly when the record itself is shared with that audience**, independent of the file's own Files-tab flags. Photos still land in the project's Files tab and photo gallery by date, not shared by default. Build order inside the ticket: attachments (backend first, can start immediately), then the task screens once S4-010 merges.

## Acceptance criteria
**Attachments and video (files module)**
- [ ] AC1: Given a ready project file and a parent of an allowed type (task or daily log), another module can attach it; the file must be in the same organization **and project** as the parent; attaching twice does nothing; a parent holds up to 20 attachments (the 21st is rejected with a clear message). Detaching removes only the link; the file stays in the Files tab.
- [ ] AC2: Listing returns each attachment with file name, kind (image, video, other), size, a thumbnail link when ready (S1-013) and a short-lived signed link, sorted by attach time; soft-removed files are not returned; removing a file in the Files tab that is attached somewhere first asks "This file is used in 2 tasks or logs", and afterwards it disappears from those records.
- [ ] AC3: Audience listing for the client or sub audience returns attachments **only when the caller says the parent is shared with that audience**, regardless of the file's own flags; tests prove an unshared parent's files are never returned and a shared parent's files are returned even when the file's flags are off.
- [ ] AC4: Video: the Files tab accepts MP4, MOV and WebM within the existing 100 MB limit, shows a video icon (no thumbnails) and plays inline through a short-lived signed link; the type check is server-side (a renamed executable is rejected; a file over 100 MB is rejected naming the limit); any header change is limited to allowing media from the storage origin.
- [ ] AC5: Tenancy: another organization's files and parents cannot be attached, listed or detached (404); a file from another project is rejected; the new table is registered in the tenant-isolation registry with get, list, update and delete isolation tests, and a test proves a signed link for organization A's attachment is never issued to organization B's user.

**Task photos and punch**
- [ ] AC6: In the task sheet, "Add photo" (camera or library on a phone, picker on desktop) uploads directly to storage with progress, attaches to the task and shows thumbnails and a photo count on the card; a task holds up to 10 photos (the 11th is rejected naming the limit). A failed upload shows "Upload failed" with Retry and the task keeps everything else.
- [ ] AC7: On a phone, tapping "+ Punch item" in the Tasks tab **opens the camera immediately**; after the picture a small sheet shows the title prefilled "Punch item", optional assignee and due date, and Save creates a punch task with the photo in one step ("Choose from library" works the same). The title cannot be left empty.
- [ ] AC8: Save works while the upload is still running; the photo attaches when it finishes. If the app closes first, the task shows "Photo missing, add again". Two quick photos create two attachments; portrait photos show upright.
- [ ] AC9: Opening a photo shows the S1-013 viewer (swipe between the task's photos, pinch zoom, Download, close within thumb reach, task title as alt text). Removing a photo asks for confirmation and keeps the file in Files; removing the task keeps its photos in Files.
- [ ] AC10: The Tasks tab's "Punch list" toggle filters to punch items and shows "X open, Y done"; a punch task can be switched to a to-do and back. The punch camera flow accepts images only (HEIC allowed, 100 MB); a non-image gets a clear message.
- [ ] AC11: Permissions: Owner, PM and Field (`tasks.manage`) add and remove task photos on projects they can see; Office views photos read-only; Client and Sub get 403 on builder endpoints; a Field user not on the project gets 404. Another organization cannot list, view or request links for a task's photos (404); isolation tests are in the registry section for task media.
- [ ] AC12: Mobile (field workflow): at 375 px open Tasks, tap + Punch item, take the picture, Save works one-handed with primary buttons in the lower half of the screen and 44 px targets, and repeats for 10 punch items without reloading; uploading a 30-second video from the Files tab shows progress and plays inline.

## Out of scope
- Photo markup (v1.1), video on tasks, video thumbnails, transcoding, files over 100 MB, offline capture.
- The log screens that use attachments (S4-012), sub uploads (Sprint 6), printable punch-list PDF, client sign-off on punch items.

## Dependencies
- **Depends on:** S1-011 (files module, upload pipeline), S1-013 (thumbnails and viewer), S4-001 (stubs and tenancy section), S4-010 (tasks; needed only for the screens in AC6 to AC12).
- **Blocks:** S4-012 (log media uses the attachment interface), S4-015 (quick add), S4-016.
- **Can be built in parallel with:** S4-002 to S4-009, S4-013; the attachment half can start on day 1 alongside S4-010.

---

## Technical approach
*(cto-architect)*

**Owns.** Part A (attachments and video, wave 1): `files/models_attachments.py`, `service_attachments.py`, `schemas_attachments.py`, `router_attachments.py` (S4-001 stubs), edits to finished S1 files that only this S4 ticket touches: `files/types.py`, `files/schemas.py` (`FileKind`), `files/service.py` (`complete_upload` content check), `files/service_media.py` + `schemas_media.py` (`video_url`), `tests/tenancy/sections/files_attachments.py`; frontend `features/files/types.ts`, `FileRowMenu.tsx` (remove confirmation), `media/FileThumb.tsx`, `media/FileViewer` (video), new `features/files/attachments/**`. Part B (task photos, after S4-010): `tasks/media/**`, `tests/tenancy/sections/tasks_media.py`, `features/tasks/media/**` and the S4-010 slot files `features/tasks/slots/TaskPhotosSection.tsx`, `TaskPhotoBadge.tsx`, `PunchToolbar.tsx`. `vercel.json` (`media-src`) and `core/storage.py` (video inline types, `read_object_head`) are done by S4-001.

**Data / migrations:** one migration `…_file_attachments_and_video`.
| Change | Detail |
|---|---|
| `project_files.kind` CHECK | drop and re-add as `kind IN ('document','image','video','other')` (`NOT VALID`, then `VALIDATE` in the same migration). Add-only in effect: old code never writes `video`. |
| new `file_attachments` | `id`, `organization_id UUID NOT NULL`, `project_id UUID NOT NULL FK projects`, `file_id UUID NOT NULL FK project_files`, `parent_type varchar(20) NOT NULL` CHECK `IN ('task','daily_log')`, `parent_id UUID NOT NULL` (polymorphic, no FK; the owning module validates it), `attached_by_user_id UUID NULL`, `created_at`. Unique `(organization_id, parent_type, parent_id, file_id)`; `ix (organization_id, parent_type, parent_id, created_at)`; `ix (organization_id, file_id)` |
Detaching hard-deletes the link row only (the file is untouched). Later parent types (S5 change orders) widen the CHECK in their own migration.

**Backend (module, services, endpoints, permissions, jobs):**

*Video (AC4):* `files/types.py` adds `mp4 → video/mp4`, `mov → video/quicktime`, `webm → video/webm` with kind `video` (100 MB limit unchanged); declared type must be empty, `application/octet-stream` or `video/*`. `complete_upload` now reads the first 64 bytes (`storage.read_object_head`) for `video` and `image` kinds and checks the signature (MP4/MOV: `ftyp` at offset 4; WebM: `1A 45 DF A3`; JPEG/PNG/GIF/WebP/HEIC magic numbers; anything starting with `MZ` or `\x7fELF` is always rejected) → mismatch: delete the object, mark removed, 422 `file_type_mismatch` ("site-video.mp4 isn't a valid MP4 video."). `get_view_links` sets a new `video_url` (inline, 5 minutes, canonical content type) for video files; no thumbnails for video (`media_status` stays `none`).

*Attachments (`service_attachments.py`, AC1–AC3; interface for S4-012, S5, S6):*
```python
class AttachmentParent(StrEnum): TASK = "task"; DAILY_LOG = "daily_log"
class AttachmentState(StrEnum): READY = "ready"; UPLOADING = "uploading"; MISSING = "missing"
class AttachmentOut(BaseModel): file: FileOut; state: AttachmentState; attached_at: datetime; attached_by: UserRef | None
class AudienceAttachmentOut(BaseModel): file_id: UUID; name: str; kind: FileKind; size_bytes: int; mime_type: str; thumbnail_url: str | None; view_url: str
async def attach_files(db, ctx, *, parent: AttachmentParent, parent_id: UUID, project_id: UUID, file_ids: Sequence[UUID],
                       max_per_parent: int, allowed_kinds: frozenset[FileKind], allow_own_pending: bool = False, commit: bool = True) -> list[AttachmentOut]
async def detach_file(db, ctx, *, parent, parent_id: UUID, file_id: UUID, commit: bool = True) -> None
async def list_attachments(db, ctx, *, parent, parent_ids: Sequence[UUID]) -> dict[UUID, list[AttachmentOut]]
async def count_attachments(db, ctx, *, parent, parent_ids: Sequence[UUID]) -> dict[UUID, int]
async def list_attachments_for_audience(db, ctx, *, parent, shared_parent_ids: Sequence[UUID], audience: Audience) -> dict[UUID, list[AudienceAttachmentOut]]
async def file_usage(db, ctx, file_id: UUID) -> FileUsageOut          # FILES_MANAGE; {task_count, daily_log_count}
```
- **Role permissions are the caller's job** (tasks, daily logs, later change orders and portals each enforce their own); these functions enforce tenancy and file state: every file must be `organization_id = ctx.org`, `project_id = project_id` (else 422 `file_wrong_project` / 404 for foreign), not removed, and `ready` — or `pending` **and** `uploaded_by_user_id = ctx.user_id` when `allow_own_pending` (used so a photo is linked before its upload finishes, AC8, S4-012 AC11). Kind must be in `allowed_kinds` (422 `file_kind_not_allowed`). Attaching an already attached file is a no-op (`ON CONFLICT DO NOTHING`, AC1). Count after insert > `max_per_parent` → 422 `too_many_attachments` ("A task can have at most 10 photos.") and nothing saved.
- Listing (AC2): joins `project_files`, excludes removed files; `state`: `ready` if the file is ready; `uploading` if pending and created < 20 minutes ago; `missing` otherwise (the upload link lasts 15 minutes). Sorted by `created_at`. Signed links come from S1-011/S1-013 helpers (`to_file_outs` → thumbnail links).
- **Audience (AC3):** the caller passes only parent ids it has already determined are shared with the audience; the function returns their **ready** attachments regardless of the files' own `visible_to_*` flags, with a 15-minute thumbnail link and a 5-minute `view_url` (inline for images, video and PDF; attachment otherwise). It never returns attachments of ids not passed in.

*Endpoints (Part A, `router_attachments.py`, tag `files`):* `GET /api/v1/files/{id}/usage` → `FileUsageOut` (`FILES_MANAGE`). Attach/detach/list are exposed only through the parent modules' routes.

*Task photos (Part B, `tasks/media/`, tag `tasks`, handlers prefixed `task_photos_`):*
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/tasks/{task_id}/photos` | | `list[AttachmentOut]` | `require_any_permission(TASKS_VIEW, TASKS_MANAGE)` |
| `POST /api/v1/tasks/{task_id}/photos` | `{file_ids: list[UUID] (1..10)}` | 201 `list[AttachmentOut]` | `TASKS_MANAGE` |
| `DELETE /api/v1/tasks/{task_id}/photos/{file_id}` | | 204 | `TASKS_MANAGE` |
The service loads the task with S4-010's `get_task_refs` (visible project, not removed; 404 otherwise), then calls `attach_files(parent=TASK, max_per_parent=10, allowed_kinds={image}, allow_own_pending=True)`. Removing a task leaves its photos in Files (AC9).

**Frontend (routes, screens, components, API calls):**
- Part A: `files/types.ts` adds the video types (client-side pre-check naming file and limit); `FileThumb` shows a video icon with a play marker for `kind === "video"`; `FileViewer` plays video inline (`<video controls playsInline preload="metadata" src={video_url}>`, Download kept); `FileRowMenu` Remove first calls `GET /files/{id}/usage` and, if used, says "This file is used in 2 tasks or logs. Removing it also removes it from them." (AC2).
- `features/files/attachments/` (shared with S4-012): `uploadStore.ts` (a module-level store, so uploads continue after a sheet closes while the app is open; state per file: queued, uploading %, finishing, done, failed), `useAttachmentUploads({projectId, attach: (fileIds) => Promise<void>})`: for each chosen `File`: client pre-check → `POST /projects/{p}/files/uploads` (one intent) → `attach([file_id])` immediately (pending allowed) → PUT via S1-011 `putToStorage.ts` with progress → `POST /files/{id}/complete`; failure → "Upload failed" + Retry (new intent, re-attach, old pending link shows as missing and can be removed). `AttachmentStrip.tsx`: thumbnails in a horizontally scrolling row (scrolls inside itself), states (progress ring, "Upload failed" + Retry, "Photo missing, add again"), tap opens the S1-013 viewer through `FileOpenerProvider`/`useFileOpener` with the strip's ready images as siblings and the parent title as alt text; remove with confirmation (detach only).
- Part B, `features/tasks/media/`: `PunchCaptureButton.tsx` (`{projectId; variant: "camera" | "library"}`: a `<label>` wrapping a hidden `<input type="file" accept="image/*" capture="environment">` so the tap itself opens the camera, which browsers require; exported for S4-015), `PunchSheet.tsx` (photo preview, title prefilled "Punch item" (required), `AssigneePicker mode="single"`, due date; Save = create the upload intent, `POST /projects/{p}/tasks` with `type: "punch"`, `POST /tasks/{id}/photos` with the pending file id, then the upload continues in the store; the sheet closes at once and a toast confirms; Save/Cancel in the lower half, 44 px). Slot fills: `TaskPhotosSection` (strip + "Add photo" camera/library; limit 10 checked before upload), `TaskPhotoBadge` (camera icon + count from `photo_count`), `PunchToolbar` ("+ Punch item" and "Choose from library", plus the "Punch list" toggle showing "X open, Y done" from S4-010's counts). On a phone the toolbar button opens the camera immediately (AC7); non-image files get "Punch photos must be images." (AC10).

**Security and tenancy:**
- Same-org **and** same-project checks for every file and parent; foreign ids 404 and nothing is linked (AC5); signed links are only produced after those checks, never for rows of another organization.
- The pending-attach exception is limited to the caller's own pending uploads.
- Video is checked by content, not only extension; executables are rejected by magic number. Inline disposition only for the canonical video types (S4-001 storage allowlist); CSP `media-src` allows only the storage origin (S4-001).
- Audience listing returns attachments only for parent ids the caller vouches are shared; the portal tickets must pass only shared ids (documented in the docstring).

**Tests to write (mapped to ACs):** `backend/tests/files/test_attachments*.py`, `backend/tests/tasks/test_task_photos.py`, real MinIO.
| AC | Tests |
|---|---|
| AC1 | `::test_attach_same_org_and_project_only`, `::test_attach_twice_noop`, `::test_21st_rejected_nothing_saved`, `::test_detach_keeps_file` |
| AC2 | `::test_list_sorted_with_thumbnail_and_state`, `::test_removed_file_not_listed`, `::test_usage_counts`; FE `FileRowMenu.test.tsx` remove confirmation text |
| AC3 | `test_attachments_audience.py::test_unshared_parent_never_returned`, `::test_shared_parent_returned_even_if_file_flags_off`, no uploader or flag keys |
| AC4 | `test_video_types.py`: MP4/MOV/WebM fixtures accepted and `video_url` inline; `.exe` renamed to `.mp4` rejected at complete (object deleted); 100 MB + 1 rejected; FE thumb icon and inline player |
| AC5 | `sections/files_attachments.py`: resource `file_attachment` on `file_attachments` (service list/delete via `list_attachments`/`detach_file`; `actions=(ApiAction("GET /api/v1/files/{id}/usage"),)` on the file); proofs `test_attachments_isolation.py::test_foreign_file_or_parent_404`, `::test_other_project_file_rejected`, `::test_signed_link_never_issued_cross_org` |
| AC6 | FE `TaskPhotosSection.test.tsx` (upload progress, count badge, 11th blocked with the limit message, failed upload Retry keeps task) |
| AC7 | FE `PunchToolbar.test.tsx` (input has `capture="environment"` and `accept="image/*"`; empty title blocked); API create punch + attach pending in one Save flow |
| AC8 | `::test_attach_own_pending_then_complete_ready`, `::test_pending_older_than_20_min_missing`, `::test_other_users_pending_rejected`; FE two quick photos → two attachments |
| AC9 | FE viewer opened with siblings and alt text; `::test_remove_task_keeps_files`; detach confirm |
| AC10 | FE toggle counts; non-image punch message; HEIC accepted |
| AC11 | role matrix on task photo routes (Owner/PM/Field write on visible projects, Office read, Client/Sub 403, Field off-team 404); `sections/tasks_media.py`: resource `task_photo` on `file_attachments` (list `GET /api/v1/tasks/{task_id}/photos` and delete `DELETE /api/v1/tasks/{task_id}/photos/{id}` via `RecordRef(id=file_id, path_params={"task_id"})`), `ScopedRoute` for the attach POST (proof `test_task_photos.py::test_attach_to_foreign_task_404`) |
| AC12 | e2e covered by S4-016 AC9 (punch from a photo at 375 px); manual check of 10 punch items in a row and a 30-second video in Files recorded |

**Risks / open questions:**
1. iPhone MOV files (HEVC) play in Safari but often not in Chrome on Android or desktop; the viewer falls back to Download with "This video can't play in this browser." No transcoding (out of scope).
2. Pending-attach rows for abandoned uploads stay as "missing" until removed by the author; a cleanup of stale pending files is the S1-011 follow-up cron.
3. Old application code briefly running during deploy cannot parse `kind = 'video'`; acceptable because videos can only be created by the new code.

**Work split and order:** Part A first (can start on day 1 after S4-001): 1) backend-dev: migration, types, content check, attachments service, usage route, view link, section, tests. 2) frontend-dev: types, thumb, viewer, remove confirm, attachments store/hook/strip. Part B after S4-010 merges: 1) backend-dev: task photo routes and tests. 2) frontend-dev: punch capture, punch sheet, slot fills, tests. **Parallel with** S4-002 to S4-009, S4-013.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
