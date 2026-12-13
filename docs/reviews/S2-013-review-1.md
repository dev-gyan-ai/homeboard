# Review: S2-013, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | worktree `C:\Code\hb-wt\S2-013`, uncommitted changes on top of S2-005 `9840095` |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/estimates/listing` (project `hb-s2013`) → 41 passed. Checked Postgres `lower()` against Python `str.lower()` in `postgres-test` (en_US.utf8). The full backend suite (2268 passed) and the frontend suites were run by the developers and were not rerun here. |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/modules/estimates/listing/service.py:51` and `:73` | The name sort orders by SQL `lower(name)`, but the next-page cursor is built from Python `row.name.lower()`. The two functions differ for some characters. I checked these in the test database (en_US.utf8): Postgres gives `lower('ΟΔΟΣ') = 'οδοσ'` and Python gives `'οδος'` (final sigma). Postgres gives `lower('İ') = 'i'` (1 character) and Python gives `'i̇'` (2 characters). If the last row of a page has such a name, the cursor no longer matches that row's sort key. | Sort Name A to Z with the page boundary on "İzmir remodel". The cursor holds `'i̇zmir remodel'`. Postgres orders `'iz…' < 'i̇…'`, so the next page's `(lower(name), id) > (cursor)` skips every estimate whose name sorts between `izmir remodel` and `i̇zmir remodel`, and those rows silently never appear. With a Greek name ending in Σ, the boundary row shows up again on the next page. The keyset pagination of this list must have no gaps or duplicates. | Sort on the persisted DB value and build the cursor from it: `_sort_key` should use `Estimate.search_text` (the `Computed("lower(name)")` column already loaded on the row), and `_cursor_for` should encode `row.search_text`. Add a cursor-walk test with names such as `"İzmir"`, `"Izmir"`, `"ΟΔΟΣ"`, `"οδος"` at `limit=1` that asserts every id appears exactly once and in the same order as the full list. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/estimates/listing/service.py:95-96` | `search_lead_ids` and `search_project_ids` stop at 500 ids each. When a search matches more than 500 leads or projects, estimates on the rest are missing from the rows, `total_count` and `accepted_total`, and nothing tells the user. This is unlikely for small builders, but a subquery (`select(Lead.id).where(...)`) would remove the cap and the large `IN` list. Alternatively, note the limit in the ticket. |
| A2 | `frontend/src/features/estimates/list/filters.ts:35` | `hasControlChars` lets through the bidi and format characters that the backend's `single_line(bidi=True)` rejects. A shared URL whose `q` holds U+202E reaches the API, gets a 422 and shows "We couldn't load the estimates" instead of dropping the bad value as the comment says. Match the backend set, or treat a 422 on `q` as "clear q". |
| A3 | `frontend/src/features/estimates/perms.ts` (`ESTIMATES_AREA`) and `EstimatesListPage.tsx` | The page opens for `estimates.manage` OR `financials.view`, but the list needs `financials.view`. A custom role with manage but no view would see the page and then get a 403 that appears as a load error. No default role has that combination. Consider a "no access" state, or gating the list query on `financials.view`. |
| A4 | `backend/tests/tenancy/sections/estimates_listing.py` (last line) | `SCOPED_ROUTES` changed from `list[ScopedRoute]` to `list[Any]`, which loses type checking for no reason. Keep the original annotation. |
| A5 | `frontend/src/features/estimates/list/EstimatesListPage.tsx` | When filters match nothing ("No estimates match"), the header hides "New estimate", so Owner and PM have no create action until they clear the filters. The ACs don't require it there, but showing it whenever `canManage` is true would be more consistent. |

## Verified (no finding)
- **Tenancy and visibility:** the page query and the aggregate query share one predicate built on `visible_estimates_clause(ctx)` (org plus `visible_project_ids_select(include_archived=True)`), `deleted_at IS NULL`, the status filter and the search. So other organizations' estimates and unseen projects' estimates are kept out of `items`, `total_count` and `accepted_total`. Tests: `test_restricted_ctx_hides_invisible_project_from_rows_counts_totals` (rows, count, total and search) and `test_other_org_absent_from_counts_and_total`. The isolation registry section `estimate_org_list` is registered. Cursor values are used only as sort bounds inside the org-scoped query.
- **Permission:** the router requires `FINANCIALS_VIEW` and the service calls `ctx.require(FINANCIALS_VIEW)` again. Field, Client and Sub get 403 at the API and at the service (`test_field_client_sub_403`).
- **Money:** `sum(grand_total) FILTER (WHERE status='accepted')` is computed as NUMERIC with `coalesce(...,0)`, converted to `Decimal`, and serialized as a 2-decimal string by `Money`. `test_accepted_total_exact` checks `0.10 + 0.20 == "0.30"` across pages, and `"0.00"` for an empty or non-accepted set. The frontend shows amounts through `formatMoney(string)` and never parses them.
- **Cursor and text:** `decode_cursor(arity=2)` and the strict `cursor_datetime`, `cursor_decimal` and `cursor_uuid` parsers apply. The name cursor is length-capped. `q` uses `SearchText` (1..100, single line, bidi). `limit` is limited to 1..100 by `LimitParam`. `test_bad_input_is_422` covers 17 crafted inputs. Ties on `updated_at` and `grand_total` are broken by `id`. The grand_total cursor is quantized to 2 decimals, which matches the `cursor_decimal` regex.
- **Frontend:** it uses only the generated `api.GET` client (list, leads and projects pickers). The URL filters are Zod-parsed with invalid values dropped, and at least one status stays selected. "New estimate" is gated on `estimates.manage`, and the route is gated by `RequirePermission`.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_list.py::test_latest_version_per_chain_newest_first`, `::test_archived_hidden`, `::test_owner_names_lead_and_project`; FE columns test |
| AC2 | yes | status, owner type, search (LIKE-escaped), sorts in both directions with a cursor walk, accepted total; FE filters, URL and sort. The cursor walk uses ASCII names only (see B1). |
| AC3 | yes | `test_visibility.py` (3 tests, 5 cases), with a restricted ctx for project visibility |
| AC4 | yes | FE `EstimatesListPage.test.tsx` (New estimate for Owner and PM, not Office; row link) and `NewEstimateDialog.test.tsx`. Office landing read-only is the editor's job (`editable`). |
| AC5 | yes | registry resource `estimate_org_list` plus `::test_other_org_absent_from_counts_and_total` |
| AC6 | partial (accepted) | jsdom class checks (cards, `aria-expanded`, `min-h-11`); the manual 375 px check has not been done yet |
| AC7 | yes | `::test_archived_owner_still_listed_and_marked`, `::test_empty_org_lists_nothing`; FE empty, no-match and Clear filters tests |
