# S5-004: Actual cost entries with receipt photo, and void

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M11 Budget / job costing |
| Size | M |
| Dependencies | S5-003, S1-002, S1-011, S2 cost codes |
| Branch | `ticket/S5-004-actual-cost-entries-with-receipts-and-void` |

---

## User story
As a **bookkeeper or builder owner**, I want **to record what I actually spent on a job, by cost code, with the receipt photo**, so that **I can see whether the job is making money while it is still running**.

## Context
M11: "Actual costs are entered manually in the MVP: date, vendor, cost code, amount, receipt photo" (`CostEntry(project_id, cost_code_id, vendor_contact_id, date, amount, receipt_file_id)`, spec §6). In v1.1 costs come from bills and POs, so this ticket keeps the entry small and does not model bills. CLAUDE.md rule 8: financial changes write `audit_log` and financial records are **never hard-deleted**: a wrong entry is **voided** (kept, excluded from totals) and can be replaced by a new entry. Roles: Owner and Office manage costs (`financials.manage`); Project Manager can view; Field has no financial access at all. **Interfaces:** S1-002 `contacts.service.get_contact_summaries` for vendor contacts of type vendor or sub; S1-011 upload pattern for the receipt, stored in the budget module's own `cost_receipts` table under a separate storage prefix (not a project file), so it never appears in the Files tab and is never shared with clients or subs. *(Amended by cto-architect, 2026-12-12, at the orchestrator's request; was "a project file in a 'Receipts' folder". See S5-001 Notes.)*

## Acceptance criteria
- [ ] AC1: Given a user with `financials.manage`, when they add a cost entry to a project (date required and not in the future beyond today in the organization's time zone, amount above 0 with up to 2 decimals, cost code required, vendor optional, description optional up to 300 characters, reference or invoice number optional up to 60 characters), then it is saved, shown in the entries list newest first and counted in the actual total of its cost code.
- [ ] AC2: Given the vendor field, then it chooses an existing contact of type vendor or sub (search) or creates one inline; a contact of type client is rejected (422); a contact of another organization returns 404; an archived vendor still shows its name on old entries.
- [ ] AC3: Given a receipt, when the user attaches a photo or PDF (camera or file picker on mobile), then it uploads directly to storage (S1-011 limits and blocked types), is stored internal-only, shows as a thumbnail on the entry and is downloadable only through a signed link by roles with `financials.view`. A receipt is optional.
- [ ] AC4: Given money, then amounts are accepted only as strings with at most 2 decimals, stored as `NUMERIC(14,2)`, returned as 2-decimal strings; unit tests cover cent-level sums (for example 0.10 + 0.20 equals 0.30), totals above 1 million and a 13-digit amount rejected.
- [ ] AC5: Given an existing entry, when a user with `financials.manage` edits the date, vendor, description, reference or receipt, then it saves; changing the **amount or cost code** is done by voiding the entry and adding a new one (the edit screen explains this) so the history stays traceable.
- [ ] AC6: Given an entry, when an Owner or Office user voids it with a reason (required, up to 300 characters), then it stays visible in the list with a "Void" badge and the reason, is excluded from every total, cannot be un-voided or edited, and there is no delete action or endpoint. Voiding writes an audit-log entry with the old amount and reason.
- [ ] AC7: Given the list, then it can be filtered by cost code, vendor, date range and "include void" (default off), and shows the running total of the visible non-void entries; with 1,000 entries it pages (keyset) without errors.
- [ ] AC8: Given a project with **no budget yet**, then entries can still be added (the report shows Original 0.00 and the actual against the cost code); the screen shows a hint to create the budget but does not block entry.
- [ ] AC9: Permissions: Owner and Office create, edit and void; Project Manager can list and view entries and receipts (read-only); Field, Client and Sub get 403 (and Field does not see the tab). A user cannot add entries to a project they cannot see (404).
- [ ] AC10: Audit: create, edit, void and receipt changes write audit-log entries with actor, project, amount and cost code.
- [ ] AC11: Tenancy: another organization cannot list, read, create, edit, void or download receipts of these entries (404); cost codes, contacts or files of another organization or project cannot be referenced (404 or 422, nothing saved); tables registered in the tenant-isolation registry (`budget_costs.py`) with isolation tests including the receipt download.
- [ ] AC12: Mobile: the add-cost form is a single column at 375 px with numeric keypad for the amount, a native date picker, and the receipt button opens the phone camera; targets 44 px; the entry list shows cards, not a wide table.
- [ ] AC13: Edge cases: a duplicate entry (same vendor, date, amount and reference) shows a warning "This looks like a duplicate" but can be saved after confirming; a zero or negative amount is rejected with a field error (refunds are a later release).

## Out of scope
- Bills, purchase orders, vendor payments and QuickBooks (Phase 4); OCR of receipts (v2); mileage and labor rates; crew time (Phase 5).
- Credits and refunds (negative entries); tax handling; splitting one receipt across cost codes (enter two entries sharing the reference); bulk import.

## Dependencies
- **Depends on:** S5-003 (budget module), S1-002 (contacts), S1-011 (uploads), S2 (cost codes).
- **Blocks:** S5-013, S5-014.
- **Can be built in parallel with:** the change-order track (S5-005 to S5-007), the portal track, and S5-012 once S5-003 is merged (S5-012 edits budget lines only; this ticket edits cost entries only).

---

## Technical approach
*(cto-architect)*

Owns: `budget/costs/**` (incl. the S5-001 `queries.py` stub), section `budget_costs.py`, seeder `seeders/cost_entries.py`, `features/budget/slots/CostEntriesSlot.tsx` and `features/budget/costs/**`.

**Receipts are not project files (Context amended; settled in S5-001 Notes).** Storing receipts as project files in a "Receipts" folder would put them in the Files tab, where every `files.manage` holder (including Field) can list and download them, contradicting AC3 and AC9. Receipts get their own small table and storage prefix in the budget module, reusing the S1-011 upload pattern (`core/storage.py` presigned PUT, complete with `head_object`, 5-minute signed GET) and the S1-011 allowlist (`files/types.py`, a constants module, imported read-only). They are never shared with clients or subs because no portal or Files route can reach them.

### Data (one add-only migration `…_cost_entries`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `cost_receipts` | `id`, `organization_id FK`, `project_id FK projects`, `storage_key varchar(300) UNIQUE` (`org/{org}/project/{project}/receipts/{id}/original`), `file_name varchar(255)`, `extension varchar(10)`, `mime_type varchar(100)`, `kind varchar(10)` CHECK in (`image`,`document`), `size_bytes bigint CHECK (size_bytes > 0 AND size_bytes <= 104857600)`, `status varchar(10)` CHECK in (`pending`,`ready`), `uploaded_by_user_id`, `uploaded_at NULL`, `created_at` | `ix (organization_id, project_id)` |
| `cost_entries` | `id`, `organization_id FK`, `project_id FK projects`, `cost_code_id UUID NOT NULL FK cost_codes`, `vendor_contact_id UUID NULL FK contacts`, `entry_date date NOT NULL`, `amount NUMERIC(14,2) NOT NULL CHECK (amount > 0)`, `description varchar(300) NULL`, `reference varchar(60) NULL`, `receipt_id UUID NULL FK cost_receipts`, `created_by_user_id`, `updated_by_user_id NULL`, timestamps, `voided_at NULL`, `voided_by_user_id NULL`, `void_reason varchar(300) NULL` | `ix (organization_id, project_id, entry_date DESC, created_at DESC, id DESC)`; `ix (organization_id, project_id, cost_code_id) WHERE voided_at IS NULL`; `ix (organization_id, project_id, vendor_contact_id)` |
Receipt types: `jpg, jpeg, png, webp, heic, heif, pdf` (subset of the S1-011 allowlist; executables and SVG impossible).

### Backend (`budget/costs/`)
```python
async def list_entries(db, ctx, project_id, f: CostEntryFilters, *, cursor, limit) -> CostEntryPage      # FINANCIALS_VIEW
    # CostEntryFilters{cost_code_id?, vendor_contact_id?, date_from?, date_to?, include_void: bool = False}
    # CostEntryPage(CursorPage[CostEntryOut]) + visible_total: Money (SUM of matching NON-void entries across all pages)
async def get_entry(db, ctx, entry_id) -> CostEntryOut                                                 # FINANCIALS_VIEW
async def create_entry(db, ctx, project_id, data: CostEntryCreate) -> CostEntryOut                     # FINANCIALS_MANAGE
async def update_entry(db, ctx, entry_id, data: CostEntryUpdate) -> CostEntryOut                       # FINANCIALS_MANAGE
async def void_entry(db, ctx, entry_id, data: VoidIn) -> CostEntryOut                                   # FINANCIALS_MANAGE
async def create_receipt_upload(db, ctx, project_id, data: ReceiptUploadIn) -> ReceiptUploadOut         # FINANCIALS_MANAGE
async def complete_receipt_upload(db, ctx, receipt_id) -> ReceiptOut                                   # FINANCIALS_MANAGE; idempotent
async def get_receipt_link(db, ctx, entry_id, *, inline: bool = False) -> SignedLinkOut               # FINANCIALS_VIEW
# queries.py (fills the S5-001 stub; used by S5-003 and S5-013)
async def project_has_active_costs(db, *, organization_id, project_id) -> bool
async def actual_totals_by_cost_code(db, *, organization_id, project_id) -> dict[UUID | None, Decimal]
async def list_entries_for_cost_code(db, *, organization_id, project_id, cost_code_id: UUID | None, include_void: bool) -> list[CostEntryRow]
```
- `CostEntryCreate{entry_date: date, amount: MoneyInput, cost_code_id: UUID, vendor_contact_id: UUID | None, description: str | None (≤300, trimmed), reference: str | None (≤60), receipt_id: UUID | None, confirm_duplicate: bool = False}`. `amount == 0.00` → 422 "Amount must be more than 0.00" (`MoneyInput` already rejects negatives, 3 decimals, numbers and 13+ integer digits, AC4/AC13). `entry_date > orgs.service.org_today(ctx)` → 422 "The date can't be in the future" (AC1).
- `CostEntryUpdate{entry_date?, vendor_contact_id?, description?, reference?, receipt_id?}` with `extra="forbid"`: sending `amount` or `cost_code_id` → 422 "To change the amount or cost code, void this entry and add a new one." (AC5). Void entries cannot be edited (409 `cost_entry_void`).
- Validation (AC2, AC11): cost code via `catalog.cost_codes.service.require_active_cost_codes` (foreign or archived → 422 on `body.cost_code_id`; old entries keep archived codes); vendor via `contacts.service.get_contact` (foreign → 404; type `client` → 422 `vendor_type_invalid` "Pick a vendor or subcontractor"); receipt must be `ready`, same org and project (else 404).
- Duplicate (AC13): a non-void entry on the project with the same vendor (`IS NOT DISTINCT FROM`), date, amount and `lower(reference)` (`IS NOT DISTINCT FROM`) and `confirm_duplicate=false` → 409 `possible_duplicate` ("This looks like a duplicate") with `details=[{"existing_entry_id": …}]`; resubmitting with `confirm_duplicate=true` saves.
- Void (AC6): `SELECT … FOR UPDATE`; already void → 409; sets `voided_at/by`, `void_reason`; no un-void, no DELETE route (test asserts no DELETE under `/cost-entries`).
- `CostEntryOut{id, project_id, entry_date, amount: Money, cost_code: CostCodeRefOut, vendor: {contact_id, name, archived} | None, description, reference, receipt: ReceiptOut{id, file_name, kind, size_bytes, thumbnail_url | None} | None, created_by: UserRef, created_at, voided: bool, voided_at, voided_by: UserRef | None, void_reason}`. `thumbnail_url` = 5-minute inline signed GET for jpeg/png/webp only (HEIC/PDF show an icon). Vendor names via `contacts.service.get_contact_summaries(include_archived=True)` (AC2).
- Keyset order `(entry_date DESC, created_at DESC, id DESC)`; filters in SQL; 1,000 entries page without errors (AC7).
- Audit (AC10): `cost_entry.created {project_id, amount, cost_code_id}`, `cost_entry.updated {from, to}` (changed fields only), `cost_entry.voided {amount, cost_code_id, reason}`, `cost_entry.receipt_changed {from, to}`; amounts as strings; same transaction.

**Endpoints** (`costs/router.py`, tag `budget`, handler names prefixed `costs_`):
| Method, path | Body / query | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/cost-entries` | filters, `cursor`, `limit` | `CostEntryPage` | `FINANCIALS_VIEW` |
| `POST /api/v1/projects/{project_id}/cost-entries` | `CostEntryCreate` | 201 `CostEntryOut`; 409 `possible_duplicate` | `FINANCIALS_MANAGE` |
| `GET /api/v1/cost-entries/{id}` | | `CostEntryOut` | `FINANCIALS_VIEW` |
| `PATCH /api/v1/cost-entries/{id}` | `CostEntryUpdate` | `CostEntryOut` | `FINANCIALS_MANAGE` |
| `POST /api/v1/cost-entries/{id}/void` | `{reason 1..300}` | `CostEntryOut` | `FINANCIALS_MANAGE` |
| `GET /api/v1/cost-entries/{id}/receipt-link` | `inline: bool = false` | `SignedLinkOut` | `FINANCIALS_VIEW` |
| `POST /api/v1/projects/{project_id}/cost-receipts/uploads` | `{file_name, size_bytes, declared_type}` | 201 `ReceiptUploadOut{receipt_id, upload}` | `FINANCIALS_MANAGE` |
| `POST /api/v1/cost-receipts/{id}/complete` | | `ReceiptOut` | `FINANCIALS_MANAGE` |

### Frontend (`features/budget/costs/`, fills `CostEntriesSlot`)
- `api.ts`: `useCostEntries(projectId, filters)` (`useInfiniteQuery`, key `["org", orgId, "projects", projectId, "cost-entries", filters]`); mutations invalidate it and `["org", orgId, "projects", projectId, "budget"]`.
- `CostEntriesView`: filter bar (`CostCodePicker` from S2, vendor select, two native date inputs, "Include void" switch), running total ("Total shown: $X"), "Add cost" button (only `financials.manage`), entries as cards below `md` and a TanStack table above, void entries with a "Void" badge, reason and struck-through amount, `LoadMoreButton`. Hint banner when the budget does not exist ("No budget yet. Costs still count; create the budget from the Budget lines view.").
- `CostEntrySheet` (create/edit; full-screen sheet below `md`, one column): native `type="date"` (max = org today), S2 `MoneyInput` (`inputMode="decimal"`), `CostCodePicker`, `VendorPicker` (S1-002 contact search with type vendor and sub, plus "New vendor" rendering the S1-002 contact form with type preset), description, reference, receipt button: `<input type="file" accept="image/*,application/pdf" capture="environment">` ("Take photo") and a plain file input; upload through S1-011's `putToStorage` (direct PUT with progress), then complete; thumbnail preview. Edit mode shows amount and cost code read-only with "To change these, void this entry and add a new one".
- `DuplicateConfirmDialog` on 409 `possible_duplicate` (resubmits with `confirm_duplicate: true`); `VoidDialog` (reason required). Receipt open/download through `receipt-link`.
- 44 px targets, no horizontal scroll at 375 px.

### Security and tenancy
Org from `TenantContext`; project via `require_visible_project`; foreign cost codes, contacts and receipts rejected before any write. Receipts are reachable only through `FINANCIALS_VIEW` routes; Field has no route to them (Files tab never lists them). `seeders/cost_entries.py` adds sentinel vendor names, descriptions, references and amounts to the client world.

### Tests to write (`backend/tests/budget/costs/`)
| AC | Tests |
|---|---|
| AC1 | `test_cost_entries.py::test_create_and_list_newest_first`, `::test_future_date_rejected_org_today` (zone where UTC date differs), field limits |
| AC2 | `::test_vendor_types` (vendor/sub ok, client 422, foreign 404), `::test_archived_vendor_name_shown` |
| AC3 | `test_receipts.py` (intent → PUT → complete; size mismatch rejected; `.exe`/`.svg` rejected; link expires ≤ 300 s; PM can download; Field 403) |
| AC4 | `test_cost_money.py` (`"0.10" + "0.20" = "0.30"` total; totals above 1,000,000; 13-digit amount 422; JSON number 422) |
| AC5 | `::test_edit_allowed_fields`, `::test_amount_or_cost_code_change_422` |
| AC6 | `::test_void_kept_excluded_not_editable`, `::test_no_delete_route`, audit row |
| AC7 | `::test_filters_and_running_total`, `::test_include_void`, `::test_paging_1000` |
| AC8 | `::test_entry_without_budget_ok` |
| AC9 | `test_cost_access.py` (Owner/Office write; PM read-only 403 on writes; Field/Client/Sub 403; invisible project 404) |
| AC10 | `test_cost_audit.py` |
| AC11 | registry `budget_costs.py`: resource `cost_entry` (get, list via `RecordRef(path_params={"project_id"})`, update PATCH `{"description": "x"}`, actions void and receipt-link); resource `cost_receipt` (action complete); `ScopedRoute`s for create and upload with proofs in `test_cost_isolation.py` (foreign cost code/contact/receipt rejected and nothing saved; B's receipt link never issued to A) |
| AC12 | FE `CostEntrySheet.test.tsx` (`inputMode="decimal"`, `type="date"`, `capture="environment"`, single column), `CostEntriesView.test.tsx` cards at mobile width |
| AC13 | `::test_duplicate_409_then_confirm`, `::test_zero_and_negative_rejected` |
| helpers | `test_queries.py` (`project_has_active_costs` ignores void; `actual_totals_by_cost_code` exact sums) |

### Risks / open questions
- Orphaned `pending` receipts (abandoned uploads) are left for the same future cleanup cron as S1-011.
- If the human later wants receipts in the Files tab, that needs a "financial-only" folder flag in the files module (a separate ticket).

### Work split and order
1. backend-dev (opus, money): migration, service, queries, router, registry section, seeder, tests. 2. frontend-dev: `make gen-api`, costs view, sheet, pickers, dialogs, tests.
**Parallel with:** S5-006, S5-007, S5-002, portal tabs; after S5-003 merges. Blocks S5-013.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
