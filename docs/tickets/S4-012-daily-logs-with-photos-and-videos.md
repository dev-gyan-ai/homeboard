# S4-012: Daily logs: post, edit and browse, with photos and videos from the camera

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M8 Daily logs |
| Size | L |
| Dependencies | S4-001, S4-003, S4-011 (attachments), S1-008 |
| Branch | `ticket/S4-012-daily-logs-with-photos-and-videos` |

---

## User story
As a **superintendent**, I want **to record what happened on site today (notes, crew, work done, delays, photos and short videos) in a minute from my phone**, so that **there is a dated record of the job for me, the office and, when I choose, the homeowner**.

## Context
M8: one or more logs per project per day: date, author, rich-text notes, weather, crew on site (team and subs), work completed, delays (yes or no plus reason), photos and videos, visibility flags; a mobile-optimized form opened with "+ Log", with camera capture. Logs are the evidence builders rely on in disputes, so edits are visible and removal is restricted. Media upload directly to storage (S1-011) and attach through S4-011; a file attached to a log is visible to a client or sub exactly when the log is shared. Weather is entered by hand (human decision 2026-12-12, DR-0017 rejected): this ticket stores it; S4-013 delivers the weather fields, validation and display. Flags default to **not shared**. Build order: core first, media second (media waits for S4-011's attachment interface); if time runs short the media half can split out.

## Acceptance criteria
**Log record**
- [ ] AC1: Given a user with `daily_logs.manage` on a project they can see, when they open "+ Log", then a form opens with the date defaulting to today in the organization's time zone, the signed-in author shown (not editable) and fields for notes, work completed, crew, delays and weather.
- [ ] AC2: Notes are rich text (bold, italic, bulleted and numbered lists only; up to 20,000 characters); work completed is plain text (up to 2,000); crew is any number (up to 50) of team members and sub contacts from the assignable list (S4-003); delays is a switch and, when yes, a reason of 1 to 500 characters is **required**; the log stores manually entered weather (conditions picklist, high and low whole °F, precipitation yes/no, a short note), whose fields, validation and display are delivered by S4-013 (scope change 2026-12-12: no automatic weather).
- [ ] AC3: Any past date up to today is allowed; a future date is rejected ("Logs can't be dated in the future"); several logs for one project and day are allowed and listed together.
- [ ] AC4: Safety: stored notes are sanitized server-side; script tags, event-handler attributes and javascript links are removed (tests with several payloads), and returned notes never contain executable markup.
- [ ] AC5: Validation: missing or invalid date, over-long text, delays yes with no reason, a non-assignable crew member (another organization, client, vendor, archived sub), and more than 50 crew are rejected with field-level errors (weather validation is S4-013 AC2).
- [ ] AC6: Sharing flags `visible_to_client` and `visible_to_subs` default to false; only Owner and PM can turn them on; the form explains them in plain words; flags are never returned to clients or subs.
- [ ] AC7: List: the Daily logs tab shows logs newest day first, each with date, author, a notes excerpt, a "Delay" badge, crew count, first photo thumbnail, media count and shared indicator; filters for date range and author; paging for 1,000 logs.
- [ ] AC8: The author can edit their own log at any time; Owner and PM edit any; Field cannot edit others' logs (403); every edited log shows "Edited <date time>" with the editor's name; only Owner and PM can remove a log, after confirmation (soft removal, recoverable); Office reads only (`daily_logs.view`).
- [ ] AC9: Audience interface for portals: a service function returns logs shared with the client or sub audience with only date, the author's first name and last initial, notes, work completed, weather, delays with reason and media; never the crew list, flags, edit history or unshared logs; tests prove each rule.

**Photos and videos**
- [ ] AC10: In the form, "Take photo" and "Record video" open the phone camera, "Choose from library" the gallery (desktop: picker and drag and drop); each file uploads directly with its own progress and appears as a thumbnail (video: icon with play marker). A log holds up to 20 files within the S1-011 and S4-011 limits (100 MB each; images including HEIC; MP4, MOV, WebM); over-limit or disallowed files are rejected before upload naming the file and limit.
- [ ] AC11: Save works while uploads continue; they finish and attach in the background while the app stays open and the log shows "Uploading 2 photos". A failed upload shows "Upload failed" with Retry; the log keeps its text and other media; closing before completion leaves "N files didn't upload" visible to the author.
- [ ] AC12: A log's detail shows a media grid: tapping a photo opens the S1-013 viewer (swipe, pinch zoom, Download), tapping a video plays inline. The author, Owner or PM can remove media with confirmation (the file stays in Files). Photos appear in the project's gallery grouped by the day taken (EXIF) or uploaded, not by the log's date (decided by the human, 2026-12-12), and are not shared by default there.
- [ ] AC13: Media are visible to a client or sub audience exactly when the log is shared with that audience (S4-011 rule); a test shows a shared log returns its media even when the files' flags are off and an unshared log returns none.
- [ ] AC14: The Daily logs tab has a prominent "+ Log" button (floating, in thumb reach on phones) opening the form with camera options first; the form also opens from `/projects/{id}/daily-logs?new=true` (used by S4-015).

**Permissions, tenancy, mobile**
- [ ] AC15: Client and Sub get 403 on builder endpoints; a Field user not on the project gets 404; logs, projects, crew ids or media of another organization return 404 or are rejected and never saved or linked; new tables are registered in the tenant-isolation registry (sections for logs and log media) with get, list, update and delete isolation tests, and signed media links of organization A are never issued to organization B's user.
- [ ] AC16: Mobile (field workflow): at 375 px the form is a full-screen sheet; the rich-text toolbar fits without horizontal scroll; Save is fixed within thumb reach; camera buttons sit in the lower half with 44 px targets; thumbnails scroll inside their own row; a typical 3 MB photo uploads while the user types; leaving with unsaved text asks for confirmation.
- [ ] AC17: Empty states: "No daily logs yet. Post the first one." with "+ Log" for `daily_logs.manage` holders; "No logs match" with filters.

## Out of scope
- Weather fields, validation and display (S4-013, manual entry only; automatic weather was dropped on 2026-12-12), the global "+" quick add (S4-015), comments threads on logs (Sprint 3 module; open question), PDF export, log templates, signatures, hours worked (Phase 5).
- Photo captions, markup, video trimming or thumbnails, offline posting, drafts that survive closing the browser.
- Showing logs in the client portal (Sprint 5).

## Dependencies
- **Depends on:** S4-001 (module, tab frame, permissions), S4-003 (crew picker), S4-011 (attachments and video; needed for AC10 to AC14), S1-008, S1-011, S1-013. The rich-text editor (Tiptap, per the tech stack) is added here as a reusable component.
- **Blocks:** S4-013, S4-014, S4-015, S4-016.
- **Can be built in parallel with:** S4-002 to S4-010 (core half starts on day 1; media half after S4-011's attachment backend).

---

## Technical approach
*(cto-architect)*

**Owns:** `daily_logs/core/**` (including `audience.py`, `rich_notes.py`), `daily_logs/media/**`, `tests/tenancy/sections/daily_logs_core.py`, `daily_logs_media.py`; frontend `features/daily-logs/**` except `dailyLogsSearch.ts` (S4-001) and `weather/**`, replacing the `DailyLogsTab.tsx` placeholder and creating the stubs `features/daily-logs/weather/WeatherFields.tsx` and `WeatherSummary.tsx` (return `null`, → S4-013). It only **calls** S4-013's `daily_logs/weather/schemas.py` and `service.py` (stubs from S4-001). **Dependency change:** also needs **S3-002** (rich-text editor, sanitizer) merged. **Internal split (size L):** core (AC1–AC9, AC14–AC17) can start on day 1; media (AC10–AC13) after S4-011 part A merges. If the media half is split out, the core still ships the media columns in its list response as zero/empty.

**Data / migrations:** one add-only migration `…_daily_logs` (manual weather columns included, so S4-013 needs no migration).
| Table | Columns | Indexes / constraints |
|---|---|---|
| `daily_logs` | `id`, `organization_id UUID NOT NULL FK`, `project_id UUID NOT NULL FK projects`, `log_date date NOT NULL`, `author_user_id UUID NOT NULL FK users`, `notes jsonb NULL` (S3 canonical rich-text document, sanitized), `notes_text text NULL` (plain text, for excerpt and length rule), `work_completed varchar(2000) NULL`, `has_delays bool NOT NULL default false`, `delay_reason varchar(500) NULL`, `weather_condition varchar(20) NULL`, `weather_high_f smallint NULL`, `weather_low_f smallint NULL`, `weather_precipitation boolean NULL`, `weather_note varchar(200) NULL` (manual entry only; values defined in S4-013), `visible_to_client bool NOT NULL default false`, `visible_to_subs bool NOT NULL default false`, `edited_at timestamptz NULL`, `edited_by_user_id UUID NULL`, `created_at`, `updated_at`, `deleted_at`, `deleted_by_user_id UUID NULL` | CHECK `has_delays = (delay_reason IS NOT NULL)`; CHECK `weather_condition IN (S4-013's list)`; CHECK temperatures −80..140 and `weather_low_f <= weather_high_f` when both set; `ix_dl_project (organization_id, project_id, log_date DESC, created_at DESC, id) WHERE deleted_at IS NULL`; `ix_dl_author (organization_id, project_id, author_user_id) WHERE deleted_at IS NULL` |
| `daily_log_crew` | `id`, `organization_id`, `daily_log_id UUID NOT NULL FK ON DELETE CASCADE`, `kind varchar(4)` (`team`/`sub`), `user_id UUID NULL FK users`, `contact_id UUID NULL FK contacts`, `position smallint` | CHECK kind/id consistency; unique `(daily_log_id, user_id)` and `(daily_log_id, contact_id)` (partial, non-null); `ix (organization_id, contact_id)` (S6) |
Soft removal only (AC8).

**Backend (module, services, endpoints, permissions, jobs):**

*Rich text (`core/rich_notes.py`, the only file that touches S3-002's API):* `LOG_NOTES_NODES` = doc, paragraph, text, hard break, bullet list, ordered list, list item; `LOG_NOTES_MARKS` = bold, italic. `def clean_notes(doc: dict | None) -> tuple[dict | None, str | None]`: `core.richtext.sanitize_doc(doc)` (S3-002 allow-list: script, `on*` attributes and `javascript:` URLs cannot survive), then a pure pass that drops any node or mark outside the log subset (headings and links unwrapped to their text, AC4), then `is_empty` → `(None, None)`, else `(doc, to_plain_text(doc))`; plain text over 20,000 characters → 422 `too_long` on `body.notes`. Request schema uses S3's `RichTextIn`.

*Schemas (`core/schemas.py`):* `WeatherIn` and `WeatherOut` are imported from `daily_logs/weather/schemas.py` (S4-013); `LogCreate{log_date: date, notes: dict | None, work_completed ≤2000, crew: list[PersonRefIn] ≤50, has_delays: bool = False, delay_reason: str | None (1..500 trimmed, required when has_delays, ignored and cleared when false), weather: WeatherIn | None, visible_to_client: bool | None, visible_to_subs: bool | None}`; `LogUpdate` same, all optional; `LogOut{id, project_id, log_date, author: UserRef, notes, work_completed, crew: list[PersonOut], has_delays, delay_reason, weather: WeatherOut | None, media_count, pending_media_count, missing_media_count, edited_at, edited_by: UserRef | None, created_at, can_edit, can_remove, visible_to_client?, visible_to_subs?}`; `LogListItemOut{id, log_date, author, notes_excerpt (first 200 chars of notes_text), weather: WeatherOut | None, has_delays, crew_count, first_thumbnail_url, media_count, shared: bool, edited_at}`.

*Service (`core/service.py`):*
```python
async def create_log(db, ctx, project_id: UUID, data: LogCreate) -> LogOut        # DAILY_LOGS_MANAGE
async def update_log(db, ctx, log_id: UUID, data: LogUpdate) -> LogOut            # DAILY_LOGS_MANAGE and (author or PROJECTS_MANAGE)
async def remove_log(db, ctx, log_id: UUID) -> None                               # PROJECTS_MANAGE (Owner, PM); soft
async def restore_log(db, ctx, log_id: UUID) -> LogOut                            # PROJECTS_MANAGE ("recoverable"; API only, no UI in S4)
async def get_log(db, ctx, log_id: UUID) -> LogOut                                # has_any(DAILY_LOGS_VIEW, DAILY_LOGS_MANAGE)
async def list_project_logs(db, ctx, project_id: UUID, f: LogFilters, *, cursor, limit=20) -> CursorPage[LogListItemOut]
async def get_log_refs(db, ctx, ids: Sequence[UUID]) -> dict[UUID, DailyLogRef]    # media, S4-014
```
- Project via `projects.service.require_visible_project` (Field: team projects; foreign → 404).
- **Date (AC1, AC3):** `log_date > orgs.service.org_today(db, ctx)` → 422 `future_date` ("Logs can't be dated in the future"); the frontend defaults to org today (returned by `GET /orgs/current`, S1-001).
- **Crew (AC2, AC5):** `assignees.service.validate_assignable(db, ctx, crew, field="body.crew")` (rejects another org, clients, vendors, archived subs, duplicates); > 50 → 422.
- **Weather (AC2):** stored with S4-013's `weather.service.weather_columns(data.weather)` and read with `weather_out(row)`; on update a sent `weather` object replaces the five columns, `null` clears them, absent leaves them. No job, no outgoing call.
- **Flags (AC6):** only `ctx.has(PROJECTS_MANAGE)` (Owner, PM) may send `true` or change them (else 403 `forbidden_field` on `body.visible_to_client`); keys only in responses for those roles (`response_model_exclude_unset`).
- **Edits (AC8):** `edited_at`/`edited_by_user_id` set on every update by anyone (including the author); Field editing another author's log → 403; Office has no `daily_logs.manage` → 403.
- **List (AC7):** filters `from`, `to` (dates), `author` (user id); order `log_date DESC, created_at DESC, id DESC`, keyset cursor; `media_count` and first thumbnail via S4-011 `count_attachments` / `list_attachments` for the page (first ready image), one batched call each.

*Audience (`core/audience.py`, AC9, AC13; S5/S6 interface):*
```python
async def list_logs_for_audience(db, ctx, *, project_id: UUID, audience: Audience, cursor: str | None = None, limit: int = 20) -> CursorPage[AudienceLogOut]
async def get_log_for_audience(db, ctx, *, log_id: UUID, audience: Audience) -> AudienceLogOut      # NotFoundError if missing, removed, foreign or not shared
async def system_list_logs_for_audience(db, *, organization_id: UUID, project_id: UUID, audience: Audience, cursor=None, limit=20) -> CursorPage[AudienceLogOut]
# AudienceLogOut{id, project_id, log_date, author_short_name ("Maria G."), notes (sanitized doc), notes_text, work_completed,
#                weather_summary: str | None ("Rain, 54/41 °F, precipitation, Muddy site"), has_delays, delay_reason,
#                photos: list[AudienceLogPhoto{file_id, caption: None, kind: "image" | "video", taken_at}],
#                media: list[AudienceAttachmentOut]}; newest day first
```
Filters `organization_id`, `project_id` (or `log_id`), not deleted and `visible_to_client` (or `visible_to_subs`) true; media via `files.service_attachments.list_attachments_for_audience(parent=DAILY_LOG, shared_parent_ids=<those ids>)` (ready files only). `photos` lists file ids so the portal (S5-010) can check a requested photo belongs to the log and sign it itself; `caption` is always `None` in Sprint 4 (captions are out of scope) and reserved for later. `weather_summary` comes from S4-013's pure `daily_logs/weather/service.py::format_weather_summary(...)` over the stored manual columns (the builder detail shows the same string), `None` when no value is set. Never returns crew, flags, edit fields, author id or unshared logs. The caller (portal) checks the audience belongs to the project (layout contract). Exported through the `daily_logs/service.py` facade (S4-001).

*Media (`media/service.py`, `media/router.py`, AC10–AC13):*
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/daily-logs/{log_id}/media` | | `list[AttachmentOut]` | any of `DAILY_LOGS_VIEW`, `DAILY_LOGS_MANAGE` |
| `POST /api/v1/daily-logs/{log_id}/media` | `{file_ids: 1..20}` | 201 `list[AttachmentOut]` | `DAILY_LOGS_MANAGE` and (author or `PROJECTS_MANAGE`) |
| `DELETE /api/v1/daily-logs/{log_id}/media/{file_id}` | | 204 | same as POST |
Calls `attach_files(parent=DAILY_LOG, max_per_parent=20, allowed_kinds={image, video}, allow_own_pending=True)` and `detach_file` (file stays in Files). `pending_media_count`/`missing_media_count` in `LogOut` come from the attachment states (AC11).

*Core endpoints (`core/router.py`, tag `daily_logs`, handlers prefixed `logs_`):*
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/daily-logs` | `from`, `to`, `author`, `cursor`, `limit` | `CursorPage[LogListItemOut]` | any of the two |
| `POST /api/v1/projects/{project_id}/daily-logs` | `LogCreate` | 201 `LogOut` | `DAILY_LOGS_MANAGE` |
| `GET /api/v1/daily-logs/{id}` | | `LogOut` | any of the two |
| `PATCH /api/v1/daily-logs/{id}` | `LogUpdate` | `LogOut` | `DAILY_LOGS_MANAGE` + service rule |
| `DELETE /api/v1/daily-logs/{id}` | | 204 | `PROJECTS_MANAGE` + `DAILY_LOGS_MANAGE` |
| `POST /api/v1/daily-logs/{id}/restore` | | `LogOut` | same |
| `GET /api/v1/projects/{project_id}/daily-logs/authors` | | `list[UserRef]` (filter options) | any of the two |

**Frontend (routes, screens, components, API calls):**
- `api.ts`: keys `["org", orgId, "projects", projectId, "daily-logs", …]`.
- `DailyLogsTab.tsx`: list of `LogCard`s (date heading per day, author, excerpt, "Delay" badge, crew count, first thumbnail, media count, shared icon with `aria-label`, "Edited"), filters (date range, author) in the URL (`dailyLogsSearch.ts`), Load more; floating "+ Log" button (bottom-right, 56 px, above the S4-015 bottom bar with safe-area inset) for `daily_logs.manage`; `?new=true` opens the form (AC14); `?log=<id>` opens the detail; empty states (AC17).
- `form/LogFormSheet.tsx` (full-screen below 768 px, AC16): camera row first ("Take photo" `accept="image/*" capture="environment"`, "Record video" `accept="video/*" capture="environment"`, "Choose from library" `accept="image/*,video/*" multiple`, each a `<label>` wrapping the input so the tap opens the camera; drag and drop on desktop), `AttachmentStrip` (S4-011) for chosen files, date (`<input type="date" max={orgToday}>`), author (read-only), notes with S3-002's editor (`features={["bold","italic","bulletList","orderedList"]}`, toolbar wraps, no horizontal scroll), work completed, crew (`AssigneePicker mode="multi" max={50}`), delays switch + reason, weather (`<WeatherFields value onChange errors/>` slot, S4-013), sharing switches with plain-words help ("Show this log to the homeowner in their portal") for Owner/PM; sticky Save; leave guard (`useBlocker` + `beforeunload`) when dirty.
- **Save with uploads (AC11):** media chosen before the log exists are held in the S4-011 upload store; Save creates the log, then `useAttachmentUploads({attach: ids => POST /daily-logs/{id}/media})` runs intent → attach (pending) → PUT → complete for each; the sheet closes and the card shows "Uploading 2 photos"; failures show "Upload failed" + Retry on the card/detail; files that never complete show to the author as "N files didn't upload" (from `missing_media_count`) with Remove.
- `detail/LogDetailSheet.tsx`: all fields (weather through `<WeatherSummary variant="detail"/>`; the card uses `variant="card"`), rendered notes via S3-002's read-only renderer, `MediaGrid` (photos open the S1-013 viewer via `useFileOpener` with siblings; videos play inline using `video_url`), remove media with confirmation for the author, Owner or PM, Edit and Remove actions per `can_edit`/`can_remove`.
- Gallery (AC12): attached photos are ordinary project files (unshared by default) and appear in S1-013's gallery automatically; see risk 2 for the day they group under.

**Security and tenancy:**
- All queries filter `organization_id = ctx.org` and resolve the project via `require_visible_project`; crew, files and logs of another organization are rejected or 404 and never saved or linked (AC15).
- Notes are sanitized on write with a strict allowlist profile and rendered by S3-002's renderer (no `dangerouslySetInnerHTML` of raw input).
- Flags and crew are excluded from audience reads; media signed links are created only after the log's tenancy and visibility checks.
- Client/Sub roles hold neither log permission → 403 on all builder routes.

**Tests to write (mapped to ACs):** `backend/tests/daily_logs/`.
| AC | Tests |
|---|---|
| AC1 | `test_logs_api.py::test_create_author_is_caller_ignores_body_author`; FE form default date = org today, author read-only |
| AC2 | `::test_fields_saved` (notes doc, crew mix of team and sub, delays reason; weather columns stored through the S4-013 helpers, asserted once S4-013 lands) |
| AC3 | `::test_future_date_422_org_timezone`, `::test_past_date_ok`, `::test_two_logs_same_day_listed` |
| AC4 | `test_rich_notes.py`: payloads (`<script>`, `onerror`, `javascript:` link, unknown node types, nested marks, oversized) stripped; returned notes contain only allowed nodes; over 20,000 chars 422 |
| AC5 | parametrized 422s with field paths (date, lengths, delays without reason, crew from other org/client/vendor/archived sub, 51 crew; weather validation is tested in S4-013) |
| AC6 | `::test_flags_default_false`, `::test_field_cannot_set_flags_403`, `::test_flag_keys_absent_for_field_raw_json` |
| AC7 | `::test_list_order_newest_day`, `::test_filters_date_and_author`, `::test_cursor_1000_logs`, card fields incl. first thumbnail and shared |
| AC8 | `::test_author_edits_own_marks_edited`, `::test_pm_edits_any`, `::test_field_edits_other_403`, `::test_office_read_only`, `::test_remove_owner_pm_only_soft_and_restore` |
| AC9 | `test_logs_audience.py`: unshared excluded per audience (list, get → NotFoundError, system variant); keys exactly the allowed set; `author_short_name` format; `photos` ids match ready media; `weather_summary` format; no crew/flags/edit fields |
| AC10 | FE `LogFormSheet.test.tsx` (inputs have `capture`/`accept`; pre-check rejects 21st file, 101 MB, `.exe` naming file and limit); API: 21st attach 422, `.txt` kind rejected |
| AC11 | `test_log_media.py::test_attach_pending_then_ready`, `::test_missing_after_20_min_counted`; FE save closes while uploads continue, failed Retry |
| AC12 | `::test_detach_keeps_file`, `::test_non_author_field_cannot_remove_media_403`; FE viewer opens with siblings, video element uses `video_url` |
| AC13 | `test_logs_audience.py::test_shared_log_returns_media_even_if_file_flags_off`, `::test_unshared_log_returns_no_media` |
| AC14 | FE `?new=true` opens form; FAB visible for manage roles only |
| AC15 | role matrix; `sections/daily_logs_core.py`: resource `daily_log` (get, list via `RecordRef(project_id)`, update PATCH `{"work_completed": "x"}`, delete, `actions=(ApiAction("POST /api/v1/daily-logs/{id}/restore"),)`), `ScopedRoute` for create (proof `test_logs_isolation.py::test_create_with_foreign_crew_rejected`), `daily_log_crew` registered with `no_access_path_reason` (only via parent); `sections/daily_logs_media.py`: resource `daily_log_media` on `file_attachments` (list, delete), `ScopedRoute` attach (proof `test_log_media.py::test_attach_foreign_file_or_log_404_no_signed_link`) |
| AC16, AC17 | FE mobile at 375 px (full-screen sheet, toolbar wraps, sticky Save, 44 px camera buttons in lower half, strip scrolls inside, leave guard); empty-state texts; manual phone check with a 3 MB photo recorded |

**Risks / open questions:**
1. **S3 alignment:** uses `core.richtext` (`RichTextIn`, `sanitize_doc`, `is_empty`, `to_plain_text`) and `components/richtext/RichTextEditor` / `RichTextView` from S3-002. The editor needs a way to show only bold, italic and lists (a `features`/toolbar prop); if S3-002 has none, this ticket wraps the editor with a reduced toolbar in `features/daily-logs/form/LogNotesEditor.tsx`, and the server subset pass enforces the rule either way. `rich_notes.py` isolates the names. Comments on logs come in Sprint 5 as one file `comments/targets/daily_log.py` (resolving through `get_log_refs`).
2. **Gallery day (AC12, for product-manager):** S1-013's gallery groups photos by their taken date (EXIF) or upload date, not by the log's date. For the normal case (log for today, photos taken today) they match; for a log back-dated with photos taken days earlier, the photo shows under the day it was taken. Recommendation: accept "under the day the photo was taken" (it is the truer record) rather than adding a gallery-date override to Files.
3. Uploads continue only while the app stays open (no background sync, per Out of scope).
4. "Edit any log" uses `projects.manage` (Owner, PM) instead of a new permission; if roles become configurable later, a dedicated `daily_logs.manage_all` may be needed.

**Work split and order:** core: 1) backend-dev: migration, rich notes, schemas, service, audience, router, section, tests. 2) frontend-dev: `make gen-api`; tab, form (without media), detail, tests. Media (after S4-011 part A): 1) backend-dev: media routes and tests. 2) frontend-dev: camera row, strip, uploads on save, media grid, tests. **Parallel with** S4-003 to S4-010; S4-013 starts after the core half merges.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
