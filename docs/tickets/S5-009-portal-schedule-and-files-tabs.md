# S5-009: Client portal Schedule and Files tabs (shared items only)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M13 Client portal (reads M6 schedule and M9 files) |
| Size | M |
| Dependencies | S5-001, S5-002, S4 schedule, S1-012 |
| Branch | `ticket/S5-009-portal-schedule-and-files-tabs` |

---

## User story
As a **homeowner**, I want **to see the schedule items my builder shared and to browse and download the plans and documents they shared**, so that **I know when crews are coming and everything for my project is in one place**.

## Context
M13 Schedule tab ("shared items only") and Files tab ("shared"). Spec §4 and CLAUDE.md rule 7. **Schedule, interface assumed from S4:** `schedule.service.list_visible_items(ctx, project_id, audience="client")` returning client-safe items (title, start, end, phase, percent complete, color; **no** assignees' details, internal notes, dependency details or cost data). The portal uses a read-only agenda list grouped by week and a month calendar, not the Gantt. **Files:** S1-012 built the sharing rule and left the consumer to this sprint: a file is visible to a client only if its own `visible_to_client` is on **and** every folder above it is shared; the files service lists files for an audience and issues signed links only for files passing the rule (S1-012 AC6, AC8). This ticket adds the first client-facing endpoints on top of that service and must not re-implement the rule. Contracts, signed proposals and signed change-order PDFs appear here only if the builder shared them. Dates use the organization's time zone. Each tab is its own folder and route file.

## Acceptance criteria
**Schedule**
- [ ] AC1: Given a client linked to the project, when they open Schedule, then they see only items with `visible_to_client` on, as an "Agenda" list grouped by week with title, dates, phase and percent complete, plus a month calendar toggle showing the same items.
- [ ] AC2: Given an item that is not shared, then its title, dates and existence are absent from the response and the screen (sentinel title test). Turning the flag on later shows it on next load; turning it off removes it.
- [ ] AC3: Given the client-facing item, then it contains no assignee names, internal notes, sub company names or cost information; the S5-001 helper passes on the endpoint.
- [ ] AC4: Given a long schedule (200 items), then the list loads in pages and remains usable; completed items appear under a collapsed "Completed" group.
- [ ] AC5: Schedule edge cases: no shared items shows "Your builder hasn't shared a schedule yet"; multi-day items show as ranges; an item with no end date shows a single date.

**Files**
- [ ] AC6: Given a client linked to the project, when they open Files, then they see a folder tree or breadcrumb list limited to shared folders and shared files, with name, type icon, size and date.
- [ ] AC7: Given the sharing rule, then a file with its flag off, a file in a folder that is not shared, and a removed file never appear in the listing; an unshared folder does not appear even as an empty name. A test covers each combination via the portal endpoint (not only via the service).
- [ ] AC8: Given a shared file, when the client taps Download or Open, then a short-lived signed link is issued only after the rule is re-checked; a file id from another project, an unshared file or a removed file returns 404, and the response never reveals whether it exists.
- [ ] AC9: Given PDFs and images, then previews open in the browser viewer from S1-013 where available; otherwise the file downloads.
- [ ] AC10: Given the response, then no storage keys, uploader emails, internal-only folder names or other projects' data are included; the S5-001 helper passes. Clients cannot upload, rename, move or delete (those routes return 403/404 for the client role).
- [ ] AC11: Files empty states: no shared files shows "Your builder hasn't shared any files yet."; a shared folder with no shared files shows "This folder is empty".

**Both tabs**
- [ ] AC12: Permissions and tenancy: only a client linked to the project (404 otherwise); builder roles get 403 on the portal routes; another organization's project returns 404; routes are in the portal registry and the `portal_schedule.py` and `portal_files.py` tenancy sections.
- [ ] AC13: Mobile and accessibility: list view is the default at 375 px, the calendar scrolls inside its own container and is keyboard-operable, folder rows are 44 px with a breadcrumb back to the top, dates are text (not only color), and an automated accessibility check reports no serious violations (WCAG 2.1 AA).
- [ ] AC14: Project membership for files: file and folder listings and download links check that the viewer belongs to the project before calling `files.sharing.list_files_for_audience` / `get_download_link_for_audience` (those S1-012 functions do not check it themselves); tenant-isolation test with a client of project A requesting project B gets 404. *(Added 2026-12-12 from the S1-012 review.)*

## Out of scope
- Gantt view, dragging, dependencies, comments on schedule items, calendar sync, sub assignments.
- Client uploads, comments on files, zip download, photo gallery (photos reach clients through the Updates feed, S5-010, unless a Photos folder is shared).

## Dependencies
- **Depends on:** S5-001, S5-002, S4 (schedule items and the audience-aware listing), S1-011/S1-012/S1-013 (sharing rule, signed downloads, previews).
- **Blocks:** S5-015, S5-016.
- **Can be built in parallel with:** S5-008, S5-010 (separate tab folders and portal route files) and the budget and change-order tracks.

---

## Technical approach
*(cto-architect)*

Owns: `portal/tabs/schedule/**`, `portal/tabs/files/**`, `portal/sections/{schedule,files}.py`, `files/service_audience_folders.py` (new file in the files module), sections `portal_schedule.py`, `portal_files.py`, `features/portal/schedule/**`, `features/portal/files/**`. No migration. Every route uses `CurrentPortalProject`. The sharing rule is **not** re-implemented: files use S1-012 `files/sharing.py`, schedule uses the S4 audience read.

### Backend
**Schedule (`portal/tabs/schedule/`):**
```python
async def list_schedule(db, pctx, *, group: Literal["upcoming", "completed"], cursor: str | None, limit: int = 50) -> PortalSchedulePage
async def list_schedule_month(db, pctx, *, month: date) -> list[PortalScheduleItemOut]     # items overlapping the month (first of month in the param)
class PortalScheduleItemOut(BaseModel): id: UUID; title: str; start_date: date; end_date: date | None; phase: str | None; percent_complete: int; completed: bool
```
- Source: S4 `schedule.service.list_items_for_audience(db, pctx.tenant, project_id=…, audience=Audience.CLIENT) -> list[AudienceScheduleItemOut{id, project_id, title, phase, color, start_date, end_date, duration_workdays, percent_complete, dates_changed_at}]` (S4-004; never notes, assignees or flags). The portal maps it into `PortalScheduleItemOut` with an explicit field list (never `**dict`), so new S4 fields cannot leak.
- Paging: the S4 function returns a full list (projects have at most a few hundred items); the portal sorts by `(start_date, id)`, splits `completed = percent_complete == 100`, and pages in memory with an opaque keyset cursor `(start_date, id)`, `limit ≤ 100`. If S4 offers a keyset variant, use it instead. 200 items load in 4 pages (AC4).
- Month view: items whose `[start, end or start]` overlaps the month; the param must be the first of a month between 2000 and 2100 (422 otherwise).

**Files (`portal/tabs/files/` + `files/service_audience_folders.py`):**
```python
# files/service_audience_folders.py (files module; builds on sharing.py, does not copy the rule)
async def list_folder_for_audience(db, ctx, *, project_id: UUID, audience: Audience, folder_id: UUID | None) -> AudienceFolderListing
    # AudienceFolderListing{folder: {id, name} | None, breadcrumb: list[{id, name}], folders: list[{id, name, updated_at}], files: list[AudienceFileOut]}
    # folder_id None = top; a folder not passing folder_visible_to_audience (or of another project) → NotFoundError
    # child folders filtered with folder_visible_to_audience; files via list_files_for_audience(..., folder_id=…)
async def get_file_link_for_audience(db, ctx, *, project_id: UUID, file_id: UUID, audience: Audience, inline: bool) -> SignedLinkOut
    # first asserts file.project_id == project_id (S1-012's function does not check the project), then sharing.get_download_link_for_audience
```
`AudienceFileOut{id, name, extension, kind, mime_type, size_bytes, uploaded_at, thumbnail_url | None, previewable: bool}`: no storage key, uploader or folder flags. `previewable` = PDF or image (S1-013 viewer).
- Portal service: `list_files(db, pctx, folder_id)` and `get_file_link(db, pctx, file_id, inline)` call the functions above with `audience=Audience.CLIENT`. Every unshared, removed, foreign-project or foreign-org case returns the same 404 body (`not_found`, "We couldn't find that file.").
- Signed links: S1-011 `sign_download` rules (5-minute TTL, `inline` sets `Content-Disposition: inline`), issued only after the rule is re-checked on this request (AC8).
- No client route exists to upload, rename, move or delete; the builder routes refuse Client centrally (S5-001 `app.access` check), proven in the test below (AC10).

**Endpoints** (tag `portal`; prefix `/api/v1/portal/orgs/{organization_id}/projects/{project_id}`):
| Method, path | Query | Response |
|---|---|---|
| `GET …/schedule` | `group=upcoming|completed`, `cursor`, `limit` | `PortalSchedulePage` |
| `GET …/schedule/month` | `month=YYYY-MM-01` | `list[PortalScheduleItemOut]` |
| `GET …/files` | `folder_id?` | `AudienceFolderListing` |
| `GET …/files/{file_id}/link` | `inline: bool = false` | `SignedLinkOut` |

### Frontend
- `features/portal/schedule/ScheduleTab.tsx`: segmented "Agenda | Month" (Agenda default). `AgendaView`: `useInfiniteQuery` on `group=upcoming`, grouped client-side by week ("Week of Mar 3", org-local), each item a card: title, date range as text ("Mar 3 – Mar 7" or a single date), phase, "40 % complete" text plus a small bar; "Load more"; collapsed `Completed` group (`<details>`-style disclosure button with `aria-expanded`) fetching `group=completed` when opened. `MonthView`: uses the S4-adopted calendar component from DR-0015 if it renders a read-only month grid; otherwise a simple accessible table grid (`role="grid"`, arrow-key navigation, day cells list item titles) in `features/portal/schedule/MonthGrid.tsx`; it scrolls inside its own container. Empty: "Your builder hasn't shared a schedule yet".
- `features/portal/files/FilesTab.tsx`: `folder` search param; breadcrumb (`nav aria-label="Folder path"`, "All files" root), 44 px rows: folders first, then files (type icon, name, size via `formatBytes`, date). Tap a file: previewable → S1-013 viewer (see risk 2) with the `inline=true` link, else download via the link (`window.location.assign`). Empty states from AC11.
- Query keys `["portal", orgId, "projects", projectId, "schedule", …]` and `[..., "files", folderId]`.

### Security and tenancy
Rule reuse only (S1-012 functions plus a project check); identical 404s; explicit output projections; signed links short-lived and issued per request. Seeders (S5-001 `files.py`, `schedule.py`) provide unshared files, folders and items with sentinel names.

### Tests to write (`backend/tests/portal/tabs/`)
| AC | Tests |
|---|---|
| AC1, AC5 | `test_schedule.py::test_shared_items_only`, `::test_month_overlap`, `::test_single_date_item`; FE `AgendaView.test.tsx` (week grouping, ranges, empty state) |
| AC2, AC3 | `test_schedule_client_safe.py` (`assert_client_safe` with sentinel unshared title and internal notes on shared items); `::test_toggle_flag_shows_then_hides` |
| AC4 | `::test_200_items_paged`, `::test_completed_group` |
| AC6, AC11 | `test_files.py::test_top_level_listing`, `::test_breadcrumb`, `::test_empty_folder` |
| AC7 | `test_files_rule_matrix.py` (parametrized through the portal endpoint: file off / folder off / parent folder off / removed / shared; unshared folder absent even when empty) |
| AC8 | `::test_link_rechecks_rule` (unshare after listing → 404), `::test_other_project_file_404`, `::test_identical_404_body` |
| AC9 | FE `FilesTab.test.tsx` (PDF/image opens viewer, other types download) |
| AC10 | `test_files_client_safe.py` (`assert_client_safe`, no `storage_key`, uploader); `::test_client_cannot_mutate` (builder file routes → 403 for the client session) |
| AC12 | sections `portal_schedule.py`, `portal_files.py` (`PORTAL_ROUTES` with proofs above); access tests (unlinked 404, builder 403, other org 404) |
| AC13 | FE `vitest-axe` on both tabs, `MonthGrid` keyboard test; S5-015 Playwright at 375 px |

### Risks / open questions
1. The S4-011 viewer (`features/files/media/FileViewer`, which also plays video) is the one to reuse.
2. **S1-013/S4-011 viewer:** if the viewer lives in `features/files/...`, the portal import fence forbids it. Recommend moving it to `components/file-viewer/` as part of this ticket's frontend work (one move, builder import updated) or, if the orchestrator prefers no cross-feature move, a thin `features/portal/files/PortalFileViewer.tsx` (native `<img>` and an `<iframe>`/new-tab fallback for PDFs). Decide at build; the move is preferred.
3. S1-012's `list_files_for_audience` signature is assumed `(db, ctx, *, project_id, audience, folder_id)`.

### Work split and order
1. backend-dev: `service_audience_folders.py`, schedule and files portal services, routers, sections, tests. 2. frontend-dev: `make gen-api`, both tabs, month grid, viewer decision, tests.
**Parallel with:** S5-002, S5-003, S5-005, S5-008, S5-010.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
