# Review: S2-001, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S2-001-module-wiring` (uncommitted worktree on origin/main 60a8ebf) |
| Reviewed | 2026-12-13 |
| Checks run | Full suites were run by the orchestrator (backend ruff, mypy, pytest 2093 passed; frontend lint, typecheck, tests green); not rerun. Targeted probe of `app.core.numbers` in the worktree's `api` container (compose project `hb-s2001`): response serialization of `Percent`/`Quantity` and edge-case inputs (`"0001"`, `"12."`, `".5"`, Arabic-Indic digit, `"12\x00"`, `"1_0"`, trailing newline, `"0000000001.5"`). |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/core/numbers.py:97` and `:105` (also `:82`, `:90`) | The response types `Percent` and `Quantity` serialize with `f"{d:.2f}"` / `f"{d:.3f}"`. `Decimal.__format__` rounds with the context's rounding, which is ROUND_HALF_EVEN by default, so this is banker's rounding. AC8 and the design call for half-up only ("never banker's rounding"), and `Money` avoids the problem by running `quantize_money` before it formats. This file is a new frozen core contract, so later tickets can't fix it. | Verified in the container: `TypeAdapter(Percent).dump_json(Decimal("0.125"))` gives `"0.12"` (half-up gives `"0.13"`), and `Quantity` with `Decimal("0.0125")` gives `"0.012"`. S2-003 plans to put computed, unstored markup percentages through `Percent` (see the docstring: "a computed markup % on a tiny cost"). A markup of 12.125% would show as 12.12%, while the same value stored in NUMERIC(5,2) by Postgres (half away from zero) would read back as 12.13%. The API would then disagree with itself. Separately, a negative value serializes as `"-1.50"`, which breaks the declared response pattern `^[0-9]{1,7}\.[0-9]{2}$`, so the generated client contract is wrong for that case. | Serialize through the helper: `PlainSerializer(lambda d: f"{round_half_up(d, 2):.2f}", ...)` for percent and `round_half_up(d, 3)` with `:.3f` for quantity (same for the `*Input` serializers). Then either allow `-?` in the response patterns or document and enforce non-negative values. Add tests: `Percent` with `Decimal("0.125")` gives `"0.13"`, `Quantity` with `Decimal("0.0125")` gives `"0.013"`, and a test for the negative case you choose. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/core/numbers.py:58`, `:73` (and `frontend/src/lib/numbers.ts` `percentInputError`/`quantityInputError`) | The range check counts raw digits, so leading zeros produce a misleading message for a valid magnitude: `"0001"` gives "Percent must be between 0 and 999.99" and `"0000000001.5"` gives "Quantity must be less than 1,000,000,000". It is still a 422, not a security issue, and the UI input can't type these. Consider stripping leading zeros before the length check, or using `PERCENT_INVALID` for this case. |
| A2 | `frontend/src/lib/numbers.ts:79`, `:88` | `percentInputSchema` and `quantityInputSchema` call `.trim()` before validating, while the server rejects `" 5"`. A form that validates with Zod but submits the raw (untrimmed) field value would pass the client check and then get a 422. Either drop `.trim()` or make sure forms submit the parsed output. |
| A3 | `backend/tests/leads/test_lead_refs.py:87`, `backend/tests/projects/test_project_refs.py:119` | The `proposals.view` test monkeypatches the `_REF_READ_PERMS` tuple, not a `Perm` member as the design describes, so it never exercises import-time `_optional_perms` resolution. `test_optional_perms_only_returns_defined_members` covers the mechanism, so this is acceptable. Sprint 3 should add a direct assertion once `Perm.PROPOSALS_VIEW` exists. |
| A4 | Ticket, AC10 | The 375 px check is recorded only as class assertions ("manual 375 px check pending"). Record the manual check, or a Playwright viewport assertion, in Test evidence before the ticket is marked `done`. |
| A5 | `backend/app/modules/leads/service.py` `get_lead_refs`, `backend/app/modules/projects/service.py` `get_project_refs` | `lead_ids`/`project_ids` go into an unbounded `IN (...)`. Callers will be paginated lists (50 to 100 rows), so this is fine for now. A docstring note on the expected size would help later callers. |

## Verified (no finding)
- Input validation: only `str` is accepted; JSON numbers, `null`, booleans, lists, exponents, `+`, whitespace, a trailing newline (`fullmatch`), underscores, non-ASCII digits and NUL all return the "invalid" message. `"9"*5000` and `"1e400"` give 422 (real-route test). No catastrophic-backtracking regex. Extra decimals are rejected, never rounded. The return value is `Decimal` quantized to 0.01 or 0.001.
- `round_half_up`: half away from zero, negative zero becomes 0, and it raises `TypeError` for float, int and bool. Tests cover 0.005, 0.015, 0.025, 2.675 and -1.005.
- Lead ref helpers: org-scoped through `ctx.organization_id` (`get_lead_refs`, `search_lead_ids`) and `_scoped` (`require_active_lead`, which excludes archived leads). Field gets 403. Foreign IDs are absent or 404. LIKE wildcards are escaped. Control characters and length are rejected. `LeadRef` exposes no money fields.
- Project ref helpers reuse S1-008's visibility rule (`_visibility_clause`), and `visible_projects_clause` behaves as before. View-assigned users see only team projects, including through `visible_project_ids_select`. The `system_*_in_org` helpers return only a boolean, and the project one excludes archived projects as designed.
- Frozen contracts: sub-router include order, model aggregators, enums, the `refresh_totals` signature, the nine tenancy section files with the four standard names, and the frontend slot and route files all match `docs/architecture/sprint2-estimates-layout.md`. `main.py` is untouched.
- Frontend: the routes wrap `RequirePermission anyOf`, `ProjectFrame` filters by `hasAnyPermission`, the lead slot is hidden without the permissions, `DecimalInput` blocks minus signs and extra decimals while typing and pasting, the formatters never call `Number`/`parseFloat`, and the ESLint guard is scoped to the three feature folders.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `NavLinks.test.tsx` |
| AC2 | yes | `features/estimates/s2Placeholders.test.tsx` (placeholders, sub-navs, redirect, not-allowed) |
| AC3 | yes | `projectFrame.test.tsx` |
| AC4 | yes | `LeadDetail.test.tsx` |
| AC5 | yes | `tests/test_module_wiring.py` |
| AC6 | yes | `tests/tenancy/test_registry_coverage.py`, `test_registry_sections.py` |
| AC7 | yes | `s2Placeholders.test.tsx` (editor frame) |
| AC8 | partial | `tests/core/test_numbers.py` covers input validation and `round_half_up`. The response serializers' rounding is untested and wrong (B1). |
| AC9 | yes | `lib/numbers.test.ts`, `components/inputs/DecimalInput.test.tsx` |
| AC10 | partial | Class assertions only; manual 375 px check pending (A4) |
