# Review: S2-005, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:\Code\hb-wt\S2-005`, uncommitted on top of `ad90d69` (S2-001) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/estimates/header` (compose project `hb-s2005`) → 41 passed. I did not rerun the full suites (the developer's targeted backend run showed 338 passed; the frontend full run was in progress elsewhere). |

Scope reviewed: the migration, `estimates/header/{models,schemas,service,router}.py`, `tests/tenancy/sections/estimates_core.py`, `backend/tests/estimates/header/*`, `features/estimates/header/*`, `owner/{OwnerEstimatesList,CreateEstimateDialog,LeadEstimatesSlot,ProjectEstimatesTab}.tsx`, `editor/EstimateEditorPage.tsx`, frontend tests, and the generated `schema.d.ts` diff.

What I verified:
- **Tenancy.** Every query on `estimates` filters on `organization_id`: through `visible_estimates_clause(ctx)` (`service.py:91-97`) on the read and lock paths, an explicit org filter on the archive chain count, and `organization_id` from the ctx or a server-side argument in `_attach`. Owners are validated through `leads.require_active_lead` and `projects.require_visible_project`, and a body `organization_id` is ignored (proved in `test_create_on_foreign_lead_or_project_404`). The tenancy section registers `estimate` and `estimate_by_project` with get, list, update and delete, the attach action, and the scoped POST route. Another org gets 404 on all routes (`test_other_org_gets_404_everywhere`).
- **Permissions.** Routers check `financials.view` for reads and `estimates.manage` for writes. The service rechecks both on writes (`_require_write`). Office can read but gets 403 on writes, and Field, Client and Sub get 403 on all six routes. A custom ctx with only `view_assigned` gets 404 on an unassigned project's estimate, list and update (`test_unseen_project_is_404`).
- **Money.** Totals are `NUMERIC(14,2)` and percents `NUMERIC(5,2)`, with `Decimal` in Python and the `Money`/`Percent` string types in JSON. `PercentInput` rejects JSON numbers, `1.234`, `1000`, fullwidth digits and `1e2` (tested). There are no floats anywhere.
- **Concurrency.** `lock_estimate_for_update` uses `SELECT … FOR UPDATE` with `populate_existing`, and checks `estimate_locked` before `estimate_stale`. The update and archive paths bump `lock_version`. Two real-session race tests cover edit against edit (one `ok`, one `estimate_stale`) and edit against archive.
- **Attach.** Both variants check the org (`get_lead_refs` plus `require_visible_project`, or `system_lead_in_org` plus `system_project_in_org`). All rows move, including archived rows and all versions, with ids unchanged. There is one audit row per chain. The function is idempotent (a second call returns `[]`), and `commit=False` rolls back with the caller.
- **Audit.** Writes `estimate.created`, `estimate.updated` (old and new values as strings, plus `grand_total`), `estimate.archived` and `estimate.repointed`. Nothing is hard-deleted.
- **Migration.** It only adds things and has `down_revision e5f1a2b3c4d6`. It creates every CHECK, unique and partial index from the design, and the downgrade drops the table.
- **Validation.** Names reject NUL, newlines, blank values, more than 120 characters and numbers (422). `base_version` is a strict int from 1 to 2^31-1, and booleans, floats and strings are rejected.
- **Frontend.** All calls go through the generated client (`api.GET/POST/PATCH/DELETE`), with no raw `fetch` and no `any`. Update and archive send `base_version` from the cached `lock_version`. A 409 `estimate_stale` shows a toast with Reload, and `estimate_locked`, `estimate_not_archivable`, 403 and 404 map to plain wording. Create and Archive controls require `estimates.manage`, and the Archive button needs `editable` and v1. No budget or margin data is shown beyond what `financials.view` already grants, and there is no client or sub surface.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/estimates/header/service.py:94-97`, `:123-131`, `:206` | `visible_estimates_clause` uses `include_archived=True`, and `lock_estimate_for_update` reuses it. As a result, an estimate on an **archived project** still comes back `editable: true` and can be edited or archived, while `create_estimate` on the same project returns 404 (`require_visible_project` excludes archived projects). This follows the design, so it is not blocking. Confirm with the CTO whether writes should exclude archived projects (for example `editable=false` plus 404 or 409 on writes), and add a test either way. |
| A2 | `frontend/src/features/estimates/header/queries.ts:121`, `:144` | `base_version: cached?.lock_version ?? null` quietly turns off the stale check when the detail cache is empty. The editor always has the cache, but S2-006 and S2-013 may reuse these hooks from other screens. Consider throwing (or fetching first) when the cache is missing, so `base_version` really is always sent. |
| A3 | `frontend/src/features/estimates/editor/EstimateEditorPage.tsx:23-27` | The owner link "Lead: …" also shows for Office. The design's risk notes say Office can't open leads, so Office lands on a page it can't use. Consider rendering plain text when the user lacks the lead permission. |
| A4 | `backend/tests/estimates/header/test_estimates_concurrency.py:54-74` | The race only exercises `FOR UPDATE` if `asyncio.gather` actually interleaves the two sessions. If they run back to back, the test passes without the lock. A deterministic version: session A locks the row and holds it until an event fires while session B starts, then A commits and B is asserted `estimate_stale`. |
| A5 | `backend/app/modules/estimates/header/service.py:294-296`, `:517-519` | With `commit=False`, an exception calls `db.rollback()`, which rolls back the **caller's** whole transaction (and discards any savepoint scheme). That is harmless today, because the caller re-raises anyway. Note it in the docstring for Sprint 3's conversion, or leave the rollback to the caller when `commit=False`. |
| A6 | `backend/app/modules/estimates/header/service.py:498-501` | `_attach` doesn't set `updated_by_user_id` or bump `lock_version` on the moved rows. An editor left open across a conversion keeps a valid `base_version`. That is harmless now (same ids), but bumping `lock_version` would make the move visible to an open editor. |
| A7 | `frontend/src/features/estimates/owner/CreateEstimateDialog.tsx:206-208` | Cancel calls `onOpenChange(false)` directly and skips the reset done in the Dialog's own `onOpenChange`, so a typed name and an error persist into the next open. Route Cancel through the same reset. |
| A8 | Ticket, AC10 | The 375 px check is by class assertions only, and the manual check hasn't been done. Do it in the sprint demo or a Playwright viewport test. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_create_on_lead_is_v1_draft_defaults`, `test_create_on_project`, `test_name_default_and_120`; FE `OwnerEstimatesList.test.tsx` (create dialog), `LeadEstimatesSlot.test.tsx` |
| AC2 | yes | `test_owner_exactly_one` (422 `owner_required`), `test_check_constraint` (DB CHECK), `test_several_estimates_per_owner` |
| AC3 | yes | `test_attach.py`: same ids, all versions including archived, idempotent, foreign org 404, audit per chain, system variant org checks, commit=False |
| AC4 | yes | `test_estimates_interface.py` (list, get, accepted: none and one, archived hidden, argument rules) |
| AC5 | yes | `test_owner_lists_latest_newest_first_hides_archived`, `test_list_unknown_parent_404`; FE list test (name, version, status, total, updated, links) |
| AC6 | yes | `test_header_update_draft_only`, `test_percent_rules`, `test_header_audit_old_new`, `test_stale_base_version_409`, `test_service_percent_change_calls_totals`, concurrency tests; FE editor tests |
| AC7 | yes | `test_archive_draft_v1`, `test_archive_sent_409` (sent, accepted, superseded), `test_archive_draft_v2_409`, `test_archived_row_kept`; FE archive tests |
| AC8 | yes | `test_estimates_permissions.py` (Owner and PM all routes, Office reads and 403 writes, Field/Client/Sub 403 everywhere, view_assigned 404); FE Office read-only and section hidden |
| AC9 | yes | tenancy section (`estimate`, `estimate_by_project`, attach action, scoped POST), `test_other_org_gets_404_everywhere`, `test_create_on_foreign_lead_or_project_404`, `test_foreign_project_404` |
| AC10 | partial | class assertions for 44 px and the full-screen single-column dialog; manual 375 px check pending (A8) |
| AC11 | yes | FE `OwnerEstimatesList.test.tsx` empty state with the action (PM) and without it (Office) |
