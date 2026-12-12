# S1-011: Project files: direct upload to storage, list and download

| Field | Value |
|---|---|
| Status | approved |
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

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
