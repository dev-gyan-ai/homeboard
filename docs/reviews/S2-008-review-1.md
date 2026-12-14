# Review: S2-008, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:/Code/hb-wt/S2-008`, uncommitted changes on top of `0bf1b84` (S2-006) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose -p hb-s2008 run --rm api pytest tests/estimates/line_types` → 22 passed; `ruff check` + `ruff format --check` on the new tests → clean; `docker compose -p hb-s2008 run --rm web npx vitest run src/features/estimates/sheet` → 5 files, 42 passed; `npm run lint` → clean; `npm run typecheck` → clean |

## Scope verified

**Backend claim ("S2-006 already implements all S2-008 behaviour"): confirmed.**
- `pricing.price_estimate` (S2-003): counted = standard, allowance, included optional; `allowance_subtotal` is the price sum of counted allowance lines; `optional_total` covers only excluded optional lines; `alternates_total` covers all alternates; `taxable_subtotal` covers counted taxable lines only; `tax = round_half_up(taxable * rate / 100)` once at the total level; `grand_total = price_subtotal + tax`. Everything uses `Decimal` with a precision-50 context, and `_check_decimal` rejects floats by type. This matches AC2–AC6 and DR-0028 ("one rate per estimate, rounded once at total level").
- `lines.service._normalise`: `is_included` is forced to false unless optional, `alternate_to` is forced to null unless alternate, and an unset `is_taxable` falls back to `fields.default_taxable(cost_type)`. Labor and Subcontractor are false; Material, Equipment, Other and hand-typed lines are true, which matches DR-0028 and the 2026-12-12 decision. `update_line` applies `_normalise` to the merged old+new values, so a type change away from optional or alternate clears the flag or note.
- `LineUpdate` refuses `null` for `line_type` / `is_included` / `is_taxable` (`_no_null_for_required`), uses `StrictBool` and caps `AlternateTo` at 200 characters. The service additionally checks for control characters.
- Draft-only: `begin_sheet_edit` → `lock_estimate_for_update(require_draft=True)` → 409 `estimate_locked`. Header PATCH (tax rate) is Draft-only as well.
- Permissions: the router uses `ESTIMATES_MANAGE` for writes and `FINANCIALS_VIEW` for reads, and the service re-checks with `_require_write`.
- Tenancy: every load is filtered by `organization_id`, and a foreign line returns 404.
- Audit: `finish_sheet_edit` writes `estimate.sheet_changed` with `changes` and `grand_total: [old, new]`. The header PATCH writes `estimate.updated` with `changes` and `grand_total: [old, new]`.
- Money serialization: `Money` / `Percent` serialize as fixed 2-place strings with half-up rounding, so `tax_rate_pct` is always `"x.xx"`. That makes the frontend's `!== "0.00"` string comparison sound.

**Frontend:**
- `lineTypes.ts` derives `LineType` from the generated `components["schemas"]` (no hand-written type and no fetch).
- The slots only format server strings (`formatMoney`, `formatPercent`). There is no parsing, no `Number()` and no float arithmetic, and zero checks are string comparisons.
- Strict TS: no `any`. The only cast is `event.target.value as LineType` on a select whose options come from `LINE_TYPES`.
- Tap targets: the type select is `min-h-11`, and the switches sit inside a `min-h-11 min-w-11` label wrapper. The `Alternate to` input is `min-h-11`.
- Read-only mode: Office gets `editable=false` from S2-006 and sees text only.
- Client visibility: these are internal estimate-editor screens behind `financials.view`. Client and Sub get 403 on the sheet, and this ticket has no client-facing surface.
- Tax-rate saving goes through S2-006's `setTaxRate` → generated client header PATCH with `base_version`.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/tests/estimates/line_types/test_line_types_and_tax.py:201-212` | `test_tax_once_at_total` proves "once at the total, not per line" (0.03 vs 0.02). It does not tell half-up apart from half-even, because 0.015 rounds to 0.02 under both. Half-up is covered by S2-003's pricing unit tests, so this is not a gap for this ticket. A second case such as a taxable subtotal of 0.25 at 10% (0.025 → half-up 0.03, half-even 0.02) would pin half-up end to end through the route. |
| A2 | `backend/tests/estimates/line_types/test_line_types_and_tax.py:356` | AC8 says every change, including tax-rate edits, is audited with old and new grand total. The header audit row is only asserted for `changes`. The code does write `grand_total` (`header/service.py:420`). Add `assert header.metadata_["grand_total"] == ["100.00", "100.00"]`, or better, keep the line taxable so the tax-rate change actually moves the total. |
| A3 | `backend/tests/estimates/line_types/test_line_types_and_tax.py:306` | In the 409 test, the tax-rate PATCH asserts only the status, not `error.code == "estimate_locked"`, unlike the line PATCHes above it. |
| A4 | `frontend/src/features/estimates/sheet/slots/LineOptionsSlot.tsx:45` | Clearing "Alternate to" sends `alternate_to: null`. That is correct, but no test covers it. Add a test that empties the field and blurs. |
| A5 | Ticket AC10 | The 375 px manual check was not done (Build notes say so). The classes are asserted, and the sticky bar's expand behaviour is S2-006's and tested there. Do the manual check, or cover it in the Sprint 2 e2e run, before the phase gate. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | BE `test_change_type_recomputes` (all four types, 422 on unknown); FE `LineOptionsSlot` select test |
| AC2 | yes | BE `test_allowance_counted_and_reported`; FE `TotalsExtrasSlot` "Includes allowances" |
| AC3 | yes | BE `test_optional_default_excluded_and_include_switch` (default off, include/exclude, no-op on standard, 422 non-bool); FE switch only on optional |
| AC4 | yes | BE `test_alternate_never_counted_with_note` (200 ok, 201/control/empty 422, dropped on non-alternate, cleared on type change); FE blur save, maxlength |
| AC5 | yes | BE `test_tax_defaults_by_cost_type`, `test_tax_rate_via_header_patch`, `test_tax_once_at_total`; FE taxable switch, tax rate input |
| AC6 | yes | BE `test_worked_example_tax` (exact figures, both states); FE tax label "Tax at 8.25% (on $1,100.00)" |
| AC7 | yes | BE `test_margin_counted_only`; FE rows hidden at `"0.00"` |
| AC8 | yes | BE `test_flags_and_tax_409_on_non_draft` (sent/accepted/superseded, unchanged sheet), `test_office_403_on_flags` (office/field/client/sub; office reads 200), `test_flag_change_audited_with_grand_totals`; FE read-only for both slots. See A2 and A3. |
| AC9 | yes | BE `test_flag_patch_on_foreign_line_404_unchanged` (lines and tax rate) |
| AC10 | partial | FE class assertions (`min-h-11`); manual 375 px check outstanding (A5) |
| AC11 | yes | BE `test_only_optional_or_alternate_grand_zero`, `test_zero_tax_rate_no_tax`, `test_zero_priced_taxable_line_adds_no_tax`, `test_all_money_two_decimals`, tax rate change recomputes; FE no tax row at `0.00`, tax row with 0.00 tax when rate set |
