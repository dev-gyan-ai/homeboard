# Review: S1-012, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-012-file-folders-and-sharing-flags` @ `2a75a2f` (base `main` `b02327b`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest` → 1858 passed (18m55s); `docker compose run --rm web npm test` → 692 passed (69 files); Playwright `--workers=1 -e S3_PUBLIC_ENDPOINT_URL=http://localhost:9400` after clearing `rl:local:*` → 24 passed (desktop and mobile, incl. `file-folders.spec.ts`); read-only probe (scratch mount, not committed) reproducing B1; OpenAPI path dump of the running API (57 paths) |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/modules/files/service_folders.py:414-447` (`remove_folder`) | The "empty" check reads ready files with a plain `SELECT` (MVCC snapshot, no lock), then moves `pending` uploads to Unfiled with `UPDATE … WHERE status='pending'`. `complete_upload` (`service.py:337-361`) holds the file row `FOR UPDATE` while it awaits the storage `HEAD`, then commits `status='ready'`. If the remove runs inside that window, its check sees the row still `pending` (no wait), its `UPDATE` blocks on the row lock, and after the complete commits Postgres re-evaluates `status='pending'` → false → the row is skipped. Result: a **ready file inside a removed folder**, contradicting AC3 ("it must be empty") and the build note's claim that "a late `complete` can never leave a file inside a removed folder". **Reproduced**: probe session A locks the pending file `FOR UPDATE` and sets it ready; `remove_folder` runs concurrently; A commits → `remove` returns "removed", file `status=ready`, `folder_id` = the removed folder. | The user uploads into "Permits" while a teammate (or the same user on another tab) removes "Permits" during the upload's completion. The file is "uploaded" but appears nowhere when browsing (top level lists only `folder_id IS NULL`, the removed folder is gone from the tree); it is only findable by search. It is also invisible to every client/sub forever (removed ancestor), even after its flag is turned on, with nothing in the UI explaining why. `test_remove_sends_unfinished_uploads_to_unfiled` is sequential and does not cover this. | Lock the folder's live file rows before deciding: e.g. `SELECT id, status FROM project_files WHERE organization_id=… AND folder_id=:f AND deleted_at IS NULL FOR UPDATE` (this waits for an in-flight `complete`), then refuse if any is `ready`, else move the locked `pending` rows to Unfiled. Add a concurrency test like the probe (hold the file row `FOR UPDATE` and flip it to ready while `remove_folder` runs; assert either "refused" or the file is Unfiled). |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/files/sharing.py:110-129` | `get_download_link_for_audience(file_id)` takes no `project_id`, so a future portal caller cannot "check the client belongs to the project" *before* calling without loading the file itself; the easy path for M13/M14 is to call it with only the id, which would let a client of project A download a shared file of project B in the same organization. Not exploitable today (verified: no route calls either audience function; the OpenAPI document has no portal/client/sub-facing file path; `router_folders.py` imports only `Audience`). Recommend making `project_id` a required keyword and filtering `ProjectFile.project_id == project_id`, and noting it in the M13/M14 tickets. |
| A2 | `backend/app/modules/files/sharing.py:59-64` | The predicate is negative (`NOT EXISTS blocked`), so a file whose `folder_id` points at a folder of another project/org, or a folder with an inconsistent `path_ids`, would be treated as visible. Impossible by construction today (`resolve_target_folder` checks org and project, folders never move), but a positive form (`EXISTS` the file's folder in the same org/project AND `NOT EXISTS` a blocking ancestor) fails closed if a later ticket (folder move, import) breaks the invariant. |
| A3 | `frontend/src/features/files/folders/folderText.ts` (`impactMessage`), `service_folders.py:453-481` | "N of M files inside are also marked shared and will become visible" overstates when a sub-folder or a parent folder is off (those files stay hidden). Either count with `visible_to_audience` semantics for the subtree, or soften the wording ("are marked shared"). |
| A4 | `frontend/src/features/files/folders/ShareFolderDialog.tsx` | The confirm button is enabled when the impact query failed ("Couldn't check the files inside."), so a folder can be shared without the AC7 information. Consider disabling it or offering Retry. |
| A5 | `backend/tests/files/test_sharing_rule.py:63-105` | The parity test sets subs flags to the exact negation of client flags, so client and subs flags are never both on/off on the same folder in that test. Independence is covered elsewhere, but a mixed case (client on, subs on, a single ancestor off for subs only) would make the "separately" in AC6 explicit. |
| A6 | `backend/app/modules/files/service_folders.py:253` | When a default is skipped because a user folder took its name, `existing < 4` forever, so every folder list issues an insert and a commit. Harmless but could compare against "defaults that could still be inserted" or check `system_key` rows plus name conflicts. |

## Checks with no finding
- Visibility SQL (compiled and read): own flag `IS true` AND (unfiled OR no ancestor in `path_ids`, own folder included, with the flag off or `deleted_at` set). Removed and off ancestors hide; renaming does not affect visibility; folders never move (`FolderUpdate` has no `parent_id`, so no cycles); audience functions also require `status='ready'`, `deleted_at IS NULL`, org = ctx; each listing is one statement, so a concurrent flag change is seen atomically. 30-case SQL/pure parity test plus removed-ancestor test.
- Client/Sub exposure today: none. Grep finds no caller of `list_files_for_audience` / `get_download_link_for_audience` in `backend/app` or `api/`; the running API's OpenAPI (57 paths) has no portal path; all 8 new routes use `require_permission(FILES_MANAGE)` and Client/Sub get 403 (`test_folders_access.py`). Not checking portal membership is acceptable for this ticket as documented, subject to A1.
- Builder routes keep S1-008 visibility: `_load_folder` → `require_visible_project` (404), `list/create` call it directly, file paths use `load_visible_file`; Field limited to team projects (tested).
- IDOR: parent, move target and upload target all filter org + project + live (`FOR SHARE`); cross-org and cross-project cases tested; mixed-parent ids tested.
- Depth: service check plus `CHECK depth BETWEEN 1 AND 3`. Sibling names: partial unique index on `lower(name)` `NULLS NOT DISTINCT` (Postgres 16 confirmed), `IntegrityError` mapped to 422 inside a savepoint; concurrent same-name test.
- Remove vs create-child / move-in races: correct (`FOR UPDATE` vs `FOR SHARE`, EvalPlanQual re-checks `deleted_at`). Only the complete-upload race (B1) is open.
- Audit: one `files.sharing_changed` row per real flag change with audience/from/to/name/project, IP and UA, same transaction.
- Migration `e5a1c9d37b20` revises `8736c4be61d8` (single child, single head), add-only, FK `NOT VALID` then `VALIDATE`, reversible downgrade.
- Names: `clean_name` drops Cc/Cs, bidi and zero-width characters (NUL, lone surrogates → no 500), 1..80 after cleaning, raw cap 400; tests for invisible-only names and NUL.
- No cursors added. Frozen files (`service.py`, `schemas.py`, `router.py`, `FilesTab.tsx`, `FileRow.tsx`, `FileRowMenu.tsx`, `media/**`) untouched.
- Shared UI: `DropdownMenuCheckboxItem` is additive; `SheetContent` keeps `left` default and identical left/right classes, `bottom` is new. Frontend uses only the generated client (`api.GET/POST/PATCH/DELETE`), no `any`, 44 px rows asserted in unit and e2e tests at 375 px.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | once, concurrent, removed/renamed not recreated, existing unfiled; e2e |
| AC2 | yes | depth, duplicates (case), lengths, cleaning, bad parent, concurrency |
| AC3 | partial | sequential remove cases covered; the complete-upload race (B1) is not, and fails |
| AC4 | yes | move, cross-project/removed 404, upload into folder, remove-vs-move race; FE sheet and DnD; e2e |
| AC5 | yes | defaults off everywhere, create cannot set flags, badges |
| AC6 | yes | truth table, 30-case parity, folder off, removed ancestor |
| AC7 | yes | share-impact counts, audit only on change, FE confirm (see A3/A4) |
| AC8 | yes | service-level listing and link: flag off, folder off, removed, pending, other project/org |
| AC9 | yes | role matrix, Field team-only, Client/Sub 403, 401, service checks |
| AC10 | yes | registry section (`file_folder`, `project_file_sharing`, scoped create) plus proofs |
| AC11 | yes | FE 44 px rows, `enterKeyHint`; e2e at 375 px |
| AC12 | yes | FE empty state and breadcrumb; e2e |
