# Review: S1-012, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-012-file-folders-and-sharing-flags` @ `5e214cf` (base `main` `b02327b`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q tests/files tests/tenancy` → 462 passed (6m04s); `tests/files/test_folders_concurrency.py` 3 runs → 5 passed each; `web npx vitest run src/features/files` → 107 passed (8 files); round-1 probe `test_probe_s1012.py` (read-only mount) → race now **refused**, file stays in the live folder; the new B1 test run against the pre-fix `service_folders.py` (`2a75a2f`, read-only mount over the module) → **fails** (`'removed' == 'refused'`), so it guards the bug; new read-only probe for the same-folder move vs remove lock order (see A1) |

## Round-1 findings
| # | Status | Notes |
|---|---|---|
| B1 | **closed** | `service_folders.py:414-443`: the folder row is locked `FOR UPDATE`, then all live file rows of the folder `FOR UPDATE ORDER BY id`. In-flight `complete_upload` (holds the file row during the storage HEAD) now makes the remove wait; after the commit, READ COMMITTED re-evaluates `folder_id`/`deleted_at` on the new version and returns `status='ready'` → `FolderNotEmptyError`. Size-mismatch completes set `deleted_at` → the row drops out and the remove proceeds; a 409 (object missing) rolls back → still pending → moved to Unfiled by id. Only the locked pending ids are updated. Verified by the probe and by the new two-session test (fails on the old code for the right reason). |
| A1 (r1) | done | `get_download_link_for_audience` takes a required keyword `project_id` and filters `ProjectFile.project_id`; `list_files_for_audience` already required it. Tests: same-org other-project file is a 404 with this project, a link with its own project. Still no route calls either function (grep of `backend/app`, `api/`). |
| A2 (r1) | done | `visible_to_audience` is now positive: the file's folder must exist with the same org and project and include itself in `path_ids`, and no ancestor in `path_ids` may be off or removed (compiled SQL read). Test: a file pointing at a shared folder of another project is hidden for both audiences. 30-case parity and the new 64-case independent client/subs matrix both pass. |
| A3 (r1) | done | Wording now "N of M files inside are marked shared. They are visible once every folder above them is shared too." (FE unit and e2e strings updated). |
| A4 (r1) | done | On an impact error the confirm button is replaced by "Try again"; confirm is disabled until the impact query succeeds. FE test covers fail → retry → confirm → one PATCH. |
| A5 (r1) | done | `test_independent_client_and_subs_flags_on_a_chain` (64 cases, file plus two folders, flags varied independently). |
| A6 (r1) | not done | Accepted as harmless (developer note). |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/files/service_folders.py:512-523` (`move_file`) vs `:413-427` (`remove_folder`) | Lock order is file → folder (`FOR SHARE`) in `move_file` and folder → files in `remove_folder`. **Verified by probe:** dropping a file onto the folder it is already in (possible via the desktop tree drop target; the Move sheet disables "Current") while someone removes that same folder → Postgres `deadlock detected`; the remove side got `OperationalError` (would surface as a 500), the move committed, file and folder unchanged. No data corruption, and the remove would have been refused anyway (the folder holds a ready file), so it needs two near-simultaneous actions on a non-empty folder: not merge-blocking. Other orders checked and fine: move out of X while removing X (remove waits, re-evaluation drops the row, remove proceeds), move into X from elsewhere (folder lock serialises, 404 or refuse), complete/rename/share/remove-file (lock only the file). Cheap fix: in `move_file`, return early when `folder_id == row.folder_id`, or resolve the target folder (`FOR SHARE`) before locking the file row so both paths lock folder first. |
| A2 | `backend/app/modules/files/sharing.py:72-81` (`folder_visible_to_audience`), `:66-69` | The folder predicate is still the negative form, and in `visible_to_audience` an id in `path_ids` that matches no row is not treated as blocking. Both are impossible by construction (folders never move, `path_ids` built by the service). If a later ticket adds folder moves or import, require each `path_ids` entry to exist in the same org/project (e.g. compare `count` of matching live, flag-on ancestors with `cardinality(path_ids)`). |
| A3 | `backend/app/modules/files/service_folders.py:253` | Round-1 A6 still open (insert attempt on every list once a default name is taken). Harmless. |

## Orchestrator ticket edits
S5-009 AC14 and S6-010 AC30 require the portal routes to check project membership before calling `list_files_for_audience` / `get_download_link_for_audience` and add a cross-project isolation test (404). Sensible and consistent with the functions' documented caller duty and the now-required `project_id`. Both remain unchecked ACs in tickets not yet built.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | unchanged from round 1 |
| AC2 | yes | unchanged |
| AC3 | yes | now includes `test_remove_folder_waits_for_a_completing_upload` (fails on pre-fix code) |
| AC4 | yes | unchanged; see advisory A1 for a same-folder drop deadlock edge |
| AC5 | yes | unchanged |
| AC6 | yes | 30-case parity, 64-case independent matrix, foreign-folder fail-closed test |
| AC7 | yes | wording and impact-failure retry tests added |
| AC8 | yes | plus same-org other-project link 404 |
| AC9 | yes | unchanged |
| AC10 | yes | tenancy suite passed |
| AC11 | yes | unchanged |
| AC12 | yes | unchanged |
