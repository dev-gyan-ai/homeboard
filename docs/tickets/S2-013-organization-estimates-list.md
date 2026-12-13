# S2-013: Organization-wide estimates list

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | S |
| Dependencies | S2-001, S2-005 (architect: S2-006 dropped; totals are stored columns from S2-005) |
| Branch | `ticket/S2-013-organization-estimates-list` |

---

## User story
As an **owner, project manager or office manager**, I want **one list of all estimates across leads and projects with status and totals**, so that **I can see what is out for pricing and what has been accepted without opening every lead**.

## Context
The Estimates navigation entry (S2-001) opens this list. Leads and projects show their own estimates (S2-005); this is the cross-cutting view. It shows prices and totals, which are financial: Owner, Project Manager and Office (`financials.view`) can read it; Field, Client and Sub cannot. Margins appear only in the editor.

## Acceptance criteria
- [ ] AC1: Given estimates on several leads and projects, when a user with `financials.view` opens Estimates, then they see a paginated list of the **latest version of each estimate** with name, owner (lead or project name with a link), version, status, grand total (2-decimal string) and last updated, newest first. Archived estimates are hidden.
- [ ] AC2: Filters and search: filter by status (multiple; default Draft, Sent and Accepted, hiding Superseded), by owner type (Lead or Project) and search by estimate name or lead or project name. A "Total of accepted estimates" figure for the filtered list is shown as a 2-decimal amount. Sorting by last updated, name or total works.
- [ ] AC3: Visibility: Owner and Office see estimates of all leads and projects; a Project Manager sees estimates only for leads and projects they can see (project visibility from S1-008, leads from S1-003; unseen ones never appear and their existence is not revealed in counts or totals). Field, Client and Sub get 403 and no navigation entry.
- [ ] AC4: Opening a row goes to the editor (S2-006); Owner and Project Manager land in edit mode for Draft estimates, Office lands read-only. A "New estimate" action is offered to Owner and Project Manager and asks first for the lead or project (search by name), then creates the estimate through the S2-005 service.
- [ ] AC5: Tenancy: another organization's estimates never appear in the list, search, counts or the accepted total (the list is registered in the tenant-isolation registry as a paginated list isolation test).
- [ ] AC6: Mobile: at 375 px the list is cards (name, owner, status chip, total), filters sit in a collapsible panel, tap targets are 44 px and there is no horizontal scroll.
- [ ] AC7: Edge cases: with no estimates the list shows "No estimates yet" and, for Owner and Project Manager, a "New estimate" action; filters with no match show "No estimates match" and a "Clear filters" action; an estimate whose lead or project was archived still lists, with the owner name marked "archived".

## Out of scope
- Reports, exports, margin columns, charts, win-rate analytics; showing estimates to clients (Sprint 3 proposals); editing from the list.

## Dependencies
- **Depends on:** S2-001, S2-005 (estimate records, stored totals and service interface). (S2-006 keeps the totals current but is not needed to build or test this list.)
- **Blocks:** S2-014 (optional navigation path in the test).
- **Can be built in parallel with:** S2-002, S2-003, S2-004, S2-006, S2-007, S2-008, S2-009, S2-010, S2-011, S2-012 (owns the Estimates list screen and its list endpoint only). Architect change: it depends on S2-005 only, because the list reads the stored `grand_total` column S2-005 creates (S2-006 keeps it current); its tests set totals through a factory.

---

## Technical approach
*(cto-architect)*

Ownership: `backend/app/modules/estimates/listing/*`, `tests/tenancy/sections/estimates_listing.py`, `backend/tests/estimates/listing/`, `frontend/src/features/estimates/list/*`.

**Data / migrations:** none. Uses `estimates` columns and the `ix_estimates_org_latest_updated` and trigram indexes created by S2-005.

**Backend** (`estimates/listing/`, tag `estimates`, function names prefixed `listing_`).

*Schemas*
- `EstimateListFilters{statuses: list[EstimateStatus] = [draft, sent, accepted], owner_type: OwnerType | None, q: str 1..100 | None, sort: Literal["updated_at","name","grand_total"] = "updated_at", order: Literal["asc","desc"] = "desc"}`.
- `EstimateListItem{id, chain_id, name, version, status, owner: EstimateOwnerOut (S2-005: type, id, name, archived), grand_total: Money, updated_at}`.
- `class EstimateListPage(CursorPage[EstimateListItem])` + `total_count: int`, `accepted_total: Money`.

*Service*
```python
async def list_org_estimates(db, ctx, f: EstimateListFilters, *, cursor: str | None, limit: int = 50) -> EstimateListPage   # FINANCIALS_VIEW
```
- Base predicate: S2-005's `visible_estimates_clause(ctx)` (org + project visibility via `projects.service.visible_project_ids_select(ctx, include_archived=True)`; lead-owned estimates visible to every `financials.view` holder, AC3) and `deleted_at IS NULL`.
- Rows: `(is_latest OR status = 'superseded') AND status IN :statuses`, so the default (no Superseded) lists exactly the latest version of each estimate, and choosing Superseded additionally shows the older versions (AC1, AC2).
- `owner_type`: `lead_id IS NOT NULL` / `project_id IS NOT NULL`.
- `q`: `search_text ILIKE %q%` OR `lead_id IN leads.service.search_lead_ids(q)` OR `project_id IN projects.service.search_project_ids(q)` (LIKE-escaped; both helpers from S2-001, visibility-aware).
- Sort/keyset: `(updated_at, id)`, `(lower(name), id)` or `(grand_total, id)`, direction per `order`; cursor via `encode_cursor`/`decode_cursor(arity=2)`.
- Aggregates in one query with the same predicate (never limited to the page): `count(*)`, `coalesce(sum(grand_total) FILTER (WHERE status = 'accepted'), 0)` (NUMERIC in SQL). Invisible projects are excluded by the predicate, so they never affect counts or totals (AC3).
- Enrichment per page: one `leads.service.get_lead_refs` and one `projects.service.get_project_refs` call (owner names, `archived` flag for AC7).

*Endpoint*
| Method and path | Query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/estimates` | `status` (repeatable), `owner_type`, `q`, `sort`, `order`, `cursor`, `limit` | 200 `EstimateListPage` | `FINANCIALS_VIEW` |
(`POST /api/v1/estimates` is S2-005's, in a different sub-router; same path, different method.)

**Frontend** (`features/estimates/list/`):
- `queries.ts`: `estimatesInfiniteQuery(filters)` key `["org", orgId, "estimates", "list", filters]`.
- `EstimatesListPage.tsx` (replaces placeholder; keeps `EstimatesSubNav`): filters in the URL (Zod-parsed in the page): status checkboxes (default Draft, Sent, Accepted), owner type `<select>`, search (debounced 250 ms), sort `<select>`; below `md` they sit behind a "Filters" toggle (`aria-expanded`). Table at `md+` (name, owner link + "(archived)", `v{n}`, status chip, `formatMoney(grand_total)`, updated); cards below `md` (name, owner, status chip, total; `min-h-11`). Footer: "Total of accepted estimates: $X" from `accepted_total`. Row link → `/estimates/$estimateId` (the editor decides edit vs read-only from `editable`, AC4).
- "New estimate" (only `estimates.manage`) opens `NewEstimateDialog.tsx`: step 1 owner picker: a segmented choice Lead/Project and a search input that calls the existing `GET /api/v1/leads?q=` (S1-003) or `GET /api/v1/projects?q=` (S1-008) and lists matches as 44 px rows; step 2 renders S2-005's exported `CreateEstimateDialog` content with the chosen owner (creates via `POST /api/v1/estimates`, then navigates to the editor).
- Empty states (AC7): none at all → "No estimates yet" (+ "New estimate" for `estimates.manage`); filtered → "No estimates match" + "Clear filters".

**Security and tenancy:** org and project visibility from `visible_estimates_clause`; search helpers are visibility-aware; aggregates share the predicate, so another organization's (or an invisible project's) estimates never appear in rows, counts or the accepted total (AC3, AC5). Field/Client/Sub 403 and no nav entry (S2-001). Margins are not in this response.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/listing/`):
| AC | Tests |
|---|---|
| AC1 | `test_list.py::test_latest_version_per_chain_newest_first` (chain with v1 superseded + v2 draft → only v2), `::test_archived_hidden`, `::test_owner_names_lead_and_project` |
| AC2 | `::test_status_filter_default_and_superseded`, `::test_owner_type_filter`, `::test_search_estimate_lead_and_project_names`, `::test_sorts_both_directions_with_cursor_complete`, `::test_accepted_total_exact` (`"0.10" + "0.20" == "0.30"`, covers all pages) |
| AC3 | `test_visibility.py::test_owner_and_office_see_all`, `::test_restricted_ctx_hides_invisible_project_from_rows_counts_totals` (custom ctx with only `projects.view_assigned` + `financials.view`), `::test_field_client_sub_403` |
| AC4 | FE `EstimatesListPage.test.tsx` (row link; "New estimate" only for Owner/PM), `NewEstimateDialog.test.tsx` (lead and project search, creates, navigates) |
| AC5 | section `estimates_listing.py`: resource `estimate_org_list` (table `estimates`; api `list="GET /api/v1/estimates"` reading `items`; service list `list_org_estimates`); plus `::test_other_org_absent_from_counts_and_total` |
| AC6 | FE cards below md, filter toggle with `aria-expanded`, 44 px; manual 375 px check |
| AC7 | `::test_archived_owner_still_listed_and_marked`; FE empty and no-match states, "Clear filters" resets URL |

**Risks / open questions:** none significant. If the PM wants Superseded rows grouped under their chain, that is a later UI change; the API already returns `chain_id`.

**Work split and order:** 1) backend-dev: schemas, service, router, section, tests. 2) frontend-dev: `make gen-api`; queries, page, new-estimate dialog, tests.

---

## Build notes
*(backend-dev / frontend-dev)*
**Backend (backend-dev, S2-013).** Filled `estimates/listing/{schemas,service,router}.py`, `tests/tenancy/sections/estimates_listing.py` and `tests/estimates/listing/{conftest,test_list,test_visibility}.py`. No migration (uses S2-005 columns and indexes). API client regenerated (`frontend/src/api/schema.d.ts`).
- `GET /api/v1/estimates` (`financials.view`): query `status` (repeatable, default draft/sent/accepted), `owner_type`, `q` (1..100, no control characters), `sort` (`updated_at|name|grand_total`), `order`, `cursor`, `limit` (1..100). Response `items`, `next_cursor`, `total_count`, `accepted_total` (aggregates share the page predicate and cover all pages).
- Keyset on `(updated_at | lower(name) | grand_total, id)` with `decode_cursor(arity=2)` plus strict `cursor_datetime/cursor_decimal/cursor_uuid`; crafted cursors, NUL, bad `limit`, bad enums give 422.
- Search: `search_text` LIKE (escaped) OR `leads.search_lead_ids` OR `projects.search_project_ids`.
- No deviations. Note: the ticket's `EstimateListFilters.q` is validated in the schema (`SearchText`), and the router builds the filters from plain query params.
**Frontend (frontend-dev, S2-013).** `features/estimates/list/`: `EstimatesListPage.tsx` (replaces the placeholder; keeps `EstimatesSubNav`), `EstimatesFilters.tsx`, `NewEstimateDialog.tsx`, `filters.ts` (URL state parsed with Zod; invalid values dropped), `queries.ts` (`estimatesInfiniteQuery` under `["org", orgId, "estimates", "list", filters]`, `ownerMatchesQuery`), `testData.ts`. Only the generated client; money shown with `formatMoney` from the API strings (rows and `accepted_total`), nothing parsed.
- Filters live in the URL (status checkboxes with at least one kept, "Belongs to" select, 250 ms debounced search, sort select); below `md` they sit behind a "Filters" toggle (`aria-expanded`). Cards below `md` (stretched name link, separate owner link, `min-h-11`), table from `md`. Owner links go to `/leads/$leadId` or `/projects/$projectId` with "(archived)". Footer shows the count and "Total of accepted estimates". Load more uses the cursor.
- "New estimate" only with `estimates.manage`: step 1 picks Lead/Project and searches `GET /leads?q=` or `GET /projects?q=` (44 px rows); step 2 is S2-005's `CreateEstimateDialog`, which creates and opens the editor. Empty states: "No estimates yet" (+ New estimate) and "No estimates match" + "Clear filters". Error state with "Try again".
- Edited the shared `s2Placeholders.test.tsx` only to drop the `/estimates` "Coming soon" row (the page is no longer a placeholder). Office read-only landing (AC4) is decided by the editor from `editable`, not here.
- Not checked in a real browser at 375 px (jsdom only; class-level checks in tests).


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
**Backend (S2-013):** all in Docker from the worktree. `ruff check .` clean, `ruff format .` clean, `mypy app` clean (179 files). `pytest` full suite: 2268 passed. `pytest tests/estimates/listing tests/tenancy`: 273 passed (includes the new `estimate_org_list` isolation resource). AC map: AC1 `test_list.py::test_latest_version_per_chain_newest_first/test_archived_hidden/test_owner_names_lead_and_project`; AC2 `::test_status_filter_default_and_superseded/test_owner_type_filter/test_search_estimate_lead_and_project_names/test_sorts_both_directions_with_cursor_complete (6 cases)/test_accepted_total_exact`; AC3 `test_visibility.py` (3 tests, 5 cases); AC5 section `estimates_listing.py` + `::test_other_org_absent_from_counts_and_total`; AC7 `::test_archived_owner_still_listed_and_marked/test_empty_org_lists_nothing`; input edge cases `::test_bad_input_is_422` (17 crafted cursors, NUL, limits, enums). API client regenerated with `npm run gen:api`.
**Frontend (S2-013):** in Docker from the worktree: `npm run lint` clean, `npm run typecheck` clean, `npm test` 902 tests (full run before the last test fix: 901 passed; the one failure was my own duplicate-link query, fixed); `npm test -- src/features/estimates`: 45 passed. AC map: AC1/AC2 `EstimatesListPage.test.tsx` (columns, links, totals, default and changed filters sent to the API, sort, search, Load more cursor, at-least-one status, URL parse round trip); AC4 same file (New estimate for Owner/PM, not Office) and `NewEstimateDialog.test.tsx` (lead search, project pick, create, navigate to editor); AC6 cards, `aria-expanded` toggle, `min-h-11`; AC7 archived marker, "No estimates yet" (Owner has the action, Office does not), "No estimates match" with Clear filters resetting the URL; error with Try again.

---

## Review
*(code-reviewer)*
**Round 1 (2026-12-13): CHANGES REQUESTED.** 1 blocking and 5 advisory findings; see [S2-013-review-1.md](../reviews/S2-013-review-1.md).
- B1: the name sort orders by SQL `lower(name)`, but the cursor is built with Python `str.lower()`, and the two differ for some names (for example `İ` and a final `Σ`). Rows get skipped or repeated across pages. Fix: sort on and build the cursor from `Estimate.search_text`, and add a non-ASCII cursor-walk test.
- Tenancy, visibility, the `financials.view` checks, the Decimal/NUMERIC accepted total and cursor hardening all passed review.
**Round 2 (2026-12-13): APPROVE.** No blocking findings; see [S2-013-review-2.md](../reviews/S2-013-review-2.md). B1 is fixed: the name sort and its cursor both use the stored `search_text`, and a non-ASCII `limit=1` page-walk test covers both directions. A2 through A5 are fixed. A1 (500-id cap in the search helpers) stays open as an accepted advisory.
