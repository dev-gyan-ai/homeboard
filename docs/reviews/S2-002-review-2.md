# Review: S2-002, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S2-002-cost-codes`, uncommitted work on top of `ad90d69`, worktree `C:\Code\hb-wt\S2-002` |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/catalog/cost_codes`: 47 passed. `docker compose run --rm web npx vitest run src/features/catalog/cost-codes`: 21 passed. Both in compose project `hb-s2002`. |

Scope: verify B1 and look for regressions in the round-2 changes (B1, A1, A4, A5) only.

## Blocking findings
None.

**B1 is fixed and verified.** In `CostCodesPage.tsx:126-157`, the search box and the "Include archived" switch now render whenever the list loaded. The empty state shows below them only when the current list is empty. With the switch on and every code archived, the list is non-empty, so the tree shows the archived rows with Restore. The new test "keeps the switch visible so archived codes can be shown and restored" covers it.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A9 | `frontend/src/features/catalog/cost-codes/CostCodesPage.tsx:108` | Turning the switch on changes the query key, so `codes.isPending` replaces the controls with skeletons until the fetch returns. The switch unmounts and keyboard focus is lost. Consider `placeholderData: keepPreviousData` on the list query. |
| A10 | `backend/app/modules/catalog/cost_codes/service.py:570` | `import_cost_codes` now uses `_flush_or_code_taken`, which calls `db.rollback()` before raising. With `commit=False`, that also discards the caller's (S2-012's) earlier work in the same transaction. That is acceptable, since the raise aborts the import anyway, but say so in the docstring so S2-012 doesn't try to continue after catching `code_taken`. |

Round-1 advisories A2, A3, A5-A8 remain as noted in round 1. A1, A4 and A5 are addressed: `sort_key` is `COLLATE "C"` in both the model and the migration (they match, so autogenerate shows no drift); the edit PATCH sends `parent_id` only when it changed, and a test asserts the body; the import maps a clash to `code_taken`.

## Acceptance-criteria coverage
Unchanged from round 1, except **AC5** is now **yes**: the UI path to show and restore archived codes when all are archived is tested.
