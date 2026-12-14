# S2-012: Apply a starter pack to an organization (load starter set, plus onboarding hook)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 (seed data for M1 onboarding) |
| Size | M |
| Dependencies | S2-001, S2-002, S2-004, S2-010, S2-011 |
| Branch | `ticket/S2-012-apply-starter-pack-to-organization` |

---

## User story
As an **owner**, I want **to load a starter set for my kind of business into my organization**, so that **I get cost codes, catalog items and an estimate template in one click**. As the **Sprint 6 onboarding wizard**, I want **one call that applies the pack for the chosen business type**, so that **a new builder lands on a dashboard that already has templates**.

## Context
S2-011 holds the pack content; S2-002, S2-004 and S2-010 hold the places it goes. This ticket loads a pack into one organization, safely and repeatably, from two entry points: (1) an Owner-only "Load starter set" action in the Catalog area (and in the empty states of cost codes, items, and templates), and (2) a service function the Sprint 6 onboarding wizard (M1) and organization creation will call. The roadmap exit criterion is a new builder reaching the dashboard with seeded templates in under 3 minutes.

## Acceptance criteria
- [ ] AC1: Given an Owner, when they open "Load starter set", then they see the three business types with a name, description and counts (cost codes, items, templates), choose one and confirm; the result screen then shows how many cost codes, items and templates were added and how many were skipped.
- [ ] AC2: Applying a pack adds its cost codes (with the tree preserved), its catalog items (linked to the new or existing codes) and its estimate templates to the organization, using the services of the catalog and estimates modules, in **one all-or-nothing operation**: if any part fails, nothing from the pack is kept and the user sees a clear error.
- [ ] AC3: Idempotent and non-destructive: applying the same pack twice adds nothing the second time (reports everything as skipped) and never duplicates; things are matched by the stable keys from S2-011; anything the organization already has or has edited (renamed, repriced, archived) is left exactly as it is, never overwritten and never restored. Applying a different pack afterwards adds only what is missing; a code that exists in both packs is created once.
- [ ] AC4: Records applied packs for the organization (pack id, version, who, when, counts) so the UI can show "Loaded: Remodeler, version 1" and so a later pack version can be offered; the history is visible to the Owner.
- [ ] AC5: Permissions: only the Owner (`org.manage`) can apply a pack; Project Manager, Office, Field, Client and Sub get 403 (Project Manager and Office see the "Load starter set" area only as an explanation "Ask the owner to load the starter set"). The action is hidden for roles that cannot use it.
- [ ] AC6: Tenancy: applying a pack only ever creates records in the caller's organization; another organization's data is never read or changed (404 for non-members), and the applied-pack record is registered in the tenant-isolation registry with get and list isolation tests; the apply route has a scoped-route proof test showing organization A applying a pack leaves organization B untouched.
- [ ] AC7: Onboarding hook: the seeding service exposes a function `apply for a new organization` that takes an organization, a business type (`home_builder`, `remodeler`, `specialty`) and an acting Owner, can be called by Sprint 6's wizard (and by organization creation) without an HTTP request, applies the matching pack with the same rules, and returns the counts. Calling it with an unknown business type fails with a clear error and nothing is applied. In this sprint no existing flow calls it automatically; a test calls it as the wizard would.
- [ ] AC8: Speed and size: applying any pack finishes within 5 seconds on the test database (it does not need a background job), and a pack with up to 500 records is supported; the Owner sees a progress state and the button is disabled while running so a double click cannot apply twice (the second call is safe by AC3).
- [ ] AC9: Audit: each application writes one audit-log entry (organization, pack id and version, counts, actor); the created records are marked in the audit trail as created by seeding, not by hand.
- [ ] AC10: Empty-state links: the empty states of Cost codes, Items and Templates show "Load starter set" to the Owner; Office and Project Manager see the explanation text from AC5.
- [ ] AC11: Mobile: at 375 px the pack choice is stacked cards with 44 px buttons, the confirmation is a full-screen sheet and the result is readable without horizontal scroll.
- [ ] AC12: Edge cases: an organization that already has 200 of its own cost codes can still apply a pack (matches by code skip collisions where the same code exists with a different name; the existing one wins and is reported as skipped); an archived existing code is not restored (reported as skipped with the reason); a pack applied by two Owners at the same moment produces one set of records.

## Out of scope
- The onboarding wizard UI, the business-type question and automatic application at sign-up (Sprint 6, M1); schedule, proposal and checklist seeds (Sprints 3 and 4); un-applying a pack; updating records when a new pack version ships; custom or uploaded packs (CSV import, Phase 4).

## Dependencies
- **Depends on:** S2-001, S2-002 (cost code service), S2-004 (item service), S2-010 (template service), S2-011 (pack content).
- **Blocks:** S2-014; Sprint 6 onboarding (consumes AC7).
- **Can be built in parallel with:** S2-007, S2-008, S2-009, S2-013 (different files: it owns the seeding module's apply logic and the Load starter set screens and slot).

---

## Technical approach
*(cto-architect)*

Ownership: `backend/app/modules/seeding/{models,schemas,service,router}.py`, `tests/tenancy/sections/seeding.py`, `backend/tests/seeding/apply/`, `frontend/src/features/seeding/*` (incl. `LoadStarterSetSlot.tsx` and `StarterSetsPage.tsx`). It only **calls** the import services of S2-002, S2-004 and S2-010; it never touches their tables.

**Data / migrations:** one add-only migration `…_applied_starter_packs`.

`applied_starter_packs`: `id`; `organization_id` NOT NULL FK; `pack_id varchar(30) NOT NULL` (CHECK in the three ids); `pack_version int NOT NULL`; `applied_by_user_id` UUID NULL FK `users.id`; `applied_at timestamptz NOT NULL default now()`; `counts jsonb NOT NULL` (`{"cost_codes": {"added": n, "skipped": n}, "items": {…}, "templates": {…}}`); `skipped jsonb NOT NULL default '[]'` (list of `{kind, key, reason}`, capped at 500). Index `(organization_id, applied_at DESC)`. Append-only (every application is recorded, including all-skipped ones).

**Backend** (`seeding/`, tag `seeding`, function names prefixed `seeding_`).

*Schemas*
- `StarterPackOut{id: PackId, version, name, description, counts: PackCounts{cost_codes, items, templates}}`.
- `KindResult{added: int, skipped: int}`; `PackApplyResult{applied_pack_id: UUID, pack_id, pack_version, cost_codes: KindResult, items: KindResult, templates: KindResult, skipped: list[SkippedSeedRow]}`.
- `AppliedPackOut{id, pack_id, pack_version, applied_by: PersonRef | None, applied_at, counts}`.

*Service*
```python
def list_starter_packs() -> list[StarterPackOut]                                         # static, from packs.PACKS
async def apply_starter_pack(db, ctx, pack_id: PackId, *, commit: bool = True) -> PackApplyResult    # ctx.require(ORG_MANAGE)
async def apply_pack_for_new_organization(db, ctx, *, business_type: PackId, commit: bool = True) -> PackApplyResult
    # Sprint 6 onboarding / org creation hook (AC7): same as apply_starter_pack; business_type validated against PackId
    # (unknown value → BusinessRuleError "unknown_business_type", nothing applied). ctx must be the new organization's Owner context.
async def list_applied_packs(db, ctx) -> list[AppliedPackOut]                            # ORG_MANAGE
async def get_applied_pack(db, ctx, applied_id: UUID) -> AppliedPackOut                  # ORG_MANAGE; registry get op
```
**Apply algorithm (AC2, AC3, AC8, AC12), one transaction:**
1. `ctx.require(ORG_MANAGE)`; `pack = get_pack(pack_id)`; `origin = SeedOrigin(pack.id, pack.version)`.
2. `SELECT pg_advisory_xact_lock(hashtextextended('starter_pack:' || :org_id, 0))`: serialises concurrent applies **per organization** (two Owners at once: the second waits, then finds everything present and skips it). The unique `seed_key` and name indexes are the backstop.
3. `catalog.cost_codes.service.import_cost_codes(db, ctx, rows, origin=origin, commit=False)` (rows mapped from `PackCostCode`, parent-first). Matching by seed key or code; existing/edited/archived are skipped, never changed or restored.
4. `catalog.items.service.import_items(db, ctx, rows, cost_code_ids_by_key=result.ids_by_key, origin=origin, commit=False)`.
5. Templates: `estimates.templates.service.find_templates_by_seed_keys` → skip existing (`exists`); `is_template_name_available` false → skip (`name_taken`); else `create_template_from_data(db, ctx, data, seed_key=…, origin=origin, commit=False)` with cost code ids from step 3 and `catalog_item_id`s from step 4 (a line whose code or item was skipped and is unavailable keeps the existing org code if one matched by key, else `NULL` and is reported in `skipped` as `line_cost_code_unavailable`; the template is still created).
6. Insert `applied_starter_packs`; audit `starter_pack.applied {pack_id, pack_version, counts}` (one row, AC9; each created record also has its own audit row with `source=starter_pack` from the import services).
7. Commit once (`commit=True`), so any exception rolls everything back (AC2): the router maps errors to the standard envelope ("Couldn't load the starter set. Nothing was changed.").
Performance (AC8): ~70 codes + ~40 items + 1 template of ~30 lines = a few bulk inserts; target < 2 s locally; tested < 5 s with a synthetic 500-record pack. No background job.

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/starter-packs` | | 200 `list[StarterPackOut]` | `ORG_MANAGE` |
| `POST /api/v1/starter-packs/{pack_id}/apply` | | 200 `PackApplyResult`; 422 unknown pack (path is the `PackId` enum) | `ORG_MANAGE` |
| `GET /api/v1/starter-packs/applied` | | 200 `list[AppliedPackOut]` | `ORG_MANAGE` |
(`/applied` is a GET and `/{pack_id}/apply` a POST, so they never collide.)

**Frontend** (`features/seeding/`):
- `queries.ts`: `starterPacksQuery` (`["org", orgId, "starter-packs"]`), `appliedPacksQuery` (`["org", orgId, "starter-packs", "applied"]`); `useApplyPack` invalidates `["org", orgId, "catalog"]`, `["org", orgId, "estimate-templates"]` and the applied list.
- `StarterSetsPage.tsx` (replaces placeholder; keeps `CatalogSubNav`): for `org.manage`: pack cards stacked below `md` (name, description, counts, "Loaded: Remodeler, version 1" badge from the applied list, "Load" button `min-h-11`); "Load" opens `ApplyPackSheet` (full-screen below `md`: what will be added, "Existing items are never changed", "Load starter set" button disabled and showing a spinner while running, AC8); result view: added/skipped per kind and the skipped reasons list; applied history (who, when, version). For other roles: the explanation "Ask the owner to load the starter set" (no API calls).
- `LoadStarterSetSlot.tsx` (`{context}`), rendered in the empty states of Cost codes, Items, Templates and the catalog picker: Owner → a "Load starter set" link to `/catalog/starter-sets`; PM/Office → the explanation text; others → nothing.

**Security and tenancy:** `org.manage` on the routes and in the service (PM, Office, Field, Client, Sub 403; non-members 404 via `get_tenant_context`). All records are created through the catalog/estimates services with the caller's `ctx`, so `organization_id` always comes from `TenantContext`; pack content contains no organization ids. The advisory lock key includes the org id, so organizations never block each other. Audit as above.

**Tests to write (mapped to ACs)** (`backend/tests/seeding/apply/`):
| AC | Tests |
|---|---|
| AC1 | `test_apply_api.py::test_list_packs_with_counts`, `::test_apply_returns_added_and_skipped`; FE `StarterSetsPage.test.tsx` (cards, confirm, result) |
| AC2 | `::test_creates_tree_items_and_templates_linked` (items point to the new codes, template lines to codes and items); `::test_all_or_nothing` (monkeypatch `create_template_from_data` to raise: zero codes, items, templates, applied rows) |
| AC3 | `::test_second_apply_all_skipped`; `::test_edited_records_untouched` (rename a code, reprice an item, archive a code, rename a template: re-apply changes none, restores none); `::test_second_pack_adds_only_missing_shared_key_once` |
| AC4 | `::test_applied_history_recorded`; `::test_list_applied` |
| AC5 | `test_apply_permissions.py`: Owner 200; PM, Office, Field, Client, Sub 403 on all three routes; FE slot variants per role |
| AC6 | section `seeding.py`: resource `applied_starter_pack` (table `applied_starter_packs`; api list `GET /api/v1/starter-packs/applied`; service get/list); `ScopedRoute("POST /api/v1/starter-packs/{pack_id}/apply", proof="tests/seeding/apply/test_apply_api.py::test_apply_leaves_other_org_untouched")` (row counts of org B's codes/items/templates/applied packs unchanged); `ScopedRoute("GET /api/v1/starter-packs", proof="…::test_list_packs_has_no_org_data")` (static catalogue behind a tenant permission check) |
| AC7 | `test_onboarding_hook.py::test_apply_for_new_org_like_wizard` (fresh org via `orgs.service.create_organization`, owner ctx, `business_type="remodeler"`, counts returned, no HTTP); `::test_unknown_business_type_nothing_applied` |
| AC8 | `::test_apply_under_5s_with_500_records` (synthetic pack injected via monkeypatching `PACKS`); FE button disabled while pending |
| AC9 | `::test_single_applied_audit_row_and_records_marked_seeded` |
| AC10, AC11 | FE `LoadStarterSetSlot.test.tsx` (Owner link; PM/Office text); manual 375 px check of cards, sheet and result |
| AC12 | `::test_org_with_200_own_codes_collisions_skipped`; `::test_archived_existing_code_not_restored_reason`; `test_concurrency.py::test_two_simultaneous_applies_one_set` (two sessions, `asyncio.gather`; record counts equal a single apply) |

**Risks / open questions:**
- **Org creation hook:** AC7 says organization creation "will" call it; S0-007's `create_organization` runs before any Owner `TenantContext` exists. Sprint 6 should call `apply_pack_for_new_organization` right after creation with a context built for the new owner (S0-007/S0-009 already build contexts per request). If S6 needs a context-free variant, add `system_apply_pack_for_new_organization(db, *, organization_id, owner_user_id, business_type)` then; not built now.
- `pg_advisory_xact_lock` is plain Postgres (Neon supports it on the pooled endpoint within a transaction).

**Work split and order:** 1) backend-dev (opus: bulk writes across modules, concurrency): migration, model, schemas, service, router, section, tests. 2) frontend-dev: `make gen-api`; queries, page, sheet, slot, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev)**
- Migration `29a736916ad2_applied_starter_packs` (down revision `062651eda1ca`): table `applied_starter_packs`, index `(organization_id, applied_at DESC)`, CHECKs on pack id and version. Add-only; downgrade drops it.
- Files: `backend/app/modules/seeding/{models,schemas,service,router}.py`, migration, `backend/tests/seeding/apply/*`, `backend/tests/tenancy/sections/seeding.py`, regenerated API client.
- Service as designed: `list_starter_packs`, `apply_starter_pack`, `apply_pack_for_new_organization` (accepts `PackId` or a plain string; unknown value gives 422 code `unknown_business_type`, nothing applied), `list_applied_packs`, `get_applied_pack`. Per-organization advisory lock `starter_pack:<org_id>` first, then `import_cost_codes`, `import_items`, templates, one `applied_starter_packs` row, one `starter_pack.applied` audit row, one commit.
- Transaction handling (S2-010 review A2): `commit=True` rolls back the whole caller transaction on any failure; `commit=False` runs everything inside one savepoint of the apply function, so the caller's earlier work survives a failure. A non-`AppError` failure becomes 503 "Couldn't load the starter set. Nothing was changed." (logged); `AppError`s (e.g. 422) pass through unchanged.
- Skipped rows (response `skipped`, stored capped at 500): `{kind: cost_code|catalog_item|estimate_template, key, reason}` with reasons `exists`, `archived`, `parent_unavailable`, `cost_code_unavailable`, `name_taken`, `line_cost_code_unavailable`. Per-kind `skipped` counts count whole records; `line_cost_code_unavailable` is a note on a template that was still created and is not counted as a skipped template. Archived templates are reported as `exists` (the template service does not say they are archived).
- Deviation: the response row type is named `SkippedPackRow` (the ticket said `SkippedSeedRow`) because catalog's `SkippedSeedRow` already exists as another OpenAPI schema with a different shape.
- Deviation: template lines whose catalog item was skipped keep `catalog_item_id = NULL` silently (only the missing cost code case is reported, as designed).
- Org-creation hook is not wired into any flow (per the ticket); Sprint 6 calls `apply_pack_for_new_organization` with the new Owner's context.

**Frontend (frontend-dev)**
- `frontend/src/features/seeding/`: `queries.ts` (starter packs, applied history, `useApplyPack` which invalidates catalog, estimate-templates and applied queries), `messages.ts` (plain wording for every skip reason and the apply error; the server's own text is never shown), `StarterSetsPage.tsx` (owner: stacked pack cards with counts, "Loaded: <name>, version n" badge, history with who and when; others: "Ask the owner to load the starter set." and no API calls), `ApplyPackSheet.tsx` (full-screen below `md`; "Existing items are never changed"; button disabled with spinner while running; result view with added/skipped per kind and the skipped reasons), `LoadStarterSetSlot.tsx` (optional `context`: catalog, cost-codes, templates, settings; owner link, explanation for roles that see the catalog, nothing for others).
- Callers now pass a context (cost codes, items, catalog picker, templates). The S2-001 "Coming soon" placeholder test for `/catalog/starter-sets` was removed from `s2Placeholders.test.tsx` since the screen is real.
- Existing `SkippedItemRow` is not reused (it models S2-004 import rows with different fields); the pack rows have their own list.
- Review round 1 fixes: skip wording now depends on kind and reason (an item `name_taken` reads "You already have an item with this name under the same cost code."); skipped rows show readable labels derived from the pack key (the response carries no names; adding names would need a backend change); the sheet cannot be closed while the load runs (mutation lifted into the sheet; Escape, overlay and X are ignored until it finishes); added tests for the Items empty state, Field and sub-navigation; slot has an `items` context.
- Unchecked: real-browser 375 px pass (layout uses stacked cards, `min-h-11` controls, full-width sheet; not viewed in a browser).
- Review round 1 fixes: A3 documented in the `apply_starter_pack` docstring (the S2-002 cost code rollback on a lost race is outside this ticket's files); A4 test now uses uncommitted earlier work (`import_cost_codes(commit=False)`); A5 a lost template name or seed key race is now a `name_taken` / `exists` skip (new test `test_template_name_race_is_a_skip`).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend:** full suite (run once, tenancy suite separately): `pytest tests/tenancy` 308 passed (13 min); `pytest --ignore=tests/tenancy` 2452 passed, 1 failed (`test_db_isolation`, caused by my concurrency fixture leaving committed rows; fixed by adding cleanup, then `tests/seeding` + `tests/test_db_isolation.py` 67 passed). Lint: `ruff check`, `ruff check --extend-select RUF100`, `ruff format --check`, `mypy app` (181 files), `mypy --explicit-package-bases -p tests.tenancy` (33 files) all clean. Migration upgrade, downgrade -1 and upgrade verified. `gen:api` run (frontend `src/api/schema.d.ts` updated). `pytest tests/seeding/apply`: 32 passed. AC mapping: AC1 `test_list_packs_with_counts`, `test_apply_returns_added_and_skipped`; AC2 `test_creates_tree_items_and_templates_linked`, `test_all_or_nothing`, `test_failure_with_commit_false_keeps_callers_earlier_work`; AC3 `test_second_apply_all_skipped`, `test_edited_records_untouched`, `test_archived_template_not_recreated`, `test_second_pack_adds_only_missing_shared_key_once`; AC4 `test_applied_history_recorded`, `test_list_applied`; AC5 `test_apply_permissions.py`; AC6 tenancy section `seeding.py` plus `test_apply_leaves_other_org_untouched`, `test_list_packs_has_no_org_data`, `test_non_member_is_404`; AC7 `test_onboarding_hook.py`; AC8 `test_performance.py` (500 records); AC9 `test_single_applied_audit_row_and_records_marked_seeded`; AC12 `test_org_with_200_own_codes_collisions_skipped`, `test_archived_existing_code_not_restored_reason`, `test_template_name_taken_is_skipped`, `test_concurrency.py::test_two_simultaneous_applies_one_set`.

---

**Frontend:** full `npm test` 109 files / 1060 tests passed; `npm run lint`, `typecheck`, `format:check` clean. AC mapping: AC1 `StarterSetsPage.test.tsx` (cards with counts; confirm, apply, result with reasons); AC2 (apply failure shows plain error and no success, retry works); AC4 (badge and history); AC5 (PM and Office explanation, no starter-pack calls); AC8 (button disabled with progress, one POST, cache refresh after apply); AC10 `LoadStarterSetSlot.test.tsx` (owner link on cost codes and templates; PM and Office text); AC11 44 px controls asserted, 375 px visual check not done.
## Review
*(code-reviewer)*

**Round 1 (2026-12-13): CHANGES REQUESTED** ([review](../reviews/S2-012-review-1.md)). 1 blocking, 8 advisory.
- B1: the frontend skip-reason text for `name_taken` always says "Another template already uses this name.", but items are skipped with `name_taken` too, so a skipped item shows a false reason. Choose the label by kind and reason, and add a test.
- Backend verified: all-or-nothing (503 path rolls back), idempotence, layering (services only), per-org advisory lock with the concurrency test, tenancy registry and proofs, permissions, audit, Decimal totals (265,170.00), and the concurrency fixture cleanup (`test_db_isolation` passes). Deviations (`SkippedPackRow` name, silent item-link drop) accepted.

**Round 2 (2026-12-13): APPROVE** ([review](../reviews/S2-012-review-2.md)). B1 resolved: skip text is chosen by kind and reason. A2, A4, A5, A6 and A7 are fixed. A3 is accepted as documented (follow-up: savepoint in S2-002 `import_cost_codes`). A8 is open: the 375 px browser check. New advisory items A9 and A10 are test-strength only. 0 blocking.
