# Review: S2-009, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:/Code/hb-wt/S2-009`, uncommitted on top of `0bf1b84` (S2-006) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose -p hb-s2009 run --rm api pytest tests/estimates/versions` → 60 passed; `pytest tests/tenancy tests/estimates` → all passed except `tests/estimates/lines/test_sheet_api.py::test_300_lines_sheet_under_500ms` (S2-006 timing test, untouched code; failed only under load from a parallel worktree stack, passes alone: 1 passed); `ruff check .` clean; `mypy app` 179 files clean; `alembic heads` → single head `3c372d941b91`; `docker compose -p hb-s2009 run --rm web npx vitest run src/features/estimates/versions` → 15 passed; `npm run typecheck` and eslint on the new folders clean |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/estimates/versions/service.py:332` | `_run` turns **every** `IntegrityError` into 409 `invalid_transition` "just changed by someone else". The unique-index race is the only expected one; an FK or CHECK failure (e.g. a bad `actor_user_id` passed by a Sprint 3 system caller, or a future column constraint in `copy_estimate_contents`) would be reported as a concurrency conflict and hide the bug. Narrow it to `uq_estimates_chain_version` / `uq_estimates_chain_latest` / `uq_estimates_chain_accepted` (check `exc.orig` constraint name) and re-raise the rest. Also, with `commit=False` the session is left in a failed state; document that the caller must roll back. |
| A2 | `backend/app/modules/estimates/versions/service.py` (`_new_version`) with `header/service.py` `_attach` (S2-005) | Narrow race: `_attach` does `SELECT ... WHERE lead_id = :lead FOR UPDATE` then re-points. If a "Create new version" on a lead estimate commits while `_attach` waits on the source row lock, Postgres (READ COMMITTED) only re-checks rows in the original snapshot, so the newly inserted v2 stays on the lead while v1 moves to the project (a chain split across owners). Very unlikely in practice; consider locking the lead row (or the chain) in both paths, or re-running the attach `UPDATE` by `chain_id`. Track for Sprint 3/5 when conversion and revisions get busier. |
| A3 | `frontend/src/features/estimates/versions/queries.ts:79-87` | If the POST succeeds but the follow-up `GET .../sheet` fails, `enqueue` rejects and the UI shows "We couldn't change the status" although the transition (or the new version) was committed; "new-version" then doesn't navigate and a retry gets 409. Consider treating the POST result as success (navigate / invalidate) and only refetching the sheet best-effort. |
| A4 | `frontend/src/features/estimates/versions/VersionBarSlot.test.tsx` | No test for a viewer without `financials.view` (History button hidden, versions query not fired). No default role hits this today (Office has `financials.view`, Field has no estimate access), but custom role permissions can; a one-case test would lock in the AC8 gating. |
| A5 | `backend/tests/estimates/versions/test_transitions.py` (`test_sent_accepted_superseded_reject_sheet_and_header_edits`) | Covers 7 write routes; add-line, insert, move-line and reorder-groups are not called here. I verified all ten line/group writers go through `begin_sheet_edit(require_draft=True)` and S2-006 tests the 409, so this is coverage polish only. |

## Deviations judged
- **Reopen clears `sent_at`:** accepted. The row is a Draft again; the send is preserved in `estimate_status_changes` and `audit_log`, and the next send sets a fresh `sent_at`.
- **`changed_at` set in Python:** accepted. DB `now()` is the transaction start, so rows written in one transaction would tie; per-row Python timestamps give the deterministic newest-first ordering the history test relies on (ties are also broken by `id DESC`, uuid7). Server default kept as fallback.
- **Two audit rows on new version** (`estimate.status_changed` on the source + `estimate.version_created` on the new row): accepted and preferable; every status change of every row has its own audit entry.

## Verified (no finding)
- Transition rules match the ticket and design table, incl. the tolerant cases (already Sent no-op, reopen outcomes, system accept on Superseded/Accepted); everything else is 409 `invalid_transition` with "A <status> estimate can't be ...". 16-pair matrix test checks status, `lock_version` and status rows unchanged on 409.
- Read-only: header PATCH needs `require_draft=True`; all ten sheet writers go through `begin_sheet_edit`; archive refuses anything but a single-row Draft v1.
- New version copies every `Estimate` header column that carries meaning (name, owners, `origin_lead_id`, percents, `source_template_id`) and contents via `copy_estimate_contents` with `GROUP_VALUE_FIELDS`/`LINE_VALUE_FIELDS`; the test asserts its sample dict equals `LINE_VALUE_FIELDS` so a new field fails it. Totals refreshed; snapshot test compares all five totals.
- `delta_from_previous` is `Decimal` subtraction on stored `NUMERIC(14,2)` totals, serialised as signed 2-decimal string (`"-120.00"` tested).
- Write protocol: `lock_estimate_for_update` (FOR UPDATE, visibility, non-archived, `base_version` → `estimate_stale`), `lock_version += 1`, status row + audit row, single commit, rollback on error. Concurrency tests use two real sessions (`asyncio.gather`): one 201 + one 409, one v2; accept vs new-version race has one winner.
- Tenancy: user paths scoped by `visible_estimates_clause`; system paths by explicit `organization_id`; history join filters both tables by org. Registry section covers the new table and all six routes. Project-visibility 404 tested for every service function.
- Permissions: router `ESTIMATES_MANAGE` / `FINANCIALS_VIEW`, service additionally `FINANCIALS_VIEW` for writes; Office 200 reads / 403 writes; Field/Client/Sub 403 on all six routes.
- Migration add-only, `down_revision e1c508a9d9f3`, downgrade drops index and table only. Status-change table is append-only (no update/delete path).
- Frontend: generated client only, no `any`, money via `formatMoney`/`formatMoneyDelta` on server strings, Accept and New version confirmed, `min-h-11` targets, card list history, Status menu one tap from the header.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_transitions.py::test_every_status_action_pair`, `::test_transition_records_who_when_and_audit`, `::test_reopen_returns_to_draft_and_is_editable` |
| AC2 | yes | `::test_sent_accepted_superseded_reject_sheet_and_header_edits`, `::test_accepted_cannot_reopen_archive_or_revise`; FE read-only banner reused from S2-006 |
| AC3 | yes | `test_new_version.py::test_copies_header_groups_order_and_every_line_field`, `::test_source_superseded_same_transaction`, `::test_not_from_draft_or_accepted`, `::test_new_version_from_superseded_is_409` |
| AC4 | yes | `::test_accept_supersedes_others_in_chain`, `::test_accept_supersedes_stray_draft_and_sent_rows`, `::test_second_separate_estimate_can_be_accepted`, `::test_get_accepted_estimates_returns_both` |
| AC5 | yes (partial, deferred) | `test_history.py::test_past_version_totals_unchanged_after_editing_the_new_draft`, `test_snapshot_totals_equal_live_totals`; FE `VersionBarSlot.test.tsx` labels. **Catalog-price variant deferred until S2-007 is on the base (not blocking).** |
| AC6 | yes | `::test_versions_delta_signed`; FE `VersionHistorySheet.test.tsx` (`+$4,250.00`, `-$120.00`) |
| AC7 | yes | `test_interface.py` (ctx and system proposal paths, invalid jump, wrong org 404, mark-sent twice, reopen outcomes, system reopen commit=False, system accept superseded) |
| AC8 | yes | `test_permissions.py`; FE "Office sees status and history but no actions" |
| AC9 | yes | `tests/tenancy/sections/estimates_versions.py` (table, four action resources, versions get, status-history list) |
| AC10 | yes | `test_concurrency.py` (two new-version requests, stale status change, accept vs new-version race); FE invalid_transition wording |
| AC11 | yes (unit) | FE `VersionBarSlot.test.tsx` (menu per status, confirmations, cancel sends nothing); 375 px not checked in a browser (Build notes) |
| AC12 | yes | `::test_single_version_label_v1`, `::test_new_version_from_empty_estimate`, `::test_transition_on_archived_404`, `::test_50_versions_listed`; FE 50 versions |
