# Review: S2-002, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S2-002-cost-codes`, uncommitted work on top of `ad90d69` (S2-001), worktree `C:\Code\hb-wt\S2-002` |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/catalog/cost_codes` (compose project `hb-s2002`): 45 passed. Full suites not rerun (developers report 2154 backend and 888 frontend passed). |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `frontend/src/features/catalog/cost-codes/CostCodesPage.tsx:48,126-130` | When the default (active-only) list is empty, the page renders the empty state, and the empty state has no "Include archived" switch. The switch only exists in the non-empty branch, so an organization whose codes are **all archived** can't reach them. AC5 says archived codes "can be shown with an Include archived toggle and restored". | Office creates `01 General`, archives it, and sees "No cost codes yet". The archived code can't be shown or restored from the UI. Trying "Add cost code" with `01` returns `code_taken`, and the message says "rename or restore the archived one", which the screen gives no way to do. | Keep the search and "Include archived" controls visible above the empty state (or add the switch to the empty state). Better still, show the empty state only when `include_archived=true` also returns nothing. Add a test: only archived codes leads to the toggle, which shows them and lets you restore. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/catalog/cost_codes/models.py:39`, `service.py:459` | `sort_key` is a plain `varchar`, so SQL `ORDER BY sort_key` follows the database collation. The tree is ordered in Python (code-point order) and is correct. But `search_cost_code_ids`, and S2-004's planned "sort by cost code", sort in SQL. Under a glibc/ICU `en_US` collation, punctuation is ignored at the first level, so SQL order can differ from the Python tree order for codes that differ only in punctuation. Consider `sort_key` with `COLLATE "C"` (cheap now, before data exists) or a note for S2-004. |
| A2 | `frontend/src/features/catalog/cost-codes/CostCodeTree.tsx:96-104` | Archived rows offer only "Restore", no "Edit". AC3/AC5 and the backend `code_taken` message ("rename or restore it") suggest renaming an archived code to free its text. That works today only as restore, rename, re-archive. Consider allowing Edit (code and name) on archived rows. The backend already allows it. |
| A3 | `frontend/src/features/catalog/cost-codes/messages.ts:126` | Every 404 maps to "That parent no longer exists", including a 404 for the edited code itself (for example after an org switch). Server `text_invalid` (control characters, which Zod doesn't check) falls through to the generic message rather than a field error. Map `details[].field` (`body.code`/`body.name`) generically for 422s. |
| A4 | `frontend/src/features/catalog/cost-codes/CostCodeFormDialog.tsx:320-325` | Edit always sends `parent_id` (and `code`/`name`). If another user moved the code while the sheet was open, saving silently moves it back. Send only the dirty fields (`formState.dirtyFields`), which also matches the PATCH `model_fields_set` contract. |
| A5 | `backend/app/modules/catalog/cost_codes/service.py:569-570` | `import_cost_codes` flushes without the `IntegrityError` to `code_taken` mapping. The Python `lower()` pre-check and the Postgres `lower()` index can disagree for a few non-ASCII letters, which would surface as a 500 during a starter-pack load. Very unlikely with curated seed content. Wrap it like `_flush_or_code_taken`, or skip the row with reason `exists`. |
| A6 | `backend/app/modules/catalog/cost_codes/service.py:407-417` | `require_active_cost_codes` doesn't take the org advisory lock, so a concurrent archive can commit between S2-004/S2-006's check and their insert (a line ends up on a just-archived code). This is harmless (archived codes still display) but worth a sentence in the interface docstring so consumers know it is a check, not a guarantee. |
| A7 | `backend/app/modules/catalog/cost_codes/schemas.py:62-71` | Codes and names appear on estimates and PDFs. Consider `single_line(bidi=True)` so bidi override controls can't make a code display differently from what is stored. |
| A8 | Ticket Build notes | AC10's 375 px check wasn't done in a real browser. Do it in the sprint e2e/manual pass. The `LoadStarterSetSlot` `context` prop hand-off to S2-012 is noted; make sure S2-012 picks it up. |

## Focus-area notes (verified, no finding)
- **Tenancy:** `cost_codes.organization_id` is NOT NULL with an FK. Every query (`_load_tree`, refs, search, the `descendant_ids` CTE on both arms) filters `ctx.organization_id`. A foreign parent resolves through the org-only tree, so it gets 404 and nothing is saved (tested on create and move). The registry section covers get, list, update and delete, plus the restore action and the scoped `POST` route with its proof test.
- **Permissions:** the router uses `Reader` (`financials.view` or `catalog.manage`) and `Manager` (`catalog.manage`), and the service re-checks on every function. Tests cover owner and office for all operations, PM read-only with 403 on writes, and field, client and sub getting 403 on all six routes, plus service-level checks.
- **Advisory-lock deviation:** this is sound. `pg_advisory_xact_lock(hashtextextended('cost_codes:<org>'))` is transaction-scoped, so it is safe behind Neon's transaction-mode pooler and is released on commit or rollback. It serializes every structural write per org. `populate_existing` reloads the tree after the lock, under READ COMMITTED, so it sees the winner's commit. Readers don't block. Row updates take `FOR NO KEY UPDATE`, which doesn't conflict with other modules' FK `KEY SHARE` locks, so the lock adds no new deadlock path. The opposite-moves and duplicate-create race tests commit for real and would fail without the lock.
- **Tree integrity:** the cycle check walks the new parent's ancestor chain. The depth check uses `new_depth + height - 1`, with height counting archived descendants. The invariant "active nodes have active parents" holds across create, move (active parent required), archive (no active children) and restore (parent must be active). Restore needs no depth check because depth is enforced over all nodes.
- **Natural sort:** digit runs are padded to 20. The worst-case key is 220 characters (`İ` lower-cases to 2 code points), which fits within 240.
- **Migration:** add-only, reversible, a single head on this branch (`down_revision e5f1a2b3c4d6`). The orchestrator re-points it at merge.
- **Validation:** `Code` and `Name` strip, check length and apply `single_line()`. NUL, newline, lone surrogate, over-length, null in PATCH, and wrong types are tested as 422 with `body.code`. Search uses `has_forbidden_characters`, a length cap and escaped `ILIKE`.
- **Frontend:** only the generated client is used (`api.GET/POST/PATCH/DELETE`), there is no `any`, change actions are gated on `catalog.manage` (tested for PM), and error codes map to plain wording.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_create_root_and_child`, `test_sibling_natural_sort`, `test_sorting.py`; FE create test |
| AC2 | yes | self parent, descendant parent, depth limit (create and move), three levels, foreign parent; concurrency cycle test |
| AC3 | yes | case-insensitive including archived, other org allowed, trim/length/NUL/surrogate, name required and 120 |
| AC4 | yes | `test_move_carries_children`, `test_rename_visible_through_refs` |
| AC5 | partial | Backend fully tested. The UI cannot show or restore archived codes when every code is archived (B1). |
| AC6 | yes | `test_cost_codes_permissions.py`; FE PM read-only tests |
| AC7 | yes | tenancy section `cost_code` plus `test_foreign_parent_404_nothing_saved`, `test_rows_in_database_are_scoped` |
| AC8 | yes | `test_cost_codes_interface.py` |
| AC9 | yes | `test_cost_codes_audit.py` (actor, old and new values, no-op writes nothing) |
| AC10 | yes (unit) | FE row `min-h-11`, chevron `size-11`, `aria-expanded`. No real 375 px browser check (A8). |
| AC11 | yes | empty state with and without manage, search keeps ancestors, `test_list_500_codes` |
