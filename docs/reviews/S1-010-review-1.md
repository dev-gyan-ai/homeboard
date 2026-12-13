# Review: S1-010, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-010-project-job-dashboard-basic` @ `b228fd3` (base `b02327b`; current `main` is `325a4bf`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest` → 1787 passed (full suite, 18m39s); `ruff check .`, `ruff format --check .`, `mypy app` clean; `web npm test` → 683 passed (67 files); `web npm run lint` + `typecheck` clean; Playwright `--workers=1` (after clearing 5 `rl:local:*` keys) → 24 passed, including `project-overview.spec.ts` on desktop and mobile-chromium. **Merge probe:** `git merge-tree b228fd3 325a4bf` merges cleanly; that merged backend tree, mounted into the api container, gives `tests/projects/test_overview.py` 9 passed / **1 failed** (see B1). |

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/modules/projects/service_overview.py:69-84` (`_manager` org-Owner fallback); `schemas_overview.py:37-42` (field description); `backend/tests/projects/test_overview.py:150` (`test_manager_falls_back_to_owner_when_manager_demoted`); `frontend/src/features/projects/overview/OverviewHeader.tsx:62-63` | When no current Owner/PM is on the project team, the dashboard picks an organization Owner who is **not on the team** and shows them as "Project manager". This contradicts the human's S1-015 decision on this ticket: no Owner fallback, show "No manager assigned". The test that covers the fallback relies on demoting the only PM, which S1-015 (now on `main`) refuses. | (1) **Verified:** after merging with `main`, `test_manager_falls_back_to_owner_when_manager_demoted` fails with `SoleProjectManagerError` (409) inside `orgs.change_member_role`. The PR would turn `main`'s CI red. (2) **Misleading:** in the remaining edge cases (custom permissions, legacy data, races), a Field user sees "Project manager: Olive Owner" on a job Olive isn't assigned to and calls the wrong person. Nothing leaks, because the org team directory is already visible with `app.access`. | Remove the fallback. `_manager` returns the first current PM, else Owner, on the team, else `None`, and no longer calls `orgs.list_team_members`. Update the schema description ("null when the team has no current Owner or Project Manager") and regenerate the client. Render "No manager assigned" (the header now says "Not assigned"). Replace the test with one that reaches the no-manager state without the guarded demotion (for example, insert the team rows directly as `test_people.py::test_former_member_does_not_count` does on `main`) and asserts `manager is None`. Add an FE case for "No manager assigned". Rebase onto `main` first. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/projects/overview/ProjectOverview.tsx:51,57` | The header uses `detail.data` (updated immediately on a status change), but `TimelineBadge` and `ContractCard` use the overview payload. After switching to Closed, the badge keeps saying "Overdue by N days" until the overview refetch lands, usually within a fraction of a second. This is acceptable. If you want it exact, derive "closed" from `project.status` in the badge. |
| A2 | Ticket AC9 / Test evidence | AC9 relies on layout classes and the e2e run on the phone project. Nothing asserts the 44 px tap targets or the "first screen without scrolling" facts. Consider a Playwright bounding-box assertion on mobile-chromium for the status select, timeline badge and maps link (above `viewport.height`, height ≥ 44). |
| A3 | `frontend/src/features/projects/overview/timelineText.ts:17-20` | `not_started` with `days_until_start === null` can't come from `compute_timeline`, and it falls back to "No dates set", which would be wrong if it ever did. Returning `null`, or treating the case as exhaustive, is clearer. |

## Focus areas checked (no finding)
- **Money / financials:** `contract_value` is a `Money` field (Decimal, 2-decimal string in JSON). `projects.get_project` leaves it unset without `financials.view`. FastAPI's `response_model_exclude_unset=True` keeps the nested `ProjectOut.fields_set`, so the key is absent from the raw JSON for Field (`test_field_overview_has_no_contract_value_key` checks `response.text`). Office and PM get `"1000.00"`. The overview adds no other financial figure. The Invoices and Budget placeholders are hidden without `financials.view` and show no digits.
- **Visibility / authz:** the route requires `VIEW_ALL|VIEW_ASSIGNED` and the service repeats the check. Field not on the team, unknown, foreign or archived projects give 404. Client and Sub give 403 (tested). For Field, client email and company stay absent through this route (S1-009 rule, tested).
- **Layering:** the service reads only through `projects.get_project`, `service_people.get_people`, `orgs.org_today` (and `orgs.list_team_members`, which B1 removes). No model access across modules.
- **Dates:** `org_today` uses the org zone through `local_date`. DST can't skew counts because the arithmetic is on `date`, not datetimes. Missing dates, start-only, end-only, end today (0, "Due today"), past end (overdue overrides not-started), closed with a past end (no counts), month, year and leap-day ends are all parametrized. `test_org_today_used` covers a zone where the UTC date differs.
- **Tenancy:** `tests/tenancy/sections/projects_overview.py` registers `project_overview` (service and API get) on `projects`. No new tables. Passing in the full suite.
- **Frontend:** only the generated client (`api.GET("/api/v1/projects/{project_id}/overview")`). The query key sits under the project detail key, so the S1-008 and S1-009 mutations invalidate it. No `any`. One column below `md`.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_overview_shape`; `Dashboard.test.tsx` header; e2e |
| AC2 | yes | Raw-JSON key absence for Field; Office value; FE card absent for Field |
| AC3 | yes | `test_timeline.py` (15 cases), `test_org_today_used`, `test_overdue_and_closed`, `timelineText` table |
| AC4 | yes | `ProjectOverview.test.tsx` status; e2e status change |
| AC5 | yes | Order, "Available soon", no digits, Field hides Invoices/Budget |
| AC6 | yes | Files link href; e2e navigates to `/files` |
| AC7 | yes | `test_field_not_on_team_404`, `test_client_sub_403`, `test_archived_project_404` |
| AC8 | yes | Tenancy registry section |
| AC9 | partial | Layout classes plus e2e on mobile-chromium; no tap-target or first-screen assertion (A2) |
| AC10 | yes | No dates, no address, no clients (BE and FE) |
| Manager (S1-015 note) | **no** | The current test asserts the rejected fallback and fails on `main` (B1) |
