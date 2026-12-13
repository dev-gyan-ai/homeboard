# Review: S2-001, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S2-001-module-wiring` (uncommitted worktree on origin/main 60a8ebf) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm --no-deps api pytest -q tests/core/test_numbers.py` (project `hb-s2001`) gave 56 passed. The orchestrator reports ruff, mypy, test_numbers, test_module_wiring and tenancy all green (291 tests). |

Scope: I re-checked B1 and looked for regressions in the fix only (`backend/app/core/numbers.py`, `backend/tests/core/test_numbers.py`).

## B1: resolved
- `_fixed()` now rounds through `round_half_up(value, places)` before formatting, and all four serializers (`PercentInput`, `QuantityInput`, `Percent`, `Quantity`) use it. `Decimal("0.125")` now serializes as `"0.13"`, `Decimal("0.0125")` as `"0.013"`, and `12.125` as `"12.13"`. All of these are tested.
- Negative values: the serializer raises `ValueError`, so the response pattern (no minus sign) now holds. A value that rounds to zero serializes as `"0.00"` (tested). This is a deliberate fail-loud choice: per the design, computed percentages and quantities are never negative, so a negative value would show up as a 500, not as wrong data. That's acceptable. If S2-003 or S2-006 ever needs a signed percentage (for example a margin delta), it needs a separate type.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A6 | `backend/app/core/numbers.py` `_percent` and `_quantity` vs `frontend/src/lib/numbers.ts:63`, `:72` | The fix also addressed round-1 A1 on the server (leading zeros no longer get the range message), but the browser mirror wasn't updated. The two now disagree. For `"0001"`, the server says "Enter a percent like 12.50" and the browser says "Percent must be between 0 and 999.99". For `"0001.234"`, the server says "Use at most 2 decimal places" and the browser gives the range message. The quantity checks have the same split. Users can't reach this through `DecimalInput`, which blocks extra integer digits, but AC9 promises the same messages. Port the `lstrip("0")` and decimal-length logic to `percentInputError` and `quantityInputError`, and add matching cases to `numbers.test.ts`. |
| A2 to A5 | see round 1 | Still open; all advisory. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC8 | yes | Now includes half-up serialization and negative refusal (`test_response_serializers_round_half_up_not_half_even`, `test_response_serializers_refuse_negative_values`). |
| Others | unchanged from round 1 | AC10 manual 375 px check still pending (A4). |
