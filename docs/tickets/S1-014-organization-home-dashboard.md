# S1-014: Organization home dashboard (leads, active jobs, follow-ups)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M3 Projects (org-wide dashboard), M2 |
| Size | S |
| Dependencies | S1-003, S1-005, S1-008 |
| Branch | `ticket/S1-014-organization-home-dashboard` |

---

## User story
As a **builder owner**, I want **a home screen that shows new leads, follow-ups due and my active jobs**, so that **I start every day knowing what needs my attention**.

## Context
MVP spec M3: "Org-wide dashboard: all active jobs, today's schedule, overdue items, cash due." Only the parts that exist in Sprint 1 are real: new leads, follow-ups due (S1-005) and active jobs (S1-008). Schedule, overdue tasks and cash due arrive in later sprints. This replaces the S0-007 placeholder dashboard. It is deliberately an integration ticket that reads from other modules through their service interfaces and edits only the home screen, so it should be built last.

## Acceptance criteria
- [ ] AC1: Given a user with `leads.manage`, when they open the home screen, then a "Leads" card shows the number of leads in New status, the number of open leads (not Won or Lost) and their total estimated value as a 2-decimal amount, each linking to the pipeline filtered accordingly. Users without `leads.manage` do not see this card and the data is not sent to them.
- [ ] AC2: Given follow-ups (S1-005), then a "Follow-ups due" card shows the number overdue and due today for the signed-in user, with the first five listed and a link to the full list. A user without `leads.manage` does not see it.
- [ ] AC3: Given projects, then an "Active jobs" card lists projects with status In progress (up to 10, newest start first) showing name, number, client name and projected completion, each linking to the project; a link goes to the full list. A Field user sees only their assigned projects; contract values are shown only to roles with `financials.view`.
- [ ] AC4: Placeholders for Today's schedule, Overdue items and Cash due appear as "Available soon" cards, with Cash due hidden from roles without `financials.view`. No fake numbers are shown.
- [ ] AC5: Given a brand-new organization, then the home screen shows a short getting-started prompt with three actions: Add a lead, Create a project and Upload plans, each linking to the right screen the user is allowed to use.
- [ ] AC6: Tenancy: all figures cover only the signed-in organization; a test with two organizations proves counts and lists never include the other organization's leads, follow-ups or projects. Any new route is registered in the tenant-isolation registry.
- [ ] AC7: Performance: the home screen's data loads in under 2 seconds with 500 leads and 100 projects in the test organization; the screen shows loading skeletons and each card fails independently (one failing card does not blank the page).
- [ ] AC8: Mobile: at 375 px the cards stack in one column in priority order (Follow-ups due, Leads, Active jobs), one-handed, with 44 px targets.
- [ ] AC9: Empty states: each card shows a friendly message when its list is empty ("No follow-ups due", "No new leads", "No active jobs").

## Out of scope
- Today's schedule, overdue tasks, cash due content (Sprints 4 to 6).
- Charts, customizable widgets, date range pickers.
- Client portal dashboard.

## Dependencies
- **Depends on:** S1-003 (leads counts), S1-005 (follow-ups due), S1-008 (active jobs).
- **Blocks:** nothing.
- **Can be built in parallel with:** S1-004, S1-006, S1-007, S1-009 to S1-013, once its three dependencies are merged (or against their agreed service interfaces). It edits only the home screen.

---

## Technical approach
*(cto-architect)*

An integration ticket: a read-only `dashboard` module (package reserved by S1-001) that calls other modules' **existing** service functions, plus the home screen. **Owns:** `app/modules/dashboard/*`, `tests/dashboard/*`, `tests/tenancy/sections/dashboard.py`, `frontend/src/features/home/**`, `routes/_builder/index.tsx`. Edits nothing in leads or projects.

### Data
None.

### Backend (`app/modules/dashboard/`)
**Services used (all already designed):**
- S1-003 `leads.service.list_leads(db, ctx, LeadFilters(statuses=…), cursor=None, limit=1)`: its `LeadPage.total_count` and `open_estimated_value_total` cover all matching rows, so two calls give the New count and the open count and value. `OPEN_STATUSES` from `leads/options.py`.
- S1-005 `leads.activity.service.count_follow_ups_due(db, ctx, today=…, scope="mine")` and `list_follow_ups_due(db, ctx, today=…, scope="mine")` (keep `overdue` and `today` buckets, first 5).
- S1-008 `projects.service.list_active_jobs(db, ctx, limit=10)` (visibility rule and contract-value omission built in; client names via S1-009's `summaries_for`, empty until S1-009 merges) and `projects.service.org_has_projects(db, ctx)`.
- S1-001 `orgs.service.org_today(db, ctx)`.

**Schemas and service (`schemas.py`, `service.py`):**
```python
class LeadsSummaryOut(BaseModel): new_count: int; open_count: int; open_value: Money
class FollowUpsDueOut(BaseModel): overdue_count: int; due_today_count: int; items: list[FollowUpOut]   # S1-005 schema, max 5
class ActiveJobOut(BaseModel): id; name; number; client_names: list[str]; projected_completion_date: date | None; contract_value: Money | None  # omitted (exclude_unset) without financials.view
class ActiveJobsOut(BaseModel): items: list[ActiveJobOut]
class GettingStartedOut(BaseModel): show: bool
async def leads_summary(db, ctx) -> LeadsSummaryOut          # ctx.require(LEADS_MANAGE)
async def follow_ups_due(db, ctx) -> FollowUpsDueOut         # ctx.require(LEADS_MANAGE)
async def active_jobs(db, ctx) -> ActiveJobsOut              # ctx.has_any(VIEW_ALL, VIEW_ASSIGNED)
async def getting_started(db, ctx) -> GettingStartedOut      # APP_ACCESS
```
- `getting_started.show` is true when the organization has no projects (`org_has_projects`) and, if `ctx.has(LEADS_MANAGE)`, no leads (`list_leads(... statuses=all, limit=1).total_count == 0`). For a Field user the leads part is skipped; the answer is only a boolean, so no lead data reaches them.
- Money stays `Decimal` end to end and goes out as a string.

**Endpoints (`router.py`, tag `dashboard`, one per card so each fails independently, AC7):**
| Method, path | Response | Permission |
|---|---|---|
| `GET /api/v1/dashboard/leads-summary` | `LeadsSummaryOut` | `LEADS_MANAGE` |
| `GET /api/v1/dashboard/follow-ups` | `FollowUpsDueOut` | `LEADS_MANAGE` |
| `GET /api/v1/dashboard/active-jobs` | `ActiveJobsOut` (`response_model_exclude_unset=True`) | `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)` |
| `GET /api/v1/dashboard/getting-started` | `GettingStartedOut` | `APP_ACCESS` |
Users without `leads.manage` get 403 on the two leads endpoints, and the UI never calls them (AC1, AC2).

**Tenancy registry (`sections/dashboard.py`):** the four routes as `ScopedRoute`s (aggregates without a single target record), all with the proof `tests/dashboard/test_dashboard_isolation.py::test_two_orgs_never_mix`. That test seeds both orgs with leads (New, open with values, won), follow-ups (overdue and today) and in-progress projects, calls all four endpoints as A, and asserts exact counts and value for A only and no B UUID or B name in any body. A second test does the same as B.

### Frontend (`features/home/`)
- `routes/_builder/index.tsx` renders `HomeDashboard` (replaces the S0 placeholder). The S0-005 `SystemStatusCard` stays, as the last card, so its tests keep passing.
- One hook per card (`useLeadsSummary`, `useFollowUpsDue`, `useActiveJobs`, `useGettingStarted`; keys `["org", orgId, "dashboard", <card>]`), each `enabled` only when the user has the card's permission. Each card is wrapped in its own error boundary + query error state with Retry (AC7), and shows a `Skeleton` while loading.
- Cards and order (one column below `md` in this order: Follow-ups due, Leads, Active jobs, then placeholders; a 2–3 column grid above):
  - `FollowUpsCard` (`leads.manage`): "N overdue · N due today", first five rows (lead title, due date, overdue badge) linking to `/leads/$leadId`; "See all" links to `/leads/follow-ups`. Empty: "No follow-ups due".
  - `LeadsCard` (`leads.manage`): New count → `/leads?status=new`; open count and `formatMoney(open_value)` → `/leads?status=<each OPEN status>` (uses S1-003's URL search schema). Empty (zero New): "No new leads".
  - `ActiveJobsCard` (view_all or view_assigned): rows with name, number, client names, projected completion, contract value only when the key is present; link to `/projects/$projectId`; "All projects" → `/projects?status=in_progress`. Empty: "No active jobs".
  - Placeholders `TodayScheduleCard`, `OverdueItemsCard`, `CashDueCard` ("Available soon", no numbers); `CashDueCard` only with `financials.view`. One file each so later sprints replace one file.
  - `GettingStartedCard` when `show`: actions filtered by permission: "Add a lead" (`leads.manage`) → `/leads/new`; "Create a project" (`projects.manage`) → `/projects?new=true` (S1-008 opens its create dialog); "Upload plans" (`files.manage`) → `/projects` (a project is needed first; the text says "Create a project, then upload plans to its Files tab").
- All rows and buttons `min-h-11`.

### Security and tenancy
Every figure comes from a service that scopes by `ctx.organization_id` and applies its own permission and visibility rules (Field: assigned projects only, no contract value; leads data only with `leads.manage`). The dashboard module adds no queries of its own.

### Tests to write (`backend/tests/dashboard/`, FE `features/home/*.test.tsx`)
| AC | Tests |
|---|---|
| AC1 | `test_dashboard.py::test_leads_summary_counts_and_value` (exact decimal sum, e.g. `"0.30"`), `::test_leads_endpoints_403_without_leads_manage`; FE card hidden and hook not called for Field |
| AC2 | `::test_follow_ups_mine_only_max_five`, uses org-local today (zone where UTC date differs) |
| AC3 | `::test_active_jobs_in_progress_only_ordered_limit_10`, `::test_field_sees_assigned_only_no_contract_value_key` |
| AC4 | FE: placeholders show "Available soon" with no digits; Cash due hidden for Field |
| AC5 | `::test_getting_started_true_for_new_org_false_after_project`; FE actions filtered per role |
| AC6 | `test_dashboard_isolation.py` (both directions) + registry coverage |
| AC7 | `::test_dashboard_under_2s` (500 leads, 100 projects via factories; the four calls sequentially under 2 s total); FE: one failing card shows its error while others render |
| AC8 | FE mobile order test (DOM order) and manual 375 px check |
| AC9 | FE empty-state texts |

### Risks and open questions
- Relies on S1-003's `LeadPage` totals and S1-005's `count_follow_ups_due`/`list_follow_ups_due` as designed; any rename there must be mirrored here.
- AC5 "Upload plans" needs a project to exist, so for a brand-new org it leads to the project list. Flag to PM if they want a guided "create project, then upload" flow.

### Work split and order
1. backend-dev: schemas, service, router, registry section, tests (after S1-003, S1-005 and S1-008 merge, or against their designed signatures). 2. frontend-dev: `make gen-api`, home cards, tests.

**Parallel with:** S1-004, S1-006, S1-007, S1-009, S1-010, S1-011, S1-012, S1-013 (touches only the dashboard module and home screen). Merges after S1-003, S1-005 and S1-008.

---

## Build notes
*(backend-dev / frontend-dev)*

- **Backend** (`app/modules/dashboard/`): four read-only GET endpoints (`/dashboard/leads-summary`, `/follow-ups`, `/active-jobs`, `/getting-started`), no tables, no migration, no queries of its own. Services called: `leads.service.list_leads` (twice for the summary: `statuses=[NEW]` and `statuses=OPEN_STATUSES`, `limit=1`, reading `total_count` and `open_estimated_value_total`; once with no filter, `limit=1`, for getting-started), `leads.activity.service.count_follow_ups_due` and `list_follow_ups_due` (scope `mine`; both get one shared `now`; the list also holds the next 7 days, so items are filtered to the `overdue`/`today` buckets, first 5), `projects.service.list_active_jobs(limit=10)` and `org_has_projects`. `leads.manage` is checked by the service before `count_follow_ups_due` (S1-005 review A6). Contract value is copied only when `financials.view` and the key is set on the projects output. `open_value` uses `leads.schemas.MoneyTotal` (string, no overflow). Possible-spam exclusion (S1-007) comes for free once the leads service applies it.
- **Frontend** (`features/home/`): `HomeDashboard` replaces the placeholder; one query hook per card (`enabled` only with the permission, `retry: false`), `CardFrame` gives each card a skeleton, its own error state with Retry and an error boundary. DOM order: Getting started, Follow-ups, Leads, Active jobs, Today's schedule, Overdue items, Cash due (financials.view only), System status. Edited `SystemStatusCard.test.tsx` (shared `mockResolvedValue` Response was consumed by the new card calls; now a fresh Response per call).
- Deviation: "Upload plans" links to `/projects` and shows the hint text; shown only with `files.manage` plus a project view permission.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

- Backend: `tests/dashboard` 21 tests; full suite 1799 passed. ruff check, ruff format --check, mypy app and `mypy --explicit-package-bases -p tests.tenancy` clean.
- Web: 685 passed (68 files), `features/home/HomeDashboard.test.tsx` 15 tests; lint, typecheck, format:check, gen:api + check:api clean. e2e typecheck clean.
- Playwright full suite: 22 passed, 2 failed under machine load (contacts and project-people, desktop); both pass on rerun together with `home-dashboard.spec.ts`.
- AC map: AC1 `test_leads_summary_counts_and_value`, `test_leads_endpoints_403_without_leads_manage`, FE "leads card" and "never calls endpoints"; AC2 `test_follow_ups_mine_only_max_five`, `test_follow_ups_use_org_today_not_utc`, FE follow-ups; AC3 `test_active_jobs_in_progress_only_ordered_limit_10`, `test_active_jobs_fields_and_client_names`, `test_field_sees_assigned_only_no_contract_value_key`, FE jobs; AC4 FE placeholders + Cash due hidden; AC5 `test_getting_started_*`, FE getting-started; AC6 `test_dashboard_isolation.py` (both directions) + tenancy section `dashboard.py`; AC7 `test_dashboard_under_2s`, FE skeleton and failing-card tests; AC8 FE DOM-order test (375 px check is by class: `grid-cols-1` below `md`, `min-h-11`; e2e checks no sideways scroll); AC9 FE empty states + e2e.

---

## Review
*(code-reviewer)*

- **From S1-005 review (A6):** `activity.service.count_follow_ups_due` raises for users without `leads.manage`; check the permission before calling it.
- **Round 1 (2026-12-12): APPROVE.** No blocking findings; 4 advisory ([review](../reviews/S1-014-review-1.md)). Each card is gated on the server by its endpoint permission and again in the service, and lead data never reaches a role without `leads.manage`. Field sees only assigned projects, and contract value is shown only with `financials.view`. There are no queries of its own, and isolation is tested in both directions. Advisory: A1 the card error boundary doesn't cover the cards' own row rendering; A2 the follow-ups endpoint loads every due follow-up twice and the perf test doesn't seed them at volume; A3 the lead summary reaches counts through `list_leads` (a leads aggregate is better, as a follow-up ticket); A4 carried to S1-007: put the spam exclusion where `list_leads`/`get_lead_briefs` apply it and add a dashboard assertion. Checks: pytest 1799 passed, web 685 passed, Playwright 24/24.
