# S2-003: Estimate calculation rules (the money math, with unit tests)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | S |
| Dependencies | S2-001 |
| Branch | `ticket/S2-003-estimate-calculation-rules-and-money-math` |

---

## User story
As a **builder**, I want **every estimate total to be computed by one set of rounding rules that never drifts by a cent**, so that **the numbers in my estimate, proposal, budget and invoices always agree**.

## Context
Estimate totals feed proposals (Sprint 3), the original budget (Sprint 5) and invoices (Sprint 6), so the math must be defined once and tested before any screen uses it. This ticket delivers a pure calculation service (no screens, no tables) that later tickets (S2-006, S2-008, S2-009, S2-010, S2-011, S2-013) call; nothing else computes estimate money. Rules from the human decisions: `NUMERIC(14,2)`, `Decimal`, strings in JSON, never floats. CLAUDE.md rule 10: money logic needs unit tests.

## Acceptance criteria
The calculation takes a list of lines and estimate-level settings and returns line results and totals. Every number below is exact `Decimal` arithmetic with **half-up rounding (0.005 becomes 0.01)** to 2 decimal places.
- [ ] AC1: Line cost: `quantity x unit cost`, rounded once at the line. Example: quantity `2.500` x unit cost `19.99` = `49.98` (49.975 rounds up).
- [ ] AC2: Line markup: `line cost x markup % / 100`, rounded once at the line; line price = line cost + line markup. A line's own markup % wins when set (including `0.00`, which is a real override); when a line has no markup % it inherits the estimate's global markup %. Example: cost `49.98` at 15% gives markup `7.50` (7.497 rounds up) and price `57.48`. Example: cost `0.05` at 10% gives markup `0.01` and price `0.06`.
- [ ] AC3: Inclusion: standard lines and allowance lines count toward the subtotal and grand total. Optional lines count only when marked included (default not included). Alternate lines never count in the grand total in this sprint. Not-counted lines still get their own cost, markup and price, and are summed into separate "optional total" and "alternates total" figures.
- [ ] AC4: Totals are sums of the already-rounded line values; they are never re-rounded or recomputed from unrounded parts. Totals returned: cost total, markup total, price subtotal, allowance subtotal (informational, already inside the subtotal), optional total, alternates total, taxable subtotal, tax, grand total, and per group the same cost, markup and price figures.
- [ ] AC5: Tax: tax = `taxable subtotal x tax rate % / 100`, rounded **once at the total level**, never per line. Taxable subtotal = the price of counted lines flagged taxable. Example: taxable subtotal `57.48` at 8.25% gives tax `4.74` (4.7421); `10.10` at 5% gives `0.51` (0.505 rounds up). Grand total = price subtotal + tax (example `57.48 + 4.74 = 62.22`).
- [ ] AC6: Percentages: markup % on cost = `markup total / cost total x 100` and margin % = `markup total / price subtotal x 100` (profit as a share of price), each rounded half-up to 2 decimals; both are `0.00` when their denominator is `0.00`. Example: markup `7.50`, cost `49.98`, price `57.48` gives markup 15.01% and margin 13.05%. Margin is never above 100.00.
- [ ] AC7: Inputs are validated: quantity up to 3 decimals and not negative, unit cost and money 2 decimals and not negative, markup and tax rates 0.00 to 999.99. Invalid inputs raise a clear business error naming the line and field; the engine never returns a partial result.
- [ ] AC8: Edge cases: an empty estimate returns all zeros as `0.00` strings; a line with quantity `0` has zero cost and price; a very large estimate (999,999,999,999.99 total) does not overflow the 14-digit money column and a total that would is rejected with a clear message; 1,000 lines compute in well under a second; results are deterministic regardless of line order.
- [ ] AC9: Output shape: all money and percentages are returned as strings with exactly 2 decimals, quantities with up to 3; no float appears anywhere in the code path (verified by a test that feeds floats and expects rejection).
- [ ] AC10: Tests: there are unit tests (no database) for every example above, for half-up versus banker's rounding at 0.005, 0.015 and 0.025, for inheritance of global markup, for optional included and excluded, for alternates, for allowances, for tax at total level (a case where per-line tax would differ by a cent), for the percentage formulas with zero denominators, and a property test that grand total equals the sum of the group price totals plus tax.
- [ ] AC11: No endpoint, screen or table is added; permissions and tenancy do not apply (pure function), and the service is importable by other modules through the estimates module's public service interface.

## Notes (decided by the human, 2026-12-12)
- Margin is profit divided by price (the number a builder compares with their target), and markup % is profit divided by cost.
- Unit cost has 2 decimal places (matches `NUMERIC(14,2)`); costs needing fractions of a cent should use a different unit (for example per 100 sq ft).
- Optional items are off by default; alternates are not counted until a later sprint (proposals, Sprint 3, lets the client pick them).

## Out of scope
- Persisting totals, screens, taxes by jurisdiction, multiple tax rates, discounts, retainage, overhead lines.
- Currency other than the organization's single currency (USD assumed).

## Dependencies
- **Depends on:** S2-001 (shared rounding helper, percent and quantity types, estimates package).
- **Blocks:** S2-006, S2-008, S2-011 (template total assertion), S2-013, S2-014.
- **Can be built in parallel with:** S2-002, S2-005, S2-011 (S2-011's total assertion lands after this merges). It owns only the calculation file and its tests in the estimates package.

---

## Technical approach
*(cto-architect)*

Two new files, owned only by this ticket: `backend/app/modules/estimates/pricing.py` (pure engine) and `backend/app/modules/estimates/pricing_schemas.py` (Pydantic output shapes shared by S2-005, S2-006, S2-010, S2-013). Tests in `backend/tests/estimates/pricing/`. This is the **single place estimate and change-order money is computed** (S5-009 reuses `line_price`).

**Data / migrations:** none.

**Backend: `pricing.py`** (no DB, no I/O, no `TenantContext`; imports only `decimal`, `dataclasses`, `app.core.numbers.round_half_up`, `app.core.errors.BusinessRuleError`, `app.modules.estimates.enums.LineType`):
```python
MONEY_LIMIT = Decimal("1000000000000")   # totals must be < 10^12 (NUMERIC(14,2))

@dataclass(frozen=True, slots=True)
class PricingLine:
    key: str                       # caller's stable id (line UUID as str); used in errors and results
    group_key: str | None
    quantity: Decimal              # >= 0, <= 3 places
    unit_cost: Decimal             # >= 0, <= 2 places
    markup_pct: Decimal | None     # None = inherit the global markup; 0.00 is a real override
    line_type: LineType = LineType.STANDARD
    is_included: bool = False      # only meaningful for OPTIONAL
    is_taxable: bool = True

@dataclass(frozen=True, slots=True)
class PricingSettings: global_markup_pct: Decimal; tax_rate_pct: Decimal          # each 0.00..999.99, <= 2 places

@dataclass(frozen=True, slots=True)
class LineAmounts: cost: Decimal; markup: Decimal; price: Decimal

@dataclass(frozen=True, slots=True)
class LineResult: key: str; markup_pct_applied: Decimal; cost: Decimal; markup: Decimal; price: Decimal; counted: bool

@dataclass(frozen=True, slots=True)
class GroupTotals: group_key: str | None; cost: Decimal; markup: Decimal; price: Decimal       # counted lines only

@dataclass(frozen=True, slots=True)
class EstimateTotals:
    cost_total: Decimal; markup_total: Decimal; price_subtotal: Decimal
    allowance_subtotal: Decimal; optional_total: Decimal; alternates_total: Decimal
    taxable_subtotal: Decimal; tax: Decimal; grand_total: Decimal
    markup_pct: Decimal; margin_pct: Decimal
    groups: tuple[GroupTotals, ...]   # ordered by first appearance of group_key in the input

@dataclass(frozen=True, slots=True)
class PricingResult: lines: tuple[LineResult, ...]; totals: EstimateTotals

class PricingError(BusinessRuleError): ...   # code "pricing_invalid" or "total_too_large"; details [{field: "lines[<key>].quantity", message}]

def line_price(quantity: Decimal, unit_cost: Decimal, markup_pct: Decimal) -> LineAmounts
def price_estimate(lines: Sequence[PricingLine], settings: PricingSettings) -> PricingResult
def percent_of(numerator: Decimal, denominator: Decimal) -> Decimal    # round_half_up(n * 100 / d); 0.00 when d == 0
```
**Rules (one function per rule, each unit-tested):**
1. *Validation (AC7, AC9):* every numeric input must be `type(x) is Decimal` (floats, ints and strings raise `PricingError` naming the line and field; `bool` is not a number); finite; not negative; places checked with `x.as_tuple().exponent` (quantity ≥ -3, money and percents ≥ -2); percents ≤ 999.99. All lines are validated **before** any arithmetic, and all errors are collected into one `PricingError` (never a partial result).
2. *Line (AC1, AC2):* arithmetic runs inside `decimal.localcontext(prec=50)` so products are exact. `cost = round_half_up(quantity * unit_cost)`; `pct = line.markup_pct if not None else settings.global_markup_pct`; `markup = round_half_up(cost * pct / 100)`; `price = cost + markup` (no further rounding).
3. *Counting (AC3):* `counted = line_type in {STANDARD, ALLOWANCE} or (line_type == OPTIONAL and is_included)`. Alternates are never counted. Non-counted lines still get cost, markup and price.
4. *Totals (AC4):* sums of already-rounded line values, never re-rounded: `cost_total`, `markup_total`, `price_subtotal` over counted lines; `allowance_subtotal` = price of ALLOWANCE lines (already inside the subtotal); `optional_total` = price of OPTIONAL lines **not** included; `alternates_total` = price of ALTERNATE lines; group cost/markup/price over counted lines only (so Σ group price = `price_subtotal`).
5. *Tax (AC5):* `taxable_subtotal` = Σ price of counted lines with `is_taxable`; `tax = round_half_up(taxable_subtotal * tax_rate_pct / 100)`, once; `grand_total = price_subtotal + tax`.
6. *Percentages (AC6):* `markup_pct = percent_of(markup_total, cost_total)`, `margin_pct = percent_of(markup_total, price_subtotal)`. Since markup ≥ 0, margin ≤ 100.00 by construction (asserted).
7. *Limits (AC8):* any line amount or total (including `grand_total`, `optional_total`, `alternates_total`) ≥ `MONEY_LIMIT` raises `PricingError` code `total_too_large`, "This estimate is larger than 999,999,999,999.99; split it into smaller estimates." Percent results are not limited to 999.99 (outputs only; see risk).
8. *Determinism:* only sums and per-line pure functions, so line order changes only the `lines` tuple order and the group order, never any amount.

**Backend: `pricing_schemas.py`** (response models built from the dataclasses; `Money` from S0-004, `Percent` from S2-001):
```python
class GroupTotalsOut(BaseModel): cost: Money; markup: Money; price: Money
class EstimateTotalsOut(BaseModel):
    cost_total: Money; markup_total: Money; markup_pct: Percent; margin_pct: Percent
    price_subtotal: Money; allowance_subtotal: Money; optional_total: Money; alternates_total: Money
    taxable_subtotal: Money; tax: Money; grand_total: Money
def totals_out(t: EstimateTotals) -> EstimateTotalsOut
def group_totals_out(g: GroupTotals) -> GroupTotalsOut
```
AC11: `price_estimate`, `line_price`, the dataclasses and `PricingError` are the public interface (`app.modules.estimates.pricing`), listed in the layout doc for S5.

**Frontend:** none. (The browser never recomputes; it displays the strings S2-006 returns.)

**Security and tenancy:** not applicable (pure function, AC11). It never receives a `TenantContext` and has no I/O.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/pricing/test_pricing.py`, no DB fixtures; `test_pricing_property.py`):
| AC | Tests |
|---|---|
| AC1 | `test_line_cost_rounds_once` (`2.500 x 19.99 = 49.98`) |
| AC2 | `test_line_markup_example` (49.98 @ 15% → 7.50, 57.48); `test_tiny_markup` (0.05 @ 10% → 0.01, 0.06); `test_zero_override_beats_global`; `test_none_inherits_global`; `test_line_price_function` (S5-009 example: 3 x 33.33 @ 10% → 99.99, 10.00, 109.99) |
| AC3 | `test_optional_excluded_default`, `test_optional_included_counts`, `test_alternate_never_counts`, `test_allowance_counts_and_is_reported`, `test_non_counted_lines_have_amounts` |
| AC4 | `test_totals_are_sums_of_rounded_lines` (three lines of 0.333 x 1.00 → each 0.33, total 0.99 not 1.00); `test_group_totals_counted_only` |
| AC5 | `test_tax_examples` (57.48 @ 8.25% → 4.74, grand 62.22; 10.10 @ 5% → 0.51); `test_tax_at_total_not_per_line` (two taxable lines of price 0.10 @ 5%: per-line would give 0.02, engine gives 0.01); `test_non_taxable_excluded` |
| AC6 | `test_percent_example` (15.01, 13.05); `test_zero_denominators` (empty → 0.00 / 0.00; all-zero cost); `test_margin_never_above_100` |
| AC7 | `test_rejects_negative_qty`, `test_rejects_4_decimal_qty`, `test_rejects_3_decimal_cost`, `test_rejects_percent_1000`, `test_collects_all_errors_named_by_line` |
| AC8 | `test_empty_estimate_zeros`; `test_qty_zero`; `test_max_total_ok` (999,999,999,999.99 exactly); `test_over_limit_rejected`; `test_1000_lines_under_200ms` (`time.perf_counter`); `test_order_independent` (shuffle with `random.Random(7)`) |
| AC9 | `test_rejects_floats_everywhere` (float in each field and in settings); `test_output_strings` (`totals_out` JSON: money `"0.00"`-style 2 decimals; percents 2 decimals) |
| AC10 | `test_half_up_vs_bankers` at 0.005, 0.015, 0.025 (0.01, 0.02, 0.03 — banker's would give 0.00, 0.02, 0.02); `test_pricing_property.py::test_grand_total_equals_groups_plus_tax` over 500 seeded random estimates (`random.Random(42)`, mixed types/flags/groups; no new library, hypothesis is not in the stack) |
| AC11 | `test_public_interface_importable` (`from app.modules.estimates.pricing import price_estimate, line_price, PricingLine, PricingSettings, PricingError`) and an import-linter-style check that `pricing.py` imports nothing from `sqlalchemy` or `app.core.db` |

**Risks / open questions:**
- `markup_pct` (output) can exceed 999.99% with a near-zero cost; S2-001's output `Percent` type therefore allows up to 7 integer digits (input stays ≤ 999.99). Results that would exceed 9,999,999.99% are capped by the money limit long before that (a 0.01 cost with 999.99% markup gives 1000.00%).
- Unit cost has 2 decimals by product decision (sub-cent prices need a bigger unit).

**Work split and order:** backend-dev only: `pricing.py`, `pricing_schemas.py`, tests. No frontend.

**Parallel build:** with S2-002, S2-005, S2-011. Blocks S2-006 (and S2-011's total test).

---

## Build notes
*(backend-dev / frontend-dev)*
Files (all new): `backend/app/modules/estimates/pricing.py`, `backend/app/modules/estimates/pricing_schemas.py`, `backend/tests/estimates/pricing/test_pricing.py`, `backend/tests/estimates/pricing/test_pricing_property.py`. No endpoint, table, migration or frontend part (no OpenAPI change, so no client regeneration).

Deviations (small):
- `PricingError` has a subclass `TotalTooLargeError(PricingError)` with code `total_too_large` (error codes are class attributes in `AppError`); `PricingError` itself is `pricing_invalid`. Both are 422 with `details[{field, message, code}]`.
- Input bounds are checked as validation too (quantity <= 999,999,999.999, unit cost <= 999,999,999,999.99), so absurd inputs give a clear `pricing_invalid` error before any arithmetic; line prices and every total are then checked against the 10^12 limit (`total_too_large`).
- Line type and the two flags are type-checked as well (`is_included`, `is_taxable` must be real booleans).
- The margin <= 100 check is a defensive `RuntimeError` instead of `assert` (ruff S101).
- `line_price` validates its inputs the same way and raises `PricingError`.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
Run in Docker from the worktree (project hb-s2003):
- `ruff check . --fix` and `ruff format .`: clean. `mypy app`: no issues in 173 files.
- `pytest tests/estimates`: 43 passed (42 unit tests in `test_pricing.py`, 1 property test over 500 seeded estimates in `test_pricing_property.py`).
- `pytest` (full backend suite): 2142 passed, 0 failed.
- AC to test: AC1 `test_line_cost_rounds_once`; AC2 `test_line_markup_example`, `test_tiny_markup`, `test_zero_override_beats_global`, `test_none_inherits_global`, `test_line_price_function`; AC3 `test_optional_*`, `test_alternate_never_counts`, `test_allowance_counts_and_is_reported`, `test_non_counted_lines_have_amounts`; AC4 `test_totals_are_sums_of_rounded_lines`, `test_group_totals_counted_only`; AC5 `test_tax_examples`, `test_tax_at_total_not_per_line`, `test_non_taxable_excluded`; AC6 `test_percent_example`, `test_zero_denominators`, `test_margin_never_above_100`; AC7 `test_rejects_*`, `test_collects_all_errors_named_by_line`; AC8 `test_empty_estimate_zeros`, `test_qty_zero`, `test_max_total_ok`, `test_over_limit_rejected`, `test_1000_lines_under_200ms`, `test_order_independent`; AC9 `test_rejects_floats_everywhere`, `test_no_float_in_results`, `test_output_strings`; AC10 `test_half_up_vs_bankers`, `test_grand_total_equals_groups_plus_tax`; AC11 `test_public_interface_importable`.

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): APPROVE.** No blocking findings, 6 advisory (A1: trailing-zero Decimals such as `19.990` are rejected as too precise, so document that callers must pass quantized values; A2: `-0.00` override echoed in `markup_pct_applied`; A3: `GroupTotalsOut` has no `group_key`; A4: line keys not checked for uniqueness; A5: `percent_of` has no type validation; A6: possible flakiness in the 200 ms timing test). All rounding, tax, inclusion, percent, bound and error-code rules match the ACs. Every AC maps to a test. I reran in Docker (hb-s2003): `pytest tests/estimates` 43 passed, and ruff and mypy were clean. Details: [docs/reviews/S2-003-review-1.md](../reviews/S2-003-review-1.md).
