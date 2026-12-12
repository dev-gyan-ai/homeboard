# S5-014: Dashboard cards: pending change orders and budget vs actual

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M3 job dashboard, M10, M11 |
| Size | S |
| Dependencies | S5-001, S5-005, S5-007, S5-012, S5-013 |
| Branch | `ticket/S5-014-dashboard-cards-pending-change-orders-and-budget-vs-actual` |

---

## User story
As a **project manager or owner**, I want **the job dashboard and the home screen to tell me which change orders are waiting for the client and how a job is doing against its budget**, so that **I chase approvals and spot overspending without opening every project**.

## Context
M3 job dashboard: "pending change orders, ... budget vs. actual (internal only)". S1-010 left self-contained "Available soon" slots for Change orders and Budget; S1-014 has the org home with card slots; S5-001 created the slot components in `features/change_orders/dashboard/` and `features/budget/dashboard/` plus an "Awaiting client approval" slot. This ticket fills only those. **Never** shown to Field (no financial permission) and never part of any client response.

## Acceptance criteria
- [ ] AC1: Given the job dashboard, then the Change orders card shows the number of Pending (awaiting client) change orders with their total price (2 decimals), the number of approved change orders and their total, and a link to the Change orders tab; the first three pending ones are listed with number, title, total and "sent N days ago" (days in the organization's time zone). Roles allowed: `change_orders.manage` or `financials.view`.
- [ ] AC2: Given the job dashboard, then the Budget card shows Revised budget, Actual to date, Variance and % spent for the whole project, plus the contract value and expected margin %, and a link to the Budget tab; a project with no budget shows "No budget yet" with a link to create it for users who can; it is shown only to roles with `financials.view`, and the data is not sent to other roles.
- [ ] AC3: Given invoice requests from approved change orders (S5-012), then the Change orders card shows "N invoice(s) to create" when any exist.
- [ ] AC4: Given the org home dashboard, then a card "Awaiting client approval" lists up to 5 pending change orders across projects the user can see (project name, number, title, total, days waiting), oldest first, with a count and a link to each; Field users do not see it and no data is sent.
- [ ] AC5: Given aggregate sums, then they are computed with exact decimals and match the underlying tabs (tests with 0.10 + 0.20 style cents and a mixed approved, pending and declined set); declined and draft change orders are not counted as pending.
- [ ] AC6: Permissions and tenancy: another organization's data never counts (test with two organizations); a Project Manager sees all their visible projects; Office sees all (`projects.view_all`); each card has its own endpoint so a failing card does not blank the page (S1-014 AC7 pattern); routes registered in the `dashboard_financial.py` registry section.
- [ ] AC7: Mobile: cards stack in one column at 375 px in the S1-010 and S1-014 order, one-handed, 44 px targets; each card has a loading skeleton and a retry on error.
- [ ] AC8: Empty states: "No change orders yet", "Nothing is waiting for approval", "No budget yet"; no fake numbers anywhere.

## Out of scope
- Invoiced vs paid and cash due cards (S6); charts and trends; client-facing dashboards.

## Dependencies
- **Depends on:** S5-001 (slots), S5-005 (change orders), S5-007 (pending status), S5-012 (invoice-request marker), S5-013 (budget summary service).
- **Blocks:** S5-016 (optional visual check).
- **Can be built in parallel with:** S5-015 (it only adds tests); edits only the slot components created in S5-001.

---

## Technical approach
*(cto-architect)*

Owns: `dashboard/router_financial.py` (S5-001 stub), `dashboard/service_financial.py`, `change_orders/summaries.py` (public read functions of the change-orders module, like `projects/service_portal.py`), section `dashboard_financial.py`, and the three S5-001 placeholder components `features/change_orders/dashboard/{ChangeOrdersCard,AwaitingApprovalCard}.tsx`, `features/budget/dashboard/BudgetCard.tsx`. No migration. One endpoint per card (S1-014 AC7 pattern).

### Backend
```python
# change_orders/summaries.py
async def project_change_order_summary(db, ctx, project_id) -> ProjectChangeOrderSummaryOut     # any of CHANGE_ORDERS_MANAGE, FINANCIALS_VIEW
    # {pending_count, pending_total, approved_count, approved_total, first_pending: list[{id, number, title, total_price, sent_at, days_waiting}] (3, oldest sent first),
    #  invoice_requests_count: int | None, invoice_requests_total: Money | None}   # invoice fields only when ctx.has(FINANCIALS_VIEW), else omitted
async def list_awaiting_approval(db, ctx, *, limit: int = 5) -> AwaitingApprovalOut               # any of CHANGE_ORDERS_MANAGE, FINANCIALS_VIEW
    # {total_count, items: list[{change_order_id, project_id, project_name, number, title, total_price, sent_at, days_waiting}]}  oldest sent first
# dashboard/service_financial.py
async def get_project_budget_card(db, ctx, project_id) -> ProjectFinancialSummaryOut              # FINANCIALS_VIEW → budget.service.get_financial_summary (S5-013)
```
- SQL: one `GROUP BY status` aggregate (`SUM(total_price)`, `COUNT(*)`) over `pending`/`approved`, non-deleted, org + project; drafts and declined never counted as pending (AC5). Invoice requests: `invoice_requested_at IS NOT NULL AND invoice_fulfilled_at IS NULL`.
- Cross-project list: `projects.service.visible_projects_clause(ctx)` (S1-008: PM sees team projects, Office/Owner all via `projects.view_all`) joined to pending change orders, `ORDER BY sent_at, id LIMIT :limit`; `total_count` from the same filter.
- `days_waiting = (orgs.service.org_today(ctx) - sent_at converted to the org time zone).days` (min 0).
- Exact `Decimal` sums in SQL `NUMERIC`; strings out.

**Endpoints** (`dashboard/router_financial.py`, tag `dashboard`):
| Method, path | Response | Permission |
|---|---|---|
| `GET /api/v1/projects/{project_id}/dashboard/change-orders` | `ProjectChangeOrderSummaryOut` | any of `CHANGE_ORDERS_MANAGE`, `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/dashboard/budget` | `ProjectFinancialSummaryOut` | `FINANCIALS_VIEW` |
| `GET /api/v1/dashboard/awaiting-approval` | `AwaitingApprovalOut` | any of `CHANGE_ORDERS_MANAGE`, `FINANCIALS_VIEW` |
Field, Client, Sub → 403; invisible project → 404.

### Frontend
- `ChangeOrdersCard.tsx` (project overview; rendered by S1-010's slot only when the user has `change_orders.manage` or `financials.view`, so Field triggers no request): "2 pending · $3,400.00", "5 approved · $12,050.00", first three pending (number, title, total, "sent 4 days ago"), "1 invoice to create" when present, link "Open change orders"; empty "No change orders yet".
- `BudgetCard.tsx` (`financials.view` only): Revised, Actual, Variance, % spent (bar + text, "Over" icon + text), contract value and expected margin % ("n/a"); `has_budget=false` → "No budget yet" plus "Create budget" link to `/projects/$projectId/budget` for `financials.manage`.
- `AwaitingApprovalCard.tsx` (home): count heading, up to 5 rows (project name, number, title, total, "waiting 6 days"), each linking to the builder change-order detail; empty "Nothing is waiting for approval".
- Each card: own `useQuery` (keys `["org", orgId, "projects", projectId, "dashboard", "change-orders" | "budget"]`, `["org", orgId, "dashboard", "awaiting-approval"]`), skeleton while loading, inline error with Retry (44 px), no fake numbers; stacks in one column in the S1-010/S1-014 order.

### Security and tenancy
Permission checked per endpoint and again in the frontend gate (no request without permission); org scoping in every query; project visibility through S1-008 helpers. No portal route touches these services.

### Tests to write (`backend/tests/dashboard/`)
| AC | Tests |
|---|---|
| AC1, AC3 | `test_financial_cards.py::test_change_order_summary_counts_totals_first_three`, `::test_days_waiting_org_zone`, `::test_invoice_requests_shown_only_with_financials_view` |
| AC2 | `::test_budget_card_matches_financial_summary`, `::test_no_budget` |
| AC4 | `::test_awaiting_approval_oldest_first_limit_5_visible_projects_only` |
| AC5 | `::test_cents_exact` (0.10 + 0.20), `::test_mixed_statuses_draft_declined_not_pending` |
| AC6 | section `dashboard_financial.py` (`ScopedRoute`s for the two project routes with proofs; `GLOBAL_ROUTES`-style org-scoped entry for awaiting-approval with proof `test_financial_cards_isolation.py::test_two_orgs`); `::test_pm_sees_team_projects_office_all`; `::test_field_client_sub_403` |
| AC7, AC8 | FE `ChangeOrdersCard.test.tsx`, `BudgetCard.test.tsx`, `AwaitingApprovalCard.test.tsx` (skeleton, retry, empty texts, hidden for Field with no request made) |

### Risks / open questions
None beyond S5-013's summary interface.

### Work split and order
1. backend-dev: summaries, service, router, section, tests. 2. frontend-dev: `make gen-api`, three cards, tests.
**After:** S5-012, S5-013. **Parallel with:** S5-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
