# S2-012: Apply a starter pack to an organization (load starter set, plus onboarding hook)

| Field | Value |
|---|---|
| Status | approved |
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

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
