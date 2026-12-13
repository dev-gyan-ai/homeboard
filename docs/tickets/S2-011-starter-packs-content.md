# S2-011: Starter packs: cost codes, catalog items and an estimate template per business type

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 (seed data for M1 onboarding) |
| Size | M |
| Dependencies | S2-001, S2-003 |
| Branch | `ticket/S2-011-starter-packs-content` |

---

## User story
As a **new builder**, I want **ready-made cost codes, catalog items and an estimate template that fit my kind of business**, so that **I can price a real job on day one without typing a catalog first**.

## Context
Mission promise 1 ("start in minutes, using ready-made templates") and roadmap exit criterion "a new builder reaches the dashboard with seeded templates in under 3 minutes". M1 says to seed by business type: **home builder, remodeler, specialty trade**. This ticket delivers the **content** (data definitions only, versioned in the repository) and checks that each pack is internally consistent. Applying a pack to an organization is S2-012; the onboarding wizard is Sprint 6. The content is generic US residential pricing and clearly a starting point, not a quote: users edit it for their market.

## Acceptance criteria
- [ ] AC1: Three packs exist, each with an id (`home_builder`, `remodeler`, `specialty`), a display name, a one-line description, cost codes, catalog items and at least one estimate template. They are data definitions in the seeding module; no organization data is touched by this ticket.
- [ ] AC2: Cost codes per pack: at least 12 top-level divisions each with at least 2 child codes (for example `03 Concrete` with `03-100 Footings`, `03-200 Slabs`), codes unique within the pack, every child's parent present, no code longer than 20 characters, every name at most 120 characters. The home builder pack covers site work through finish and closeout (a division set based on the standard construction division numbering); the remodeler pack adds demolition, cabinetry, countertops, plumbing and electrical fixtures, tile and permits; the specialty pack is a trade-neutral set (labor, materials, subcontractors, equipment, permits, overhead) for roofing, decks, painting, flooring and similar trades.
- [ ] AC3: Catalog items per pack: at least 30 items (home builder and remodeler) and at least 20 (specialty), each with a name, an existing cost code of that pack, a cost type from the fixed list (every one of the five types appears in each pack), a unit, a unit cost with at most 2 decimals and not negative, and an optional default markup % between 0.00 and 999.99. Item names are unique per cost code.
- [ ] AC4: Estimate templates: the **remodeler pack includes "Kitchen remodel"** with at least 8 groups and 25 lines, using only cost codes and (where linked) catalog items from the pack, a global markup % and a tax rate, at least one allowance line (for example cabinets, countertops, appliances) and at least one optional line. The home builder pack includes "New home, single family" (at least 10 groups, 30 lines); the specialty pack includes one template for a typical job of that kind (for example "Roof replacement", at least 4 groups, 10 lines).
- [ ] AC5: Kitchen total: the "Kitchen remodel" template's grand total under the S2-003 rules (global markup applied, optional lines not included) is between `225000.00` and `275000.00`, and its exact figure, cost total, markup total and margin % are asserted by a test with the values written in the test, so that a later edit to the content cannot change them silently and the Sprint 2 demo can state its expected number. Margin % is between 15.00 and 35.00.
- [ ] AC6: Consistency tests (no database): for each pack, every code unique, every parent exists and is not circular, every item and template line references a code in the pack, every number obeys the money, percent and quantity limits (2 decimals, 2 decimals, 3 decimals), quantities are not negative, template group names are non-empty, and the pack loads and validates in under a second.
- [ ] AC7: Stable identity: each pack has a version number, and each cost code, item and template has a stable key in the pack (for example the code itself, or a short slug), so S2-012 can detect what has already been loaded and a later content update can add to a pack without duplicating. Keys are unique within a pack and never change once released; a test checks keys against a recorded list.
- [ ] AC8: Content quality: names are plain builder language (no brand names), units are common (`sq ft`, `LF`, `ea`, `hr`, `CY`, `day`), no price or text claims to be a quote or a legal or tax statement, and pack descriptions say "A starting point you can edit."
- [ ] AC9: No endpoint, screen, table or permission is added; tenancy and roles do not apply to the static definitions. Listing which packs exist is done through S2-012.

## Notes (decided by the human, 2026-12-12)
- Three packs exactly as in the spec (home builder, remodeler, specialty trade). Specialty is deliberately trade-neutral; trade-specific packs (roofing, decks, electrical) can follow from beta feedback.
- Pricing is rough national-average style numbers; the human (or a builder advisor) may want to review the Kitchen remodel numbers because the demo quotes the total.
- All amounts in USD.

## Out of scope
- Applying packs to an organization (S2-012); the onboarding wizard UI (Sprint 6); schedule and proposal boilerplate seeds (Sprints 3 and 4); regional price adjustment; CSV import (Phase 4).

## Dependencies
- **Depends on:** S2-001 (seeding package), S2-003 (calculation rules for the template totals).
- **Blocks:** S2-012, S2-014.
- **Can be built in parallel with:** S2-002, S2-004, S2-005, S2-006, S2-007, S2-008, S2-009, S2-010, S2-013 (it owns only the pack data and its consistency tests inside the seeding module; it starts alongside S2-002 and finishes its total assertion after S2-003 is merged).

---

## Technical approach
*(cto-architect)*

Ownership: `backend/app/modules/seeding/packs/*` (new) and `backend/tests/seeding/packs/`. Content is **typed Python data** (checked by mypy, bundled with the function like any module; no YAML library, no file I/O at import except the two small JSON fixtures read by tests and S2-014).

**Data / migrations:** none.

**Backend**
```
seeding/packs/
  __init__.py        # class PackId(StrEnum): HOME_BUILDER="home_builder"; REMODELER="remodeler"; SPECIALTY="specialty"
                     # PACKS: Mapping[PackId, StarterPack]; def get_pack(pack_id: PackId) -> StarterPack
  schema.py          # frozen dataclasses below + validate_pack(pack) -> list[str] (problems; empty = valid)
  home_builder.py  remodeler.py  specialty.py     # one `PACK = StarterPack(...)` each
  expected_totals.json   # {"template:kitchen-remodel": {"cost_total": "...", "markup_total": "...", "price_subtotal": "...",
                         #   "tax": "...", "grand_total": "...", "margin_pct": "...", "markup_pct": "..."}, ... one per template}
  released_keys.json     # {"home_builder": [...keys], "remodeler": [...], "specialty": [...]}: keys released so far (AC7)
```
`schema.py` (all money/percent/quantity are `Decimal` built from string literals, e.g. `D("19.99")`; enums from `catalog.enums.CostType` and `estimates.enums.LineType`):
```python
@dataclass(frozen=True) class PackCostCode: key: str; code: str; name: str; parent_key: str | None
@dataclass(frozen=True) class PackItem: key: str; name: str; cost_code_key: str; cost_type: CostType; unit: str; unit_cost: Decimal; default_markup_pct: Decimal | None
@dataclass(frozen=True) class PackLine: description: str; cost_code_key: str; quantity: Decimal; unit: str; unit_cost: Decimal
                                        markup_pct: Decimal | None = None; line_type: LineType = LineType.STANDARD; is_included: bool = False
                                        is_taxable: bool = True   # explicit in content (no dependency on S2-006's default rule); a test checks it matches the rule: False for labor/subcontractor
                                        item_key: str | None = None; cost_type: CostType | None = None   # if item_key is set, cost_type must equal the item's
@dataclass(frozen=True) class PackGroup: name: str; lines: tuple[PackLine, ...]; cost_code_key: str | None = None
@dataclass(frozen=True) class PackTemplate: key: str; name: str; description: str; global_markup_pct: Decimal; tax_rate_pct: Decimal; groups: tuple[PackGroup, ...]
@dataclass(frozen=True) class StarterPack: id: PackId; version: int; name: str; description: str
                                           cost_codes: tuple[PackCostCode, ...]; items: tuple[PackItem, ...]; templates: tuple[PackTemplate, ...]
```
- **Stable keys (AC7) are global, not per pack**, so the same thing in two packs is created once (S2-012 AC3): cost codes `code:<code>` (e.g. `code:03-100`), items `item:<slug>` (e.g. `item:drywall-hang-finish-sqft`), templates `template:<slug>` (`template:kitchen-remodel`). If two packs share a key, the entries must be identical (test). Keys never change after release; `released_keys.json` is append-only (test: every released key still exists).
- Codes follow a CSI-style division numbering (`01 General requirements`, `02 Site work` / `Demolition`, `03 Concrete`, … `33 Utilities`), children as `03-100`. Remodeler adds Demolition, Cabinetry, Countertops, Plumbing fixtures, Electrical fixtures, Tile, Permits; Specialty is trade-neutral (Labor, Materials, Subcontractors, Equipment, Permits and fees, Overhead, with roofing/decks/painting/flooring children). At least 12 divisions × 2 children each (AC2).
- Items: ≥30 (home builder, remodeler), ≥20 (specialty), all five cost types present per pack (AC3); generic names, common units (`sq ft`, `LF`, `ea`, `hr`, `CY`, `day`), no brand names (AC8).
- Templates (AC4): remodeler "Kitchen remodel" (≥8 groups, ≥25 lines, global markup e.g. `20.00`, tax rate `0.00` (all templates), ≥1 allowance line such as "Cabinet allowance", "Countertop allowance", "Appliance allowance", ≥1 optional line); home builder "New home, single family" (≥10 groups, ≥30 lines); specialty "Roof replacement" (≥4 groups, ≥10 lines). Pack descriptions include "A starting point you can edit."
- **Kitchen total (AC5):** the content author tunes quantities/prices so that, under `estimates.pricing.price_estimate` with optional lines not included, the grand total is in 225,000.00..275,000.00 and margin 15.00..35.00 %, then records the exact strings in `expected_totals.json` **and** as literals in the test. The JSON file is the "documented value" S2-014 reads.

**Frontend:** none.

**Security and tenancy:** not applicable (static definitions, AC9). No organization data is touched; nothing is exposed until S2-012.

**Tests to write (mapped to ACs)** (`backend/tests/seeding/packs/`, no database):
| AC | Tests |
|---|---|
| AC1 | `test_packs.py::test_three_packs_with_ids_names_descriptions_content` |
| AC2 | `test_consistency.py::test_codes` (per pack: ≥12 top-level with ≥2 children each, unique keys and codes, parents exist, no cycles, code ≤20, name ≤120) |
| AC3 | `::test_items` (counts, existing code, all five cost types, unit_cost ≤2 places and ≥0, markup 0..999.99 ≤2 places, names unique per code) |
| AC4 | `::test_templates` (group/line minimums, codes and item keys from the same pack, allowance and optional present in Kitchen remodel, `item_key` cost type consistent) |
| AC5 | `test_totals.py::test_kitchen_remodel_exact` (literal expected strings == engine result == `expected_totals.json`; range and margin bounds); `::test_every_template_matches_expected_totals_json` |
| AC6 | `::test_number_limits` (all Decimals: places and signs via `as_tuple`, never floats: `type(x) is Decimal`), `::test_group_names_non_empty`, `::test_load_and_validate_under_1s`; `validate_pack` returns no problems for each pack |
| AC7 | `test_keys.py::test_keys_unique_and_prefixed`, `::test_shared_keys_identical_across_packs`, `::test_released_keys_still_present`, `::test_version_is_positive_int` |
| AC8 | `test_content_quality.py` (allowed units list; banned words list: "quote", "guarantee", "tax advice", brand-name denylist; description sentence present) |
| AC9 | `test_packs.py::test_no_db_or_router_imports` (module import graph: no `sqlalchemy`, no `fastapi`) |

**Risks / open questions:**
- **Pricing realism:** numbers are rough national-average style. The human (or a builder advisor) should review the Kitchen remodel content before the demo, since the demo states its total.
- **Decided (human, 2026-12-12):** every starter template's tax rate is `0.00` (sales tax varies by state; the builder sets it per estimate, and S2-014 sets a rate explicitly). Settled by the orchestrator, 2026-12-12. The Kitchen expected totals therefore have `tax = "0.00"`.

**Work split and order:** backend-dev only (sonnet is fine; content + tests). Start with codes/items/template structure; add `test_totals.py` once S2-003 is merged.

---

## Build notes
*(backend-dev / frontend-dev)*
**Build notes (backend-dev, 2026-12-13)**
- New: `backend/app/modules/seeding/packs/` with `__init__.py` (PACKS, get_pack, PackId re-export), `schema.py` (dataclasses, `PackId`, `validate_pack`, `default_taxable`), `_library.py` (shared cost codes and items so shared keys are identical by construction), `home_builder.py`, `remodeler.py`, `specialty.py`, `expected_totals.json`, `released_keys.json`.
- Sizes: home builder 17 divisions / 61 codes / 75 items; remodeler 15 / 54 / 70; specialty 14 / 43 / 30. Templates: "New home, single family" (13 groups, 52 lines), "Kitchen remodel" (12 groups, 35 lines, 3 allowances, 2 optional), "Roof replacement" (4 groups, 15 lines). All: global markup 20.00, tax 0.00.
- Kitchen remodel under the S2-003 rules: cost 220975.00, markup 44195.00, price/grand total 265170.00, tax 0.00, margin 16.67 %, markup 20.00 %. New home grand total 745980.00; roof 23722.80 (in `expected_totals.json`).
- Deviation: `PackId` is defined in `schema.py` (to avoid a circular import) and re-exported from `packs/__init__.py`; `from app.modules.seeding.packs import PackId` works as designed. Division `02` is shared and named "Site work and demolition" (home builder children 02-100..300, remodeler 02-400/500) so the global `code:<code>` keys stay identical across packs. Specialty codes use letter prefixes (LAB, MAT, ...), items use `item:trade-*` slugs.
- The engine-based total tests (`test_kitchen_remodel_exact`, `test_every_template_matches_expected_totals_json`) are skipped with reason "needs S2-003" until `app.modules.estimates.pricing.price_estimate` exists (they un-skip by themselves; they use `PricingLine`/`PricingSettings` exactly as in the S2-003 design). Until then the literals are also checked against an independent reference implementation of the S2-003 rules inside `test_totals.py`.
- The human should review the Kitchen remodel numbers before the demo (the demo quotes 265,170.00).


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
- `docker compose run --rm api ruff check . && ruff format --check . && mypy app`: clean.
- `docker compose run --rm api pytest`: 2127 passed, 2 skipped (the two "needs S2-003" tests); `tests/seeding/packs`: 28 passed, 2 skipped.
- AC map: AC1 `test_packs.py::test_three_packs_with_ids_names_descriptions_content`; AC2 `test_consistency.py::test_codes`; AC3 `::test_items`; AC4 `::test_templates`; AC5 `test_totals.py::test_kitchen_literals_match_json_reference_and_bounds` (+ engine tests, skipped until S2-003); AC6 `::test_number_limits`, `::test_group_names_non_empty`, `::test_load_and_validate_under_1s`, `::test_validate_pack_detects_problems`; AC7 `test_keys.py` (4 tests); AC8 `test_content_quality.py` (3 tests); AC9 `test_packs.py::test_no_db_or_router_imports`.

---

## Review
*(code-reviewer)*
**Round 1 (light review, 2026-12-13): APPROVE.** 0 blocking, 6 advisory findings. See [docs/reviews/S2-011-review-1.md](../reviews/S2-011-review-1.md).
- Schema, global stable keys and `released_keys.json` (336 keys) match the content and the design. Every template has tax 0.00 per DR-0028, the taxable flags follow the default rule, and no floats are used.
- I recomputed the Kitchen remodel by hand: cost 220,975.00, markup 44,195.00, grand total 265,170.00, margin 16.67%. These match the literals and the JSON, and the engine tests passed against PR #36.
- Advisory: make the released-keys check two-way (A1); remove the S2-003 `skipif` once S2-003 is on `main` (A2); avoid `importlib.reload` in the timing test (A3); check the tax type of the "installed" material items during the builder sanity check (A4); correct the build note that says the specialty pack has 14 divisions (it has 12) (A5); the human still needs to review the kitchen pricing before the demo (A6).
