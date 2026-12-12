# S5-013: Budget report by cost code, project profit and CSV export

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M11 Budget / job costing |
| Size | M |
| Dependencies | S5-003, S5-004, S5-012 |
| Branch | `ticket/S5-013-budget-report-profit-and-csv-export` |

---

## User story
As a **builder owner or project manager**, I want **a report that shows, by cost code, what we planned, what changed, what we have spent and where we are over budget, plus the job's profit, and a CSV download of it**, so that **I can catch a losing job while there is still time to act and give my accountant the numbers**.

## Context
M11: "Budget report by cost code: Original | Change orders | Revised | Actual | Variance | % spent. Also shows project profit: contract value vs. revised cost vs. actual. Export to CSV/PDF." **Decision for the MVP: CSV now, PDF later** (P1; the report is printable from the browser). Mission promise 6 ("your data is yours"). Definitions (budget holds **cost**, contract value holds **price**, S5-005): **Revised** = Original + Change orders (approved); **Actual** = sum of non-void cost entries; **Variance** = Revised minus Actual (positive means under budget); **% spent** = Actual / Revised x 100, 1 decimal, "n/a" when Revised is 0.00 and Actual is 0.00, shown with "over" text and icon above 100 %. **Project profit:** expected profit = contract value minus revised budget; profit-to-date view = contract value minus actual; projected margin % = expected profit / contract value. Sums use exact decimals; percentages are display-only, rounded half up. The CSV export reuses the same report service so numbers always match the screen. Internal only: never reachable by clients or Field.

## Acceptance criteria
**Report**
- [ ] AC1: Given a project with a budget, change orders and cost entries, when a user with `financials.view` opens the Budget tab, then the report lists one row per cost code (hierarchy-aware: child codes roll up into their parent group, with the parent subtotal) with columns Original, Change orders, Revised, Actual, Variance and % spent, a totals row, and an "Unassigned" row when needed; amounts have 2 decimals with thousands separators.
- [ ] AC2: Given a worked example (cost code 03-100 original 10,000.00; one approved CO with cost 1,500.00; actual entries 4,000.00 and 2,250.50, one void entry of 999.00), then the row shows Revised 11,500.00, Actual 6,250.50, Variance 5,249.50 and % spent 54.3; the void entry is excluded; a unit test covers this and a case where Actual exceeds Revised (negative variance, over 100 %).
- [ ] AC3: Given the report, then pending and declined change orders are excluded and approved change orders are included, with the CO numbers shown in a tooltip or detail row.
- [ ] AC4: Given the profit card, then it shows contract value, original budget, revised budget, actual to date, expected profit and projected margin %, with the margin as "n/a" when the contract value is 0.00; a unit test checks rounding of margin percentages and that a revised budget above the contract value shows a negative profit with warning text (not only red color).
- [ ] AC5: Given a project with no budget but with cost entries, then the report shows Original 0.00 and the costs as actual with negative variance; a project with a budget and no costs shows Actual 0.00 and 0.0 % spent; a project with nothing shows the "No budget yet" state from S5-003.
- [ ] AC6: Given a cost-code row, when the user selects it, then the underlying lines are shown: original lines, change-order lines (with CO number links) and cost entries (date, vendor, amount, link to receipt), so every number can be traced; void entries are hidden by default with a "show void" toggle that displays them struck through.
- [ ] AC7: Given large data (100 cost codes, 1,000 cost entries, 20 change orders), then the report loads in under 2 seconds in the test environment, and sums match a recomputation from raw rows (test).
- [ ] AC8: Report edge cases: a cost code archived after use still shows its name; zero-amount lines do not create empty rows unless costs exist; a cost entry in a cost code without a budget line gets its own row with Original 0.00.

**CSV export**
- [ ] AC9: Given a user with `financials.view`, when they choose "Export CSV" on the Budget tab, then a file `<project-number>-budget-<yyyy-mm-dd>.csv` downloads containing one row per cost code with the columns Cost code, Name, Original, Change orders, Revised, Actual, Variance, % spent and a final Totals row, with amounts as plain 2-decimal numbers (no currency symbols or thousands separators), and the date in the organization's time zone.
- [ ] AC10: Given the second export "Cost entries CSV", then it lists all cost entries (date, vendor, cost code, description, reference, amount, void yes or no, void reason, entered by) including void ones marked as void, so the accountant can reconcile.
- [ ] AC11: Given values that start with `=`, `+`, `-` or `@` (a vendor name, description), then the exported cell is neutralized against spreadsheet formula injection (prefixed so it is read as text), and quotes, commas and line breaks inside values are escaped correctly; a test covers each leading character and an embedded newline. Negative numbers in amount columns remain valid numbers.
- [ ] AC12: Given the same project data, then the CSV totals equal the on-screen report totals to the cent (test comparing both from the same fixture, including a void entry and a change order).
- [ ] AC13: Given the export action, then an audit-log entry records who exported which project's report and when; no row data is stored in the log.
- [ ] AC14: Export edge cases: a project with no budget or costs exports header and totals row with 0.00 values and succeeds; 5,000 cost entries complete within the function time limit (test with 5,000 rows); the file is UTF-8 with a byte-order mark so names with accents display correctly.

**Access**
- [ ] AC15: Permissions: Owner, Project Manager and Office (`financials.view`) can read and export; Field, Client and Sub get 403 and no tab or button; a project the user cannot see returns 404. **The report and export are never part of any portal response** (S5-015 covers it).
- [ ] AC16: Tenancy: another organization's project returns 404; aggregates and files never include another organization's rows (test with two organizations sharing cost code numbers); the aggregate and export routes are registered as scoped routes in the registry (`budget_report.py`) with proof tests.
- [ ] AC17: Mobile: at 375 px the report becomes a list of cost-code cards showing Revised, Actual and a "% spent" bar (with text value) and expands for the other columns; no horizontal scroll; export buttons reachable with 44 px targets and the download works from a phone browser.

## Out of scope
- PDF export (P1, later), charts, forecasting, committed costs from POs (Phase 4), budget by phase, org-wide cross-project cost reports, scheduled or emailed exports, organization-wide data export (Phase 3), exporting change orders or invoices.

## Dependencies
- **Depends on:** S5-003 (budget), S5-004 (cost entries), S5-012 (change-order lines in the budget); S2 (cost code hierarchy).
- **Blocks:** S5-014, S5-015, S5-016.
- **Can be built in parallel with:** S5-011 and the portal tabs (separate modules). Build after S5-012 is merged or against its designed interface.

---

## Technical approach
*(cto-architect)*

Owns: `budget/report/**` (`calc.py`, `service.py`, `csv_export.py`, `schemas.py`, `router.py`), the `get_financial_summary` facade target, section `budget_report.py`, `features/budget/report/**`, and takes over `features/budget/slots/{BudgetSummarySlot,BudgetReportSlot}.tsx`. One one-line edit outside: the default of `view` in `routes/_builder/projects/$projectId/budget.tsx` becomes `"report"` (S5-003 merged before this; no parallel conflict). No migration. **Build against factory rows:** change-order budget lines are just `budget_lines.source_type = 'change_order'` (S5-003 schema), so this ticket does not wait for S5-012 (the S5-012 Dependency becomes "designed interface", wave 3).

### Definitions (pure, `report/calc.py`)
```python
@dataclass(frozen=True) class Amounts: original: Decimal; change_orders: Decimal; actual: Decimal
    revised = original + change_orders; variance = revised - actual
def pct_spent(actual: Decimal, revised: Decimal) -> tuple[Decimal | None, bool]   # (round_half_up(actual / revised * 100, 1), over = actual > revised); revised == 0 → (None, actual > 0)
def profit(contract: Decimal | None, original: Decimal, revised: Decimal, actual: Decimal) -> ProfitFigures
    # expected_profit = contract - revised; profit_to_date = contract - actual; margin_pct = round_half_up(expected_profit / contract * 100, 1) or None when contract is None/0.00;
    # warning = "Revised budget is above the contract value" when expected_profit < 0
def roll_up(rows: Mapping[UUID | None, Amounts], codes: Mapping[UUID, CostCodeNode]) -> list[ReportRow]   # parent groups = sum of children + own; totals = sum of leaf rows only (no double counting)
```
Exact `Decimal` sums; quantize only for output; percentages display-only.

### Backend (`report/service.py`)
```python
async def get_report(db, ctx, project_id) -> BudgetReportOut                                    # FINANCIALS_VIEW
async def get_row_detail(db, ctx, project_id, *, cost_code_id: UUID | None, include_void: bool) -> ReportRowDetailOut   # FINANCIALS_VIEW
async def get_financial_summary(db, ctx, project_id) -> ProjectFinancialSummaryOut               # FINANCIALS_VIEW; facade (S5-014, S6)
async def export_budget_csv(db, ctx, project_id) -> CsvFile                                       # FINANCIALS_VIEW; audit
async def export_cost_entries_csv(db, ctx, project_id) -> CsvFile                                 # FINANCIALS_VIEW; audit
```
- **Queries (AC7):** three aggregates, no N+1: `SELECT cost_code_id, SUM(amount) FILTER (WHERE source_type <> 'change_order'), SUM(amount) FILTER (WHERE source_type = 'change_order'), array_agg(DISTINCT change_order_number) FILTER (…) FROM budget_lines WHERE org, project, voided_at IS NULL GROUP BY cost_code_id`; `budget.costs.queries.actual_totals_by_cost_code` (S5-004; non-void only); cost codes via `catalog.cost_codes.service.get_cost_code_refs(db, ctx, ids)` (S2-002: `CostCodeRef{id, code, name, parent_id, archived}`, always includes archived codes; parents are fetched in a second call for any `parent_id` not yet loaded; AC8). Contract value via `projects.service_contract.get_contract_value`. Pending/declined change orders have no budget lines, so they cannot be counted (AC3).
- Rows: one per cost code that has a non-zero budget amount **or** any actual (zero-amount budget lines without costs create no row, AC8); codes with only costs get Original 0.00 (AC8); `cost_code_id NULL` → "Unassigned" last. Hierarchy: parent group rows (`is_group=True`, `depth`) with subtotals; leaf rows beneath; ordered by code.
- `BudgetReportOut{has_budget: bool, has_costs: bool, rows: list[ReportRowOut{key ("unassigned" or id), cost_code_id, code, name, archived, is_group, depth, parent_key, original, change_orders, revised, actual, variance, pct_spent: str | None, over: bool, change_order_numbers: list[str]}], totals: ReportTotalsOut, profit: ProfitOut{contract_value, original, revised, actual, expected_profit, profit_to_date, margin_pct, warning}}`; all amounts `Money`. No budget and no costs → `has_budget=False, has_costs=False` (UI shows S5-003 "No budget yet", AC5).
- `ReportRowDetailOut{original_lines: list[{description, amount, is_allowance}], change_order_lines: list[{change_order_id, change_order_number, description, amount}], cost_entries: list[{id, entry_date, vendor_name, description, amount, voided, void_reason, has_receipt}]}` (cost entries via `budget.costs.queries.list_entries_for_cost_code`; receipt opened with the S5-004 `receipt-link` route).
- `ProjectFinancialSummaryOut{project_id, has_budget, contract_value, original, change_orders, revised, actual, variance, pct_spent, over, expected_profit, margin_pct}`.

**CSV (`report/csv_export.py`):**
- `CsvFile{filename: str, content: bytes}`; Python `csv.writer` (`QUOTE_MINIMAL`, `lineterminator="\r\n"`), UTF-8 with BOM (AC14). Text cells pass through `neutralize(value)`: a value starting with `=`, `+`, `-`, `@`, tab or carriage return gets a leading `'` (OWASP guidance); amount and percent columns are written as plain numbers (`"-1250.50"`, `"54.3"`, empty for n/a) and are never neutralized (AC11).
- Budget CSV columns `Cost code, Name, Original, Change orders, Revised, Actual, Variance, % spent`, leaf rows plus group rows marked by code, final `Totals` row computed by the same `calc` (AC9, AC12). Cost entries CSV: `Date, Vendor, Cost code, Description, Reference, Amount, Void, Void reason, Entered by`, all entries incl. void, ordered by date then created time (AC10). Built in memory (5,000 rows ≈ 1 MB, well inside the function limit).
- Filename `<project number sanitized to [A-Za-z0-9_-]>-budget-<org_today ISO>.csv` / `…-cost-entries-…csv`.
- Audit `budget.report_exported {project_id, kind: "budget" | "cost_entries", rows: <count>}`; no row data (AC13).

**Endpoints** (tag `budget`, handler names prefixed `report_`):
| Method, path | Query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/budget/report` | | `BudgetReportOut` | `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/budget/report/detail` | `cost_code_id?` (absent = Unassigned), `include_void=false` | `ReportRowDetailOut` | `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/budget/exports/budget.csv` | | `text/csv; charset=utf-8` + `Content-Disposition: attachment; filename=…` (OpenAPI `responses` declares the binary body) | `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/budget/exports/cost-entries.csv` | | same | `FINANCIALS_VIEW` |
Exports use `Cache-Control: no-store`.

### Frontend (`features/budget/report/`)
- `BudgetReportSlot` → `BudgetReport.tsx`: above `md` a TanStack table (sticky header, group rows bold with indentation, "Unassigned" last, totals row, `% spent` text plus a small bar and an "Over" icon + text above 100 %, CO numbers in a disclosure on the Change orders cell); below `md` `ReportCostCodeCard`s showing Revised, Actual and the bar, expanding (`aria-expanded`) to Original, Change orders, Variance. Selecting a row opens `RowDetailSheet` (original lines, CO lines linking to `/projects/$projectId/change-orders/$id`, cost entries with receipt link, "Show void" switch showing struck-through rows).
- `BudgetSummarySlot` → `ProfitCard.tsx`: contract, original, revised, actual, expected profit, margin % ("n/a"), negative profit warning as text with an icon.
- `ExportButtons.tsx`: "Export CSV" and "Cost entries CSV" (44 px). Downloads through the generated client with `parseAs: "blob"`, then `URL.createObjectURL` + a temporary `<a download={filename}>` (filename from `Content-Disposition`); works on mobile Safari and Chrome. Errors in a toast.
- `formatMoney` for screen values; no number parsing of amounts in the browser.

### Security and tenancy
`FINANCIALS_VIEW` on every route; project via `require_visible_project`; all aggregates filter by `organization_id` and `project_id`; cost codes resolved for the org. No portal route calls this module; S5-015 sweeps it.

### Tests to write (`backend/tests/budget/report/`)
| AC | Tests |
|---|---|
| AC1 | `test_report.py::test_rows_hierarchy_unassigned_totals` |
| AC2 | `test_calc.py::test_worked_example_03_100` (11,500.00 / 6,250.50 / 5,249.50 / 54.3, void excluded), `::test_over_budget_negative_variance` |
| AC3 | `::test_only_approved_change_orders_counted` (factory CO lines + pending/declined COs without lines), CO numbers listed |
| AC4 | `test_calc.py::test_margin_rounding_half_up`, `::test_contract_zero_na`, `::test_negative_profit_warning` |
| AC5 | `::test_costs_without_budget`, `::test_budget_without_costs_zero_pct`, `::test_nothing` |
| AC6 | `::test_row_detail_traces_every_number`, `::test_include_void` |
| AC7 | `test_report_perf.py` (100 codes, 1,000 entries, 20 COs: < 2 s; sums equal a raw recomputation) |
| AC8 | `::test_archived_code_name`, `::test_zero_lines_no_row`, `::test_cost_only_code_row` |
| AC9, AC14 | `test_csv.py::test_budget_csv_columns_plain_numbers_filename_org_date`, `::test_empty_project_export`, `::test_bom_and_accents`, `::test_5000_entries_time` |
| AC10 | `::test_cost_entries_csv_includes_void` |
| AC11 | `::test_neutralize_each_leading_char` (`=`, `+`, `-`, `@`, tab, CR), `::test_quotes_commas_newlines`, `::test_negative_amount_stays_number` |
| AC12 | `::test_csv_totals_equal_report_totals` (fixture with void entry and CO) |
| AC13 | `::test_export_audit_no_row_data` |
| AC15 | `test_report_access.py` (Owner/PM/Office ok; Field/Client/Sub 403; invisible project 404); FE `BudgetTab` hides report and export without `financials.view` |
| AC16 | section `budget_report.py` (`ScopedRoute`s for report, detail and both exports with proof `test_report_isolation.py::test_two_orgs_same_cost_code_numbers`) |
| AC17 | FE `BudgetReport.test.tsx` (cards at mobile width, bar has text value, 44 px export buttons) |

### Risks / open questions
- S2 cost codes are two levels (parent and child) as far as S2-002 defines them; `roll_up` handles any depth but the UI indents two levels.
- PDF export stays P1 (browser print stylesheet is enough for now).

### Work split and order
1. backend-dev (opus, money): calc, service, CSV, router, section, tests. 2. frontend-dev: `make gen-api`, report table/cards, detail sheet, profit card, exports, tests.
**After:** S5-003, S5-004. **Parallel with:** S5-007, S5-011, S5-012, portal tabs.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
