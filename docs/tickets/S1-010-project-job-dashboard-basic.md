# S1-010: Project job dashboard (basic)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M3 Projects (job dashboard) |
| Size | M |
| Dependencies | S1-008, S1-009 |
| Branch | `ticket/S1-010-project-job-dashboard-basic` |

---

## User story
As a **project manager or superintendent**, I want **one overview screen per job showing its status, address, dates, people and contract summary**, so that **I know where the job stands the moment I open it, from the truck or the office**.

## Context
MVP spec M3 job dashboard: schedule progress, open tasks, recent daily logs and photos, pending change orders, invoiced vs. paid, budget vs. actual (internal only). In Sprint 1 only project facts exist, so this ticket delivers the Overview tab with the cards that can be real today and clearly shaped slots for the cards that later sprints fill (schedule, tasks, logs, change orders, invoices, budget). It must not show fake numbers. Budget vs. actual is internal only and never client-visible; the contract value is hidden from roles without `financials.view`.

## Acceptance criteria
- [ ] AC1: Given a project the user can see, when they open its Overview tab, then it shows a header with project name, number, status badge, address with "Open in maps", contract type, start date and projected completion, and the client name(s) and team members from S1-009.
- [ ] AC2: Given a user with `financials.view` (Owner, Project Manager, Office), then the page also shows a "Contract" card with the contract value as a 2-decimal amount. For a Field user the card is absent from the page and the field is absent from the API response.
- [ ] AC3: Given the project dates, then the page shows days until start, days remaining until projected completion, or "Overdue by N days" when the projected completion has passed and the status is not Closed. Day counts use the organization's local date and are correct across month ends.
- [ ] AC4: A user with `projects.manage` can change the project status from the header (any of the four statuses), and the change shows immediately and is recorded as in S1-008. Others see the status read-only.
- [ ] AC5: Given the dashboard, then cards for Schedule, Tasks, Daily logs and photos, Change orders, Invoices and Budget are shown as "Available soon" placeholders in a fixed order, each as a self-contained slot, without any numbers. The Budget and Invoices placeholders are not shown to roles lacking `financials.view`.
- [ ] AC6: A "Files" card links to the project's Files tab (S1-011). No file data is read by this ticket.
- [ ] AC7: Permissions and visibility: a Field user can open the dashboard only for projects they are on (otherwise 404); Client and Sub roles get 403. No client- or sub-facing version exists in this sprint, and nothing on this page is exposed to them.
- [ ] AC8: Tenancy: another organization's project returns 404 and no data. No new tables are added; any new route is registered in the tenant-isolation registry.
- [ ] AC9: Mobile: at 375 px the cards stack in one column, the most important facts (status, address, next date) are visible without scrolling, the address opens the phone's map app, and tap targets are 44 px.
- [ ] AC10: Edge cases: a project with no dates shows "No dates set" rather than a broken count; a project with no address hides the map link; a project with no clients shows "No client assigned".

## Out of scope
- Real content for schedule, tasks, logs, change orders, invoices and budget cards (Sprints 4 to 6).
- The organization-wide home dashboard (S1-014).
- Embedded map, charts, activity feed, weather.
- Client portal overview (M13).

## Dependencies
- **Depends on:** S1-008 (project, project detail frame), S1-009 (team and clients). It reads the contract value only through the projects service.
- **Blocks:** nothing (later sprints add cards).
- **Can be built in parallel with:** the leads track (S1-003 to S1-007) and the files track (S1-011 to S1-013). It owns only the Overview tab content; the Files tab is owned by S1-011.

---

## Technical approach
*(cto-architect)*

Owns: `projects/service_overview.py`, `schemas_overview.py`, `router_overview.py`, `tests/tenancy/sections/projects_overview.py`, `frontend/src/features/projects/overview/**` (replaces S1-008's `ProjectOverview.tsx` stub). Reuses S1-008 (`get_project`, `ProjectStatusControl`, `ProjectActionsMenu`, `mapsUrl`) and S1-009 (`get_people`, `ProjectPeopleSection`).

### Data
None.

### Backend
**Schemas.**
```python
class TimelineState(StrEnum): NO_DATES, NOT_STARTED, IN_PROGRESS, OVERDUE, CLOSED
class ProjectTimelineOut(BaseModel):
    org_today: date; state: TimelineState
    days_until_start: int | None; days_remaining: int | None; overdue_days: int | None
class ProjectOverviewOut(BaseModel):
    project: ProjectOut              # contract_value absent for roles without financials.view (S1-008 rule)
    people: ProjectPeopleOut         # S1-009
    timeline: ProjectTimelineOut
```
**Service.**
```python
def compute_timeline(today: date, start: date | None, end: date | None, status: ProjectStatus) -> ProjectTimelineOut   # pure
async def get_overview(db, ctx, project_id) -> ProjectOverviewOut   # require_any(VIEW_ALL, VIEW_ASSIGNED); uses projects.get_project, service_people.get_people, orgs.org_today
```
`compute_timeline` rules: status `closed` gives `CLOSED` (no counts). No start and no end gives `NO_DATES`. `days_until_start = (start - today).days` when start > today (state `NOT_STARTED`). With an end date: `days_remaining = (end - today).days` when ≥ 0, otherwise `overdue_days = (today - end).days` and state `OVERDUE` (overrides `NOT_STARTED`). Date arithmetic on `date` objects, so month and year ends are exact. `today` comes from `orgs.service.org_today` (organization time zone, S1-001).

**Endpoint** (`router_overview.py`, tag `projects`): `GET /api/v1/projects/{project_id}/overview` → `ProjectOverviewOut` with `response_model_exclude_unset=True`; permission `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)`; invisible/foreign/archived gives 404, Client/Sub 403 (no `app.access`, so neither view permission). Status changes reuse S1-008's `POST /projects/{id}/status`.

**Tenancy registry** (`sections/projects_overview.py`): resource `project_overview` on table `projects`, `create` returns `RecordRef(id=p, path_params={"project_id": p})`, api get `GET /api/v1/projects/{project_id}/overview`.

### Frontend (`features/projects/overview/`)
- `useProjectOverview(projectId)`: key `["org", orgId, "projects", projectId, "overview"]`. Invalidated by the S1-008 project mutations (they invalidate `["org", orgId, "projects"]`, which is a prefix) and S1-009 people mutations.
- `ProjectOverview.tsx` layout, one column below `md`, two columns above:
  1. `OverviewHeader`: name, number, `ProjectStatusControl` (editable only with `projects.manage`; optimistic update then invalidate), address with "Open in maps" (`mapsUrl`, hidden when null; `target="_blank" rel="noopener"`), contract type label, start and projected completion, `TimelineBadge` ("Starts in N days", "N days remaining", "Overdue by N days", "No dates set"), client names ("No client assigned"), `ProjectActionsMenu`. Status, address and next date are in the first screen at 375 px (AC9).
  2. `ContractCard`: rendered only when `"contract_value" in project` **and** `usePermission(financials.view)`; shows `formatMoney` or "Not set".
  3. `<ProjectPeopleSection projectId/>` (S1-009).
  4. `FilesCard`: link to `/projects/$projectId/files`; no file data (AC6).
  5. `PlaceholderCards`: fixed order Schedule, Tasks, Daily logs and photos, Change orders, Invoices, Budget. Each is its own component file under `overview/cards/` (so later sprints replace one file each), showing "Available soon" and no numbers. Invoices and Budget render only with `financials.view`.
- Loading skeleton; 404 renders the frame's not-found state.

### Security and tenancy
Read-only endpoint built only from the projects/people services (no new queries on other modules' tables); the contract value omission is server-side, the UI check is cosmetic. No client/sub route.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/projects/test_overview.py::test_overview_shape` (project, people, timeline); FE `ProjectOverview.test.tsx` header facts |
| AC2 | `::test_field_overview_has_no_contract_value_key` (raw JSON); FE: card absent for Field, shown for Office |
| AC3 | `test_timeline.py` (pure, parametrized): before start, in progress, overdue across Jan 31→Mar 1 and Dec 31→Jan 1, leap day, end today = 0 remaining, closed with past end not overdue; `::test_org_today_used` (org zone where UTC date differs) |
| AC4 | FE: status control editable for PM, badge for Field; mutation calls the S1-008 endpoint |
| AC5 | FE `PlaceholderCards.test.tsx`: order, "Available soon", no digits rendered, Invoices/Budget hidden for Field |
| AC6 | FE: Files card link target |
| AC7 | `::test_field_not_on_team_404`, `::test_client_sub_403` |
| AC8 | registry `project_overview-get-api` isolation |
| AC9 | manual 375 px check recorded (first-screen facts, tap targets) |
| AC10 | `compute_timeline` no-dates case; FE: no map link without address, "No client assigned" |

### Risks and open questions
Day counts depend on the organization time zone default (S1-001 open question 1).

### Work split and order
1. backend-dev: schemas, pure function, service, route, registry section, tests. 2. frontend-dev: `make gen-api`, overview components, tests.

**Parallel with:** S1-009 (code against S1-009's `get_people`/`ProjectPeopleOut`; merge after S1-009), S1-011, S1-012, S1-013, S1-014, and S1-003..S1-007. Starts after S1-008 is merged.

---

## Build notes
*(backend-dev / frontend-dev)*

- Backend: `schemas_overview.py` (`TimelineState`, `ProjectTimelineOut`, `ProjectOverviewOut`), `service_overview.py` (pure `compute_timeline`, `get_overview` built from `projects.get_project`, `service_people.get_people`, `orgs.org_today`), route `GET /api/v1/projects/{project_id}/overview` in `router_overview.py` (already included by `router.py`). No tables, no migration.
- Addition to the designed schema: `ProjectOverviewOut.manager` (the first current Project Manager, else Owner, on the team; with none it falls back to an organization Owner). This resolves the carried S1-009 review note A1 without touching `service_people.py`. `get_overview` takes an optional `now` so tests can fix "today".
- Frontend: `features/projects/overview/` (`api.ts`, `ProjectOverview`, `OverviewHeader`, `TimelineBadge`, `timelineText`, `ContractCard`, `FilesCard`, `PlaceholderCards`, `cards/*` one file per slot). The status control gets the detail query's project so a status change shows at once; the overview refetches after it. The `h2` "Overview" is kept (frame tests rely on it).
- Existing tests that render `/projects/<id>` (`ProjectOverview.test`, `ProjectPeopleSection.test`, `projectFrame.test`) now stub the overview route.
- AC9 (375 px): one column below `md`; status, timeline badge and address are the first items; the maps link and Files link are `min-h-11`; the status select is `h-11`. The e2e spec runs on the phone project too.

**Review round 1 fixes:**
- B1: no organization-Owner fallback (human decision). `_manager` is now synchronous: the first current Project Manager, else current Owner, on the project team, else `null`; `orgs.list_team_members` is no longer called. Schema description updated, `schema.d.ts` regenerated, header shows "No manager assigned". The demotion test (refused by S1-015) is replaced by one that inserts team rows directly.
- A1: `ProjectOverview` derives a closed timeline from the fresh detail `project.status`, so the badge does not lag the refetch.
- A3: `timelineText` returns `null` for `not_started` with no `days_until_start` (impossible state) instead of "No dates set".
- A2: unit-level assertion that the Files card link keeps `min-h-11`; the status select `h-11` was already asserted. No Playwright bounding-box test added.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

| AC | Tests |
|---|---|
| AC1 | `tests/projects/test_overview.py::test_overview_shape`; `Dashboard.test.tsx` "shows the clients and manager"; `ProjectOverview.test.tsx` "overview facts" |
| AC2 | `test_office_sees_contract_value`, `test_field_overview_has_no_contract_value_key` (raw text); `Dashboard.test.tsx` "contract card (AC2)" |
| AC3 | `tests/projects/test_timeline.py` (15 cases: month/year ends, leap day, end today, closed); `test_org_today_used`; `test_overdue_and_closed`; `Dashboard.test.tsx` "timelineText (AC3)" |
| AC4 | `ProjectOverview.test.tsx` "status (AC6)" (PM changes, Office/Field read-only; uses the S1-008 endpoint); e2e |
| AC5 | `Dashboard.test.tsx` "placeholders and files (AC5, AC6)"; e2e |
| AC6 | `Dashboard.test.tsx` Files card link; e2e |
| AC7 | `test_field_not_on_team_404`, `test_client_sub_403`, `test_archived_project_404` |
| AC8 | tenancy registry `project_overview-get-api`/service (`tests/tenancy/sections/projects_overview.py`) |
| AC9 | layout classes plus e2e on the phone project (no manual device check) |
| AC10 | `test_no_dates_no_clients`, `compute_timeline` no-dates case; `Dashboard.test.tsx` "header (AC1, AC10)" |
| A1 (manager) | `test_no_manager_when_team_has_no_owner_or_pm` (team rows inserted directly; `manager is None`); `Dashboard.test.tsx` "no current manager reads No manager assigned" |

**Review round 1 fixes (test evidence):** `pytest tests/projects` 178 passed (incl. `test_overview.py` 10); full pytest, `npm test` 690 passed, ruff, mypy, lint, typecheck, format:check, check:api clean. New FE tests: "No manager assigned" (B1), closing drops the overdue badge before the refetch (A1), `timelineText` not_started with null days gives null (A3), Files card link has `min-h-11` (A2, unit-level only; no Playwright change).

---

## Review
*(code-reviewer)*


- **Note (S1-015, orchestrator):** S1-015 blocks demoting or removing a project's only Owner/PM, so the normal case always has a manager. Edge cases can still leave none (archived projects, custom permissions, races), so when the team has no current Owner/PM the dashboard shows "No manager assigned" rather than failing or guessing.

**Round 1 (2026-12-12): CHANGES REQUESTED.** 1 blocking, 3 advisory. See [`docs/reviews/S1-010-review-1.md`](../reviews/S1-010-review-1.md). Verified in Docker: pytest 1787 passed (full suite), ruff/format/mypy clean, web 683 passed with lint and typecheck clean, Playwright 24 passed (`--workers=1`). Money, visibility, Field 404, Client/Sub 403, org-zone dates and tenancy all check out. The contract value is absent from the raw JSON for Field. **B1:** the manager fallback to an org Owner contradicts the S1-015 decision ("No manager assigned") and shows someone who isn't on the team as "Project manager". Its test fails once merged with `main`: the demotion now raises `SoleProjectManagerError`. Fix: rebase, return `null` with no team Owner/PM, render "No manager assigned", and replace the test.

**Round 2 (2026-12-12): APPROVE.** 0 blocking, 1 advisory. See [`docs/reviews/S1-010-review-2.md`](../reviews/S1-010-review-2.md). B1 is closed: the manager is the first current PM, else Owner, on the team, else `null`, with no org-Owner fallback and no `orgs.list_team_members` call. The header shows "No manager assigned". The replacement test inserts team rows directly and would fail if the fallback came back. A1 and A3 are closed; A2 is partly addressed (unit-level `min-h-11`) and accepted. Verified in Docker on top of `main` 325a4bf: `pytest tests/projects tests/tenancy` 372 passed, ruff/format/mypy clean; web `src/features/projects` 116 passed, lint and typecheck clean. Advisory: reopening a closed project shows no badge until the overview refetch lands (harmless).
