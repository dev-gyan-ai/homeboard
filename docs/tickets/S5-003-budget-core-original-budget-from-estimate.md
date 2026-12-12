# S5-003: Budget core: original budget from the accepted estimate

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M11 Budget / job costing |
| Size | M |
| Dependencies | S5-001, S1-008, S2 estimates, S3 conversion |
| Branch | `ticket/S5-003-budget-core-original-budget-from-estimate` |

---

## User story
As a **project manager or bookkeeper**, I want **the project's original budget created from the estimate the client accepted**, so that **I can compare what we planned to spend with what we actually spend, without retyping numbers**.

## Context
M4: "The approved estimate becomes the project's original budget (M11)." M11: "Budget lines = original estimate + approved change orders (revised budget)." **When:** the original budget is created when the lead is converted to a project on proposal acceptance (S3 calls `budget.service.create_original_budget(ctx_or_system, project_id, estimate_id)` in the same transaction as the conversion, which links the accepted estimate and sets the contract value). Projects created manually (S1-008) and projects converted before the budget existed can create it from this screen. **Interface assumed from S2/S3:** `estimates.service.get_budget_source_lines(ctx, estimate_id)` returns the lines that are part of the accepted scope: non-optional lines plus optional lines the client accepted, with cost code, description, **cost** (qty x unit cost) and price. The budget holds **cost** (before markup), grouped by cost code; allowances are included as normal lines flagged as allowance. The budget is **financial and internal**: roles without `financials.view` and all clients never see it.

## Acceptance criteria
- [ ] AC1: Given a project converted from a lead whose accepted estimate has lines, when the S3 conversion runs, then budget lines are created from the estimate's accepted lines in the same transaction, one per estimate line (cost code, description, cost amount, allowance flag, source = estimate, source id = estimate id), and a failure to create the budget rolls the whole conversion back (test with a forced failure).
- [ ] AC2: Given a project with no budget, when a user with `financials.manage` (Owner, Office) opens the Budget tab, then they see "No budget yet" with two actions: "Create from estimate" (lists estimates linked to this project or its lead, with version and status, and creates the budget from the chosen one) and "Start with an empty budget". Project Manager can view but, under the current permission map, cannot create (see open question).
- [ ] AC3: Given the cost rule, then each budget line amount is the line's **cost** to 2 decimals (qty x unit cost, rounded half up), never the marked-up price; the sum of budget lines is the "original budget total" shown with 2 decimals; unit tests cover rounding, allowances, zero-cost lines and a 200-line estimate.
- [ ] AC4: Given a budget exists, then it is created **once**: creating again returns 409 `budget_exists`. Only the Owner may "Reset budget" (voids all original lines and recreates from a chosen estimate), which requires typing the project number to confirm and writes an audit entry; voided lines stay in history, are excluded from totals and are never hard-deleted.
- [ ] AC5: Given a budget, then lines can be viewed grouped by cost code with subtotals, and an Owner or Office user can adjust an original line's amount or add or void a line **before** any cost entry exists against that cost code; once costs exist against the project, the original lines are read-only (use a change order to move the budget) except the Owner's reset. Every adjustment writes an audit entry with old and new values.
- [ ] AC6: Given estimate lines without a cost code, then their budget lines are grouped under "Unassigned" and shown with a prompt to assign a cost code, which is allowed (Owner, Office) until costs exist.
- [ ] AC7: Given the contract value, then it is set by the conversion (S3) or by the project's own field (S1-008); this ticket never changes it. The Budget tab shows contract value, original budget total and the simple expected margin (contract value minus original budget total, and as a percent of contract value with 1 decimal) to roles with `financials.view`. Division by zero (contract value 0.00) shows "n/a".
- [ ] AC8: Permissions: `financials.view` (Owner, Project Manager, Office) can read; `financials.manage` (Owner, Office) can create and adjust; Field gets 403 and the tab is hidden; Client and Sub get 403 on every budget route. The budget and margin never appear in any portal route (helper from S5-001, enforced in S5-015).
- [ ] AC9: Audit: budget creation (with the source estimate id and total), reset, line adjustment and void write audit-log entries with actor and old and new values.
- [ ] AC10: Tenancy: another organization cannot read or change this budget (404); an estimate of another organization or another project cannot be used as a source (404, nothing saved); the budget tables are registered in the tenant-isolation registry (`budget_core.py`) with get, list, update and delete isolation tests.
- [ ] AC11: Mobile: the budget tab at 375 px shows cost-code groups as collapsible cards with subtotals, 44 px targets, no horizontal scroll.
- [ ] AC12: Edge cases: an estimate with zero accepted lines creates an empty budget with a notice; an estimate in a status that is not accepted cannot be used for "Create from estimate" unless the Owner confirms (a warning dialog); two users creating at once produce exactly one budget.

## Out of scope
- Change-order lines in the budget (S5-012), actual costs (S5-004), the report with variance and CSV (S5-013).
- Editing estimates from the budget; re-baselining history beyond the Owner reset; multiple budgets per project; budget by phase; cash-flow forecasting.

## Dependencies
- **Depends on:** S5-001, S1-008 (projects), S2 (estimates, cost codes, `get_budget_source_lines`), S3 (conversion that calls the budget service; a manual fallback exists so the screen can be built and tested before S3 is merged).
- **Blocks:** S5-004, S5-012, S5-013, S5-014.
- **Can be built in parallel with:** the portal track (S5-002, S5-008 to S5-010) and the change-order track up to S5-007 (S5-005, S5-006, S5-007). It touches only the budget module and the Budget tab.

---

## Technical approach
*(cto-architect)*

**Money rule (PM recommendation, adopted):** budget lines hold **cost** (qty x unit cost, before markup); the contract value and change-order totals hold **price**. Profit = contract value minus cost. Owns: `budget/core/**` (except `service_change_orders.py`, S5-012), `budget/on_project_converted.py`, section `budget_core.py`, seeder `seeders/budget.py`, `features/budget/**` except `costs/`, `report/`, `dashboard/` and the slots handed over below.

### Data (one add-only migration `…_budget_core`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `budgets` | `id`, `organization_id FK`, `project_id UUID NOT NULL FK projects`, `origin varchar(15)` CHECK in (`estimate`,`empty`,`change_order`), `source_estimate_id UUID NULL` (plain; estimates are never hard-deleted), `created_by_user_id NULL`, `reset_at NULL`, `reset_by_user_id NULL`, `lock_version int NOT NULL default 0`, timestamps | unique `(organization_id, project_id)` (one budget per project; concurrency guard, AC12) |
| `budget_lines` | `id`, `organization_id FK`, `budget_id FK budgets`, `project_id FK projects`, `source_type varchar(15)` CHECK in (`estimate`,`manual`,`change_order`), `source_id UUID NULL` (estimate id or change-order id), `source_line_id UUID NULL`, `change_order_number varchar(20) NULL`, `cost_code_id UUID NULL FK cost_codes`, `description varchar(300) NOT NULL`, `amount NUMERIC(14,2) NOT NULL CHECK (amount >= 0)`, `is_allowance bool NOT NULL default false`, `sort_order int NOT NULL`, `created_by_user_id NULL`, `updated_by_user_id NULL`, timestamps, `voided_at NULL`, `voided_by_user_id NULL`, `void_reason varchar(300) NULL` | `ix (organization_id, project_id) WHERE voided_at IS NULL`; `ix (organization_id, budget_id, cost_code_id)`; **partial unique** `uq_budget_lines_co_line (organization_id, source_line_id) WHERE source_type = 'change_order' AND voided_at IS NULL` (S5-012 idempotency); CHECK `source_type <> 'change_order' OR (source_id IS NOT NULL AND source_line_id IS NOT NULL)` |
All columns S5-012 and S5-013 need are here. No delete path exists; wrong lines are voided.

### Backend (`budget/core/`)
**Pure calc (`calc.py`):** `sum_money(values) -> Decimal` (exact, quantized), `expected_margin(contract: Decimal | None, cost: Decimal) -> Decimal | None`, `margin_pct(contract, cost) -> Decimal | None` (`round_half_up((contract - cost) / contract * 100, 1)`; `None` when contract is `None` or `0.00`, shown as "n/a").

**Service (`service.py`):**
```python
async def get_budget(db, ctx, project_id) -> BudgetOut                       # FINANCIALS_VIEW; exists=False when none
async def list_source_estimates(db, ctx, project_id) -> list[SourceEstimateOut]   # FINANCIALS_MANAGE
async def create_from_estimate(db, ctx, project_id, data: CreateFromEstimateIn) -> BudgetOut   # FINANCIALS_MANAGE
async def create_empty(db, ctx, project_id) -> BudgetOut                      # FINANCIALS_MANAGE
async def reset_budget(db, ctx, project_id, data: ResetBudgetIn) -> BudgetOut # FINANCIALS_MANAGE + ORG_MANAGE (Owner)
async def add_line(db, ctx, project_id, data: BudgetLineCreate) -> BudgetOut  # FINANCIALS_MANAGE
async def update_line(db, ctx, line_id, data: BudgetLineUpdate) -> BudgetOut  # FINANCIALS_MANAGE
async def void_line(db, ctx, line_id, data: VoidIn) -> BudgetOut              # FINANCIALS_MANAGE
# interface for S3 conversion (via the budget facade)
async def create_original_budget(db, ctx, *, project_id, estimate_id, commit: bool = True) -> BudgetOut   # requires PROJECTS_MANAGE (the converter), not FINANCIALS_MANAGE
async def system_create_original_budget(db, *, organization_id, project_id, estimate_id, actor_user_id: UUID | None, commit: bool = False) -> UUID
# same-module helper for S5-012
async def lock_budget(db, *, organization_id, project_id, create_origin: str | None = None) -> Budget | None   # SELECT … FOR UPDATE; with create_origin, INSERT … ON CONFLICT DO NOTHING first
# budget/on_project_converted.py (new file joining the S3-001 "project converted" collector; nothing in S3 is edited)
ORDER = 10
async def HOOK(db, event: ProjectConverted) -> None   # leads.conversion.hooks.ProjectConverted{organization_id, lead_id, project_id, estimate_id, source, proposal_id, actor_user_id}
```
- **Conversion hook (AC1):** `HOOK` runs inside `system_convert_lead`'s transaction (S3-012/S3-013). `event.estimate_id is None` → return (no budget; the project shows "No budget yet"). A budget already exists for the project → return (idempotent per project, as the S3 collector requires). Else `system_create_original_budget(db, organization_id=event.organization_id, project_id=event.project_id, estimate_id=event.estimate_id, actor_user_id=event.actor_user_id, commit=False)`. Any exception propagates, so S3 rolls the conversion back (the signed path retries via S3-013). The system variant reads lines with S2's `estimates.lines.service.system_get_budget_source_lines(db, *, organization_id, estimate_id)`, requires the estimate to belong to the same organization and project, and does not apply the "accepted" check (S3's conversion already chose the estimate; on the signed path S3-010 accepts it in the same flow).
- `create_original_budget` (ctx) stays for manual use from the Budget tab flows and tests; conversion uses the hook.
- **Source lines (AC1, AC3):** `estimates.lines.service.get_budget_source_lines(db, ctx, estimate_id) -> BudgetSource` (S2-006: counted lines only, optional lines only if included, no alternates) → one line each: `cost_code_id`, `description` (truncated to 300 with "…"), `amount = line.cost` (asserted to be 2-decimal; the S2 engine rounds qty x unit cost half up), `is_allowance = line_type == allowance`, `source_type="estimate"`, `source_id=estimate_id`, `source_line_id=line id`, `sort_order` = sheet order. Zero lines → empty budget with `notice="The estimate had no lines in its accepted scope."`.
- **Eligibility (AC10, AC12):** `estimates.header.service.get_estimate` must belong to this project (S2-005 attaches a converted lead's estimates to the project) and org, else 404 and nothing saved; status not `accepted` → 422 `estimate_not_accepted` unless `confirm_not_accepted=true`, which additionally requires `ORG_MANAGE` (Owner).
- **Once only (AC4):** insert into `budgets`; `IntegrityError` on the unique index → 409 `budget_exists` (also the "two users at once" case). `create_original_budget` raises the same 409 so a re-run conversion is visible, and runs in the caller's transaction with `commit=False` (S3 rolls everything back on failure, AC1).
- **Reset (AC4):** `confirm_project_number` must equal the project's number (case-insensitive) else 422; void every non-void `estimate`/`manual` line (`void_reason="Budget reset"`), recreate from the chosen estimate, `reset_at/by`, `source_estimate_id`; change-order lines are untouched.
- **Read-only rule (AC5, AC6):** `add_line`, `update_line` (amount, cost code, description) and `void_line` on `estimate`/`manual` lines are allowed only while `budget.costs.queries.project_has_active_costs(...)` is false (S5-001 stub, S5-004 implements), else 409 `budget_locked` ("Costs have been recorded. Use a change order to move the budget."). Change-order lines are never editable here (409 `change_order_line_locked`, S5-012 AC10). Cost-code assignment for Unassigned lines is the same `update_line` path. Cost codes via `catalog.cost_codes.service.require_active_cost_codes` (foreign → 422 on the field). This implements AC5's stricter reading (per project, not per cost code); see question 1.
- **`BudgetOut`:** `{exists, origin, has_original_budget, source_estimate: {id, name, version} | None, notice, contract_value: Money | None, original_total, change_orders_total, revised_total, expected_margin: Money | None, expected_margin_pct: str | None ("12.3"), read_only_reason: str | None, groups: list[BudgetGroupOut{cost_code: CostCodeRefOut{id, code, name, archived} | None, original_subtotal, change_orders_subtotal, revised_subtotal, lines: list[BudgetLineOut{id, source_type, change_order_id, change_order_number, description, amount, is_allowance, voided, void_reason, editable}]}], lock_version}`. Contract value from `projects.service.get_project` (S1-008). Totals exclude voided lines. Groups order by cost code `code`, Unassigned last. `origin == "change_order"` produces `has_original_budget=False` ("No original budget was created for this project", S5-012 AC4).
- **Audit (AC9):** `budget.created {origin, source_estimate_id, original_total}`, `budget.reset {old_total, new_total, source_estimate_id}`, `budget.line_added`, `budget.line_updated {from: {amount, cost_code_id, description}, to: {...}}`, `budget.line_voided {amount, reason}`; amounts as strings; same transaction.

**Endpoints** (`core/router.py`, tag `budget`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/budget` | | `BudgetOut` | `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/budget/source-estimates` | | `list[SourceEstimateOut{id, name, version, status, total_price, line_count}]` | `FINANCIALS_MANAGE` |
| `POST /api/v1/projects/{project_id}/budget/from-estimate` | `{estimate_id, confirm_not_accepted=false}` | 201 `BudgetOut` | `FINANCIALS_MANAGE` |
| `POST /api/v1/projects/{project_id}/budget/empty` | | 201 `BudgetOut` | `FINANCIALS_MANAGE` |
| `POST /api/v1/projects/{project_id}/budget/reset` | `{estimate_id, confirm_project_number, confirm_not_accepted=false}` | `BudgetOut` | `FINANCIALS_MANAGE` (+ `ORG_MANAGE` in service) |
| `POST /api/v1/projects/{project_id}/budget/lines` | `{cost_code_id?, description (1..300), amount: MoneyInput, is_allowance=false}` | 201 `BudgetOut` | `FINANCIALS_MANAGE` |
| `PATCH /api/v1/budget-lines/{id}` | `{amount?, cost_code_id?, description?}` | `BudgetOut` | `FINANCIALS_MANAGE` |
| `POST /api/v1/budget-lines/{id}/void` | `{reason (1..300)}` | `BudgetOut` | `FINANCIALS_MANAGE` |
Unknown, foreign or invisible projects 404; Field 403 (no `financials.*`); Client/Sub 403 (S5-001).

### Frontend (`features/budget/`)
- `api.ts`: `useBudget(projectId)` key `["org", orgId, "projects", projectId, "budget"]`; mutations update it from the response and invalidate `["org", orgId, "projects", projectId]`.
- `BudgetTab.tsx` (replaces the S5-001 placeholder): `<BudgetSummarySlot projectId/>` on top, then a segmented control bound to the `view` search param: **Report** → `<BudgetReportSlot projectId/>` (stub, S5-013), **Budget lines** → `BudgetLinesView`, **Costs** → `<CostEntriesSlot projectId/>` (stub, S5-004). Default view: `lines` until S5-013 lands (S5-013 changes the default in the route's search default, which it may edit then).
- `slots/BudgetSummarySlot.tsx` (implemented here, handed to S5-013): contract value, original total, change orders, revised, expected margin and % ("n/a" when contract is 0.00).
- `NoBudgetState`: "No budget yet" with "Create from estimate" (`CreateFromEstimateSheet`: list with version and status; a non-accepted pick opens a warning dialog shown only to Owners) and "Start with an empty budget"; PM sees the text without the actions. 409 `budget_exists` refreshes the tab.
- `BudgetLinesView`: cost-code groups as collapsible cards (button with `aria-expanded`, subtotal in the header: Original, Change orders, Revised), lines with source badge ("Estimate", "Added", "CO-003"), allowance badge, "Unassigned" group with an "Assign cost code" prompt; line sheet (S2 `MoneyInput`, `CostCodePicker`), void dialog (reason), Owner-only "Reset budget" dialog (type the project number). `read_only_reason` shown as a banner and disables editing.
- Mobile: single column, 44 px targets, no horizontal scroll.

### Security and tenancy
Every query filters `organization_id = ctx.org` and goes through `projects.service.require_visible_project`; estimate and cost-code ids are validated through their modules' services. No portal route reads budgets; `seeders/budget.py` puts sentinel amounts and descriptions into the client world so S5-015 proves it.

### Tests to write (`backend/tests/budget/`)
| AC | Tests |
|---|---|
| AC1 | `test_conversion_hook.py::test_hook_discovered_by_s3_collector` (ORDER 10), `::test_convert_lead_creates_budget_in_same_transaction` (through `system_convert_lead`), `::test_hook_failure_rolls_back_conversion` (forced failure; no project, no budget), `::test_no_estimate_id_no_budget`, `::test_rerun_idempotent` |
| AC2 | `test_budget_api.py::test_no_budget_state`, `::test_create_from_estimate`, `::test_create_empty`, `::test_pm_cannot_create_403`; FE `NoBudgetState.test.tsx` (actions per role) |
| AC3 | `test_calc.py` (half-up cases, allowance flag, zero-cost line, 200-line estimate total equals sum of line costs, never price) |
| AC4 | `::test_second_create_409`, `test_reset.py` (Owner only, wrong number 422, voided lines kept and excluded, CO lines untouched, audit) |
| AC5, AC6 | `test_lines.py` (adjust/add/void before costs; after a cost entry (patched `project_has_active_costs`) 409; CO line edit 409; unassigned group and assignment; audit old/new) |
| AC7 | `::test_margin_and_pct`, `::test_contract_zero_na` |
| AC8 | `test_budget_access.py` (Owner/PM/Office read; Office write ok; PM write 403; Field 403; Client/Sub 403) |
| AC9 | `test_budget_audit.py` |
| AC10 | registry `budget_core.py`: resource `budget_line` (update PATCH `{"description": "x"}`, `actions=(ApiAction("POST /api/v1/budget-lines/{id}/void", lambda: {"reason": "x"}),)`); `ScopedRoute`s for the GET, source-estimates, creates, reset and line create with proofs in `test_budget_isolation.py` (foreign project 404; foreign estimate 404 and nothing saved; estimate of another project 404) |
| AC11 | FE `BudgetLinesView.test.tsx` at mobile width (collapsible cards, `min-h-11`); manual 375 px check |
| AC12 | `::test_zero_line_estimate_notice`, `::test_not_accepted_requires_owner_confirm`, `::test_concurrent_create_one_budget` (two sessions, `asyncio.gather`) |

### Risks / open questions
1. **AC5 reading (settled, S5-001 Notes):** original and manual lines lock once the project has any non-void cost entry (per project, not per cost code). The human can relax it to per cost code later without a schema change.
2. The hook depends on S3-001's collector and `ProjectConverted.estimate_id`; both are in the S3 layout.

### Work split and order
1. backend-dev (opus, money): migration, calc, service, router, registry section, seeder, tests. 2. frontend-dev: `make gen-api`, Budget tab, summary slot, lines view, dialogs, slot stubs, tests.
**Parallel with:** S5-002, S5-005, S5-008/009/010. Blocks S5-004, S5-012, S5-013.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
