# S1-011: Project files: direct upload to storage, list and download

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M9 Files and photos |
| Size | L |
| Dependencies | S1-001, S1-008 |
| Branch | `ticket/S1-011-project-file-upload-and-download` |

---

## User story
As a **project manager or superintendent**, I want **to upload plans, permits and photos to a project from my computer or phone and open them again later**, so that **everyone on the job works from the same documents**.

## Context
MVP spec M9 and tech stack: the browser uploads directly to storage (Cloudflare R2; MinIO locally) and files are only ever opened through short-lived signed links; large files never pass through a backend function. Sprint 1 demo: "upload plans to a project." The data model `File(project_id, folder_id, name, storage_key, mime, size, version, visible_to_client, visible_to_subs)` is the target. This ticket delivers the Files tab with upload, list and download in a flat list. Folders and visibility controls are S1-012; previews, thumbnails and the photo gallery are S1-013. The visibility flags exist from day one and default to **not shared**, so nothing becomes client- or sub-visible by accident.

## Acceptance criteria
- [ ] AC1: Given a project the user can see, when they choose files (file picker or drag and drop on desktop, "Take photo" or "Choose from library" on a phone) and confirm, then each file uploads directly from the browser to storage, shows its own progress bar, and appears in the project's file list when done.
- [ ] AC2: A file is listed only after the upload has been confirmed complete. If the browser closes or the upload fails midway, no file appears in the list; the user sees "Upload failed" with a Retry button for that file only, and other files in the same batch are not affected.
- [ ] AC3: Limits: each file may be up to 100 MB and a batch up to 20 files; larger files or other limits are rejected before upload starts, with a message naming the file and the limit. File type is checked by extension and declared type against an allowed list (PDF, common image formats including HEIC and JPEG, Office documents, CSV, TXT, DWG, ZIP); executable and script types are rejected. The checks are enforced by the server, not only the screen.
- [ ] AC4: Given the file list, then each row shows name, type icon, size (human readable), uploader, and uploaded date, sorted newest first by default, with search by name and a type filter (Documents, Images, Other). Names with unusual characters or very long names (up to 255) are shown safely and downloaded with a sensible file name.
- [ ] AC5: Given a file, when the user chooses Download or Open, then the browser receives a short-lived signed link (valid for minutes, not hours) and the file opens or downloads. Requesting a link for a file the user cannot see returns 404. Files are never served from a permanent public address.
- [ ] AC6: Given a file, when a user with `files.manage` renames it or removes it, then a rename keeps the stored file and a removal hides it from lists (soft delete) while the stored object remains for recovery. Removal asks for confirmation.
- [ ] AC7: Uploading a file with the same name as an existing one in the project does not overwrite it: both are kept, and the newer one is shown with its upload time (versioning is out of scope).
- [ ] AC8: Permissions: Owner, Project Manager, Office and Field (`files.manage`) can upload, rename, remove, list and download files on projects they can see (a Field user only on assigned projects); Client and Sub roles get 403. Each new file defaults to not visible to clients and not visible to subs (the two flags are stored; no UI to change them here).
- [ ] AC9: Tenancy: storage locations are namespaced by organization and project and are never derived from a client-supplied path; another organization cannot list, request an upload for, download, rename or remove these files (404); a user cannot request an upload for a project in another organization (404). The new table(s) are registered in the tenant-isolation registry with get, list, update and delete isolation tests, and a test proves a signed download link for organization A's file is never issued to organization B's user.
- [ ] AC10: Another module can fetch file metadata and a signed download link through a files service interface (needed later by daily logs, change orders and the portal).
- [ ] AC11: Mobile (field workflow): at 375 px the Files tab shows file cards, an always-visible "Upload" button within thumb reach, camera capture works, uploads continue while the user scrolls, and a phone upload of a typical 3 MB photo completes and shows in the list. Tap targets are 44 px.
- [ ] AC12: Empty state: a project with no files shows "No files yet. Upload plans, permits or photos." with the Upload button.
- [ ] AC13: Storage use per organization is recorded as total bytes of non-removed files, available through the files service (plan-based quota enforcement comes with billing in Sprint 6).

## Out of scope
- Folders and visibility toggles (S1-012); thumbnails, previews and photo gallery (S1-013).
- File versions, photo markup (v1.1), virus scanning, OCR.
- Plan-based storage quotas and enforcement (Sprint 6).
- Attaching files to tasks, logs and change orders (those sprints use the service interface).
- Sub or client uploads (portal sprints).

## Dependencies
- **Depends on:** S1-001 (Files tab frame, module wiring), S1-008 (projects service interface to check project access).
- **Blocks:** S1-012, S1-013.
- **Can be built in parallel with:** S1-002 to S1-007 (leads track) and S1-009, S1-010 (projects track). Start once S1-008's service interface is agreed; merge after S1-008. It owns the files module and the Files tab.

---

## Technical approach
*(cto-architect)*

Builds on S1-001 (module `app/modules/files/` with `router.py` including the empty `router_folders.py` and `router_media.py`, the Files tab route) and S1-008 (`projects.service.require_visible_project`). This ticket also creates the **extension points** S1-012 (folders, sharing) and S1-013 (previews, gallery) fill in, so those two can be built in parallel without touching the same files (see "Extension points").

### Data (one add-only migration `…_project_files`)
Table `project_files`. It already holds every column S1-012 and S1-013 need, so neither of them alters this table (S1-012 only adds the folder FK).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK (uuid7) | |
| `organization_id` | UUID NOT NULL FK organizations | |
| `project_id` | UUID NOT NULL FK `projects.id` | |
| `folder_id` | UUID NULL | no FK yet; S1-012 adds FK to `file_folders` |
| `name` | varchar(255) NOT NULL | display name |
| `extension` | varchar(10) NOT NULL | lower-case, from the allowlist |
| `mime_type` | varchar(100) NOT NULL | canonical type from the allowlist, not the browser's |
| `kind` | varchar(10) NOT NULL CHECK in (`document`,`image`,`other`) | |
| `size_bytes` | bigint NOT NULL CHECK `> 0 AND <= 104857600` | declared, then verified on complete |
| `storage_key` | varchar(300) NOT NULL UNIQUE | server-built |
| `status` | varchar(10) NOT NULL CHECK in (`pending`,`ready`) default `pending` | only `ready` is ever listed |
| `uploaded_by_user_id` | UUID NOT NULL | |
| `uploaded_at` | timestamptz NULL | set on complete |
| `visible_to_client`, `visible_to_subs` | boolean NOT NULL default false | |
| `media_status` | varchar(10) NOT NULL default `none` CHECK in (`none`,`pending`,`ready`,`failed`) | S1-013 |
| `media_attempts` | smallint NOT NULL default 0 | S1-013 |
| `thumb_key`, `preview_key` | varchar(300) NULL | S1-013 |
| `photo_date` | date NULL | S1-013 |
| `created_at`, `updated_at`, `deleted_at`, `deleted_by_user_id` | | soft delete |

Indexes: `ix (organization_id, project_id, uploaded_at DESC) WHERE status='ready' AND deleted_at IS NULL`; `ix (organization_id, folder_id)`; GIN `gin_trgm_ops` on `lower(name)`; `ix (organization_id, status, created_at)` (stale-pending cleanup later).

**Storage keys** (AC9): `org/{organization_id}/project/{project_id}/files/{file_id}/original`. Derivatives (S1-013) go beside it (`…/thumb.jpg`, `…/preview.jpg`). No client-supplied text is ever part of a key.

### Backend
**Storage adapter (`app/core/storage.py`, new, generic).** boto3 moves to runtime dependencies (planned in S0-004). Settings (required): `s3_endpoint_url`, `s3_public_endpoint_url`, `s3_region`, `s3_bucket`, `s3_access_key_id`, `s3_secret_access_key` (env names from S0-001/S0-003, already in `.env.example`), plus `file_upload_url_ttl_seconds=900`, `file_link_ttl_seconds=300`.
```python
@dataclass(frozen=True) class PresignedUpload: url: str; method: Literal["PUT"]; headers: dict[str, str]; expires_at: datetime
@dataclass(frozen=True) class ObjectInfo: size: int; content_type: str | None
def presign_put(key: str, *, content_type: str, ttl_s: int) -> PresignedUpload
def presign_get(key: str, *, ttl_s: int, download_name: str | None, inline: bool, content_type: str | None) -> str
async def head_object(key: str) -> ObjectInfo | None        # boto3 call in asyncio.to_thread
async def download_to_temp(key: str, *, max_bytes: int) -> Path   # under tempfile.gettempdir(); caller deletes (S1-013)
async def put_object(key: str, data: bytes, *, content_type: str) -> None
async def delete_object(key: str) -> None
```
- Two cached boto3 clients (`lru_cache`; a reusable connection pool, not request state): internal (`s3_endpoint_url`) for head/get/put/delete, public (`s3_public_endpoint_url`) **only for presigning**, so signatures match the host the browser uses. `Config(signature_version="s3v4", s3={"addressing_style": "path"}, request_checksum_calculation="when_required", response_checksum_validation="when_required")`. The checksum settings stop newer boto3 from adding CRC headers to presigned URLs, which browsers can't send and R2/MinIO then reject.
- `presign_get` sets `ResponseContentDisposition` (`attachment` or `inline`, with an ASCII-safe `filename="…"` plus RFC 5987 `filename*=UTF-8''…`) and `ResponseContentType`. `inline=True` is allowed only for `application/pdf` and browser-safe images (jpeg, png, gif, webp); everything else is forced to `attachment` with `application/octet-stream`.

**Allowlist (`files/types.py`).** `ALLOWED: dict[ext, (mime, kind)]`: documents `pdf, doc, docx, xls, xlsx, ppt, pptx, csv, txt`; images `jpg, jpeg, png, gif, webp, heic, heif, tif, tiff`; other `dwg, zip`. No SVG, HTML or scripts. Declared browser type must be empty, `application/octet-stream`, or match the extension's family (e.g. `image/*` for an image extension); otherwise 422.

**Schemas (`schemas.py`)**, fixed here so S1-012/S1-013 never change them:
```python
class UserRef(BaseModel): id: UUID; name: str
class FileMediaOut(BaseModel): status: Literal["none","pending","ready","failed"]; thumbnail_url: str | None; photo_date: date | None
class FileOut(BaseModel):
    id: UUID; project_id: UUID; folder_id: UUID | None; name: str; extension: str; kind: FileKind; mime_type: str
    size_bytes: int; uploaded_by: UserRef; uploaded_at: datetime
    visible_to_client: bool; visible_to_subs: bool; media: FileMediaOut
class FilePage(CursorPage[FileOut])
class UploadIntentIn(BaseModel): name: str (1..255); size_bytes: int (1..104857600); declared_type: str | None (max 100)
class CreateUploadsIn(BaseModel): folder_id: UUID | None = None; files: list[UploadIntentIn] (1..20)
class UploadTicketOut(BaseModel): file_id: UUID; name: str; upload: PresignedUploadOut{url, method, headers, expires_at}
class CreateUploadsOut(BaseModel): uploads: list[UploadTicketOut]
class RenameFileIn(BaseModel): name: str (1..255)
class SignedLinkOut(BaseModel): url: str; expires_at: datetime
```
Name rules: NFC-normalize, strip control characters, replace `/` and `\` with `_`, trim; 1..255 after cleaning.

**Service (`service.py`).**
```python
async def create_uploads(db, ctx, project_id, data: CreateUploadsIn) -> CreateUploadsOut      # FILES_MANAGE
async def complete_upload(db, ctx, file_id) -> FileOut                                        # FILES_MANAGE
async def list_files(db, ctx, project_id, *, folder_id: UUID | None, q: str | None, kind: FileKind | None, cursor, limit) -> FilePage
async def get_file(db, ctx, file_id) -> FileOut                                               # public interface (AC10)
async def get_files(db, ctx, file_ids: Sequence[UUID]) -> list[FileOut]                      # public interface (AC10)
async def get_download_link(db, ctx, file_id, *, inline: bool = False) -> SignedLinkOut      # public interface (AC10)
async def rename_file(db, ctx, file_id, name: str) -> FileOut
async def remove_file(db, ctx, file_id) -> None                                               # soft delete; object kept
async def get_storage_usage_bytes(db, ctx) -> int                                             # AC13: SUM(size_bytes) ready, not removed
# in-module helpers S1-012/S1-013 reuse (not for other modules):
async def load_visible_file(db, ctx, file_id, *, for_update: bool = False) -> ProjectFile     # ready, not removed, project visible, else NotFoundError
async def to_file_outs(db, ctx, rows: Sequence[ProjectFile]) -> list[FileOut]                # names + media hook
def sign_download(row: ProjectFile, *, inline: bool) -> SignedLinkOut
```
Every function calls `ctx.require(Perm.FILES_MANAGE)` and `projects.service.require_visible_project` (Field only on its team's projects; foreign projects 404).
- **create_uploads (AC1, AC3, AC7):** validate every file (allowlist, size, declared type, name); any failure gives one 422 with `details` like `{field: "body.files.3.size_bytes", message: "site-photos.zip is larger than 100 MB."}` and nothing is created. Resolve the folder through the hook `service_folders.resolve_target_folder(db, ctx, project_id=…, folder_id=…)`. Insert one `pending` row per file (same names allowed, no overwrite), commit, return one presigned PUT per file (`Content-Type` = canonical mime, signed; TTL 15 min).
- **complete_upload (AC2, AC3):** `load` with `status='pending'` and `uploaded_by_user_id = ctx.user_id`; `head_object`: missing gives 409 `upload_incomplete`; actual size different from declared or over 100 MB: delete the object, mark the row removed, 422 `upload_size_mismatch`. Else set `status='ready'`, `uploaded_at=now()`, commit, then call the hook `service_media.after_upload_committed(db, ctx, file_id)`. Idempotent: completing a `ready` file returns it.
- **Never listed:** `pending` rows (abandoned uploads) are invisible everywhere. A retry in the UI requests a new intent. Orphaned pending rows and objects are left for a later cleanup cron (risk below).
- **list_files (AC4):** `status='ready' AND deleted_at IS NULL`; `folder_id` filter: given → that folder; not given and no `q` → `folder_id IS NULL` (top level; before S1-012 that is every file); with `q` → whole project, `lower(name) LIKE %q%`. Order `uploaded_at DESC, id DESC`, keyset cursor. `kind` filter.
- **Download (AC5):** `sign_download` with `file_link_ttl_seconds` (5 min); download name = `name`, plus `.{extension}` if the name doesn't already end with it.
- **rename/remove (AC6):** rename changes only `name`; remove sets `deleted_at`, `deleted_by_user_id`; the object stays.

**Endpoints (`router.py`, tag `files`):**
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `POST /api/v1/projects/{project_id}/files/uploads` | `CreateUploadsIn` | 201 `CreateUploadsOut` | `FILES_MANAGE` |
| `POST /api/v1/files/{id}/complete` | | `FileOut` | `FILES_MANAGE` |
| `GET /api/v1/projects/{project_id}/files` | `folder_id`, `q`, `kind`, `cursor`, `limit` | `FilePage` | `FILES_MANAGE` |
| `GET /api/v1/files/{id}` | | `FileOut` | `FILES_MANAGE` |
| `GET /api/v1/files/{id}/download-link` | `inline: bool = false` | `SignedLinkOut` | `FILES_MANAGE` |
| `PATCH /api/v1/files/{id}` | `RenameFileIn` | `FileOut` | `FILES_MANAGE` |
| `DELETE /api/v1/files/{id}` | | 204 | `FILES_MANAGE` |
`FILES_MANAGE` is held by Owner, PM, Office, Field only, so Client/Sub get 403.

### Extension points (S1-012 and S1-013 build in parallel against these)
**Backend hooks** (created here with the stub body shown; after merge each file belongs to the named ticket, which replaces the body and keeps the signature):

| File | Signature | Stub behavior | Owner |
|---|---|---|---|
| `files/service_folders.py` | `async def resolve_target_folder(db, ctx, *, project_id: UUID, folder_id: UUID \| None) -> UUID \| None` | `None` returns `None`; any id raises `NotFoundError("Folder not found.")` | S1-012 |
| `files/sharing.py` | `class Audience(StrEnum): CLIENT="client"; SUB="sub"`; `def visible_to_audience(audience: Audience) -> ColumnElement[bool]` (predicate on `ProjectFile`); `def is_visible(file_flag: bool, ancestor_flags: Sequence[bool]) -> bool` | own flag only: `ProjectFile.visible_to_client` / `visible_to_subs` (the correct rule while no folders exist); `is_visible` = `file_flag and all(ancestor_flags)` | S1-012 |
| `files/service_media.py` | `async def after_upload_committed(db, ctx, file_id: UUID) -> None`; `def media_for(rows: Sequence[ProjectFile]) -> dict[UUID, FileMediaOut]` | no-op; returns `FileMediaOut(status=row.media_status, thumbnail_url=None, photo_date=row.photo_date)` | S1-013 |
| `files/router_folders.py`, `files/router_media.py` | `router = APIRouter()` (from S1-001) | empty | S1-012, S1-013 |
| `tests/tenancy/sections/files_folders.py`, `files_media.py` | | not created here | S1-012, S1-013 |

Rules: S1-012 may edit `files/models.py` (add `FileFolder`, FK) and must not touch `service_media.py`; S1-013 must not touch `models.py` (all its columns exist) or `sharing.py`. Neither edits `service.py`, `schemas.py` or `router.py`; new endpoints go in their own router file, new schemas in `schemas_folders.py` / `schemas_media.py`.

**Frontend (`frontend/src/features/files/`):**

| File | Created by S1-011 as | Then owned by | Contract |
|---|---|---|---|
| `FilesTab.tsx` | full component | S1-011 (frozen) | wraps content in `UploadQueueProvider` and `FileOpenerProvider`; toolbar (Upload, search, kind filter, List/Photos toggle shown only if `PHOTOS_VIEW_ENABLED`); renders `<FolderNav projectId folderId/>` then `FileList` or `<PhotosView projectId folderId/>` |
| `filesSearch.ts` | full | S1-011 | route search schema (Zod): `{folder?: uuid, view?: "list" \| "photos", q?: string, kind?: FileKind}`; `useFilesSearch()` / `useSetFilesSearch()`. Folder and view live in the URL so S1-012 and S1-013 never pass props through `FilesTab` |
| `FileList.tsx`, `FileRow.tsx`, `FileCard.tsx` (mobile) | full | S1-011 (frozen) | row = `<FileThumb file size="row"/>`, name, `formatBytes(size)`, uploader, date, `<FileBadges file/>`, `<FileRowMenu file/>`; click/Enter on the row calls `useFileOpener().open(file, siblings)` where `siblings` = files in the current list; desktop rows are `draggable` with `dataTransfer.setData("application/x-bm-file-id", file.id)` |
| `FileRowMenu.tsx` | full | S1-011 (frozen) | items Open, Download, Rename, Remove (confirm), then `<FileRowMenuExtras file/>` |
| `folders/FolderNav.tsx` | stub returning `null` | S1-012 | props `{projectId: string; folderId: string \| undefined}` |
| `folders/FileRowMenuExtras.tsx` | stub returning `null` | S1-012 | props `{file: FileOut}`; renders `DropdownMenuItem`s |
| `sharing/FileBadges.tsx` | stub returning `null` | S1-012 | props `{file: FileOut}` |
| `media/FileThumb.tsx` | type icon by `kind`/`extension` | S1-013 | props `{file: FileOut; size: "row" \| "grid"}` |
| `media/FileOpenerProvider.tsx` | provider whose `open(file)` fetches `download-link?inline=true` and opens it in a new tab | S1-013 | exports `FileOpenerProvider` and `useFileOpener(): {open(file: FileOut, siblings?: readonly FileOut[]): void}` |
| `media/PhotosView.tsx` | `export const PHOTOS_VIEW_ENABLED = false`; component returns `null` | S1-013 | props `{projectId; folderId}` |
| `upload/UploadQueueProvider.tsx` | full | S1-011 | `useUploadQueue(): {enqueue(files: File[], opts: {projectId; folderId?: string}): void; items}`; S1-013's camera button calls `enqueue` |

Query keys: files list `["org", orgId, "projects", projectId, "files", search]`; single file `["org", orgId, "files", fileId]`. Mutations invalidate `["org", orgId, "projects", projectId, "files"]`.

### Frontend (this ticket's behavior)
- `routes/_builder/projects/$projectId/files.tsx` gets `validateSearch` from `filesSearch.ts`.
- **Upload flow (AC1–AC3, AC11):** client-side checks first (same allowlist/limits in `files/types.ts`, message naming file and limit); one `POST …/files/uploads` per batch (with `folder` from the URL); then up to 3 parallel PUTs; each PUT through `upload/putToStorage.ts` using `XMLHttpRequest` (for `upload.onprogress`) to the presigned URL with exactly the returned headers. This is a direct storage call, not an `/api` call, so CLAUDE.md rule 5 is respected; it's the only XHR in the app. Then `POST /files/{id}/complete`. Per-file states: queued, uploading (%), finishing, done, failed ("Upload failed" + Retry, which starts a new intent for that file only). `beforeunload` warning while uploads run. The queue lives in `FilesTab`, so uploads continue while scrolling.
- **Inputs:** desktop drop zone over the list (ignores drags carrying `application/x-bm-file-id`); "Upload" opens a menu: "Choose files" (`<input type=file multiple>`) and, on touch devices, "Take photo" (`accept="image/*" capture="environment"`) and "Choose from library" (`accept="image/*"`, no `capture`). The Upload button is fixed at the bottom-right below `md` (thumb reach, 56 px).
- **List (AC4):** desktop TanStack Table; mobile `FileCard`s; search (debounced 300 ms), kind filter (Documents, Images, Other); "Load more" via `useInfiniteQuery`. Names are rendered as text (React escaping), truncated with CSS and full name in `title`.
- **Open/Download (AC5):** Download fetches `download-link` and assigns `window.location.href` to it (attachment disposition); Open uses the opener provider.
- **Rename/Remove (AC6):** dialog; remove asks "Remove <name>? You can ask support to recover it." with confirm.
- **Empty (AC12):** `EmptyState` "No files yet. Upload plans, permits or photos." with the Upload button; when `folder` is set: "This folder is empty".
- `lib/format.ts` `formatBytes(n)`.

### Infrastructure (backend-dev)
- `docker-compose.yml`: `MINIO_API_CORS_ALLOW_ORIGIN=http://localhost:${WEB_PORT:-5173},http://web:5173`.
- Test settings: `S3_PUBLIC_ENDPOINT_URL=http://minio:9000` inside the test run, so tests can PUT to presigned URLs from the `api` container; `api` test runs depend on `minio` healthy and `minio-init`.
- e2e (frontend-dev, `e2e/playwright.config.ts`): Chromium `launchOptions.args: ["--host-resolver-rules=MAP localhost minio"]` so the browser in the Playwright container reaches the presigned `localhost:9000` URL with the signed Host header intact.
- Deployed environments (human, S0-001/S0-011 follow-up): R2 bucket CORS rule allowing `PUT, GET, HEAD` with header `content-type` from the production, staging and preview origins. The S0-011 CSP already allows `https://*.r2.cloudflarestorage.com` in `connect-src` and `img-src`.

### Security and tenancy
- Project access and org come from `require_visible_project(ctx)`; file lookups filter `organization_id = ctx.org` and the visible-project predicate; foreign ids give 404.
- Keys are server-built from ids; the browser never names a key. Upload URLs are signed for one key, one content type, 15 minutes; size is verified server-side on complete. Download links last 5 minutes and are issued only after the same visibility check.
- Allowlist by extension plus declared-type family; no SVG/HTML; inline display only for PDF and safe images, everything else as an attachment.
- New files default to not shared with clients or subs; no endpoint here changes the flags.

### Tests to write (`backend/tests/files/`, real MinIO)
| AC | Tests |
|---|---|
| AC1 | `test_upload_flow.py::test_intent_put_complete_lists` (httpx PUT to presigned URL, complete, appears in list) |
| AC2 | `::test_pending_not_listed_or_gettable`, `::test_complete_without_object_409`, `::test_failed_file_does_not_affect_others` |
| AC3 | `test_upload_validation.py`: 21 files, 100 MB + 1, `.exe`, `.svg`, `.js`, declared `application/x-msdownload` for `.pdf`, HEIC with empty declared type OK; `::test_size_mismatch_on_complete_deletes_object` |
| AC4 | `test_list_files.py`: newest first, search, kind filter, cursor, 255-char and unicode names; FE `FileList.test.tsx` |
| AC5 | `test_download.py::test_link_short_lived_and_disposition` (parse `X-Amz-Expires` ≤ 300; `response-content-disposition` contains `filename*`); `::test_html_never_inline` |
| AC6 | `::test_rename_keeps_object`, `::test_remove_soft_deletes_object_kept` |
| AC7 | `::test_same_name_both_kept` |
| AC8 | `test_files_access.py`: each builder role OK on visible projects; Field on non-team project 404; Client/Sub 403; new file flags false |
| AC9 | registry `sections/files_core.py`: resource `project_file` (get `GET /api/v1/files/{id}`, list `GET /api/v1/projects/{project_id}/files` via `RecordRef`, update PATCH `{"name": "x.pdf"}`, delete, `actions` = `GET /api/v1/files/{id}/download-link` and `POST /api/v1/files/{id}/complete` (idempotent on a ready file, so the positive control passes)); `ScopedRoute` for the uploads POST with proofs in `test_files_isolation.py` (`::test_upload_intent_foreign_project_404`), plus `::test_download_link_never_issued_cross_org` (body has no URL); `::test_storage_key_has_org_and_project` |
| AC10 | `test_files_interface.py` (`get_file`, `get_files`, `get_download_link`) |
| AC11 | e2e `e2e/tests/files-upload.spec.ts` (mobile-chromium project: upload a ~3 MB JPEG fixture via the file chooser, appears in list); manual phone check recorded |
| AC12 | FE empty state test |
| AC13 | `::test_storage_usage_excludes_removed_and_pending` |

### Risks and open questions
- **Abandoned uploads** leave `pending` rows and maybe objects (not counted in usage). Follow-up: a daily cron deleting pending rows/objects older than 24 h (needs a `vercel.json` cron entry; propose for Sprint 2).
- **R2 CORS for preview URLs:** preview origins change per deployment; the human must confirm R2 accepts a wildcard origin rule for `*.vercel.app` (or test uploads on staging only).
- **Bundle size:** boto3/botocore is large; S0-011's size check must be re-run after this ticket.
- Single PUT up to 100 MB on a weak phone connection can fail; Retry restarts the file. Multipart upload is a later improvement.

### Work split and order
1. backend-dev: storage adapter, migration, types, service, hooks (stubs), router, compose/test settings, registry section, tests.
2. frontend-dev: `make gen-api`; Files tab, upload queue, list, menu, stubs for the S1-012/S1-013 slots, e2e config + spec, tests.

**Parallel with:** S1-002..S1-007, S1-009, S1-010, S1-014. Start once S1-008's interface is fixed (it is, above in S1-008); merge after S1-008. S1-012 and S1-013 start after this merges.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev, 2026-12-12).** Built as designed on S1-001's head; not committed (worktree `C:\Code\hb-wt\S1-011`).

- **Storage adapter** `app/core/storage.py` (new): `PresignedUpload`, `ObjectInfo`, `presign_put`, `presign_get`, `head_object`, `download_to_temp`, `put_object`, `delete_object`, plus `content_disposition`, `INLINE_SAFE_TYPES`, `StorageUnavailableError` (503 `storage_unavailable`) and `ObjectTooLargeError`. Two `lru_cache`d boto3 clients (internal for network calls, public only for presigning), each from its own `boto3.session.Session` under a lock (the default session isn't thread-safe and calls run in `asyncio.to_thread`). Config as designed (s3v4, path style, checksums `when_required`) plus short timeouts and 3 standard retries. Botocore errors become a 503 in the envelope; the log line carries only the operation and error code.
- **Settings** (`core/config.py`): `s3_endpoint_url`, `s3_public_endpoint_url` (both required, http(s), trailing `/` stripped), `s3_region` (default `auto`), `s3_bucket`, `s3_access_key_id`, `s3_secret_access_key` (required, `repr=False`), `file_upload_url_ttl_seconds` (900, bounded 60..3600), `file_link_ttl_seconds` (300, bounded 30..900, so links can't be configured to last hours). `.env.example` documents the two TTLs.
- **boto3** moved from the dev group to runtime dependencies (`>=1.36`, for the checksum settings); `uv.lock` refreshed with `uv lock` in the tools container (locked version unchanged, 1.44.23).
- **Allowlist** `files/types.py`: the design's extensions, a canonical type and kind per extension, and the declared types accepted per extension (`image/*` for images; the Office families; `application/vnd.ms-excel` also for `.csv`, which is what Windows reports; the common DWG and ZIP variants). Empty and `application/octet-stream` are always accepted; `image/svg+xml`, `text/html` and `application/xhtml+xml` never are. `clean_name` does NFC, drops control (`Cc`), surrogate (`Cs`) and bidi-control characters, replaces `/` and `\` with `_`, trims.
- **Model and migration** `project_files` exactly as designed (all S1-012/S1-013 columns, the four indexes; the trigram index is declared with `postgresql_ops` so `alembic check` compares it cleanly). Extra CHECK `ready_uploaded_at` (`status = 'pending' OR uploaded_at IS NOT NULL`). Migration `20261212_d4c8e2f6a1b3_project_files.py`; `alembic check` reports no drift.
- **Service** (`files/service.py`): every function from the design with its signature; each calls `ctx.require(FILES_MANAGE)` and checks the project through `projects.service.require_visible_project` (for a file: load by `id` + `organization_id`, then the project check; a project that is invisible, archived or foreign makes the **file** "File not found."). `complete_upload` locks the row (`FOR UPDATE`), so concurrent completes mark it ready and run the media hook once. Wrong-size objects are deleted and the row soft-removed (422 `upload_size_mismatch`); a missing object is 409 `upload_incomplete`; completing a ready file returns it; someone else's pending upload is 404. `list_files` follows the design's folder/q rules, escapes `%`, `_` and `\` in the search, and pages on `(uploaded_at, id)` with the cursor used only as a sort bound. `get_files` returns visible files in the given order (deduplicated; unknown/foreign/pending/invisible ids are left out; more than 500 ids is a 422). Uploader names come from `orgs.service.get_display_names` ("Former teammate" when none). `download_name` appends `.ext` unless the name already ends with it (case-insensitive).
- **Hooks (stubs, as designed):** `service_folders.resolve_target_folder`, `sharing.Audience` / `visible_to_audience` / `is_visible`, `service_media.after_upload_committed` / `media_for`.
- **Router**: the seven endpoints of the design (operation ids `files_create_uploads`, `files_complete_upload`, `files_list_files`, `files_get_file`, `files_get_download_link`, `files_rename_file`, `files_remove_file`), all `require_permission(FILES_MANAGE)`; 409 and 503 are documented in OpenAPI.
- **Compose / CI**: `api` now depends on `minio` (healthy) and `minio-init` (completed), so every `docker compose run api ...` (tests, lint, migrations) has the bucket. MinIO CORS allows `http://localhost:${WEB_PORT}`, `http://web:5173` and `http://web-e2e:5173`. The MinIO image's busybox now comes from `public.ecr.aws/docker/library` (Docker Hub rate limits, as in #12). Every CI job that runs the `api` service now also builds `minio` (bake target), because compose starts it as a dependency. `tests/conftest.py` sets `S3_PUBLIC_ENDPOINT_URL` to the internal MinIO address so tests can PUT/GET the presigned URLs from inside the container.
- **Tenancy registry**: `tests/tenancy/sections/files_core.py`: resource `project_file` (service get/update/delete and actions download link, complete, `get_files`; API list via `RecordRef(project_id)`, get, update, delete, actions `GET …/download-link` and `POST …/complete`), and the `ScopedRoute` for the uploads POST with its proof.

**Deviations**
1. **S1-008 stub (temporary).** S1-008 isn't in this branch, so these files carry a minimal stand-in, each marked `# S1-008 provides this; replaced at merge`: `app/modules/projects/models.py` (`Project`, `ProjectTeamMember`, only the columns used, S1-008 names/types), `app/modules/projects/schemas.py` (`ProjectRef`), `app/modules/projects/service.py` (`require_visible_project`, `visible_projects_clause`, S1-008's visibility rule), migration `20261212_b7e3f1a2c9d4_s1011_stub_projects.py` (revises `60fe6178a92d`) and registry section `tests/tenancy/sections/projects_stub_s1011.py`. At merge: drop all five, take S1-008's versions, and point `d4c8e2f6a1b3`'s `down_revision` at S1-008's projects migration (it currently revises the stub). `tests/files/helpers.py::make_project` writes `Project`/`ProjectTeamMember` rows with S1-008's column names (organization_id, number, name, created_by_user_id, deleted_at; team rows organization_id, project_id, user_id), so it keeps working on S1-008's models.
2. **The upload length is signed too.** `presign_put` takes an extra keyword `content_length`; the service passes the declared size, so storage refuses a body of any other size (checked against MinIO: SignedHeaders `content-length;content-type;host`). The browser sets Content-Length itself, so the returned `headers` stay `{"Content-Type": …}`. The size check on complete remains as designed.
3. **100 MB and 20-file limits are checked in the service**, not in the schema, so the 422 can name the file ("site-photos.zip is larger than 100 MB.") as AC3 asks. The schema keeps `size_bytes` a strict integer 1..2^53 and caps `files` at 200 entries (request size only).
4. **Shared files touched (minimal):** `app/core/config.py` (settings), `tests/conftest.py` (one env line), `docker-compose.yml`, `.github/workflows/ci.yml`, `.env.example`, `pyproject.toml`/`uv.lock`. `app/core/storage.py` is new.

**Follow-ups / for the human**
- Deployed environments need all `S3_*` variables (R2) before this merges: the settings are required, so a preview without them won't start. Plus the R2 CORS rule from the design.
- Abandoned `pending` rows/objects: cleanup cron proposed for Sprint 2 (design risk). Within the 15-minute window the uploader can PUT again to the same key, but only a body of the signed length and type.

**Frontend (frontend-dev, 2026-12-12).** Built on head `d789826` (S1-011 backend over S1-008's projects backend); not committed. Client regenerated with `npm run gen:api` (adds the projects and files operations; `check:api` up to date).

- **Files tab** (`features/files/FilesTab.tsx`, replaces the S1-001 placeholder): h2 "Files", Upload button, toolbar, upload panel, `<FolderNav/>`, then `FileList` (or `<PhotosView/>` once S1-013 turns `PHOTOS_VIEW_ENABLED` on). Wrapped in `UploadQueueProvider` (keyed by organization) and `FileOpenerProvider`. A role without `files.manage` sees "You don't have access to project files." and no requests are made.
- **URL search** (`filesSearch.ts`): `{folder?: uuid, view?: "list"|"photos", q?: string, kind?: FileKind}`, each field validated on its own and dropped when bad; `useFilesSearch()` / `useSetFilesSearch()` (replace history). The route got `validateSearch`.
- **Upload flow** (AC1–AC3, AC7, AC11): `types.ts` mirrors the backend allowlist, size, batch and name rules and the declared-type check, with the backend's wording (naming the file and the limit). `upload/uploadEngine.ts` (no React, unit-tested) runs the queue: bad files are refused on screen and the rest of the batch still uploads; more than 20 files refuses the whole pick before any request; one `files_create_uploads` per batch (with `folder` from the URL); at most 3 PUTs at a time; then `files_complete_upload`. A file is "Uploaded" only after the PUT returned 2xx **and** complete succeeded; any failure marks that file alone "Upload failed" with a plain reason and Retry, which requests a new intent for that file only. A server 422 marks the named files (by `details[].field` index) with our wording, never the server's text. Per-file states: Waiting, Uploading n% (progress bar, `role=progressbar`), Finishing, Uploaded, Upload failed, Can't upload; Cancel/Dismiss per row, Clear finished, an `aria-live` summary. Stale async results are ignored through a per-file attempt counter; Retry only acts on a failed file (no double start).
- **The direct PUT** (`upload/putToStorage.ts`): the only non-generated request; `XMLHttpRequest` for `upload.onprogress`, PUT of the raw `File` to `upload.url` with exactly `upload.headers` (Content-Length/Host are never set by us). Success is decided by status 2xx; network error, abort, non-2xx and a 60 s stall are `StorageUploadError`s whose messages never contain the signed URL.
- **Leaving while uploading:** TanStack Router `useBlocker` asks before in-app navigation to another path (search/filter changes don't ask) and enables the `beforeunload` prompt only while files upload; unmounting the tab aborts running PUTs.
- **Inputs** (`upload/UploadInputs.tsx`, `UploadButton.tsx`): three hidden inputs rendered once (any allowed file with `accept` = allowlist, camera `accept="image/*" capture="environment"`, library `accept="image/*"` multiple). With a mouse "Upload" opens the picker; on a touch screen (`(pointer: coarse)`) it opens a menu: Take photo, Choose from library, Choose files. Below `md` the button is fixed bottom-right (56 px, safe-area aware) and the tab has bottom padding so it never covers the last card. Desktop drag and drop (`upload/DropZone.tsx`) over the tab with a "Drop files to upload" overlay; drags carrying `application/x-bm-file-id` are ignored.
- **List** (AC4, AC12): `useInfiniteQuery` over `files_list_files` (50 per page, "Load more files"), key `["org", orgId, "projects", projectId, "files", filters]`; uploads, rename and remove invalidate `["org", orgId, "projects", projectId, "files"]`. Desktop (`md`+) table: Name (type icon + name), Size, Uploaded by, Uploaded (date and time in the organization's zone), actions; rows are `draggable` with the file id. Phone: `FileCard`s whose whole card opens the file. Names render as text, truncated with the full name in `title`. States: loading skeleton, error with Try again, 404 "This project doesn't exist or you don't have access to it.", empty "No files yet. Upload plans, permits or photos." with an Upload button, "This folder is empty" when a folder is set, "No files match your search." with Clear search. Search is debounced 300 ms; type filter Documents/Images/Other.
- **Open/Download** (AC5): Download fetches `download-link` (`inline=false`) and assigns the location (attachment, page stays). Open (row click/Enter, card tap or menu) opens an empty tab inside the click (popup blockers), then points it at the `inline=true` link, or closes it and shows a toast on failure. Both live in `browser.ts` so tests can replace them.
- **Rename/Remove** (AC6): `RenameFileDialog` (React Hook Form + Zod, the server's messages "A file needs a name." / "The name is longer than 255 characters."); `RemoveFileDialog` asks "Remove <name>? You can ask support to recover it." and stays open with a plain error until the server confirms. Hidden without `files.manage`.
- **Extension points** created as designed: `folders/FolderNav.tsx`, `folders/FileRowMenuExtras.tsx`, `sharing/FileBadges.tsx` (stubs returning `null`), `media/FileThumb.tsx` (type icon by kind/extension), `media/FileOpenerProvider.tsx`, `media/PhotosView.tsx` (`PHOTOS_VIEW_ENABLED = false`), `upload/UploadQueueProvider.tsx`.
- **Shared helpers:** `lib/format.ts` (`formatBytes`, `formatDateTime`), `lib/useMediaQuery.ts` (`DESKTOP_QUERY`, `TOUCH_QUERY`).
- **e2e:** `e2e/playwright.config.ts` adds `--host-resolver-rules=MAP <S3_PUBLIC_ENDPOINT_URL host:port> minio:9000` to both projects, so the browser in the Playwright container reaches MinIO with the signed Host header intact (default `localhost:9000`, the `.env.example` value). New `e2e/tests/project-files.spec.ts`. `e2e/tests/sprint1-shell.spec.ts` no longer expects the Files placeholder.

**Deviations**
1. **Hooks live beside their providers**, not in the provider files: `useUploadQueue()` in `upload/uploadQueue.ts`, `useFileOpener()` in `media/fileOpener.ts` (the lint rule `react-refresh/only-export-components` forbids exporting hooks from component files). Contracts are unchanged; S1-012/S1-013 import from those modules. `useUploadQueue()` returns more than `{enqueue, items}` (retry, cancel, dismiss, clearFinished, batchError, busy).
2. **No TanStack Table** for the desktop list: the shadcn `Table` primitives render the five fixed columns (sorting is the server's, no column features needed), which avoids a new dependency and a `package-lock.json` conflict with the parallel S1-008 frontend build. Easy to swap later if a list needs sorting or column controls.
3. **e2e spec name:** `project-files.spec.ts` (as the orchestrator asked) instead of the design's `files-upload.spec.ts`; it covers the design's AC11 case (a ~3 MB JPEG on the 375 px touch project) plus a PDF upload and download on both projects. The project is created through the API with the browser's session (S1-008's projects UI is in another worktree).
4. **`projectFrame.test.tsx`** (S1-001): its fetch stub now answers the files list with an empty page, and one test title says "Files tab" instead of "placeholder" (minimal edit; the S1-008 frontend may touch the Overview half of this file).

**Follow-ups / for the human or backend-dev**
- The `playwright` service doesn't receive `S3_PUBLIC_ENDPOINT_URL`, so a worktree with shifted ports must pass it (`docker compose --profile e2e run --rm -e S3_PUBLIC_ENDPOINT_URL=http://localhost:9400 playwright`). Suggest backend-dev adds `S3_PUBLIC_ENDPOINT_URL: ${S3_PUBLIC_ENDPOINT_URL:-http://localhost:9000}` to the `playwright` service environment; CI with default ports works as is.
- This worktree's dev database was at head `d4c8e2f6a1b3` but still had the old S1-011 stub `projects` schema (no `project_number_sequences`, so `POST /projects` was 500). The three empty tables (`projects`, `project_team_members`, `project_files`, 0 rows) were dropped, the version set to `60fe6178a92d` and `alembic upgrade head` re-run; `alembic check` is clean. Other worktrees that ran the stub migration need the same.
- Manual phone check (real device camera) not done here: no device or browser available to this agent. The 375 px touch Playwright project covers layout, overflow, the touch menu and a 3 MB photo upload.

**Rebase onto S1-008 (orchestrator agent, 2026-12-12).** The three S1-011 commits were rebased from the old S1-008 backend commit `20fd9d4` onto S1-008's PR #17 head (`9089635`), then, when S1-008 moved, onto `ticket/S1-008-projects-core-v2` (`b0c494b`, on main `6d5a30a` with S1-002 contacts). Not pushed.

- **Conflicts (first rebase):** `lib/useMediaQuery.ts` (one implementation: S1-008's hook and `DESKTOP_QUERY`, plus S1-011's `TOUCH_QUERY`); `projectFrame.test.tsx` (S1-008's `stubProject()` now also answers `GET …/files` with an empty page; the Files test is titled "Files tab"); `e2e/tests/sprint1-shell.spec.ts` (S1-008's version: its project rows and S1-011's Files row are both gone); `api/schema.d.ts` (S1-008's, then regenerated with `npm run gen:api`; `check:api` up to date). `package.json`/lock and `routeTree.gen.ts` merged cleanly (S1-011 changes neither). The second rebase onto v2 had no conflicts; regenerating the client produced no diff.
- **Alembic:** `d4c8e2f6a1b3` revises `195284c450dc`, which now revises contacts `c0a7a1c70001`; one head. This worktree's dev DB was at `d4c8e2f6a1b3` without the contacts table; its project rows were e2e data, so instead of dropping them it was stamped to `60fe6178a92d`, upgraded to `c0a7a1c70001`, stamped to head; `alembic check` is clean.
- **Post-rebase fixes:** `FilesTab.test.tsx` looks up the list request by route (the frame now loads the project first); `tests/files/helpers.py::make_project` docstring no longer mentions the removed stub (its columns already match S1-008's model).
- **e2e timing investigation (`signup-create-org.spec.ts` and the other sign-up flows timing out at 5 s with many workers):** every `/api` call through the Vite dev server took about 250–330 ms (2 ms direct to the API), and parallel calls queued: 8 parallel `/api/health` took 1.7 s. Cause: Vite's proxy opens a new socket per request and resolves `api` with `getaddrinfo` on libuv's 4-thread pool, which the polling watcher (`WATCH_POLLING=true`, Windows bind mounts) keeps busy. With polling off, 8 parallel took 62 ms. Fix in `vite.config.ts`: a keep-alive `http.Agent` for the `/api` proxy. Proxied calls now take about 25 ms once a socket exists, and the app's `me`/`csrf`/`refresh` boot calls take ms instead of 1–2 s each. The remaining failures at 10 workers come from a cold, shared host: on-demand Vite transforms of route chunks (0.4–1.2 s per module under load, with other worktree stacks running pytest) on each `page.goto`. The pages render, but only after the 5 s waits. With `--workers=1` the full suite passes 10/10. The test waits were not raised, so real failures stay visible. CI runs on Linux ext4, where polling stats are cheap.

**Review round 1 fixes (backend-dev, 2026-12-12).** Against [docs/reviews/S1-011-review-1.md](../reviews/S1-011-review-1.md).
- **B1 (fixed):** `backend/app/modules/files/service.py::_decode_list_cursor` now accepts only the exact shapes the server writes: a string timestamp matching `YYYY-MM-DDTHH:MM:SS[.ffffff]+00:00` (ASCII digits) and a canonical lower-case UUID string. Parsing and the conversion to UTC happen inside the `try`, which catches `ValueError` and `OverflowError`, so `["0001-01-01T00:00:00+14:00", id]` and `["9999-12-31T23:59:59-14:00", id]` are now 422 `invalid_cursor` instead of 500. Other offsets, `Z`, naive and date-only values, ISO week dates, invalid dates, non-ASCII digits, `{uuid}`/`urn:uuid:`/upper-case ids, ints, null, bools, `NaN`, `1e999`, huge ints and wrong arity are all 422 `invalid_cursor`. `projects.service._cursor_datetime` is private to the projects module (the layering rule forbids importing it), so files keeps a local, stricter equivalent; the shared `core/pagination.py` helper stays a follow-up (A9).
- **A2 (fixed):** `backend/app/core/config.py::_check_s3_endpoint` refuses non-`https://` `S3_ENDPOINT_URL` and `S3_PUBLIC_ENDPOINT_URL` unless `APP_ENV` is `local` or `test`. The deployed-environment fixtures in `tests/test_settings.py` and `tests/auth/oidc/test_oidc_config.py` now set https R2-style endpoints (they had inherited the container's `http://minio:9000`, as a real deployment never would).
- **A5 (fixed):** `backend/app/modules/files/types.py::clean_name` always drops U+200B, U+2060 and U+FEFF; U+200C/U+200D (ZWNJ/ZWJ) are dropped at either end of the name but kept between characters, because Persian, Indic and emoji names need them (deviation from "strip all five", kept to the smallest change that still stops a name from looking empty). A name that becomes blank is 422 `name_invalid` on upload and rename; `"​.pdf"` becomes `.pdf`, which has no name before the dot and is 422 `file_type_not_allowed`.
- **A8 (fixed):** `frontend/vite.config.ts` keep-alive agent now has `timeout: 4_000`, so idle sockets are dropped before uvicorn's 5 s keep-alive close (Node's agent destroys only *free* sockets on timeout; in-flight requests aren't cut). Dev and `vite preview` only.
- **A7 (follow-up, frontend-dev):** not changed here: the fix is in `frontend/src/features/files/upload/uploadEngine.ts` (application code, outside backend-dev's files). Suggested fix: hide Cancel while an entry is `finishing`, or invalidate the files list when an in-flight `complete` settles after cancel.
- **Documented follow-ups (not fixed in this ticket):**
  - **A1 (merge/deploy precondition):** deployment is deferred to **S0-011**, which must set all six `S3_*` variables (https R2 endpoints, now enforced by A2) and the R2 CORS rule in every deployed environment (preview, staging, production) before this code is deployed; without them the API fails at startup.
  - **A3:** a presigned PUT stays valid for its TTL after `complete`, so the uploader could replace a ready file's bytes (same type and length). Follow-up: record the `ETag` from `head_object` on complete (S1-013 can compare it) or shorten `FILE_UPLOAD_URL_TTL_SECONDS`.
  - **A4:** `complete_upload` holds the row lock across `head_object`/`delete_object`. Follow-up: lower `max_attempts` for that call, or replace the lock with a conditional `UPDATE … WHERE status='pending'`.
  - **A6 (frontend):** tickets for a whole batch are requested up front; on slow uplinks later files can hit the 15-minute expiry. Follow-up: request tickets per file just before its PUT, or re-request automatically on 403 after `expires_at`.
  - **A9:** add `decode_datetime_cursor()` to `core/pagination.py` in the next ticket that owns core, and use it in projects and files.
  - **A10:** no per-user limit on `create_uploads`, and pending objects aren't counted in AC13 usage. Follow-up: the Sprint 2 pending-upload cleanup cron must be ticketed, and Sprint 6 quotas must count pending bytes (or run after the cron).
  - **A11:** the real-phone camera check (AC11) is a manual check for the human before the phase gate.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (backend-dev, 2026-12-12), all in Docker from the worktree (compose project `hb-s1011`, real MinIO):**
- `ruff check .`: all checks passed. `ruff format --check .`: 198 files already formatted.
- `mypy app`: no issues in 93 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 14 source files.
- `pytest` (full): **1011 passed, 0 skipped** (before: 853 passed, 1 skipped; the skipped empty action parametrization now runs with this ticket's actions).
- Tenancy: 12 `project_file-*` cases pass (get/update/delete service and API, list API, 3 service actions, 2 API actions); coverage tests pass with `project_files`, the new routes and the uploads `ScopedRoute`.
- Race: `test_concurrent_completes_mark_ready_once` repeated 10 times: 10 passed.
- Alembic: single head `d4c8e2f6a1b3`; on the dev DB `upgrade head`, `downgrade -1` twice (to `60fe6178a92d`), `upgrade head`, then `alembic check`: "No new upgrade operations detected". `test_migrations.py` (base to head round trip) passes.

| AC | Tests (`backend/tests/files/` unless noted) |
|---|---|
| AC1 | `test_upload_flow.py::test_intent_put_complete_lists`, `::test_upload_ticket_shape` |
| AC2 | `::test_pending_not_listed_or_gettable`, `::test_complete_without_object_409`, `::test_failed_file_does_not_affect_others`, `::test_retry_is_a_new_intent`, `::test_complete_is_idempotent`, `::test_concurrent_completes_mark_ready_once`, `::test_storage_outage_on_complete_is_503` |
| AC3 | `test_upload_validation.py` (21 files, 100 MB + 1 and exactly 100 MB, 11 disallowed types incl. exe/svg/js/html, names without a type, declared `application/x-msdownload` for `.pdf`, HEIC with empty/None declared type, 13 allowed type cases, mixed batch creates nothing, bad sizes incl. strings/floats/bools/`1e400`/non-ASCII digits, malformed bodies, names that clean to nothing, lone surrogate 422) and `::test_size_mismatch_on_complete_deletes_object`; `test_upload_flow.py::test_presigned_put_is_bound_to_size_type_and_key` |
| AC4 | `test_list_files.py` (newest first with row facts, pending/removed hidden, search incl. literal `%`/`_`, kind filter, cursor pages with equal timestamps, bad params 422, 255-char and unicode names, unknown project 404) |
| AC5 | `test_download.py::test_link_short_lived_and_disposition` (`X-Amz-Expires` <= 300, `filename*`, fetched bytes and headers), `::test_inline_only_for_pdf_and_safe_images`, `::test_html_never_inline`, `::test_download_name_gets_the_extension`, `::test_never_a_permanent_public_address`, `::test_content_disposition_is_header_safe`; `tests/core/test_storage_adapter.py`, `tests/core/test_storage_settings.py::test_link_lifetimes_are_bounded` |
| AC6 | `test_rename_remove.py::test_rename_keeps_object`, `::test_rename_rejects_bad_names`, `::test_remove_soft_deletes_object_kept` |
| AC7 | `test_upload_flow.py::test_same_name_both_kept` |
| AC8 | `test_files_access.py` (Owner, PM, Office use every route; Field only on team projects, 404 elsewhere; Client and Sub 403 on all 7 routes; services check the permission; new file flags false even if the body tries; archived project hidden; anonymous 401; CSRF required) |
| AC9 | registry `tests/tenancy/sections/files_core.py` (12 isolation cases); `test_files_isolation.py::test_upload_intent_foreign_project_404` (ScopedRoute proof), `::test_download_link_never_issued_cross_org`, `::test_storage_key_has_org_and_project`, `::test_cross_org_ids_are_404_everywhere`; `test_upload_validation.py::test_names_are_cleaned_and_never_reach_the_key` |
| AC10 | `test_files_interface.py::test_get_file`, `::test_get_files_keeps_order_and_skips_invisible`, `::test_get_download_link` |
| AC11, AC12 | frontend (not in this backend pass) |
| AC13 | `test_files_interface.py::test_storage_usage_excludes_removed_and_pending` |

**Frontend (frontend-dev, 2026-12-12), all in Docker from the worktree (`hb-s1011`):**
- `npm test`: **41 files, 427 passed** (before: 35 files, 332 passed; 95 new: `FilesTab.test.tsx` 30, `uploadEngine.test.ts` 16, `putToStorage.test.ts` 11, `types.test.ts` 22, `filesSearch.test.ts` 2, `lib/format.test.ts` 14). `projectFrame.test.tsx` 5 passed after its stub update.
- `npm run lint`: clean (0 warnings). `npm run typecheck`: clean. `npm run format:check`: all files formatted. `npm run check:api`: up to date. e2e `npm run typecheck`: clean.
- Playwright (`rl:local:*` cleared, web up, `-e S3_PUBLIC_ENDPOINT_URL=http://localhost:9400`): `project-files.spec.ts` passed on **desktop-chromium and mobile-chromium in two consecutive full-suite runs** against real MinIO (PDF + 3 MB JPEG uploaded, listed, PDF downloaded with the right name and identical bytes, link carries `X-Amz-Signature` and `X-Amz-Expires` <= 300, no horizontal scroll at 375 px, Upload button >= 44 px). `sprint1-shell.spec.ts` passed on both. `signup-create-org.spec.ts` (unchanged) timed out at its 5 s first-page wait under the 6-worker run on this busy host (several worktree stacks running) and passed on both projects when run alone and in a `--workers=1` full run.

| AC | Frontend tests (`frontend/src/features/files/` unless noted) |
|---|---|
| AC1 | `FilesTab.test.tsx`: "each file goes straight to storage with its own progress, then appears in the list" (intent body, PUT URL and exact headers, 42% progress bar, nothing listed until complete, then listed); "desktop drag and drop uploads the dropped files; a dragged file row is ignored"; `uploadEngine.test.ts` (one intent per batch, at most 3 PUTs); `putToStorage.test.ts` (raw file, exact signed headers only, progress); e2e `project-files.spec.ts` |
| AC2 | `FilesTab.test.tsx`: "a failed file shows Upload failed with Retry; the other file is unaffected; Retry uploads that file only", "when complete fails after the PUT, the file is never shown as uploaded", "an empty-body 503 from the intent request fails the files"; `uploadEngine.test.ts` (failed PUT/complete never done, 403 from storage, retry is a new single-file intent, retry only when failed, cancel, dispose); `putToStorage.test.ts` (non-2xx, network, abort, stall timeout, settles once, URL never in the message) |
| AC3 | `types.test.ts` (allowed types incl. HEIC with empty type, exactly 100 MB vs +1 byte, exe/sh/js/svg/html/bat refused, declared-type mismatch, no extension, empty file, 255-char names); `FilesTab.test.tsx` "a file over 100 MB or of a refused type is rejected before upload, naming the file", "more than 20 files are refused as a batch before upload", "the server's per-file refusal is shown in plain words, never its raw text"; `uploadEngine.test.ts` (bad file refused, rest uploads; server 422 by index) |
| AC4 | `FilesTab.test.tsx`: phone cards (name, size, uploader, date in the org's zone, server order), 255-character name with markup shown as text with `title`, desktop table columns and draggable rows, debounced search and type filter to server and URL, no-match Clear search, Load more with the cursor, error with Try again; `lib/format.test.ts`; `filesSearch.test.ts` |
| AC5 | `FilesTab.test.tsx`: Download uses `inline=false` and hands the link to the browser, 404 link shows a message and downloads nothing, tapping a file opens an `inline=true` link in a new tab, failed open closes the tab; e2e download (name, bytes, signature, expiry <= 300 s) |
| AC6 | `FilesTab.test.tsx`: Rename (validation, PATCH, list refresh, toast), failed rename keeps the dialog with a plain message, Remove asks first then removes, Cancel keeps the file, failed removal says so and never shows success |
| AC7 | `FilesTab.test.tsx` "two files with the same name are both uploaded" |
| AC8 | `FilesTab.test.tsx` "a role without files.manage sees no files and no Upload button" (Field, Office, PM and Owner cases use their default permissions across the suite); server-side 403 for Client/Sub is the backend's |
| AC11 | `FilesTab.test.tsx` "on a phone the Upload button floats within thumb reach and offers camera and library" (fixed, 56 px, `capture="environment"`, library without capture), "a typical 3 MB phone photo uploads and is listed", "asks before leaving the project while files upload" (uploads continue through filter changes); e2e mobile-chromium (375 px, touch menu, 3 MB JPEG, no horizontal scroll, 44 px target). Real-phone camera check: not done (no device available) |
| AC12 | `FilesTab.test.tsx` "an empty project shows the empty state with an Upload button" |

**Review round 1 fixes (backend-dev, 2026-12-12), all in Docker from the worktree (`hb-s1011`):**
- `ruff check .`: all checks passed. `ruff format --check .`: 215 files already formatted. `mypy app`: no issues in 94 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 16 source files.
- `pytest` (full): **1283 passed, 0 failed** (round 1 review: 1233; +50 new cases). A first full run showed 10 failures in `tests/test_settings.py` and `tests/auth/oidc/test_oidc_config.py`: their preview/staging/production fixtures had inherited the container's `http://minio:9000`, which A2 now refuses. The fixtures now set https endpoints, as a deployment must.
- New tests: B1 `tests/files/test_list_files.py::test_unusual_cursors_are_422_invalid_cursor` (29 cursors through the real route, including both review probes `0001-01-01T00:00:00+14:00` and `9999-12-31T23:59:59-14:00`, other offsets, `Z`, naive, date-only, week dates, invalid dates, non-ASCII digits, non-canonical UUIDs, int/null/bool/NaN/`1e999`/300-digit int, wrong arity, empty cursor; each 422 `invalid_cursor`) and `::test_extreme_server_shaped_cursors_are_200` (year 1 and 9999 `+00:00` bounds bind and page correctly). A2 `tests/core/test_storage_settings.py::test_plain_http_endpoint_refused_when_deployed` (both variables × preview/staging/production), `::test_https_endpoints_accepted_when_deployed`, `::test_plain_http_endpoint_allowed_locally`. A5 `tests/files/test_upload_validation.py::test_names_that_clean_to_nothing_are_422` (+4 zero-width/BOM cases), `::test_zero_width_characters_are_dropped` (ZWSP/BOM/WJ dropped, ZWNJ kept inside a Persian name, ZWJ emoji kept, `"​.pdf"` 422), `tests/files/test_rename_remove.py::test_rename_to_zero_width_only_is_422` (3 cases, name unchanged), `::test_rename_drops_zero_width_characters`.
- Web (after the A8 `vite.config.ts` change): `npm test` **54 files, 550 passed**; `npm run lint` clean; `npm run typecheck` clean; `npm run format:check` all formatted; `npm run check:api` up to date (no endpoint or schema changes).
- Playwright `project-files.spec.ts` (`rl:local:*` cleared, `-e S3_PUBLIC_ENDPOINT_URL=http://localhost:9400`, `--workers=1`): the first run, straight after the full pytest run and Vite's restart for the config change, failed once on desktop-chromium (mobile passed; the failure detail was overwritten by the rerun, so the cause wasn't captured). The next three runs all passed: desktop alone 1/1, then the full spec twice in a row, 2/2 each time (desktop and mobile).

---

## Review
*(code-reviewer)*

**Round 1 (code-reviewer, 2026-12-12): CHANGES REQUESTED.** [docs/reviews/S1-011-review-1.md](../reviews/S1-011-review-1.md). 1 blocking, 11 advisory.
- **B1:** `files/service.py:367-378` `_decode_list_cursor` doesn't normalize the cursor timestamp to UTC inside the `try`. Cursors `["0001-01-01T00:00:00+14:00", uuid]` and `["9999-12-31T23:59:59-14:00", uuid]` return **500** instead of 422 (same bug as S1-008 B1). Reuse `projects.service._cursor_datetime`'s pattern and add both cursors to the tests.
- Merge precondition (A1): all `S3_*` variables and the R2 CORS rule must exist in every deployed environment before merge, or the whole API fails to start. This needs the human's confirmation.
- Checks: pytest 1233 passed; ruff, format and mypy clean; web 550 passed, lint, typecheck and check:api clean; Playwright `--workers=1` 10/10; single Alembic head.

**Round 2 (code-reviewer, 2026-12-12): APPROVE.** [docs/reviews/S1-011-review-2.md](../reviews/S1-011-review-2.md). 0 blocking, 4 new advisory.
- **B1 closed:** both round-1 cursors now return 422 `invalid_cursor`, and so do 13 more crafted shapes (leap second, hour 24, a trailing newline, a full-width digit and others). Server-shaped bounds return 200, and a real multi-page walk returns every file once.
- **A2, A5 and A8 closed.** The https check doesn't affect local, test, CI or e2e (`APP_ENV=local`/`test`), and the fixture changes only add https values. Keeping ZWNJ/ZWJ between characters is accepted. A7 (cancel while finishing) can't show a false success or lose data; it stays a frontend UX follow-up. The rebase kept the `SIGNUP_MAX_PER_IP` settings tests intact.
- **New advisories:** other invisible characters (U+3164, U+00AD, U+2061 and others) still allow a name that looks empty; the zero-width sets are literal invisible characters in the source (use `\u` escapes); one storage-settings positive test is loose; a first e2e run had 2 slow-render timeouts in pre-existing specs (rerun 12/12).
- **Still open for the human:** A1, the deploy precondition (all six https `S3_*` variables and the R2 CORS rule in every deployed environment, S0-011), and A11, the real-phone camera check.
- **Checks:** pytest 1547 passed; ruff, format and mypy clean; single Alembic head `d4c8e2f6a1b3` on top of leads; web 618 passed, lint, typecheck and check:api clean; Playwright `--workers=1`: 10/12 on the first run, then 12/12 on the rerun.
