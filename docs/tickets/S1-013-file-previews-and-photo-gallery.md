# S1-013: File previews and photo gallery by date

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M9 Files and photos |
| Size | M |
| Dependencies | S1-011 |
| Branch | `ticket/S1-013-file-previews-and-photo-gallery` |

---

## User story
As a **superintendent or project manager**, I want **to preview plans and photos without downloading them and to browse job photos by date**, so that **I can check a detail or find yesterday's photo from my phone in seconds**.

## Context
MVP spec M9: "previews for PDFs and images" and "photo gallery grouped by date" (photo markup is v1.1 and out of scope). Pictures from phones are large, so thumbnails are generated in the background (queued work, not during the request), as the tech stack requires. Downloads stay on short-lived signed links. This is a field workflow: usable one-handed on a phone.

## Acceptance criteria
- [ ] AC1: Given an uploaded image (JPEG, PNG, WebP or HEIC), when the upload is confirmed, then a small thumbnail is produced in the background and shown in the file list as soon as it is ready; until then, a neutral placeholder is shown and the file is still usable. A failure to make a thumbnail never hides or removes the file and is retried or shown as "No preview".
- [ ] AC2: Given a photo, then the date shown in the gallery is the date the photo was taken when the picture carries one, otherwise the upload date; the date is grouped by the organization's local day. Photos with a rotation setting display upright.
- [ ] AC3: Given a user opens a file, when it is an image, then a larger preview opens in a viewer with Previous and Next across the images in the same folder, a Download button, and close by tap, button or Escape key. When it is a PDF, then it opens in a viewer that allows paging and zooming, with Download. Other types show an icon and a Download button.
- [ ] AC4: Given the Files tab, when the user switches to the Photos view, then all non-removed images in the project are shown as a grid grouped under date headings, newest day first, 3 columns at 375 px (larger on wide screens). Opening a photo uses the viewer from AC3. A filter limits the grid to one folder.
- [ ] AC5: Given the photo grid with many photos (for example 500), then it loads progressively (not all at once) and scrolls smoothly; thumbnails and previews are fetched through short-lived signed links, never permanent public addresses.
- [ ] AC6: Given a phone, when the user taps "Take photo" in the Photos view, then the camera opens, and on confirming, the photo uploads with the same rules as S1-011 and appears at the top of today's group.
- [ ] AC7: Photos inherit the sharing flags from S1-012. The gallery for a builder user shows all photos; a service function for client and sub audiences (used later by the portals) returns only photos allowed by the S1-012 sharing rule, and tests prove that thumbnails and previews of unshared photos are never returned to those audiences.
- [ ] AC8: Permissions: Owner, Project Manager, Office and Field (`files.manage`) on projects they can see; Client and Sub roles get 403 on builder endpoints.
- [ ] AC9: Tenancy: another organization cannot see, request a thumbnail or preview of, or list these photos (404). Any new table, column or route is registered in the tenant-isolation registry; a test proves a thumbnail link for organization A's photo is never issued to organization B's user.
- [ ] AC10: Mobile (field workflow): all of the above is usable at 375 px one-handed: viewer swipes left and right, pinch-zoom works on images, close and Download are within thumb reach with 44 px targets, and no horizontal page scroll.
- [ ] AC11: Empty states: no photos shows "No photos yet. Take the first one." with the camera button; a folder with no photos shows "No photos in this folder".
- [ ] AC12: Accessibility: images have the file name as alt text, the viewer traps focus while open and returns focus to the photo that opened it, and every control is reachable by keyboard.

## Out of scope
- Photo markup (draw, arrows, text), photo versions (v1.1), captions and tags, albums.
- Video preview and playback.
- Full-text search inside PDFs, page thumbnails for PDFs.
- Folder and sharing management (S1-012).

## Dependencies
- **Depends on:** S1-011 (files and storage). It uses S1-012's sharing rule only through a service interface; if S1-012 is not yet merged, AC7 is verified with the rule's agreed signature and finished when S1-012 merges (see Out of scope for the order: S1-012 should merge first if both finish together).
- **Blocks:** nothing.
- **Can be built in parallel with:** S1-012 (folders and flags; they share only the file row and are designed with agreed extension points), the leads track (S1-003 to S1-007) and the projects track (S1-009, S1-010).

---

## Technical approach
*(cto-architect)*

Fills the S1-011 extension points owned by this ticket. **Depends on DR-0004 (proposed)** for `pillow-heif` (HEIC) and `pdfjs-dist` (PDF viewer); the fallback if it is rejected is at the end. **Owns:** `files/service_media.py`, `files/media_processing.py`, `files/schemas_media.py`, `files/router_media.py`, `files/jobs.py`, `tests/tenancy/sections/files_media.py`, `frontend/src/features/files/media/**`. **Must not touch:** `files/models.py` (all columns exist since S1-011), `sharing.py`, `service.py`, `schemas.py`, `router.py`, `FilesTab.tsx`, `FileRow.tsx`, anything under `folders/` or `sharing/` (S1-012).

### Data
No migration. Uses the S1-011 columns `media_status`, `media_attempts`, `thumb_key`, `preview_key`, `photo_date`. Derivative keys: `org/{org}/project/{project}/files/{file_id}/thumb.jpg` (longest side 400 px) and `…/preview.jpg` (longest side 2048 px), JPEG quality 80, EXIF stripped.

### Backend
**Dependencies:** Pillow moves to runtime; `pillow-heif` (DR-0004).

**Hook bodies (`service_media.py`, same signatures as the S1-011 stubs):**
- `after_upload_committed(db, ctx, file_id)`: if the file's `kind == "image"`, set `media_status='pending'`, commit, then `enqueue("files.generate_media", GenerateMediaPayload(organization_id=…, file_id=…))`. If `enqueue` raises, log and set `media_status='failed'` (the file stays usable; UI shows "No preview").
- `media_for(rows)`: for `ready` media, presign `thumb_key` with `storage.presign_get(..., ttl_s=900, inline=True, content_type="image/jpeg")`; `photo_date` as stored. Presigning is local computation, so a page of 60 rows costs no network calls.

**Job (`files/jobs.py`, picked up by S1-001's `MODULE_JOBS`):** `JOBS = {"files.generate_media": JobSpec(GenerateMediaPayload, handle_generate_media)}`. The handler calls the system function
```python
async def process_media(db, *, organization_id: UUID, file_id: UUID) -> None   # system function: no ctx; filters by both ids
```
1. Load the row (`ready`, not removed, `kind='image'`, `media_status != 'ready'`); otherwise return (idempotent, safe on QStash redelivery).
2. Increment `media_attempts`, commit.
3. If `size_bytes > 40 MB`: mark `failed` (no preview for very large images).
4. `storage.download_to_temp`, then in `asyncio.to_thread` run `media_processing.make_derivatives(path) -> Derivatives{thumb: bytes, preview: bytes, taken_on: date | None}`: `pillow_heif.register_heif_opener()` (once), `Image.MAX_IMAGE_PIXELS = 120_000_000`, `ImageOps.exif_transpose` (upright, AC2), RGB convert, `thumbnail()` to both sizes, EXIF `DateTimeOriginal` (tag 36867, else `DateTime` 306) parsed as a local wall-clock date (camera local time, no conversion).
5. Upload both with `storage.put_object`; set keys, `photo_date = taken_on or local_date(uploaded_at, org tz)`, `media_status='ready'`; commit; delete the temp file in `finally`.
6. Errors: decoding errors (`UnidentifiedImageError`, `DecompressionBombError`, `OSError` from the decoder) mark `failed` at once. Other errors (storage/network) re-raise so QStash retries (S0-006 sets 3 retries); when `media_attempts >= 3`, mark `failed` instead of raising.
- The job runs inside the 30 s function limit (`vercel.json` `maxDuration`): 40 MB cap and Pillow's `draft()` mode for JPEG keep decode time low.

**Viewer and gallery service (`service_media.py`):**
```python
async def get_view_links(db, ctx, file_id) -> FileViewOut          # FILES_MANAGE + project visible (S1-011 load_visible_file)
async def list_photos(db, ctx, project_id, *, folder_id: UUID | None, cursor, limit) -> PhotoPage
async def list_photos_for_audience(db, ctx, *, project_id, audience: Audience, folder_id: UUID | None, cursor, limit) -> PhotoPage
async def get_view_links_for_audience(db, ctx, *, file_id, audience: Audience) -> FileViewOut   # NotFoundError unless sharing.visible_to_audience
```
- `FileViewOut{file: FileOut, preview_url: str | None, pdf_url: str | None, download_url: str}` (all 5-minute links). Image `preview_url`: the derivative when `ready`; otherwise the original inline only for jpeg/png/gif/webp; otherwise `None` (UI shows "Preview not ready yet"). PDF: `pdf_url` = original with `inline=True`, `content_type="application/pdf"`.
- `PhotoOut{id: UUID (= file.id), file: FileOut, group_date: date}`; `PhotoPage(CursorPage[PhotoOut])`. Query: `kind='image'`, `status='ready'`, not removed, project visible, optional `folder_id`; `group_date = COALESCE(photo_date, (uploaded_at AT TIME ZONE :org_tz)::date)` (org zone from `orgs.service.get_org_timezone`). Order `group_date DESC, uploaded_at DESC, id DESC`; keyset cursor on those three; `limit` default 60. The client groups headings by `group_date`.
- Audience variants add `sharing.visible_to_audience(audience)` (S1-012's rule; until S1-012 merges, the S1-011 stub's own-flag rule) and never sign thumbnails/previews for rows that fail it. Like S1-012, they assume the caller (future portal) has checked project membership.

**Endpoints (`router_media.py`, tag `files`, handler names prefixed `media_`):**
| Method, path | Query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/files/{id}/view` | | `FileViewOut` | `FILES_MANAGE` |
| `GET /api/v1/projects/{project_id}/photos` | `folder_id`, `cursor`, `limit` | `PhotoPage` | `FILES_MANAGE` |
No retry endpoint: failed media shows "No preview" (AC1 allows either).

**Tenancy registry (`sections/files_media.py`):** resource `project_photo` on `project_files` (`create` makes a ready image row and returns `RecordRef(id, {"project_id": p})`; list = photos route (items read from `items`, each item's `id` is the file id: `PhotoOut` therefore also carries a top-level `id` equal to `file.id`); get = `GET /api/v1/files/{id}/view`).

### Frontend (`features/files/media/`)
- `FileThumb.tsx` (fills the slot): `media.status === "ready"` gives `<img src={thumbnail_url} alt={file.name} loading="lazy" decoding="async">` in a fixed-size box (`row`: 40 px, `grid`: square cell); `pending` gives a neutral placeholder; `failed`/`none` gives the type icon. On `<img>` error (expired link), invalidate the owning query once.
- `FileOpenerProvider.tsx` (fills the slot): `open(file, siblings)` opens `FileViewer` as a full-screen Radix `Dialog` (focus trap, Escape, returns focus to the opener element, AC12).
  - **Images:** `GET /files/{id}/view`; previous/next across `siblings.filter(kind==="image")` (the current folder list, or the gallery's loaded photos); swipe left/right and pinch-zoom via a small in-house `usePinchZoom` hook (Pointer Events, `touch-action: none` on the image only); arrow keys on desktop. Close and Download buttons in a bottom bar within thumb reach, 44 px.
  - **PDFs:** `PdfViewer.tsx` lazily imports `pdfjs-dist` (`import()` plus the worker via Vite `?url`, same-origin), loads `pdf_url`, renders one page to a canvas at a time with Previous/Next page, zoom −/+ and fit-width, pinch-zoom via the same hook.
  - **Other types:** icon, name, size, Download.
- `PhotosView.tsx` (fills the slot): `export const PHOTOS_VIEW_ENABLED = true`. `useInfiniteQuery` over `/photos` (key `["org", orgId, "projects", projectId, "photos", folderId]`), an `IntersectionObserver` sentinel loads the next page (progressive, AC5); headings per `group_date` (formatted with date-fns, "Today"/"Yesterday"); grid `grid-cols-3` below `sm`, 4–6 above, `FileThumb size="grid"`; a folder filter select (reads folders from S1-012's `useFolders` if present, otherwise S1-011's search param; writes `folder` with `useSetFilesSearch`). Empty states (AC11): "No photos yet. Take the first one." with the camera button; with a folder set, "No photos in this folder".
- "Take photo" button in the Photos view: `<input type=file accept="image/*" capture="environment">` passed to `useUploadQueue().enqueue(files, {projectId, folderId})` (S1-011 rules). On completion, the queue invalidates the files prefix, and this view also invalidates its photos key so the photo appears at the top of today's group.
- Uploaded images show the placeholder until the job finishes; the photos/files queries refetch every 5 s while any visible item is `pending` (`refetchInterval` returns `false` otherwise).

### Security and tenancy
- Every link is presigned per request after the visibility check; thumbnail links last 15 minutes, preview/download/PDF links 5 minutes; nothing is public.
- Job payloads carry only ids; `process_media` filters by `organization_id` and `file_id`; derivative keys sit under the same org/project prefix.
- Audience functions use the single S1-012 rule; unshared photos never get a signed thumbnail or preview.
- Decompression-bomb limit and a 40 MB processing cap protect the function; EXIF (including GPS) is stripped from derivatives.

### Tests to write (`backend/tests/files/test_media*.py`, real MinIO, `JOBS_BACKEND=inline`)
| AC | Tests |
|---|---|
| AC1 | `::test_jpeg_png_webp_heic_get_thumbnails` (small fixture images, incl. a HEIC fixture), `::test_corrupt_image_marks_failed_file_still_listed`, `::test_storage_error_retries_then_fails`, `::test_enqueue_failure_marks_failed`, `::test_non_image_no_job` |
| AC2 | `test_media_processing.py`: EXIF date used; no EXIF uses org-local upload date (zone where the UTC date differs); EXIF orientation 6 produces a portrait derivative |
| AC3 | `::test_view_links_image_pdf_other` (PDF link inline + `application/pdf`; HEIC without derivative gives `preview_url=None`); FE `FileViewer.test.tsx` (prev/next, Escape, focus return), `PdfViewer.test.tsx` with `pdfjs-dist` mocked |
| AC4 | `::test_photos_grouped_newest_first`, `::test_folder_filter`; FE `PhotosView.test.tsx` headings and 3 columns at mobile width |
| AC5 | `::test_photo_cursor_pagination_500` (500 rows, pages of 60, no duplicates/gaps), `::test_thumbnail_link_ttl` (≤ 900 s) |
| AC6 | FE camera input attributes and `enqueue` call; e2e covered by S1-011's upload spec |
| AC7 | `test_media_audience.py`: unshared photo, photo in unshared folder (after S1-012), removed photo all excluded; `get_view_links_for_audience` 404; no thumbnail URL for excluded rows |
| AC8 | role matrix; Client/Sub 403 |
| AC9 | registry isolation (`project_photo-*`), `::test_thumbnail_link_never_issued_cross_org` |
| AC10, AC12 | FE: swipe and pinch handlers (pointer event simulation), keyboard reachability, alt text; manual 375 px phone check recorded |
| AC11 | FE empty states |

### Risks and open questions
- **DR-0004 rejected:** HEIC shows the type icon and "No preview"; PDFs open in a new tab (Android downloads them). PM would need to relax AC1 (HEIC) and AC3 (phone PDF paging/zoom).
- AC3 "Previous and Next across the images in the same folder": in the gallery without a folder filter, Previous/Next runs across all loaded photos (interpretation; flag if PM disagrees).
- **CSP and PDF.js:** the viewer runs with `isEvalSupported: false` and a same-origin worker, which the current app CSP (S1-001 `vercel.json` entry 2) allows. Some scanned PDFs use JPEG 2000/JBIG2 images that recent PDF.js versions decode with WebAssembly, which needs `'wasm-unsafe-eval'` in `script-src`. This design does **not** add it (those images may render blank; Download still works). Adding it is a human security call: **declined for now by the human (2026-12-12)**; revisit if builders report blank scanned PDFs.
- Large photo sets refetch thumbnail links each page load; fine for 500 photos, revisit (longer TTL or CDN) if projects reach thousands.

### Work split and order
1. backend-dev: dependencies, processing, job, hook bodies, service, router, registry section, tests. 2. frontend-dev: `make gen-api`, thumb, opener/viewer, PDF viewer, Photos view, tests.

**Parallel with:** S1-012 (only the S1-011 extension points are shared, each file has one owner; merge S1-012 first if both finish together), S1-009, S1-010, S1-014, S1-003..S1-007. Starts after S1-011 is merged.

---

## Build notes
*(backend-dev / frontend-dev)*

Built as designed; no migration (all columns exist since S1-011). Deviations and decisions:

- **Dependencies:** `pillow` and `pillow-heif` added to the backend runtime group (`uv.lock` updated inside Docker); `pdfjs-dist` 6.5 added to the frontend (`package-lock.json`). Per DR-0004. `'wasm-unsafe-eval'` was not added to the CSP (human decision). In pdfjs-dist 6 there is no `isEvalSupported` option (eval is gone), so none is passed.
- **Job queue in the hook:** `after_upload_committed(db, ctx, file_id)` has no `JobQueue` parameter and `service.py`/`router.py` are S1-011's, so the hook builds a `JobQueue(JobContext(db, sender, settings))` itself. The sender is a stub that raises if used (media jobs send no email), so no mail configuration is needed. Same behavior in `inline` (tests) and `qstash` (deployed) modes.
- **`orgs.service.get_org_timezone_for_job(db, organization_id)`:** one small system function added to the orgs service, because `process_media` runs without a `TenantContext` and `get_org_timezone` needs one. It never takes a request value.
- **Audience functions take a required `project_id`** (`list_photos_for_audience`, `get_view_links_for_audience`), like S1-012's `list_files_for_audience` / `get_download_link_for_audience`; the ticket's signature for the view function had none. Same caller duty (portal membership already checked).
- **`PhotoOut`** carries a top-level `id` (= `file.id`) as the design asked; the `limit` of `GET /photos` is the shared `LimitParam` (1 to 100) with default 60.
- **A failed job can still be retried** by a queue redelivery: `process_media` skips only `ready`, removed and non-image rows. On the third storage failure it marks `failed` and returns (no raise).
- **Date headings** use the existing `formatDate` helper and `Intl` (organization zone for "Today"/"Yesterday"), not date-fns (not a dependency of the app).
- **Folder filter** in the Photos view lists the whole folder tree (S1-012 `useFolders`) and filters to photos directly in that folder (the same rule as the Files list), not its sub-folders.
- **S1-011 files touched (minimal):** `features/files/api.ts` (`useFileList` polls every 5 s while any file is `pending`); `FilesTab.test.tsx` (the two "opens in a new tab" tests became viewer tests; the PDF viewer is mocked there). `FilesTab.tsx`, `FileRow.tsx`, `FileCard.tsx`, `FilesToolbar.tsx`, `moveSheetStore` and `FolderNav` are untouched: the List/Photos toggle appears because `PHOTOS_VIEW_ENABLED` is now `true`.
- **Viewer extras:** Zoom in/out buttons on images (keyboard users cannot pinch); the HEIC original is never shown inline (browsers can't decode it), so a HEIC without derivatives shows "Preview not ready yet" with Download. Tapping the dark area closes the viewer (ignored after a swipe/pan).
- **Not done / limits:** the manual 375 px phone check (AC10) is covered by Playwright on a 375 px touch viewport (`mobile-chromium`), not by a physical phone. Scanned PDFs with JPEG 2000/JBIG2 images may render blank (no WebAssembly, by decision); Download still works.

### Review round 1 fixes

- **B1:** `make_derivatives` rejects any image with `width * height > MAX_IMAGE_PIXELS` right after `Image.open` (before EXIF, draft or decode) with `MediaDecodeError`, so the job marks it `failed` (no preview) at once, without retry. Pillow's own bomb check only errors above 2x the limit. The limit stays 120 MP.
- **B2:** `process_media` counts the attempt and commits it before any download or decode, so a hard kill still counts. On entry, a row already at `MAX_ATTEMPTS` is marked `failed` and the job stops (no download). Any unexpected `Exception` on the last attempt is final (`failed`, no re-raise); earlier attempts re-raise so the queue retries.
- **A1:** not changed. TanStack v5 has no per-page refetch for infinite queries, and with B2 polling always ends; a first-page-only poll would need a separate query.
- **A2:** noted. Confirm `FileOut` carries nothing builder-only before M13/M14 use the audience functions.
- **A3:** `docs/constitution/tech-stack.md` (the PDF row still mentions `isEvalSupported: false`) is the CTO's file and was not touched; the CTO should reword it.
- **A4:** noted. An RGBA PNG at 120 MP peaks around 1.3 GB; the function memory setting must be sized for it, or the limit lowered (CTO).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Backend (`docker compose run --rm api pytest`): see the report; media tests are `backend/tests/files/test_media.py`, `test_media_processing.py`, `test_media_audience.py` and the registry section `backend/tests/tenancy/sections/files_media.py` (`project_photo-*`). Frontend: `frontend/src/features/files/media/*.test.tsx` and `FilesTab.test.tsx`. E2E: `e2e/tests/file-previews.spec.ts` (desktop and 375 px touch).

| AC | Tests |
|---|---|
| AC1 | `test_media.py::test_jpeg_png_webp_heic_get_thumbnails` (JPEG, PNG, WebP, HEIC), `::test_pending_until_the_job_runs`, `::test_corrupt_image_marks_failed_file_still_listed`, `::test_storage_error_retries_then_fails`, `::test_enqueue_failure_marks_failed`, `::test_non_image_no_job`, `::test_job_skips_removed_and_non_images`, `::test_oversized_image_is_failed_without_download`; FE `PhotosView.test.tsx` (pending placeholder and polling, failed "No preview", expired link refetched once); e2e thumbnail appears |
| AC2 | `test_media_processing.py` (EXIF date, DateTime fallback, unset clock, org-local upload date in two zones, orientation 6 gives portrait, EXIF stripped); `test_media.py::test_photos_grouped_newest_first`, `::test_photo_group_date_uses_stored_taken_date` |
| AC3 | `test_media.py::test_view_links_image_pdf_other`, `::test_view_of_removed_or_unknown_file_404`; FE `FileViewer.test.tsx` (previous/next, counter, arrow keys, Escape and focus return, Close, tap on the dark area, Download, PDF, other types, no preview yet), `PdfViewer.test.tsx` (paging, zoom, fit width, error); `FilesTab.test.tsx` (open and retry) |
| AC4 | `test_media.py::test_photos_grouped_newest_first`, `::test_folder_filter`; FE `PhotosView.test.tsx` (headings Today/Yesterday/date, 3 columns, folder filter), `photoDays.test.ts` |
| AC5 | `test_media.py::test_photo_cursor_pagination_500`, `::test_crafted_photo_cursor_is_422`, `::test_thumbnail_link_ttl` (15 min, signed, unsigned address refused); FE `PhotosView.test.tsx` (next page only when the end scrolls into view, limit 60) |
| AC6 | FE `PhotosView.test.tsx` (camera input `capture="environment"`, upload through the S1-011 queue, grid refreshes, uploads into the open folder); e2e (Take photo button) |
| AC7 | `test_media_audience.py` (unshared photo, photo in an unshared or removed folder, removed photo, other project excluded for client and sub; no thumbnail key or id in the output; `get_view_links_for_audience` 404; other organization) |
| AC8 | `test_media.py::test_builder_roles_see_photos` (PM, Office), `::test_field_only_on_team_projects`, `::test_client_and_sub_get_403` |
| AC9 | tenancy registry `project_photo-*` (get, list, mixed-parent); `test_media.py::test_thumbnail_link_never_issued_cross_org`, `::test_job_filters_by_organization`; `test_media_audience.py::test_audience_never_sees_another_organizations_photos` |
| AC10 | FE `usePinchZoom.test.tsx` (swipe, pinch, pan, limits, cancel), `FileViewer.test.tsx` (swipe pages and does not close, 44 px targets, zoom buttons); e2e on a 375 px touch viewport (no horizontal scroll, 44 px Close and Download) |
| AC11 | FE `PhotosView.test.tsx` ("No photos yet. Take the first one." with the camera button; "No photos in this folder") |
| AC12 | FE `FileViewer.test.tsx` (alt text, Tab stays in the dialog and reaches every control, focus returns to the opener), `PhotosView.test.tsx` (alt text); e2e (Escape returns focus) |


Review round 1 fixes: `test_media_processing.py::test_pixel_limit_is_hard_between_one_and_two_times` (B1); `test_media.py::test_row_at_max_attempts_is_failed_without_download` and `::test_unexpected_error_on_last_attempt_is_final` (B2).

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-12): CHANGES REQUESTED.** 2 blocking findings, 4 advisory. See [S1-013-review-1.md](../reviews/S1-013-review-1.md). Checks: pytest 1977 passed; web 764/765 (1 unrelated flake that passes on rerun); Playwright 30 passed (`--workers=1`).
- B1: the pixel limit is effectively 240 MP (Pillow only raises above 2× `MAX_IMAGE_PIXELS`). An 800 KB 196 MP PNG decodes at about 3.2 GB RSS, so the job is OOM-killed on Vercel.
- B2: a job that crashes, times out or raises an unexpected exception leaves `media_status='pending'` forever (`media_attempts` is only checked for storage errors). The UI never shows "No preview" and polls every 5 s indefinitely.

**Round 2 (2026-12-12): APPROVE.** 0 blocking findings, 2 new advisory findings (round-1 advisories carried over). See [S1-013-review-2.md](../reviews/S1-013-review-2.md). Checks: `pytest tests/files tests/tenancy` 524 passed; web `src/features/files` 142 passed; the 196 MP PNG probe is now rejected in 0.015 s at 29 MB RSS (round 1: 3.2 GB).
- B1 closed: hard `width*height` check right after `Image.open`, before any decode.
- B2 closed: the attempt is committed before risky work, a row at the limit becomes `failed` with no download, and an unexpected error on the last attempt is final, so UI polling ends.
