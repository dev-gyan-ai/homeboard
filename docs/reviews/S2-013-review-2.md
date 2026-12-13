# Review: S2-013, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:\Code\hb-wt\S2-013`, uncommitted changes on top of S2-005 `9840095` |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm api pytest tests/estimates/listing` (project `hb-s2013`) → 43 passed, including the new non-ASCII walk test (asc and desc). Frontend: the developer's run (estimates tests, 48 passed) was not repeated. |

Scope: I checked that round 1's B1 is fixed and looked for regressions in the round-2 changes only.

## Blocking findings
None.

## Round 1 follow-up
| Round-1 item | Status | Evidence |
|---|---|---|
| B1: name-sort cursor used Python `str.lower()` | Fixed | `service.py:51` sorts on `(Estimate.search_text, Estimate.id)` and `service.py:73` encodes `row.search_text`, the stored `Computed("lower(name)")` column. The sort key and the cursor now come from the same Postgres value. `test_list.py::test_name_sort_non_ascii_walks_pages_at_limit_one[asc/desc]` walks `İstanbul, ΟΔΟΣ, Ödön, odos, istanbul, Zed, ΣΑΣ` at `limit=1` and asserts the ids are unique, complete and in the same order as the full list. The `len > NAME_MAX * 3` cursor cap still covers the stored lowercase value. |
| A2: frontend `q` allowed bidi characters | Fixed | `filters.ts` now rejects U+202A..U+202E and U+2066..U+2069, the same set as the backend's `BIDI_CONTROLS` (`core/text.py:25`). |
| A3: page opened without `financials.view` | Fixed | `EstimatesListPage` wraps its content in `RequirePermission anyOf=[FINANCIALS_VIEW]`. The route-level `ESTIMATES_AREA` gate is unchanged, so the sub-nav area still opens for manage-only roles and the list shows the standard not-allowed screen. |
| A4: `SCOPED_ROUTES` annotation | Fixed | `list[ScopedRoute]` restored, with the import added back. |
| A5: "New estimate" hidden on no-match | Fixed | The header shows `newButton` when `estimates.length > 0 \|\| filtered`. It is still gated on `canManage`. |
| A1: 500-id cap in search helpers | Open (advisory, accepted) | Not changed. The cap comes from the design's helpers. Revisit if organizations grow past 500 matching leads or projects. |

## Advisory findings
None new.

## Acceptance-criteria coverage
Unchanged from round 1 (all ACs mapped). AC2's sort coverage now includes non-ASCII names. AC6's 375 px check still has to be done by hand in a browser.
