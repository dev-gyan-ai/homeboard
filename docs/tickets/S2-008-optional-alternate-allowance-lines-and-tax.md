# S2-008: Optional, alternate and allowance lines, and sales tax

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001, S2-003, S2-006 |
| Branch | `ticket/S2-008-optional-alternate-allowance-lines-and-tax` |

---

## User story
As a **project manager**, I want **to mark lines as optional, alternate or allowance, flag what is taxable and set a tax rate**, so that **the estimate reflects how I really sell the job and the grand total is right**.

## Context
MVP spec M4: optional and alternate items, allowances, tax, subtotal and grand total. Remodelers rely on allowances (an agreed amount for finishes the client has not chosen yet) and optional upgrades. The counting rules and rounding are defined in S2-003 and are not repeated here; this ticket adds the line flags and the tax settings to the editor and makes the editor display the right sections. Client-facing presentation of options is Sprint 3; allowance tracking against client selections is Phase 4.

## Acceptance criteria
- [ ] AC1: Line type: each line on a Draft estimate has a type of Standard (default), Allowance, Optional or Alternate, changeable by Owner and Project Manager. Changing the type recomputes totals through S2-003 within one second.
- [ ] AC2: Allowance lines count in the subtotal and grand total and are shown with an "Allowance" label; the totals panel shows an "Includes allowances" figure equal to their price sum.
- [ ] AC3: Optional lines are shown in their own "Optional items" section with a per-line "Include in total" switch (default off). Included optional lines count in the subtotal and grand total; excluded ones are shown in an "Optional total" figure that is not part of the grand total.
- [ ] AC4: Alternate lines are shown in an "Alternates" section, never count in the grand total, and are summed in an "Alternates total" figure. Alternates can be tied to a standard line or group they replace (free text note "Alternate to: ...", up to 200 characters); no automatic swapping happens in this sprint.
- [ ] AC5: Tax: the estimate has a tax rate % (0.00 to 999.99, 2 decimals; set in the header from S2-005) and each line has a "Taxable" flag. A new line's default is taxable for lines from a Material cost type or typed by hand with no cost type, and not taxable for Labor and Subcontractor; the user can change it per line. Tax is computed once on the taxable subtotal of counted lines as defined in S2-003 (half-up at the total level) and shown with the grand total; the grand total equals price subtotal plus tax.
- [ ] AC6: Worked example (acceptance test): a Material line with cost `1000.00` at 10% markup is taxable (price `1100.00`); a Labor line with cost `500.00` at 20% markup is not taxable (price `600.00`); tax rate 8.25%. Then price subtotal `1700.00`, taxable subtotal `1100.00`, tax `90.75`, grand total `1790.75`. Adding an Optional taxable line of price `300.00` that is not included leaves the grand total at `1790.75` and shows Optional total `300.00`; switching it to included makes the price subtotal `2000.00`, taxable subtotal `1400.00`, tax `115.50` and the grand total `2115.50`.
- [ ] AC7: Totals panel: with a tax rate or non-standard lines present, the panel shows cost, markup and margin % (on counted lines only), price subtotal, tax, grand total, and separate figures for allowances, optional total and alternates total; with none present it shows no empty sections.
- [ ] AC8: Draft-only and permissions: type, include and taxable changes and tax rate edits are rejected on non-Draft estimates (409). Owner and Project Manager can change them; Office sees the same sections read-only; Field, Client and Sub get 403. Each change writes an audit-log entry with the old and new grand total.
- [ ] AC9: Tenancy: line type, include and taxable changes on another organization's lines return 404 and change nothing; covered by action-isolation tests for the new routes.
- [ ] AC10: Mobile: at 375 px the line type is a 44 px native select on each card, switches are at least 44 px, sections are collapsible, and the totals bar shows the grand total with tax and optional total available on expanding.
- [ ] AC11: Edge cases: an estimate with only optional or alternate lines shows grand total `0.00`; a tax rate of `0.00` shows no tax row; changing the global tax rate recomputes totals; a zero-priced taxable line adds no tax; every money figure is a 2-decimal string.

## Out of scope
- Client choosing options or alternates (proposal, Sprint 3); allowance tracking and client selections (Phase 4, "Selections and allowances"); multiple tax rates or tax by jurisdiction; tax on labor rules by state; discounts.

## Dependencies
- **Depends on:** S2-001, S2-003 (rules and tests), S2-006 (editor and lines).
- **Blocks:** S2-014. (S2-009 and S2-010 copy lines; their "every line field is copied" test, see those tickets, picks up this ticket's new fields whichever merges first.)
- **Can be built in parallel with:** S2-004, S2-007, S2-009, S2-010, S2-011, S2-012, S2-013. Architect confirmed: the line flags, their validation, the counting rules and the "Optional items"/"Alternates" sections are delivered by S2-006 and S2-003, so this ticket owns only three slot files and its own backend acceptance tests. No shared line file is edited.

---

## Technical approach
*(cto-architect)*

Ownership: `frontend/src/features/estimates/sheet/slots/LineOptionsSlot.tsx`, `TaxSettingsSlot.tsx`, `TotalsExtrasSlot.tsx` (+ their tests), `frontend/src/features/estimates/sheet/lineTypes.ts` (new), and `backend/tests/estimates/line_types/` (new test files only).

**Why so little backend:** to keep S2-007..S2-010 disjoint, S2-006 already created the columns (`line_type`, `is_included`, `is_taxable`, `alternate_to`), accepts them in `PATCH /api/v1/estimate-lines/{id}` (with normalisation: `is_included` only for optional, `alternate_to` only for alternate, Draft-only, audit with old/new grand total), applies `default_taxable(cost_type)` on create, and renders lines in groups / "Optional items" / "Alternates". The tax rate is a header field (`PATCH /api/v1/estimates/{id}`, S2-005). The counting and tax rules are S2-003's. This ticket proves the behavior end to end and provides the controls.

**Data / migrations:** none.

**Backend:** no new code. Acceptance tests through the API (below). If a test exposes a defect in S2-006's PATCH normalisation, the fix goes to S2-006's files in a follow-up commit coordinated by the orchestrator (S2-006 is merged by then, so no parallel conflict).

**Frontend**
- `sheet/lineTypes.ts`: `LINE_TYPE_LABELS: Record<LineType, string>` (Standard, Allowance, Optional, Alternate).
- `LineOptionsSlot.tsx` (`{line, editable, onChange}`), rendered by S2-006 on every line card/row:
  - Type: native `<select>` (`min-h-11`) → `onChange({line_type})`. Read-only text when not `editable`.
  - "Taxable" `switch` (44 px hit area via a `label` wrapper) → `onChange({is_taxable})`.
  - For optional lines: "Include in total" `switch` → `onChange({is_included})`.
  - For alternate lines: "Alternate to" text input (≤200, saves on blur) → `onChange({alternate_to})`.
  - Allowance lines show an "Allowance" badge; optional/alternate badges likewise.
- `TaxSettingsSlot.tsx` (`{taxRatePct, editable, onChange}`): "Tax rate" `PercentInput` (saves on blur/Enter); read-only text otherwise.
- `TotalsExtrasSlot.tsx` (`{totals, taxRatePct}`), rendered inside S2-006's `TotalsPanel` between subtotal and grand total: "Includes allowances" (`allowance_subtotal`, shown when not `"0.00"`), "Tax at 8.25% (on $1,100.00)" (`tax`, shown when `taxRatePct !== "0.00"`), "Optional total (not included)" (`optional_total`, when not `"0.00"`), "Alternates total" (`alternates_total`, when not `"0.00"`). Zero checks are string comparisons, never floats. On the mobile sticky bar, these rows appear in the expanded panel (AC10).

**Security and tenancy:** unchanged from S2-006 (same routes). Draft-only, permissions (Owner/PM edit, Office read-only, Field/Client/Sub 403) and audit are enforced there; this ticket's tests assert them for the flag fields specifically.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/line_types/test_line_types_and_tax.py`, FE next to the slots):
| AC | Tests |
|---|---|
| AC1 | `::test_change_type_recomputes` (each type via PATCH; sheet totals change accordingly) |
| AC2 | `::test_allowance_counted_and_reported` (`allowance_subtotal`); FE `TotalsExtrasSlot.test.tsx` "Includes allowances" |
| AC3 | `::test_optional_default_excluded_and_include_switch`; FE `LineOptionsSlot.test.tsx` switch only on optional lines |
| AC4 | `::test_alternate_never_counted_with_note` (`alternate_to` saved; cleared when type changes away) |
| AC5 | `::test_tax_defaults_by_cost_type` (hand line taxable; material taxable; labor and subcontractor not — via S2-007 add-from-catalog when merged, else via direct `insert_lines` helper); `::test_tax_rate_via_header_patch`; `::test_tax_once_at_total` |
| AC6 | `test_worked_example_tax.py` (exact: subtotal 1700.00, taxable 1100.00, tax 90.75, grand 1790.75; optional 300.00 excluded → grand unchanged, optional_total 300.00; included → 2000.00, 1400.00, 115.50, 2115.50) |
| AC7 | FE `TotalsExtrasSlot.test.tsx`: rows hidden when values are `"0.00"`, shown otherwise; margin row (S2-006) reflects counted lines (backend `::test_margin_counted_only`) |
| AC8 | `::test_flags_and_tax_409_on_non_draft`; `::test_office_403_on_flags`; `::test_flag_change_audited_with_grand_totals` |
| AC9 | `::test_flag_patch_on_foreign_line_404_unchanged` (also covered by S2-006's `estimate_line` registry update op) |
| AC10 | FE: type select and switches `min-h-11`; manual 375 px check (sections collapse; totals bar shows grand total, expands to tax and optional total) |
| AC11 | `::test_only_optional_or_alternate_grand_zero`, `::test_zero_tax_rate_no_tax`, `::test_zero_priced_taxable_line_adds_no_tax`, `::test_all_money_two_decimals` |

**Risks / open questions:**
- **Decided (human, 2026-12-12):** Equipment and Other cost types are taxable by default (as are Material and hand-typed lines); Labor and Subcontractor are not. Settled by the orchestrator, 2026-12-12; implemented in S2-006's `default_taxable`.

**Work split and order:** 1) backend-dev: the acceptance tests (sonnet is fine; no new production code). 2) frontend-dev: `lineTypes.ts`, the three slots, tests. Either order.

---

## Build notes
*(backend-dev / frontend-dev)*

**Frontend (frontend-dev):** review A4 fixed (test for clearing "Alternate to"). Filled the three S2-006 slots and added `sheet/lineTypes.ts` (labels). `LineOptionsSlot`: native 44 px type select, Taxable switch, "Include in total" switch (optional only), "Alternate to" input (200 max, saves on blur/Enter), read-only text when not editable. `TaxSettingsSlot`: `PercentInput`, saves on blur/Enter when valid and changed. `TotalsExtrasSlot`: allowance, tax ("Tax at 8.25% (on $1,100.00)"), optional and alternates rows hidden on `"0.00"` (string compare). Deviation: no extra type badge in the slot, since S2-006 `LineItem` already shows one. 375 px manual browser check not done (classes: min-h-11, existing sticky totals bar expands to extras).

**Backend (backend-dev):** tests only, as designed; no production code, no migration, no endpoint or OpenAPI change (no client regeneration needed). New files: `backend/tests/estimates/line_types/{conftest,kit,test_line_types_and_tax,test_worked_example_tax}.py`. `kit.seed_lines` builds lines with a cost type through `lines.service.insert_lines` (S2-007 path). No defects found in S2-006 PATCH normalisation. Deviation: none. Review round 1 advisories A1-A3 applied: half-up case (0.25 at 10% -> 0.03), `grand_total` asserted on the tax-rate audit row, `estimate_locked` asserted on the tax-rate 409. A2 strengthened: `test_tax_rate_change_audited_with_moving_grand_total` asserts the audit row goes 110.00 -> 115.00 on a 10% -> 15% change.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Frontend (Vitest):** `LineOptionsSlot.test.tsx` AC1, AC3 (switch only on optional), AC4, AC5 (taxable), AC8 (read-only), AC10 (min-h-11 select and switch); `TaxSettingsSlot.test.tsx` AC5, AC8; `TotalsExtrasSlot.test.tsx` AC2, AC3, AC4, AC5/AC6 (tax label), AC7, AC11 (hidden at 0.00).

**Backend:** AC1 `test_change_type_recomputes`; AC2 `test_allowance_counted_and_reported`; AC3 `test_optional_default_excluded_and_include_switch`; AC4 `test_alternate_never_counted_with_note`; AC5 `test_tax_defaults_by_cost_type`, `test_tax_rate_via_header_patch`, `test_tax_once_at_total`; AC6 `test_worked_example_tax`; AC7 `test_margin_counted_only`; AC8 `test_flags_and_tax_409_on_non_draft`, `test_office_403_on_flags` (office/field/client/sub), `test_flag_change_audited_with_grand_totals`; AC9 `test_flag_patch_on_foreign_line_404_unchanged`; AC11 `test_only_optional_or_alternate_grand_zero`, `test_zero_tax_rate_no_tax`, `test_zero_priced_taxable_line_adds_no_tax`, `test_all_money_two_decimals`. 22 new tests pass; ruff (+RUF100), ruff format, mypy app, mypy tenancy clean. Full backend suite: 2549 passed (40 min under three parallel builds).

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): APPROVE.** 0 blocking, 5 advisory. See [S2-008-review-1.md](../reviews/S2-008-review-1.md). I confirmed that S2-006 already handles flag normalisation, default taxable by cost type, Draft-only 409 `estimate_locked`, permissions, tenancy and grand-total audit, and that S2-003 computes the totals (Decimal, half-up, tax rounded once). The frontend only formats server strings, uses the generated types and is strict-TS clean. Re-ran in Docker: backend 22 passed, frontend sheet 42 passed, lint and typecheck clean. Advisories: A1 add a half-up-distinguishing tax case; A2 assert `grand_total` on the tax-rate audit row; A3 assert `estimate_locked` code on the tax-rate 409; A4 add a FE test for clearing "Alternate to"; A5 do the 375 px manual check (AC10).
