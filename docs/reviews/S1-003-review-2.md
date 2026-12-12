# Review: S1-003, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-003-leads-core-and-list` @ `d4ca39b` (round-1 fixes `d6ff9ba`, rebase fix-up `d4ca39b`), on `main` `a8138a4` (includes S1-002 and S1-008) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q` → **1314 passed** (3 existing Sentry deprecation warnings); `ruff check .` clean; `mypy app` clean (95 files); `alembic heads` → single head `bf61fe995742`. `docker compose run --rm web npm test` → **523 passed** (52 files); `npm run lint` and `npm run typecheck` clean; `npm run check:api` → client up to date. Playwright (`--workers=1`, rate-limit keys cleared) → 9 passed, 1 failed: `projects.spec.ts` desktop timed out at 5 s waiting for the Projects heading while the backend suite was loading the machine, and it passed 2/2 when rerun on its own. That S1-008 spec has no S1-003 changes in its path, so this is a flake. Reviewer probes (scratch pytest files mounted read-only at `tests/zprobe`): the round-1 S1-003 probes plus 40 new round-2 probes all give 200/422 as expected (the one round-1 probe failure is the test client refusing to JSON-encode a lone surrogate before any request is sent). |

Scope: the round-1 fix commit `d6ff9ba` (cursor parsing, `MoneyTotal`, the A1 log, the A2 URL `q` handling, the A3 inbound check, the A5 sale-date range, and their tests), the rebase fix-up `d4ca39b` (migration `down_revision`, regenerated `schema.d.ts`), and the rebase resolution in `e2e/tests/sprint1-shell.spec.ts` and `frontend/src/app/placeholders.test.tsx`.

## Round-1 findings, re-verified

| # | Status | Evidence |
|---|---|---|
| B1 crafted cursors → 500 | **Closed** | `_parse_cursor` (`service.py:584-628`) now fullmatches exactly what `_sort_value` writes (ASCII `[0-9]`, money `-?[0-9]{1,12}\.[0-9]{2}` or the `-1` sentinel, date `YYYY-MM-DD`, moment `…+00:00` with 0 or 6 fractional digits). It converts and range-checks inside the `try` and also catches `OverflowError`. The non-string guard runs before the regex, so an int or null value can't reach `re.fullmatch` (a `TypeError` there would have been a 500). I re-ran the round-1 probe: every B1 input now gives 422 `invalid_cursor` in both orders. I also probed 31 more edge cursors in both orders, and all gave 200 or 422: offsets ≠ `+00:00`, `Z`, 3-digit fractions, year 0000 and 9999, `T24:00`, Feb 30, Arabic-Indic digits, `-0.00`, `-999999999999.99`, `000000000000.00`, `1e2`, NaN, Infinity, leading space, trailing `\n`, date sentinels, month 13, int or null value, int id, and `{uuid}`/`urn:uuid:`/garbage ids. A real cursor walk at `limit=1` across all 3 sorts in both orders, over leads valued 0.00, 999999999999.99, null and 1250.50, returned every lead exactly once. The new tests (`test_bad_cursor_is_422`, both orders, plus `test_cursor_formats_the_server_writes_are_accepted`) would fail without the fix. |
| B2 totals ≥ $1T → 500 | **Closed** | `MoneyTotal` (`schemas.py:136`) is used only on the two `LeadPage` total fields and is never an input type. Its validator accepts only `Decimal`/`int`: no float, no bool, no str, and it rejects non-finite values. JSON serialization is a 2-decimal string (`ROUND_HALF_UP` at precision 60, with `-0` normalized to `0.00`). The OpenAPI type is `string`/`decimal` with pattern `^-?[0-9]+\.[0-9]{2}$`, and `schema.d.ts` has `estimated_value_total: string` (`check:api` says it's up to date). Probe: three leads at 999999999999.99 → 200, `"2999999999999.97"` (a str). An empty org gives `"0.00"`. `test_totals_above_one_value_bound` asserts `"1999999999999.98"`. |
| A1 contact-search cap | **Acceptable** | It's documented in the router docstring (and so in the OpenAPI description) and next to the call. It logs `lead_search_contact_cap_reached` with the org id and the cap only (not `q`, so no PII). This is fine for MVP. |
| A2 URL `q` with control chars | **Closed** | `filters.ts` refines `q` with `hasControlChars`, and `.catch(undefined)` drops the bad value. The tests cover C0, DEL, C1, tab and newline (`helpers.test.ts`), plus a page-level test showing the other params survive and there's no error state (`LeadsPage.test.tsx`). |
| A3 inbound contact org check | **Closed (safe); follow-up advised, see A6** | Probe: another org's contact and an unknown id each raise `NotFoundError`, and no `leads`, `lead_contacts` or `lead_status_changes` row is written in either org. A same-org contact succeeds. `test_system_create_inbound_lead_rejects_another_orgs_contact` covers it. I judged the synthetic context safe, see A6. |
| A4 ticket tidy | **Partly; see A7** | |
| A5 sale-date strictness | **Closed** | `SaleDate` rejects datetimes (including Python `datetime` instances), non-`YYYY-MM-DD` strings and ints with `date_only`, and dates outside 2000-01-01..2100-12-31 with `date_out_of_range`, on both create and PATCH. Probe: 1999-12-31, 2101-01-01, `2026-12-12T00:00:00`, `2026-2-1`, `20261212`, an int and Feb 30 → 422; 2000-01-01, 2100-12-31 and null → 201. The form schema and `<input min/max>` match the API range. The cursor format for `projected_sale_date` doesn't depend on the input range: the null sentinel `0001-01-01` and `9999-12-31` cursors still give 200. |

**Rebase resolution (no coverage lost).** `placeholders.test.tsx` drops only the `/leads` "coming soon" row, which is correct because `/leads` is a real screen now and `LeadsPage.test.tsx` covers its heading and states. The not-allowed rows (`field`→`/leads`, `field`→`/contacts`, `office`→`/leads`) and both S1-008 projects tests from `main` are kept. `sprint1-shell.spec.ts` keeps `main`'s `/projects` heading, empty state and no-scroll block. It drops only the "Coming soon" assertion for `/leads` and *adds* `/contacts` to the heading-and-fits loop, so it checks more than before. Migration `bf61fe995742` now has `down_revision = "195284c450dc"` (S1-008 projects), and there's a single Alembic head (see Checks).

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A6 | `backend/app/modules/leads/service.py:732-746, 768-772` (`_system_read_context`) | **Judged safe to merge.** The context is module-private and built per call. It's passed to exactly one read-only function, `contacts.get_contact_summaries`, which needs only `app.access` and does one `SELECT … WHERE organization_id = ctx.organization_id AND id IN (…)`. It's never returned, stored or passed to a write, so the nil user, session and membership ids can't reach a row or the audit log. `role=FIELD` has no effect, because no contacts interface function branches on role. It holds no permission beyond `app.access`, so it can't pass any `leads.manage`, `contacts.manage` or other check. The org id comes from the S1-006 caller's server-resolved record, the same trust that `system_get_or_create_by_email` already assumes. The cost is architectural: it's the only place outside `core/tenancy.py` that builds a `TenantContext`, so it breaks that module's stated invariant ("access is always granted by the verified session plus a membership row") and is an easy pattern to copy into a write path, where a nil `user_id` would land in `created_by`/`updated_by` or audit rows. Suggested follow-up, at the latest in S1-006 (its only caller): add `contacts.service.system_contact_in_organization(db, *, organization_id, contact_id) -> bool` (or have `system_get_or_create_by_email` return what the leads check needs), delete `_system_read_context` and `_NO_USER`, and consider a test or lint guard that `TenantContext(` is built only in `core/tenancy.py` and tests. Record this in the S1-006 ticket so its review checks it. |
| A7 | `docs/tickets/S1-003-leads-core-and-list.md:248, 266` | The ticket is stale again after the second rebase. Line 248 still says the round-1 fixes are "Not committed" (they're `d6ff9ba`). Line 266 says the leads head revises `c0a7a1c70001`, but it now revises S1-008's `195284c450dc`. Nothing in the ticket mentions the rebase onto `a8138a4`, the `d4ca39b` fix-up, or the current test counts. Add a short "rebase onto S1-008" note with the current numbers before the PR. |
| A8 | `backend/app/modules/leads/service.py:601-602` | `UUID(raw_id)` also accepts non-canonical forms such as `{…}` and `urn:uuid:…` (probed: 200). That's harmless, because the value only becomes a sort bound inside an org-scoped query. If you want strictness to match the value check, fullmatch the canonical lowercase form. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | Unchanged from round 1 |
| AC2 | yes | Unchanged |
| AC3 | yes | Now also `test_projected_sale_date_range_edges_and_errors` and the frontend date-range test |
| AC4 | yes | Round-1 gaps closed: hostile cursors (both orders), accepted server formats, totals above the single-value bound |
| AC5 | yes | Unchanged |
| AC6 | yes | Unchanged |
| AC7 | yes | Unchanged |
| AC8 | yes | Unchanged |
| AC9 | yes | Plus `test_system_create_inbound_lead_rejects_another_orgs_contact` |
| AC10 | yes | `test_leads_interface.py` |
| AC11 | yes | Unchanged; Playwright mobile project |
| AC12 | yes | Unchanged |
