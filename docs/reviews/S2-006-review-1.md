# Review: S2-006 (backend), round 1

| Field | Value |
|---|---|
| Verdict | APPROVE (backend part; the frontend is reviewed separately) |
| Branch / commit | worktree `C:\Code\hb-wt\S2-006`, uncommitted on top of `506205c` (S2-002) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/estimates/lines tests/tenancy -k "estimate_line or estimate_group or estimate_sheet or lines"` (compose project `hb-s2006`) → 107 passed. A pydantic probe in the container confirmed where the model-level validation errors point (A1). I did not rerun the full suite; the developer reports 2388 passed plus the replaced stub test. |

Scope: `estimates/lines/{models,fields,schemas,service,router}.py`, `estimates/totals.py`, migration `20261216_e1c508a9d9f3_estimate_lines.py`, `tests/tenancy/sections/estimates_lines.py`, `tests/test_module_wiring.py`, `backend/tests/estimates/lines/*`, and the generated `frontend/src/api/schema.d.ts` (type shapes only).

What I verified:
- **Money:** every amount comes from `pricing.price_estimate` (`build_sheet_body`, `refresh_totals`, the proposal snapshot, the budget source). This module does no arithmetic or rounding of its own. Columns are `NUMERIC(14,2)` for money, `(12,3)` for quantities and `(5,2)` for percents, all `Decimal` in Python. Requests use the strict string-only `MoneyInput`/`PercentInput`/`QuantityInput`, and responses use `Money`/`Percent`/`Quantity` (strings in `schema.d.ts`). The audit stores amounts as fixed-place strings. Too-large totals raise `TotalTooLargeError` (422) and the request is rolled back; `test_total_too_large_422_nothing_saved` covers add and update. The header's percent PATCH (S2-005) now calls the real `refresh_totals` inside its own try/rollback, so a global markup that overflows is also rolled back.
- **Write protocol:** every mutation runs `_require_write` → `lock_estimate_for_update(require_draft=True, base_version)` (`FOR UPDATE`, visibility clause, 409 `estimate_locked` / `estimate_stale`) → row changes → `finish_sheet_edit`. That bumps `lock_version`, calls `refresh_totals`, writes one `estimate.sheet_changed` audit row and commits once. `_rollback_on_error` wraps each endpoint. A no-op commits without a bump or an audit row. Rows looked up by id are read again under the lock, filtered by `estimate_id` and `organization_id` with `populate_existing`. The concurrency tests use real separate sessions.
- **Tenancy:** line and group ids are resolved with `organization_id = ctx.org` first, then the estimate goes through the visibility clause, and the rows are read again under the lock scoped to that estimate. A group from another estimate (same organization or foreign) is a 404 on add-line and move, with no side effects (`test_foreign_estimate_group_and_cost_code_404`, `test_move_to_foreign_group_404`, B's state unchanged). Foreign cost codes go through `require_active_cost_codes` and get a 404. The section registers `estimate_sheet` (get), `estimate_group` (get/update/delete) and `estimate_line` (get/update/delete plus service actions duplicate and move, and the API duplicate action), plus four `ScopedRoute`s with proofs.
- **Permissions:** reads need `financials.view`. Writes need `estimates.manage` at the router and both permissions in the service. Field, Client and Sub get 403 on all ten routes, even for unknown ids. Office reads and gets 403 on writes.
- **Client visibility:** `ProposalEstimateSnapshot` is an explicit allow-list. The key-set test asserts the exact keys at every level, with no key containing `cost`, `markup`, `margin`, `catalog` or `unit_cost` (which also covers `cost_code*` and `cost_type`). `include_line_ids` is validated against this estimate's optional and alternate lines; a standard line, an allowance, a foreign line or a random id gives 422 `invalid_selection` on field `include_line_ids`. Nothing is saved (stored flags, `lock_version` and `grand_total` are unchanged).
- **Budget source:** only counted lines (optional only when included, never alternates), in sheet order, with exact strings. `system_get_budget_source_lines` filters `organization_id AND id AND deleted_at IS NULL`, gives the same output as the ctx version, and a wrong organization is `NotFoundError`.
- **Copy contract:** `LINE_VALUE_FIELDS`/`LINE_STRUCTURAL_FIELDS` match the design. `GROUP_*` are also classified. The column-classification tests would fail on any new column. `copy_estimate_contents` checks that both estimates belong to the organization, copies values and positions with new ids, and refreshes the target's totals. The test compares every `LINE_VALUE_FIELDS` value, including `cost_type` and `catalog_item_id`.
- **Migration:** add-only, with `down_revision = 8a2efd825f33`. It creates both tables with every Sprint 2 line column, the CHECKs and both indexes (the catalog one is partial). The downgrade drops them. The orchestrator must re-point it relative to S2-004 at merge.
- **Input validation:** the 28 parametrised create cases each return 422 with the field named. Update rejects nulls for required fields, names are validated, and `MoveLineIn.position` is a strict int.
- **Deviations 1–7:** all are reasonable and consistent with the design. Deviation 2 matches the design: `LineCreate` never listed `cost_type`/`catalog_item_id`. Deviation 6 (stub test replaced) is correct because `refresh_totals` now has real behaviour.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/estimates/lines/schemas.py:116-133` (`LineUpdate._no_null_for_required`), `:72-77` (`GroupCreate._name_or_code`) | These model-level validators raise with an empty `loc`, so the 422 detail field is `body` and not `body.description` (probe: `LineUpdate [((), 'not_nullable')]`). AC2 asks for a field message. The editor never sends these payloads, so the impact is low. Raising a field-located error (for example `field_validator`, or `ValidationError.from_exception_data` with `loc=(name,)`) would let the UI attach it to the right input. |
| A2 | `backend/app/modules/estimates/lines/service.py:540-579` (`insert_lines`), `:379-397` (`ensure_group`) | These same-module helpers trust their callers. An unknown `line_type`, a description over 300 characters or an empty `new_group_name` would surface as a DB `IntegrityError`/`DataError` (500). A quantity with more than 3 decimals would be silently rounded by `NUMERIC(12,3)`. S2-007 and S2-010 should pass schema-validated values. Consider a cheap guard in `_line_values` (enum coercion, length and precision checks via `pricing._check_decimal`) so misuse fails loudly. |
| A3 | `backend/app/modules/estimates/lines/service.py:699-708` (`duplicate_line`) | Duplicating a line whose cost code was later archived creates a **new** line with that archived code, which bypasses "each line must have an active cost code" (AC6). Either keep this as intended (a duplicate counts as an existing value) and document it, or run `validate_line_values(previous_cost_code_id=None)` on the copy. |
| A4 | `backend/app/modules/estimates/lines/schemas.py:90` (`ReorderGroupsIn.group_ids`) | The list is unbounded. Add `Field(max_length=MAX_GROUPS)` so an oversized body fails at validation and not in the set comparison. |
| A5 | `backend/app/modules/estimates/lines/models.py:62,75` | `estimate_lines.group_id` → `estimate_groups.id` does not enforce that the group belongs to the same estimate or organization (no composite FK). The service guarantees it today. A composite FK `(group_id, estimate_id) → estimate_groups(id, estimate_id)` would make it structural. This is defence in depth for a later migration, not now. |
| A6 | `backend/tests/estimates/lines/test_sheet_api.py:565-592` | The wall-clock assertions (`< 0.5 s` read, `< 1.0 s` edit) may be flaky on a loaded CI runner. Consider a looser bound or a query-count assertion. |
| A7 | `frontend/src/api/schema.d.ts` | The regenerated file also reorders and adds S2-002/S2-005 operations that the base had not generated yet. Regenerate after rebasing on the merged S2-004 so the diff stays clean. |

## Acceptance-criteria coverage (backend)
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_add_group_and_line_amounts` |
| AC2 | yes | `test_input_rules` (28), `test_input_rules_on_update_and_edges`, `test_edit_delete_duplicate_reorder_move`, `test_delete_group_removes_lines`, `test_rename_and_reorder_groups`. Field location for null/empty-body errors: see A1. |
| AC3 | yes | `test_custom_markup_survives_global_change`, `test_clear_markup_inherits` |
| AC4 | yes (backend) | `test_totals_match_engine`, `test_totals.py`. The "no browser arithmetic" part is the frontend's. |
| AC5 | yes | `test_worked_example.py` (API and stored header totals) |
| AC6 | yes (backend) | `test_archived_code_rejected_on_create`, `test_archived_code_still_displays`, `test_group_by_cost_code_default_name`. The picker UI is the frontend's. |
| AC7 | yes | `test_concurrency.py` (real parallel sessions; stale → 409 with "reload"; edit/delete race) |
| AC8 | yes (backend) | `test_non_draft_409_on_every_mutation` (3 statuses × 9 routes; sheet unchanged) |
| AC9 | yes | `test_sheet_permissions.py` (all roles, all ten routes, 401 anonymous) |
| AC10 | yes | Section `estimates_lines.py` (get/update/delete plus actions), `test_foreign_estimate_group_and_cost_code_404`, `test_move_to_foreign_group_404` |
| AC11 | yes | `test_sheet_audit.py` (one row per op, changes and `grand_total [old, new]`; failed edit writes none) |
| AC12 | n/a | Frontend |
| AC13 | yes (backend) | `test_add_line_without_group_creates_general`, `test_qty_zero`, `test_total_too_large_422_nothing_saved`, `test_delete_last_line_zero_totals`, `test_300_lines_sheet_under_500ms`, `test_limits` |
| Contracts | yes | `test_fields.py`, `test_interface.py` (allow-list, stored flags, `include_line_ids` pricing and 422, budget source and system variant, copy, `insert_lines` validation) |
