# Review: S1-014, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-014-organization-home-dashboard` @ 7f95f58 (base `main` 325a4bf) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest` → 1799 passed; `docker compose run --rm web npm test` → 685 passed (68 files); Playwright `--workers=1` (rl:local:* cleared) → 24 passed (incl. `home-dashboard.spec.ts` desktop + mobile) |

## Summary
Read-only dashboard module with four endpoints, each gated twice (router dependency + `ctx.require` in the service). It has no queries of its own and reads only through `leads.list_leads`, `leads.activity.count_follow_ups_due`/`list_follow_ups_due`, `projects.list_active_jobs` and `projects.org_has_projects`. Checked:

- **Permissions:** both lead endpoints need `leads.manage`, so Field, Office, Client and Sub get 403 (tested). Active jobs needs `view_all`/`view_assigned`, and Field is limited to assigned projects by `visible_projects_clause`. The getting-started check needs `app.access` and returns only a boolean; it counts leads only for callers with `leads.manage`. Client and Sub get 403 on all four endpoints (tested).
- **Money:** `open_value` is a `MoneyTotal` (Decimal, string, 2 decimals); the test pins `"0.30"`. `contract_value` is copied only when `financials.view` is held and the projects service set the key, and `response_model_exclude_unset` drops the key otherwise (tested for Field).
- **Follow-ups permission order:** `leads.manage` is checked before `count_follow_ups_due` (the S1-005 A6 carry-over is resolved).
- **Tenancy:** isolation is tested in both directions, and `sections/dashboard.py` registers all four routes.
- **Frontend:** it uses only the generated client. Hooks run only when the card is rendered, which needs its permission (tested: Office never calls the lead endpoints).
- **SystemStatusCard test edit:** each mock call now returns a fresh `Response`, and the endpoint check changed from "first call is /api/health" to "a call is /api/health". It still proves the generated client hits `/api/health`, so the test is not meaningfully weaker.
- **S1-007 spam flag:** the dashboard picks it up automatically if S1-007 adds the exclusion in `leads/service.py` `_scoped`/`_filter_conditions`. The lead counts go through `list_leads` → `_filter_conditions` → `_scoped`, and follow-ups go through `get_lead_briefs` → `_scoped`.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/home/CardFrame.tsx:65`, `ActiveJobsCard.tsx:26`, `FollowUpsCard.tsx:30` | `CardBoundary` wraps only the already-built `children`. The row mapping (`data.items.map(...)`, `join`, `formatCalendarDate`) runs in the card component's own render, which is outside the boundary. So a render error in that code (for example, an unexpected shape after a future API change) reaches the route error boundary and blanks the whole page, which goes against the AC7 intent. Query errors are handled correctly. Fix: move each card's body into a child component (`<ActiveJobsList data={data} />`) so it renders inside the boundary, and add one test that throws from the body. |
| A2 | `backend/app/modules/dashboard/service.py:49-50`; `tests/dashboard/test_dashboard_perf.py:18` | `follow_ups_due` loads every open due follow-up twice: once in `count_follow_ups_due` (up to today) and again in `list_follow_ups_due` (up to today + 7). Neither has a limit, and both fetch lead briefs, all to return 5 rows. Old overdue follow-ups pile up, so the cost grows with them. The AC7 perf test seeds only one follow-up, so this path is not exercised at volume. Fix: derive the counts from the list buckets (the same `now`, so they agree) and drop the count call, or add a `limit`/count-only query in S1-005's service. Also seed a few hundred follow-ups in the perf test. |
| A3 | `backend/app/modules/dashboard/service.py:34-35, 86` | Each `list_leads(limit=1)` call fetches and hydrates one lead (primary contact, contact summaries, salesperson) only to read the totals. That is about 4–5 queries per call and about 10 for the summary card. A leads-owned aggregate such as `leads.service.lead_counts(db, ctx)` (one `COUNT ... FILTER` query) would cut this to 1. It belongs to the leads module, so it needs a follow-up ticket, not this one. |
| A4 | carried to S1-007 | When S1-007 adds `possible_spam`, put the exclusion where `list_leads` (`_filter_conditions`/`_scoped`) and `get_lead_briefs` pick it up. Add one dashboard assertion: a spam lead is not counted in `new_count`/`open_count`/`open_value` or in follow-ups due. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_leads_summary_counts_and_value`, `test_leads_summary_empty_org`, `test_leads_endpoints_403_without_leads_manage`; FE leads card + Office never calls endpoints |
| AC2 | yes | `test_follow_ups_mine_only_max_five`, `test_follow_ups_use_org_today_not_utc`; FE follow-ups card |
| AC3 | yes | `test_active_jobs_in_progress_only_ordered_limit_10`, `test_active_jobs_fields_and_client_names`, `test_field_sees_assigned_only_no_contract_value_key`, `test_contract_value_only_with_financials_view`; FE jobs and Field without money |
| AC4 | yes | FE placeholders (no digits), Cash due hidden for Field; e2e |
| AC5 | yes | `test_getting_started_*` (3); FE actions per role; e2e |
| AC6 | yes | `test_dashboard_isolation.py` both directions; tenancy registry section |
| AC7 | yes (partial) | `test_dashboard_under_2s` (500 leads, 100 projects, but only one follow-up, see A2); FE skeleton + one failing card with Retry |
| AC8 | yes | FE DOM-order test; e2e mobile project checks no sideways scroll; `min-h-11` on rows and links |
| AC9 | yes | FE empty states; e2e empty cards |
