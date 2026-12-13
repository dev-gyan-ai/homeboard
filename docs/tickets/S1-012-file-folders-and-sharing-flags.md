# S1-012: File folders and sharing flags (visible to client / visible to subs)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M9 Files and photos |
| Size | M |
| Dependencies | S1-011 |
| Branch | `ticket/S1-012-file-folders-and-sharing-flags` |

---

## User story
As a **project manager**, I want **my project files organized in folders like Plans, Contracts, Permits and Photos, and to choose what clients and subs may see**, so that **documents are easy to find and I never share something by accident**.

## Context
MVP spec M9: "a folder tree (Plans, Contracts, Permits, Photos…) ... and visibility flags per file or folder." Mission principle 5 (shared by choice) and CLAUDE.md rule 7: client- and sub-facing data respects `visible_to_client` and `visible_to_subs`. Client and sub portals arrive in Sprints 5 and 6, but the rule must be correct and tested now so those tickets simply call it. This ticket adds the folder tree, moving files, the two sharing toggles and the shared-listing rule in the files service.

## Acceptance criteria
- [ ] AC1: Given any project, when the user first opens its Files tab, then four default folders exist: Plans, Contracts, Permits, Photos. They are created once per project (opening twice, or two users opening at the same moment, never creates duplicates), and files uploaded earlier appear under "Unfiled" at the top level.
- [ ] AC2: Given the Files tab, when a user with `files.manage` creates a folder (name 1 to 80 characters, unique among siblings, case-insensitive) inside the root or inside another folder up to 3 levels deep, then it appears in the tree. A duplicate name or a fourth level is rejected with a clear message.
- [ ] AC3: Given a folder, when the user renames it, then files stay inside; when the user removes it, then it must be empty (otherwise a message says "Move or remove the files first") and the removal is a soft delete. Default folders can be renamed and removed like any other.
- [ ] AC4: Given a file, when the user moves it to another folder (a "Move to" menu that works with touch, plus drag and drop on desktop), then it appears there after reload. Moving to a folder in a different project, or to a removed folder, is rejected (404). Uploading while a folder is open places the new file in that folder.
- [ ] AC5: Given a file or a folder, when a user with `files.manage` turns on "Share with client" or "Share with subs", then the flag is saved and the item shows a small badge for each flag that is on. Both flags are off by default for every file and folder, including ones created by upload, move or the default set.
- [ ] AC6: Sharing rule, defined in the files service for later portals: a file is visible to a client only if its own `visible_to_client` is on AND every folder above it has `visible_to_client` on; the same rule applies separately to subs with `visible_to_subs`. Turning a folder off hides everything inside it from that audience without changing the flags of the files inside. A unit test covers each combination across nested folders. An unfiled file uses only its own flag.
- [ ] AC7: When a user turns on sharing for a folder, a confirmation shows how many files inside are also marked shared, so the effect is clear. Sharing changes (who, what, on or off) are recorded in the audit log.
- [ ] AC8: A files service function lists, for a project, the files visible to a given audience (client or sub) using the rule in AC6; and a signed download link can only be issued to a client or sub for a file passing that rule (404 otherwise). No client- or sub-facing endpoint is exposed in this ticket; tests call the service directly and prove that a file with the flag off, a file in a folder with the flag off and a removed file are all excluded.
- [ ] AC9: Permissions: Owner, Project Manager, Office, Field (`files.manage`) can manage folders and flags on projects they can see; Client and Sub roles get 403 on all builder endpoints. Budgets, contract values and internal notes are never part of any file listing.
- [ ] AC10: Tenancy: another organization cannot list, create, rename, remove or move into these folders (404). The new folder table is registered in the tenant-isolation registry with get, list, update and delete isolation tests; a file cannot be moved into a folder of another organization or project.
- [ ] AC11: Mobile: the folder tree collapses into a breadcrumb plus a folder list at 375 px, the "Move to" and sharing controls are reachable with 44 px targets, and creating a folder works with the on-screen keyboard.
- [ ] AC12: Empty states: an empty folder shows "This folder is empty"; the breadcrumb always lets the user get back to the top.

## Out of scope
- The client and sub portals that consume the shared listing (Sprints 5 and 6).
- Per-user or per-company permissions, link sharing with an outside address.
- Bulk move and bulk share, folder templates per business type (M1 onboarding).
- Photo gallery (S1-013).

## Dependencies
- **Depends on:** S1-011 (files, Files tab, storage).
- **Blocks:** nothing in S1 (M13 and M14 later).
- **Can be built in parallel with:** S1-013 (it must keep its changes to the folder tree and flags code, while S1-013 owns previews and gallery; they meet only at the file row, so agree the row component's extension points in design), plus the leads track (S1-003 to S1-007) and the projects track (S1-009, S1-010).

---

## Technical approach
*(cto-architect)*

Fills the S1-011 extension points owned by this ticket. **Owns:** `files/models.py` (adds `FileFolder` + FK), `files/service_folders.py`, `files/sharing.py`, `files/schemas_folders.py`, `files/router_folders.py`, `tests/tenancy/sections/files_folders.py`, `frontend/src/features/files/folders/**` and `sharing/**`. **Must not touch:** `service.py`, `schemas.py`, `router.py`, `FilesTab.tsx`, `FileRow.tsx`, `FileRowMenu.tsx`, anything under `media/` (S1-013).

### Data (one add-only migration `…_file_folders`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `file_folders` | `id`, `organization_id UUID NOT NULL FK organizations`, `project_id UUID NOT NULL FK projects`, `parent_id UUID NULL FK file_folders`, `path_ids uuid[] NOT NULL` (ancestor ids then own id; folders never move, so it never changes), `depth smallint NOT NULL CHECK (depth BETWEEN 1 AND 3)`, `name varchar(80) NOT NULL`, `system_key varchar(20) NULL` (`plans`,`contracts`,`permits`,`photos`), `visible_to_client bool NOT NULL default false`, `visible_to_subs bool NOT NULL default false`, `created_by_user_id UUID NULL`, timestamps, `deleted_at NULL` | unique index `(organization_id, project_id, parent_id, lower(name)) NULLS NOT DISTINCT WHERE deleted_at IS NULL` (sibling names, case-insensitive; PG16); unique `(organization_id, project_id, system_key)` (all rows, so a removed default is never recreated); `ix (organization_id, project_id)`; GIN on `path_ids` |
| `project_files` (existing) | add FK `folder_id → file_folders.id` | `NOT VALID` then `VALIDATE` in the same migration (all values are NULL today) |

### Sharing rule (AC6), `files/sharing.py`
```python
class Audience(StrEnum): CLIENT = "client"; SUB = "sub"          # unchanged from S1-011
def is_visible(file_flag: bool, ancestor_flags: Sequence[bool]) -> bool   # file_flag and all(ancestor_flags); unfiled -> ancestor_flags == []
def visible_to_audience(audience: Audience) -> ColumnElement[bool]
def folder_visible_to_audience(audience: Audience) -> ColumnElement[bool]   # same rule for a folder (its own flag and all ancestors)
async def list_files_for_audience(db, ctx, *, project_id: UUID, audience: Audience, folder_id: UUID | None = None) -> list[FileOut]
async def get_download_link_for_audience(db, ctx, *, file_id: UUID, audience: Audience) -> SignedLinkOut   # NotFoundError unless visible
```
`visible_to_audience(CLIENT)` is, in SQL terms, `project_files.visible_to_client AND (project_files.folder_id IS NULL OR NOT EXISTS (SELECT 1 FROM file_folders f JOIN file_folders a ON a.id = ANY(f.path_ids) WHERE f.id = project_files.folder_id AND (a.visible_to_client IS FALSE OR a.deleted_at IS NOT NULL)))`; SUB uses `visible_to_subs`. The audience functions also require `status='ready'`, `deleted_at IS NULL` and `organization_id = ctx.org`. They do **not** check project visibility or portal membership: the portal tickets (M13/M14) call them after checking that the client/sub belongs to the project (documented in the docstring). Turning a folder off hides its subtree without touching file flags. S1-013 uses `visible_to_audience` for photos.

### Backend: folders (`service_folders.py`, `schemas_folders.py`, `router_folders.py`)
```python
async def ensure_default_folders(db, ctx, project_id) -> None   # INSERT 4 rows ... ON CONFLICT (organization_id, project_id, system_key) DO NOTHING
async def list_folders(db, ctx, project_id) -> list[FolderOut]  # calls ensure_default_folders first
async def create_folder(db, ctx, project_id, data: FolderCreate) -> FolderOut
async def update_folder(db, ctx, folder_id, data: FolderUpdate) -> FolderOut      # rename and/or flags
async def remove_folder(db, ctx, folder_id) -> None
async def share_impact(db, ctx, folder_id, audience: Audience) -> ShareImpactOut
async def move_file(db, ctx, file_id, folder_id: UUID | None) -> FileOut
async def set_file_sharing(db, ctx, file_id, data: FileSharingUpdate) -> FileOut
async def resolve_target_folder(db, ctx, *, project_id, folder_id) -> UUID | None  # replaces the S1-011 stub, same signature
```
All require `FILES_MANAGE` and `projects.service.require_visible_project`; file access uses S1-011's `load_visible_file`, output uses `to_file_outs`.
- `FolderOut{id, parent_id, name, depth, is_default: bool, visible_to_client, visible_to_subs, file_count (direct, ready, not removed), child_count}`; `FolderCreate{name: 1..80 trimmed, parent_id: UUID | None}`; `FolderUpdate{name?, visible_to_client?, visible_to_subs?}`; `ShareImpactOut{file_count, shared_file_count}` (whole subtree, via `path_ids @> ARRAY[:id]`); `MoveFileIn{folder_id: UUID | None}`; `FileSharingUpdate{visible_to_client?: bool, visible_to_subs?: bool}`.
- **Defaults (AC1):** names Plans, Contracts, Permits, Photos at the top level, flags off. The unique `system_key` index makes concurrent first opens safe and keeps removed or renamed defaults from coming back. If a user-made top-level folder already has a default's name, that default is skipped (`ON CONFLICT DO NOTHING` also covers the sibling-name index).
- **Create (AC2):** parent must be a live folder in the same project (`SELECT … FOR SHARE`), else 404; `depth = parent.depth + 1`, over 3 gives 422 code `folder_too_deep` ("Folders can be at most 3 levels deep."); sibling-name `IntegrityError` gives 422 code `folder_name_taken` on `body.name`.
- **Remove (AC3):** `SELECT … FOR UPDATE` on the folder; any ready, non-removed file or live child folder gives 422 code `folder_not_empty` ("Move or remove the files first."); else soft delete.
- **Move / upload target (AC4):** `resolve_target_folder` locks the target `FOR SHARE` (so a concurrent remove waits), requires same org, same project, not removed; otherwise `NotFoundError`. `move_file` uses it; `None` moves to Unfiled.
- **Flags and audit (AC5, AC7):** in `update_folder` and `set_file_sharing`, for each flag that actually changes, `audit.service.record(action="files.sharing_changed", entity_type="file"|"folder", entity_id, metadata={"audience": "client"|"sub", "from": bool, "to": bool, "name": …})` in the same transaction.

**Endpoints (tag `files`; handler names prefixed `folders_`):**
| Method, path | Body / query | Response |
|---|---|---|
| `GET /api/v1/projects/{project_id}/folders` | | `list[FolderOut]` (whole tree, flat) |
| `POST /api/v1/projects/{project_id}/folders` | `FolderCreate` | 201 `FolderOut` |
| `GET /api/v1/folders/{id}` | | `FolderOut` |
| `PATCH /api/v1/folders/{id}` | `FolderUpdate` | `FolderOut` |
| `DELETE /api/v1/folders/{id}` | | 204 |
| `GET /api/v1/folders/{id}/share-impact` | `audience` | `ShareImpactOut` |
| `POST /api/v1/files/{id}/move` | `MoveFileIn` | `FileOut` |
| `PATCH /api/v1/files/{id}/sharing` | `FileSharingUpdate` | `FileOut` |
All `require_permission(FILES_MANAGE)`; Client/Sub 403; foreign or invisible 404.

**Tenancy registry (`sections/files_folders.py`):** resource `file_folder` (get, list via `RecordRef(path_params={"project_id"})`, update PATCH `{"name": "Renamed"}`, delete, `actions=(ApiAction("GET /api/v1/folders/{id}/share-impact"),)`; the `audience` query parameter defaults to `client`); a second resource `project_file_sharing` on `project_files` with `actions` for `POST /api/v1/files/{id}/move` (body `{"folder_id": null}`) and `PATCH /api/v1/files/{id}/sharing` (body `{"visible_to_client": true}`); `ScopedRoute` for folder create, with proofs in `tests/files/test_folders_isolation.py`, which also covers "move A's file into B's folder 404" and "move into another project's folder 404".

### Frontend (`features/files/folders/`, `features/files/sharing/`)
- `api.ts`: `useFolders(projectId)` key `["org", orgId, "projects", projectId, "folders"]`; mutations invalidate folders and the files list prefix.
- `FolderNav.tsx` (fills the slot): reads `folder` from `useFilesSearch()`, writes it with `useSetFilesSearch()`.
  - `md` and up: a left tree inside the Files tab (Unfiled/top, then folders, expandable, 3 levels), each folder a drop target for `application/x-bm-file-id` (calls move), plus "New folder".
  - Below `md`: breadcrumb (Files > Plans > Structural; first crumb always returns to the top, AC12) and a list of child folders as 44 px rows above the files.
  - Folder row menu: Rename, Share with client, Share with subs, Remove. Turning sharing **on** first calls `share-impact` and shows "This shares the folder. N of M files inside are marked shared. They are visible once every folder above them is shared too." (AC7); off needs no confirm. Remove errors show the server message.
  - Folder badges ("Client", "Subs") use the same `SharingBadges` component.
- `FileRowMenuExtras.tsx` (fills the slot): "Move to…" opens `MoveToSheet` (bottom sheet, folder tree as 44 px rows, "Unfiled" option), and two checkbox items "Share with client", "Share with subs" (PATCH sharing).
- `sharing/FileBadges.tsx` (fills the slot) and `sharing/SharingBadges.tsx`: small badges for each flag that is on, with `aria-label` "Shared with client" / "Shared with subs".
- `CreateFolderDialog.tsx`: single input, `enterKeyHint="done"`, server errors on the field.
- Uploading while a folder is open already works: S1-011's upload queue sends `folder` from the URL; this ticket's `resolve_target_folder` makes it valid.

### Security and tenancy
- Folder ids are always checked against org and project; files can't be moved across projects or orgs.
- Flags default off at every creation path (DB defaults; no API sets them on create).
- The audience rule is one SQL predicate plus a pure mirror, tested against each other; S1-013 and the portals reuse it, so there is one definition.
- No client/sub endpoint added; file listings carry only `FileOut` (no budget, contract or notes data).

### Tests to write (`backend/tests/files/test_folders*.py`, `test_sharing*.py`)
| AC | Tests |
|---|---|
| AC1 | `::test_defaults_created_once` (two calls), `::test_defaults_concurrent` (two sessions with `asyncio.gather`), `::test_removed_default_not_recreated`, `::test_existing_files_are_unfiled` |
| AC2 | `::test_create_nested_to_depth_3`, `::test_fourth_level_422`, `::test_duplicate_sibling_case_insensitive_422`, `::test_same_name_different_parent_ok`, name length 0/81 |
| AC3 | `::test_rename_keeps_files`, `::test_remove_nonempty_422`, `::test_remove_empty_soft_deletes`, defaults removable |
| AC4 | `::test_move_and_list`, `::test_move_to_other_project_folder_404`, `::test_move_to_removed_folder_404`, `::test_upload_into_folder` |
| AC5 | `::test_flags_default_off_everywhere` (upload, move, default folders, created folders) |
| AC6 | `test_sharing_rule.py`: pure `is_visible` truth table; DB parity test builds every flag combination for a file at depths 0–3 (2^4 cases per audience) and asserts `visible_to_audience` matches `is_visible`; client and sub independent |
| AC7 | `::test_share_impact_counts`, `::test_sharing_audited_only_on_change` |
| AC8 | `test_audience_listing.py`: flag off, folder off, removed file, pending file all excluded; `get_download_link_for_audience` 404 for each |
| AC9 | `test_folders_access.py` role matrix; Client/Sub 403 |
| AC10 | registry isolation + proofs |
| AC11, AC12 | FE `FolderNav.test.tsx` (breadcrumb at mobile width, back to top, child folder rows), `MoveToSheet.test.tsx`, `CreateFolderDialog.test.tsx`; manual 375 px check |

### Risks and open questions
- Moving folders (not only files) is out of scope; `path_ids` relies on that. A later "move folder" ticket must rewrite `path_ids` for the subtree.

### Work split and order
1. backend-dev: migration, model, sharing, folders service, router, registry section, tests. 2. frontend-dev: `make gen-api`, folder nav, menus, badges, dialogs, tests.

**Parallel with:** S1-013 (they meet only at the S1-011 extension points above; if both finish together, merge this one first so S1-013's audience test runs against the folder-aware rule), S1-009, S1-010, S1-014, S1-003..S1-007. Starts after S1-011 is merged.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend.** Migration `e5a1c9d37b20_file_folders` (revises main's real head `8736c4be61d8`, lead activity; the brief named `bf61fe995742`, which is no longer the head). Adds `file_folders` and the `project_files.folder_id` FK (`NOT VALID` then `VALIDATE`). Sibling-name unique index `uq_file_folders_sibling_name` (`lower(name)`, `NULLS NOT DISTINCT`, live rows only) and `uq_file_folders_system_key`. Files: `models.py` (`FileFolder`), `schemas_folders.py`, `service_folders.py`, `router_folders.py`, `sharing.py`, `tests/tenancy/sections/files_folders.py`. Not touched: `service.py`, `schemas.py`, `router.py`, `FilesTab.tsx`, `FileRow.tsx`, `FileRowMenu.tsx`, `media/**`.
- Folder names reuse `files.types.clean_name` (control, zero-width and bidi characters dropped, `/` becomes `_`, NFC) and then require 1 to 80 characters (422 `name_invalid` on `body.name`). A raw name over 400 characters is refused by the schema.
- Sharing rule: `sharing.is_visible` (pure) and `visible_to_audience` / `folder_visible_to_audience` (SQL, through `path_ids`; a removed ancestor hides everything below it). `list_files_for_audience` (capped at 500, `folder_id` optional) and `get_download_link_for_audience` do not check project visibility or portal membership (documented; the portal tickets must). Sharing flag changes write `files.sharing_changed` audit rows (one per flag that really changes, with `audience`, `from`, `to`, `name`, `project_id`), in the same transaction, with IP and user agent.
- `remove_folder` locks the folder row `FOR UPDATE`, then the folder's live file rows `FOR UPDATE` (waits for an in-flight `complete_upload`, which locks only its file row, so no lock cycle), refuses if any is `ready`, and moves the locked `pending` ones to Unfiled (see Review round 1 fixes; the first version used an unlocked check and could miss a completing upload). `service.py` is frozen, so this lives in the folder service. Create-child, move-in and upload-into take `FOR SHARE` on the folder, so a concurrent remove waits.
- `share-impact` counts ready, live files in the whole subtree (`path_ids @> ARRAY[id]`) and those with the audience's own flag on. `audience` defaults to `client`.
- Flag inputs are `StrictBool` (a string or number is a 422).

**Frontend.** `folders/` (`api.ts`, `FolderNav`, `FolderMenu`, `CreateFolderDialog`, `RenameFolderDialog`, `RemoveFolderDialog`, `ShareFolderDialog`, `MoveToSheet`, `FileRowMenuExtras`, `folderTree.ts`, `folderText.ts`, `moveSheetStore.ts`) and `sharing/` (`SharingBadges`, `FileBadges`). Two small shared UI additions: `DropdownMenuCheckboxItem` in `ui/dropdown-menu.tsx` and a `side="bottom"` variant of `SheetContent` in `ui/sheet.tsx`.
- Phone: breadcrumb + child folders of the open folder as 44 px rows. From `md` up: breadcrumb plus a tree (3 levels, expandable, each folder and "Unfiled" a drop target for `application/x-bm-file-id`).
- The "Move to…" sheet cannot live inside the file menu (the menu unmounts when an item is chosen), so the menu item sets a target in `moveSheetStore` and `MoveToSheetHost` (mounted by `FolderNav`) shows it.
- File sharing checkboxes keep the menu open (`preventDefault` on select) and save at once; folder sharing "on" goes through `ShareFolderDialog` (impact first), "off" saves directly.

**Deviations.** (1) The desktop tree sits above the file list (inside the `FolderNav` slot) rather than as a left column, because `FilesTab.tsx` is frozen and stacks its slots vertically. (2) The migration's `down_revision` is `8736c4be61d8` (see above). (3) The default folder order is A to Z (not Plans, Contracts, Permits, Photos). (4) A folder with sub-folders can only be created in via "New folder" while that folder is open (no per-row "New subfolder" item). (5) `list_files_for_audience` has an extra `limit` keyword (default 500).

**Follow-ups.** Moving folders is out of scope (`path_ids` relies on it). `FileOut` does not carry the folder's name, so a search result across folders does not show where a file lives.

**Review round 1 fixes (2026-12-12).** B1: `remove_folder` now locks the folder's live file rows `FOR UPDATE` before deciding (see above). A1: `list_files_for_audience` and `get_download_link_for_audience` take a required `project_id`; a file of another project of the same org is a 404 (portal tickets M13/M14 must pass the project they checked). A2: `visible_to_audience` is fail-closed (the file's folder must exist in the same org and project and list itself in `path_ids`, and no ancestor may be off or removed). A3: share-impact wording is now "N of M files inside are marked shared. They are visible once every folder above them is shared too." (the count itself is unchanged). A4: when the impact check fails the confirm button is replaced by "Try again". A5: added a 64-case independent client/subs matrix. A6 not done (harmless). Known edge: `move_file` locks the file then the folder (FOR SHARE) while remove locks folder then files, so moving a file that is already in folder X into X while X is removed could deadlock; Postgres aborts one side, it is not data-corrupting and not covered.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

AC to test map (backend `backend/tests/files/`, frontend `frontend/src/features/files/folders/`, e2e `e2e/tests/file-folders.spec.ts`):
| AC | Tests |
|---|---|
| AC1 | `test_folders.py::test_defaults_created_once`, `::test_defaults_are_per_project`, `::test_removed_default_not_recreated`, `::test_renamed_default_not_recreated`, `::test_default_skipped_when_user_folder_has_its_name`, `::test_existing_files_are_unfiled`; `test_folders_concurrency.py::test_defaults_concurrent`; e2e |
| AC2 | `test_folders.py::test_create_nested_to_depth_3`, `::test_fourth_level_422`, `::test_duplicate_sibling_case_insensitive_422`, `::test_duplicate_of_a_default_name_422`, `::test_same_name_different_parent_ok`, `::test_name_length_bounds`, `::test_invisible_only_names_are_422`, `::test_name_is_cleaned`, `::test_nul_in_name_never_500`, `::test_create_with_bad_parent_404`, `::test_create_with_parent_from_another_project_404`; `test_folders_concurrency.py::test_concurrent_same_name_creates_one_folder`, `::test_remove_parent_races_create_child`; FE `CreateFolderDialog.test.tsx`, `FolderNav.test.tsx` (depth 3) |
| AC3 | `test_folders.py::test_rename_keeps_files`, `::test_rename_to_sibling_name_422_and_case_change_ok`, `::test_remove_nonempty_422`, `::test_remove_folder_with_child_422`, `::test_remove_empty_soft_deletes`, `::test_defaults_can_be_removed_and_renamed`, `::test_remove_sends_unfinished_uploads_to_unfiled`; FE `FolderNav.test.tsx` (Rename, Remove) |
| AC4 | `test_folders.py::test_move_and_list`, `::test_move_requires_folder_id_key`, `::test_move_to_other_project_folder_404`, `::test_move_to_removed_or_unknown_folder_404`, `::test_upload_into_folder`, `::test_upload_into_foreign_or_removed_folder_404`; `test_folders_concurrency.py::test_remove_folder_races_move_into_it`; FE `MoveToSheet.test.tsx`, `FolderNav.test.tsx` (drag and drop); e2e |
| AC5 | `test_folders.py::test_flags_default_off_everywhere`, `::test_create_cannot_set_flags`, `::test_set_folder_and_file_flags`, `::test_moving_does_not_change_flags`; FE badges tests; e2e |
| AC6 | `test_sharing_rule.py` (pure truth table, 30-case SQL parity for both audiences, folder predicate, folder off hides without changing file flags, removed ancestor) |
| AC7 | `test_folders.py::test_share_impact_counts`, `::test_sharing_audited_only_on_change`; FE `FolderNav.test.tsx` (impact confirmation, subs audience, off needs none); e2e |
| AC8 | `test_audience_listing.py` (flag off, folder off, removed folder, removed file, pending file, other project, other organization, response fields) |
| AC9 | `test_folders_access.py` (Owner, PM, Office, Field on own projects and 404 elsewhere, Client and Sub 403 on all 8 routes, 401, service-level permission checks) |
| AC10 | `sections/files_folders.py` (resources `file_folder`, `project_file_sharing`, scoped create route); `test_folders_isolation.py` (create, parent, get/patch/delete/share-impact, move across orgs and projects, upload into foreign folder, mixed parent ids, audit rows) |
| AC11 | FE `FolderNav.test.tsx` (44 px rows), `MoveToSheet.test.tsx` (44 px rows), `CreateFolderDialog.test.tsx` (`enterKeyHint`); e2e at 375 px |
| AC12 | FE `FolderNav.test.tsx` (empty folder text, first crumb returns to the top); e2e |

Run results (worktree `C:\Code\hb-wt\S1-012`, compose project `hb-s1012`): backend `pytest` 1858 passed (about 130 of them new: folders, sharing rule, audience listing, access, isolation, concurrency, tenancy registry); `ruff check`, `ruff format --check`, `mypy app` and `mypy --explicit-package-bases -p tests.tenancy` clean; web `npm test` 692 passed (69 files; 25 new in `features/files/folders`); `lint`, `typecheck`, `format:check` clean; `gen:api` then `check:api` up to date; e2e `typecheck` clean; Playwright (`-e S3_PUBLIC_ENDPOINT_URL=http://localhost:9400 --workers=1`) 24 passed (desktop and mobile), including the new `file-folders.spec.ts`.

---

Round 1 fixes evidence: new tests `test_folders_concurrency.py::test_remove_folder_waits_for_a_completing_upload` (B1, two sessions), `test_audience_listing.py` project checks (A1), `test_sharing_rule.py::test_independent_client_and_subs_flags_on_a_chain` (A5) and `::test_file_in_a_folder_of_another_project_is_hidden` (A2), FE `FolderNav.test.tsx` impact-failure retry (A4). Re-run: backend `pytest` 1862 passed, ruff, ruff format, mypy (app and tenancy) clean; web `npm test` 693 passed (69 files), lint, typecheck, format:check, check:api clean; e2e typecheck clean; Playwright 24 passed.

## Review
*(code-reviewer)*

### Round 1 (2026-12-12): CHANGES REQUESTED
Review: [`docs/reviews/S1-012-review-1.md`](../reviews/S1-012-review-1.md). 1 blocking, 6 advisory. Checks: pytest 1858 passed, web 692 passed, Playwright 24 passed.
- **B1** `service_folders.py:414-447` `remove_folder`: the empty check doesn't lock the folder's file rows, so a `complete_upload` in flight (row locked during the storage HEAD) commits `ready` after the check and the `pending`→Unfiled update skips it. Reproduced with a probe: the folder is removed while a ready file stays inside it, so the file disappears from browsing and stays hidden from clients and subs. Fix: `SELECT … FOR UPDATE` the folder's live file rows before deciding, and add a concurrency test.
- Advisory: A1 `get_download_link_for_audience` should require `project_id` before the portals use it (verified that no route calls the audience functions today); A2 fail-closed form of the visibility predicate; A3/A4 share-impact wording and confirming when the impact check failed; A5 mixed-flag parity case; A6 default-folder insert on every list once a default is skipped.

### Round 2 (2026-12-12): APPROVE
Review: [`docs/reviews/S1-012-review-2.md`](../reviews/S1-012-review-2.md). 0 blocking, 3 advisory. Checks: `pytest tests/files tests/tenancy` 462 passed; folder concurrency tests 3 runs, 5 passed each; web `src/features/files` 107 passed.
- **B1 closed:** `remove_folder` locks the folder's live file rows `FOR UPDATE`; the round-1 probe now gets "refused" with the file still in the live folder, and the new two-session test fails on the pre-fix code (`'removed' == 'refused'`). Round-1 A1 to A5 done and tested; A6 not done (harmless).
- Advisory: A1 lock order: dropping a file onto its own folder while that (non-empty) folder is removed deadlocks. Verified with a probe: Postgres aborts the remove (500), and no data changes. Fix: skip no-op moves or lock the folder before the file in `move_file`. A2 the folder predicate and missing `path_ids` entries still fail open, but this can't happen today. A3 round-1 A6.
- The S5-009 AC14 and S6-010 AC30 project-membership ACs are sensible.
