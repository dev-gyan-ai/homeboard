# Review: S2-012, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:/Code/hb-wt/S2-012`, uncommitted changes on `a3dd2bc` |
| Reviewed | 2026-12-13 |
| Checks run | `pytest tests/seeding tests/test_db_isolation.py` → 68 passed; `ruff check`, `ruff format --check`, `mypy app` clean; `vitest run src/features/seeding src/features/catalog src/features/estimates` → 26 files, 208 tests passed; `npm run typecheck`, `npm run lint` clean |

## Round 1 findings
| # | Status | Notes |
|---|---|---|
| B1 | **Resolved** | `messages.ts` `skipReasonText(row)` chooses the text by kind and reason: an item gets "You already have an item with this name under the same cost code." and a template gets "Another template already uses this name." The `testData.ts` result now has a `catalog_item` `name_taken` row. The old bug would make `getByText("Another template already uses this name.")` match twice and fail, so the test guards against a regression (see A9). |
| A1 | Resolved (partly) | `skipRowLabel` turns keys into readable labels. Real names would still need a backend field; a later follow-up is fine. |
| A2 | Resolved | `useApplyPack` moved up to the sheet. `close()` does nothing while pending (Escape, overlay, X and Cancel) and resets the mutation on close. Escape is tested. |
| A3 | Accepted as documented | The `apply_starter_pack` docstring states the exception. The cause lives in S2-002 code, the per-org lock makes it unlikely, and the only `commit=False` caller (Sprint 6) does not exist yet. Recommend a small S2-002 follow-up (wrap the insert in a savepoint, as `import_items` does). |
| A4 | Resolved | The earlier work is now `import_cost_codes(commit=False)` (flush only), so the test proves the savepoint. |
| A5 | Resolved | `TemplateNameTakenError` becomes a `name_taken` skip and `TemplateSeedKeyTakenError` an `exists` skip. Both are raised inside the template service's own savepoint, so the rest of the pack is kept. `test_template_name_race_is_a_skip` covers the name case. |
| A6 | Resolved | Owner Items empty state, PM and Office text, and Field rendering nothing are tested. `ItemsPage` now passes `context="items"`. |
| A7 | Resolved | Sub-nav tabs, `min-h-11` and `overflow-x-auto` are asserted in `StarterSetsPage.test.tsx`. |
| A8 | Open | The 375 px check in a real browser is still not done. The orchestrator or S2-014 e2e should confirm it. |

## New advisory findings (non-blocking)
| # | File:line | Suggestion |
|---|---|---|
| A9 | `frontend/src/features/seeding/StarterSetsPage.test.tsx:68` | Also assert the item text ("...under the same cost code.") directly, so the test passes for the right reason and does not rely on `getByText` failing on two matches. |
| A10 | `backend/tests/seeding/apply/test_apply_api.py` | The seed-key race (`TemplateSeedKeyTakenError` → `exists`) has no test. It mirrors the tested name path. |

No regressions found in the round-2 diff. All acceptance criteria map to tests; AC11 is complete apart from the manual 375 px check (A8).
