# Review: S2-011, round 1 (light review)

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:\Code\hb-wt\S2-011`, uncommitted changes on base `ad90d69` (S2-001) |
| Reviewed | 2026-12-13 |
| Checks run | Not rerun on request. The orchestrator ran `tests/seeding/packs` against S2-003's real pricing engine (PR #36): 30 passed, including `test_kitchen_remodel_exact` and `test_every_template_matches_expected_totals_json`. The developer ran the full suite green (2127 passed, 2 skipped on base). I recomputed the Kitchen remodel cost total by hand from the content: 220,975.00. Markup at 20% is 44,195.00, the grand total is 265,170.00 and the margin is 16.67%. All four match `expected_totals.json` and the test literals. I also checked that `released_keys.json` holds 336 keys, which matches the current pack contents (137 + 125 + 74). |

Scope: `backend/app/modules/seeding/packs/**`, `backend/tests/seeding/packs/**` and the ticket file. There are no endpoints, tables or permissions. The content is static data, so tenancy and roles don't apply (AC9).

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/tests/seeding/packs/test_keys.py:36-40` | `test_released_keys_still_present` checks only one direction: released keys must still exist. A key added to a pack but not recorded in `released_keys.json` isn't caught, so it could be renamed later without any test failing. Today the file matches the content exactly (336 keys). Assert `set(RELEASED[pack]) == set(_keys(pack))` so that every new key has to be recorded on purpose. The file stays append-only, because removing a key still fails the test. |
| A2 | `backend/tests/seeding/packs/test_totals.py:17-22` | The engine tests skip when `app.modules.estimates.pricing.price_estimate` is missing. After S2-003 merges, a later rename or move of the pricing module would skip them silently. The reference implementation would still pass, so AC5's link to the real engine would be lost. Remove the `skipif` (import `pricing` directly) as soon as S2-003 is on `main`. A small follow-up in S2-012 or S2-014 would do. |
| A3 | `backend/tests/seeding/packs/test_consistency.py:153-162` | `test_load_and_validate_under_1s` uses `importlib.reload` on `_library`, `home_builder`, `remodeler` and `specialty`. Afterwards `home_builder.PACK` is a new object while `PACKS[...]` still holds the old one. The two are equal (frozen dataclasses), but any later test that checks with `is` across them would fail depending on test order. Run the timing check in a subprocess, or time `validate_pack` over `PACKS.values()` together with a fresh import in `python -c`. |
| A4 | `backend/app/modules/seeding/packs/_library.py` (for example `window-double-hung-ea`, `hardwood-floor-sqft`, `floor-tile-sqft`, `exterior-door-ea`) | Several "…, installed" items are typed `MATERIAL`, so under DR-0028 they are taxable on their full installed price, labor included. Tax is 0.00 in every template today, so the totals are unaffected. Once a builder sets a rate, though, installed work would be taxed like material. The builder sanity check of the pack (DR-0028, still open) could confirm whether these should be `SUBCONTRACTOR`. If they change, update `expected_totals.json` only if the totals change, which they won't at a tax rate of 0.00. |
| A5 | Ticket Build notes | The build notes say the specialty pack has "14 divisions". The content has 12 (LAB, MAT, SUB, EQP, PRM, OVH, RFG, DCK, PNT, FLR, TOR, GEN), which still meets AC2's minimum of 12. Fix the note. Also, the design described roofing, decks, painting and flooring as children of the trade-neutral divisions, but they are separate top-level divisions. That is acceptable, but record it as a deviation. |
| A6 | `backend/app/modules/seeding/packs/remodeler.py` (Kitchen remodel) | This is content realism, not a code issue. The $265k kitchen includes a structural steel beam, 240 demolition hours and 160 supervision hours, which is high for a typical kitchen but required to reach AC5's $225k–$275k band. The human or a builder advisor still needs to review these numbers before the demo (DR-0028 "still open" item). |

## Checks against the brief
- **Schema:** the frozen dataclasses match the design. The only deviation is that `PackId` is defined in `schema.py` and re-exported from `packs/__init__.py`, and it is documented. `validate_pack` checks the following:
  - code and key uniqueness, missing and circular parents, code length 20 and name length 120
  - item references, names unique per cost code, and Decimal type, places, sign and maximum (it rejects floats via `type(x) is Decimal`)
  - template codes and item keys
  - the taxable flag against the DR-0028 default rule
  - that a line's cost type matches its item's
- **Stable keys (AC7):** keys are global and prefixed (`code:`, `item:`, `template:`). The home builder and remodeler packs build from one shared library, so their shared keys are identical by construction, and a test checks this too. Specialty keys (`code:LAB…`, `item:trade-*`) don't collide with the others. `released_keys.json` matches the content.
- **DR-0028:** all three templates have `tax_rate_pct = Decimal("0.00")`, and the test asserts it. The `is_taxable` flag follows the rule: labor and subcontractor lines are not taxable, while material, equipment, other and hand-typed allowance lines are. Optional lines are not included by default and are excluded from totals. Alternates aren't used.
- **No floats:** every value is built as `Decimal` from a string literal. Searching the pack sources for `float` finds nothing, and the only float in the tests is a deliberate negative test that `validate_pack` rejects.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_packs.py::test_three_packs_with_ids_names_descriptions_content`, `::test_each_pack_has_its_named_template`, `::test_registry_is_read_only` |
| AC2 | yes | `test_consistency.py::test_codes` (≥12 divisions, ≥2 children each, unique, parent present, two levels, lengths). The required remodeler and specialty divisions were checked by reading the content. |
| AC3 | yes | `test_consistency.py::test_items` (counts, codes, all five cost types, places, markup range, names unique per code) |
| AC4 | yes | `test_consistency.py::test_templates` (minimums, codes and items from the same pack, the three kitchen allowances, an optional line, cost type and taxable consistency) |
| AC5 | yes | `test_totals.py::test_kitchen_literals_match_json_reference_and_bounds`, `::test_kitchen_remodel_exact` (engine; passed against PR #36), `::test_every_template_matches_*`. See A2 about the skip. |
| AC6 | yes | `::test_number_limits`, `::test_group_names_non_empty`, `::test_load_and_validate_under_1s`, `::test_validate_pack_detects_problems` |
| AC7 | yes | `test_keys.py` (4 tests). See A1 for making the recorded-list check two-way. |
| AC8 | yes | `test_content_quality.py` (units, banned words, brand denylist, description sentence) |
| AC9 | yes | `test_packs.py::test_no_db_or_router_imports`. No router, table, migration or permission was added. |
