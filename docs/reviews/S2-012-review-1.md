# Review: S2-012, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | worktree `C:/Code/hb-wt/S2-012`, uncommitted changes on `a3dd2bc` |
| Reviewed | 2026-12-13 |
| Checks run | `pytest tests/seeding tests/test_db_isolation.py` → 67 passed; `pytest tests/tenancy -k "applied_starter_pack or starter or registry or coverage or routes or tables"` → 68 passed; `ruff check`, `ruff format --check`, `mypy app` clean; `alembic heads` → single head `29a736916ad2`; `vitest run` for seeding, catalog, templates and the placeholder test → 86 passed; `npm run typecheck`, `npm run lint` clean |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `frontend/src/features/seeding/messages.ts:26` (used at `ApplyPackSheet.tsx:139-141`) | `REASON_LABEL` is keyed by reason only, but `name_taken` is produced for **two** kinds: `estimate_template` (template name in use) and `catalog_item` (`import_items` skips an item when an active item with the same name already exists under that cost code, `catalog/items/service.py` "name_taken"). Every skipped item gets the text "Another template already uses this name." | Owner who already has an item "Drywall sheet" under code 09-200 loads the Remodeler set; the result says `Item: item:...` / "Another template already uses this name." This is a false reason. The scope asks for plain wording per skip reason, and AC12 requires the reason to be reported. | Pick the label by (kind, reason): for example, items "You already have an item with this name under the same cost code." and templates "Another template already uses this name." Add a test with an item `name_taken` row. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/seeding/ApplyPackSheet.tsx:139` | Skipped rows show the raw stable key (`code:06-100`, `item:...`) in monospace. For plain language, add `name` (and `code` for cost codes) to `SkippedPackRow` on the server and show it, keeping the key only as a secondary detail. |
| A2 | `frontend/src/features/seeding/ApplyPackSheet.tsx:29-30` | Cancel is disabled while pending, but the sheet can still be dismissed with Escape, the overlay or the close X. The mutation keeps running, the owner never sees the result, and reopening allows a second POST (safe by AC3, but it adds a second all-skipped history row). Block `onOpenChange(false)` while `isPending`, or lift the mutation to the page. |
| A3 | `backend/app/modules/catalog/cost_codes/service.py:216` vs `backend/app/modules/seeding/service.py:269` | With `commit=False`, `apply_starter_pack` promises that a failure rolls back only its own savepoint. But `_flush_or_code_taken` (S2-002) calls `db.rollback()` on an IntegrityError, which discards the caller's whole transaction and leaves the `begin_nested` context with no savepoint to roll back. The per-org lock makes this unlikely, but the docstring is not guaranteed. Either make S2-002's import path use a savepoint (as `import_items` does) or document the exception. |
| A4 | `backend/tests/seeding/apply/test_apply_api.py:154` | `test_failure_with_commit_false_keeps_callers_earlier_work` creates its "earlier work" with `create_cost_code`, which **commits**, so the test would still pass if the apply rolled back the whole transaction. Make the earlier work uncommitted (for example `db.add` plus `flush`, or `import_cost_codes(commit=False)`) so the test proves the savepoint. |
| A5 | `backend/app/modules/seeding/service.py:170-177` | Race between `is_template_name_available` and `create_template_from_data`: a template with the same name created manually in between (manual creation does not take the `starter_pack` lock) raises `TemplateNameTakenError`, and the **whole** apply fails with 422 instead of skipping with `name_taken`. Catch `TemplateNameTakenError` and `TemplateSeedKeyTakenError` around the create (it already runs in its own savepoint) and record a skip. |
| A6 | `frontend/src/features/seeding/LoadStarterSetSlot.test.tsx` | AC10 names the Items empty state too, but only Cost codes and Templates are tested. The "others see nothing" branch (Field, for example) is also untested. Add one case for each. `ItemsPage` passes `context="catalog"`, so an `"items"` context value would read better. |
| A7 | `frontend/src/features/estimates/s2Placeholders.test.tsx` | Removing the placeholder entry also removed the only assertions that `/catalog/starter-sets` renders `CatalogSubNav` with its tabs, `min-h-11` and `overflow-x-auto`. Move a subnav assertion into `StarterSetsPage.test.tsx`. |
| A8 | Ticket, AC11 | The 375 px check in a real browser has not been done (the Build notes say so). The orchestrator or the S2-014 e2e should confirm the stacked cards, the full-screen sheet and the result view with no horizontal scroll. |

### Deviations judged
- **`SkippedPackRow` instead of `SkippedSeedRow`:** accepted. The catalog's `SkippedSeedRow` is already an OpenAPI schema with a different shape, so reusing the name would collide in the generated client.
- **Template line keeps no item link when its catalog item was skipped, unreported:** accepted. Line values (quantity, unit cost, markup, cost code) come from the pack and not from the item, so totals and content are unchanged. Only the convenience link is lost, and the item's own skip is already reported under `catalog_item`. Optionally mention it in the template note later.

### Verified (no finding)
- All-or-nothing: with `commit=True`, any failure after codes and items are flushed (including inside `create_template_from_data`'s savepoint) rolls back the request transaction. Non-`AppError` failures become 503 "Nothing was changed". `test_all_or_nothing` checks zero codes, items, templates and applied rows after the 503.
- Idempotence and non-destruction: matching uses seed key or code (codes), seed key or (code, name) (items), and seed key including archived (templates). Renamed, repriced and archived records are left alone; archived records are never restored. A second apply records an all-skipped history row (append-only, as designed).
- Layering: only `cost_codes.import_cost_codes`, `items.import_items`, `templates.find_templates_by_seed_keys`, `is_template_name_available`, `create_template_from_data` and `orgs.get_display_names` are called. No other module's models are touched in `app/`.
- Concurrency: `pg_advisory_xact_lock` per org runs before any read. Under READ COMMITTED the waiting transaction sees the first one's committed rows. `test_two_simultaneous_applies_one_set` passes. Its fixture cleans up committed rows in `finally`, and `test_db_isolation` passes after it in the same run.
- Tenancy: `organization_id` comes from `ctx` everywhere. The new table is in the registry with service list/get and API list. Scoped-route proofs exist for apply and list. Non-member requests get 404.
- Permissions: `org.manage` is checked on all three routes and in the service; PM, Office, Field, Client and Sub get 403 (parametrised test). The frontend makes no starter-pack calls without `org.manage` (tested).
- Money: pack amounts are `Decimal`. The Kitchen remodel template total `265170.00` after apply is asserted.
- Audit: one `starter_pack.applied` row with pack id, version, counts and actor. Each created record has `source=starter_pack` in its audit metadata.
- Migration: add-only, reversible, single head.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_list_packs_with_counts`, `test_apply_returns_added_and_skipped`; FE cards, confirm and result. The wrong item reason text is B1. |
| AC2 | yes | `test_creates_tree_items_and_templates_linked`, `test_all_or_nothing`; FE plain error and retry. A4 is about the strength of the commit=False test. |
| AC3 | yes | `test_second_apply_all_skipped`, `test_edited_records_untouched`, `test_archived_template_not_recreated`, `test_second_pack_adds_only_missing_shared_key_once` |
| AC4 | yes | `test_applied_history_recorded`, `test_list_applied`; FE badge and history |
| AC5 | yes | `test_apply_permissions.py`; FE PM and Office explanation with no API calls |
| AC6 | yes | tenancy section `seeding.py`, `test_apply_leaves_other_org_untouched`, `test_non_member_is_404` |
| AC7 | yes | `test_onboarding_hook.py` (wizard-style call, unknown type, commit=False) |
| AC8 | yes | `test_performance.py` (500 records under 5 s); FE disabled button with spinner, one POST (see A2) |
| AC9 | yes | `test_single_applied_audit_row_and_records_marked_seeded` |
| AC10 | partly | Cost codes and Templates are tested; Items is not (A6) |
| AC11 | partly | 44 px classes are asserted; the 375 px visual check is not done (A8) |
| AC12 | yes | `test_org_with_200_own_codes_collisions_skipped`, `test_archived_existing_code_not_restored_reason`, `test_template_name_taken_is_skipped`, `test_concurrency.py` |
