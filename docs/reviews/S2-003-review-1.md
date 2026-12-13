# Review: S2-003, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S2-003-estimate-money-math`, uncommitted work on top of ad90d69 (S2-001) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest -q tests/estimates` (project hb-s2003) → 43 passed in 2.70s; `ruff check` + `ruff format --check` on `app/modules/estimates` and `tests/estimates` → clean; `mypy` on `pricing.py`, `pricing_schemas.py` → no issues. Also ran ad-hoc probes in the container (trailing-zero unit cost, negative zero, sub-cent line, `percent_of(1, 3)`). I did not re-run the full suite of 2142 tests: the change only adds files. |

Scope: `backend/app/modules/estimates/pricing.py`, `backend/app/modules/estimates/pricing_schemas.py`, `backend/tests/estimates/pricing/test_pricing.py`, `backend/tests/estimates/pricing/test_pricing_property.py`. It's a pure engine with no I/O, tables, endpoints or tenant context, so the tenancy, authorization and auth checks don't apply (AC11).

I checked each rule against the ticket:
- **Rounding:** `round_half_up` (ROUND_HALF_UP) runs once for line cost, once for line markup and once for tax. Price is `cost + markup`, with no further rounding. Every total is a plain sum of rounded line values. All arithmetic runs in `localcontext(prec=50)`, so products are exact before rounding. The worst-case product is about 10^21, well inside 50 digits.
- **Tax:** it's computed once on `taxable_subtotal` (counted lines with the taxable flag) and never per line.
- **Inclusion:** standard and allowance lines always count. Optional lines count only when `is_included`. Alternates never count, even with `is_included=True` (tested). Lines that don't count still get their own amounts. `optional_total` is the sum of optional lines that aren't included, and `alternates_total` is the sum of alternates. Allowances are reported separately and are already inside the subtotal.
- **Percentages:** `percent_of` returns `0.00` when the denominator is 0. Margin is markup divided by price, and markup % is markup divided by cost. The margin-above-100 check is defensive.
- **Bounds:** validation happens up front and collects every error into one `PricingError` (`pricing_invalid`, 422, fields like `lines[<key>].<field>`). The check is `type(x) is Decimal`, so floats, ints, strings and bools are all rejected. Values must be finite and not negative, the exponent check limits decimal places, and percents are capped at 999.99. Line price and every total are checked against 10^12 and raise `TotalTooLargeError` (`total_too_large`). No partial result is ever returned.
- **Floats:** there is no float literal or conversion anywhere in either file. The only `float` in the tests is the rejection inputs.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/estimates/pricing.py:123-126` | The decimal-places check uses the exponent of the value as written, so an equal value with trailing zeros is rejected. I verified that `unit_cost=Decimal("19.990")` gives `too_precise`. Values loaded from `NUMERIC(14,2)` / `NUMERIC(12,3)` columns and from `Money`/`PercentInput`/`QuantityInput` are already quantized, so today's callers are safe. A future caller that builds a Decimal by arithmetic (S2-011 template math, S5-009) could hit a confusing error, though. Either document in the docstring that callers must pass values quantized to the column scale, or check `x != x.quantize(...)` instead of the raw exponent. |
| A2 | `backend/app/modules/estimates/pricing.py:121` | `Decimal("-0.00")` is accepted, and on an override it comes back unchanged as `LineResult.markup_pct_applied` (`Decimal('-0.00')`, verified). It's harmless: the S2-001 serializers use `abs()` on zero and the amounts come out as `0.00`. If you'd rather it be fully normalized, return `abs(pct)` or reject a signed zero. |
| A3 | `backend/app/modules/estimates/pricing_schemas.py:9-12` | `GroupTotalsOut` has no `group_key`, which matches the design. S2-006 will need to attach the group id itself. Consider adding it now so that every caller shares one output shape. |
| A4 | `backend/app/modules/estimates/pricing.py:138-139` | `key` isn't checked for type or for uniqueness. With duplicate keys, errors and results would be ambiguous. Callers pass line UUIDs, so the risk is low. A uniqueness check would be cheap. |
| A5 | `backend/app/modules/estimates/pricing.py:178` | `percent_of` is public but doesn't validate its arguments. A float raises a raw `TypeError` instead of `PricingError`. That's acceptable for an internal helper. Consider marking it private, or documenting that it takes Decimal only. |
| A6 | `backend/tests/estimates/pricing/test_pricing.py:338-351` | The 200 ms timing assertion could be flaky on a loaded CI runner. A local run takes about 10 ms, so there's plenty of headroom. Just keep it in mind if CI turns red for no clear reason. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_line_cost_rounds_once` (2.500 x 19.99 = 49.98) |
| AC2 | yes | `test_line_markup_example` (7.50 / 57.48), `test_tiny_markup` (0.005 → 0.01 at the line markup), `test_zero_override_beats_global`, `test_none_inherits_global`, `test_line_price_function`, `test_line_price_validates` |
| AC3 | yes | `test_optional_excluded_default`, `test_optional_included_counts`, `test_alternate_never_counts` (included alternate still excluded, tax unaffected), `test_allowance_counts_and_is_reported`, `test_non_counted_lines_have_amounts`, `test_taxable_ignores_uncounted_lines` |
| AC4 | yes | `test_totals_are_sums_of_rounded_lines` (0.99 not 1.00), `test_group_totals_counted_only`; property test asserts `cost_total + markup_total == price_subtotal` |
| AC5 | yes | `test_tax_examples` (4.74 / 62.22 and 0.51), `test_tax_at_total_not_per_line` (0.01 vs per-line 0.02), `test_non_taxable_excluded` |
| AC6 | yes | `test_percent_example` (15.01 / 13.05), `test_zero_denominators`, `test_margin_never_above_100` (also covers markup % 1000.00 > 999.99 output) |
| AC7 | yes | `test_rejects_negative_qty`, `test_rejects_4_decimal_qty`, `test_rejects_3_decimal_cost`, `test_rejects_percent_1000` (incl. 999.99 boundary), `test_rejects_nonfinite_and_negative_others`, `test_collects_all_errors_named_by_line` (code, status, field names, order) |
| AC8 | yes | `test_empty_estimate_zeros`, `test_qty_zero`, `test_max_total_ok`, `test_over_limit_rejected` (sum, markup, tax, optional total), `test_huge_quantity_rejected_not_crashing`, `test_1000_lines_under_200ms`, `test_order_independent` |
| AC9 | yes | `test_rejects_floats_everywhere` (each field, settings, `line_price`; also int/str/bool), `test_no_float_in_results`, `test_output_strings` (exact JSON strings, 2 decimals) |
| AC10 | yes | `test_half_up_vs_bankers` at 0.005/0.015/0.025 for line cost and tax; `test_pricing_property.py::test_grand_total_equals_groups_plus_tax` (500 seeded estimates, mixed types/flags/groups) |
| AC11 | yes | `test_public_interface_importable` (imports and no `sqlalchemy` / `app.core.db` in the source); no endpoint, table, migration or OpenAPI change in the diff |
