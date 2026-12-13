# S2-006: Estimate editor: groups, lines, markup and live totals

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001, S2-002, S2-003, S2-005 |
| Branch | `ticket/S2-006-estimate-editor-groups-lines-markup-totals` |

---

## User story
As a **project manager**, I want **to build an estimate from grouped lines (quantity x unit cost) with markup, and see cost, markup, margin and totals as I type**, so that **I know my price and my profit before I send anything**.

## Context
This is the core of M4. The editor lets a user organize lines into groups (by cost code division or any custom group name), enter lines by hand (adding from the catalog is S2-007; options, allowances and tax are S2-008). All arithmetic uses the rules from S2-003 and the server is the single source of truth for totals. Estimates are internal: Field, Client and Sub never see them. Only Draft estimates are editable (statuses: S2-005, S2-009).

## Acceptance criteria
- [ ] AC1: Given a Draft estimate and a user with `estimates.manage`, when they add a group with a name (up to 120 characters) and then a line with description (required, up to 300), cost code (an active code from S2-002), quantity, unit (up to 20 characters), unit cost and optional markup %, then it is saved and the line shows cost, markup amount and price computed by S2-003.
- [ ] AC2: Line editing: quantity (up to 3 decimals), unit cost (2 decimals) and markup % (2 decimals) accept only valid values, reject bad input with a field message, and show the recomputed line and totals within one second of saving. Lines can be edited, deleted (a Draft's lines are real deletes; estimate versions are the history), duplicated, reordered within a group and moved to another group; group order can be changed and groups can be renamed or deleted (deleting a non-empty group asks for confirmation and removes its lines).
- [ ] AC3: Global and per-line markup: the estimate shows a global markup % that applies to every line without its own markup %; a line with its own markup (including `0.00`) is marked "custom" and keeps its value when the global markup changes. Clearing a line's markup makes it inherit the global value again.
- [ ] AC4: Totals panel: shows cost total, markup total, markup % on cost, margin %, price subtotal and grand total for the estimate and a cost and price subtotal per group, all as 2-decimal strings from the server (the browser performs no floating-point money arithmetic), matching S2-003 exactly. Margin and markup % are visible to Owner, Project Manager and Office only (all with `financials.view`).
- [ ] AC5: Worked example (acceptance test): a group "Demolition" with one line of quantity `2.500` x unit cost `19.99` at 15% markup shows cost `49.98`, markup `7.50`, price `57.48`; adding a second line quantity `1` x `100.00` with no own markup under a 10% global markup brings totals to cost `149.98`, markup `17.50`, subtotal `167.48`, markup % 11.67 and margin 10.45.
- [ ] AC6: Cost code on lines: each line must have an active cost code; the picker shows the tree with search by code or name; lines whose cost code was archived later still display it. Lines grouped by cost code division can be created by choosing the group "by cost code" when adding (the group name defaults to the division), but custom groups are always allowed.
- [ ] AC7: Concurrency: two people editing the same estimate cannot silently overwrite each other; saving stale data returns a clear 409 message ("This estimate changed, reload to continue") and nothing is lost on the other side.
- [ ] AC8: Draft-only: editing lines, groups or markup of a Sent, Accepted or Superseded estimate is rejected (409) and the editor shows it read-only with a status banner; a user who cannot edit (Office) sees the same read-only view with no edit controls.
- [ ] AC9: Permissions: Owner and Project Manager can edit; Office can open read-only; Field, Client and Sub get 403 on every line, group and editor endpoint. Totals and prices are absent from any response a role without `financials.view` could receive.
- [ ] AC10: Tenancy: another organization cannot read or change these groups and lines (404); a cost code from another organization is rejected and never saved. The new tables are registered with get, list, update and delete isolation tests; every line mutation by id has an action-isolation test.
- [ ] AC11: Audit: line and group changes write audit-log entries summarizing what changed and the estimate's new grand total (financial change), with actor and time.
- [ ] AC12: Mobile: at 375 px the editor shows lines as stacked cards (description, qty x unit cost, price), the totals panel is a sticky bottom bar that expands, inputs show numeric keypads, tap targets are at least 44 px and nothing scrolls horizontally. A user can change a quantity one-handed.
- [ ] AC13: Edge cases: an estimate with no groups shows "Add your first group" (and a one-tap "Add line" that creates a default group named "General"); quantity `0` is allowed and produces `0.00`; a total that would exceed the money limit is rejected with a clear message; 300 lines load and edit without noticeable lag; deleting the last line leaves totals `0.00`.

## Out of scope
- Picking items from the catalog (S2-007); optional, alternate and allowance lines and tax (S2-008); status changes and versions (S2-009); templates (S2-010); proposal detail levels (Sprint 3); drag-and-drop between estimates; import from spreadsheets.
- Unit conversions, takeoff measurements (Phase 6), attachments on lines.

## Dependencies
- **Depends on:** S2-001, S2-002 (cost code interface), S2-003 (calculation rules), S2-005 (estimate header and owner).
- **Blocks:** S2-007, S2-008, S2-009, S2-010, S2-013, S2-014.
- **Can be built in parallel with:** S2-004, S2-011 and S2-013 (architect: S2-013 added). S2-007 to S2-010 each fill their own slot and must be merged after this one. It owns the lines and groups files and the editor frame; the slot files from S2-001 keep returning `null` (this ticket only finalises their prop types, see Frontend).

---

## Technical approach
*(cto-architect)*

Ownership: `docs/architecture/sprint2-estimates-layout.md`. Owns `backend/app/modules/estimates/lines/*`, `backend/app/modules/estimates/totals.py` (replacing the S2-001 no-op), `tests/tenancy/sections/estimates_lines.py`, `backend/tests/estimates/lines/`, `frontend/src/features/estimates/sheet/*` (except `sheet/slots/*` bodies), `features/estimates/editor/EstimateEditorPage.tsx` (taken over from S2-005) and `features/estimates/editor/*` except `editor/slots/*` bodies.

**Key decision: this ticket creates every line column Sprint 2 needs** (`line_type`, `is_included`, `is_taxable`, `alternate_to`, `cost_type`, `catalog_item_id`) and accepts the flag fields in its line PATCH. So S2-007 and S2-008 add no columns and S2-008 adds no backend routes: the parallel tickets never touch the same model, schema or migration.

**Data / migrations:** one add-only migration `…_estimate_lines`.

`estimate_groups`: `id`; `organization_id` NOT NULL FK; `estimate_id` NOT NULL FK `estimates.id`; `name varchar(120) NOT NULL` (CHECK `<> ''`); `position int NOT NULL`; `cost_code_id` UUID NULL FK `cost_codes.id` (set when created "by cost code"); `created_at`, `updated_at`. Index `ix (organization_id, estimate_id, position)`.

`estimate_lines`
| Column | Type / rule |
|---|---|
| `id`, `organization_id` (FK), `estimate_id` (FK `estimates.id`), `group_id` (FK `estimate_groups.id`) | UUID NOT NULL |
| `position` | `int NOT NULL` (order within the group) |
| `description` | `varchar(300) NOT NULL`, CHECK `<> ''` |
| `cost_code_id` | UUID NULL FK `cost_codes.id` (API requires it on create; NULL only when a template's code is missing, S2-010) |
| `quantity` | `NUMERIC(12,3) NOT NULL`, CHECK `>= 0` |
| `unit` | `varchar(20) NOT NULL`, CHECK `<> ''` |
| `unit_cost` | `NUMERIC(14,2) NOT NULL`, CHECK `>= 0` |
| `markup_pct` | `NUMERIC(5,2) NULL`, CHECK `BETWEEN 0 AND 999.99` (NULL = inherit global) |
| `line_type` | `varchar(20) NOT NULL default 'standard'`, CHECK in (`standard`,`allowance`,`optional`,`alternate`) |
| `is_included` | `bool NOT NULL default false` (meaningful for optional only; forced false otherwise) |
| `is_taxable` | `bool NOT NULL default true` |
| `alternate_to` | `varchar(200) NULL` (kept only for alternates) |
| `cost_type` | `varchar(20) NULL`, CHECK in the five cost types (NULL = typed by hand) |
| `catalog_item_id` | UUID NULL, **no FK** (items arrive in parallel in S2-004; never hard-deleted) |
| `created_by_user_id`, `updated_by_user_id`, `created_at`, `updated_at` | as usual |

Indexes: `ix (organization_id, estimate_id, group_id, position)`; `ix (organization_id, catalog_item_id) WHERE catalog_item_id IS NOT NULL`. **No `deleted_at`:** lines and groups of a **Draft** are really deleted (AC2; versions are the history); Sent/Accepted/Superseded estimates are locked, so their lines can never be deleted. Limits: 100 groups and 1,000 lines per estimate (422 `too_many_lines`).

`lines/fields.py` (the copy contract for S2-009 and S2-010):
```python
LINE_VALUE_FIELDS = ("description", "cost_code_id", "quantity", "unit", "unit_cost", "markup_pct", "line_type",
                     "is_included", "is_taxable", "alternate_to", "cost_type", "catalog_item_id")
LINE_STRUCTURAL_FIELDS = frozenset({"id", "organization_id", "estimate_id", "group_id", "position",
                                    "created_by_user_id", "updated_by_user_id", "created_at", "updated_at"})
GROUP_VALUE_FIELDS = ("name", "cost_code_id")
def default_taxable(cost_type: CostType | None) -> bool   # False for LABOR and SUBCONTRACTOR, else True (hand-typed → True)
```
A test asserts `set(EstimateLine.__table__.c.keys()) == set(LINE_VALUE_FIELDS) | LINE_STRUCTURAL_FIELDS`, so any future column must be classified (and is then copied by versions and templates automatically).

**Backend** (`estimates/lines/`, tag `estimates`, function names prefixed `sheet_`).

*Schemas* (shared with S2-010 templates, so OpenAPI component names are generic):
- `GroupCreate{name: str 1..120 | None, cost_code_id: UUID | None, base_version: int | None}`: name required unless `cost_code_id` is given ("by cost code": name defaults to `"<code> <name>"` of that code, AC6).
- `GroupUpdate{name: str 1..120, base_version}`; `ReorderGroupsIn{group_ids: list[UUID], base_version}` (must be exactly the estimate's groups).
- `LineCreate{group_id: UUID | None, description: str 1..300, cost_code_id: UUID, quantity: QuantityInput, unit: str 1..20, unit_cost: MoneyInput, markup_pct: PercentInput | None, line_type: LineType = standard, is_included: bool = False, is_taxable: bool | None (None → default_taxable(None) = True), alternate_to: str ≤200 | None, base_version}`. `group_id` None → add to (or create) a group named "General" (AC13).
- `LineUpdate`: every `LineCreate` value field optional (no `group_id`), `markup_pct` explicit `null` clears the override (`model_fields_set`), `base_version`. Normalisation: `is_included` forced false unless `line_type == optional`; `alternate_to` cleared unless `alternate`.
- `MoveLineIn{group_id: UUID, position: int ≥ 0, base_version}`; `BaseVersionIn{base_version: int | None}`.
- `SheetLineOut{id, group_id, position, description, cost_code: CostCodeRef | None, quantity: Quantity, unit, unit_cost: Money, markup_pct: Percent | None, markup_pct_applied: Percent, is_custom_markup: bool, line_type, is_included, is_taxable, alternate_to, cost_type: CostType | None, catalog_item_id: UUID | None, cost: Money, markup: Money, price: Money, counted: bool}`.
- `SheetGroupOut{id, name, position, cost_code_id, totals: GroupTotalsOut}`.
- `EstimateSheetOut{estimate: EstimateOut, groups: list[SheetGroupOut], lines: list[SheetLineOut], totals: EstimateTotalsOut}` (`EstimateTotalsOut` from S2-003).
- `ProposalEstimateSnapshot` (Sprint 3, client-safe): `{estimate_id, name, version, status, line_count, tax_rate_pct: Percent, groups: list[{id, name, price: Money}], lines: list[{id, group_id, description, quantity: Quantity, unit, price: Money, line_type, is_included, selected: bool, is_taxable, alternate_to}], totals: {price_subtotal, allowance_subtotal, optional_total, alternates_total, taxable_subtotal, tax, grand_total}}`. **No** cost, unit_cost, markup, markup_pct, margin, cost_code, cost_type or catalog fields.
  - The snapshot deliberately has no cost code (client-safe). Sprint 6 invoices from estimate lines use `get_budget_source_lines`, which gives per line: stable `line_id`, `group_id`, `group_name`, `quantity`, `unit`, `price` and `cost_code_id` (S6 shows the client only description, quantity, unit and price).
  - **Decision (no sell unit price):** lines carry quantity, unit and the line price only. A per-unit sell price (`price / quantity`) would need its own rounding and would not multiply back to the line price exactly; proposals show quantity, unit and line price.
- `BudgetSource{estimate_id, status, lead_id, project_id, origin_lead_id, lines: list[BudgetSourceLine{line_id (stable: the estimate line's own id), group_id, group_name, group_position, position, cost_code_id: UUID | None, description, line_type, is_allowance: bool, quantity: Decimal, unit, unit_cost: Decimal, cost: Decimal, markup: Decimal, price: Decimal}]}` (counted lines only).

*Service*
```python
# endpoints
async def get_estimate_sheet(db, ctx, estimate_id: UUID) -> EstimateSheetOut                         # FINANCIALS_VIEW
async def add_group(db, ctx, estimate_id: UUID, data: GroupCreate) -> EstimateSheetOut
async def update_group(db, ctx, group_id: UUID, data: GroupUpdate) -> EstimateSheetOut
async def delete_group(db, ctx, group_id: UUID, *, base_version: int | None) -> EstimateSheetOut      # deletes its lines too
async def reorder_groups(db, ctx, estimate_id: UUID, data: ReorderGroupsIn) -> EstimateSheetOut
async def add_line(db, ctx, estimate_id: UUID, data: LineCreate) -> EstimateSheetOut
async def update_line(db, ctx, line_id: UUID, data: LineUpdate) -> EstimateSheetOut
async def delete_line(db, ctx, line_id: UUID, *, base_version: int | None) -> EstimateSheetOut
async def duplicate_line(db, ctx, line_id: UUID, data: BaseVersionIn) -> EstimateSheetOut            # copy placed right after the source
async def move_line(db, ctx, line_id: UUID, data: MoveLineIn) -> EstimateSheetOut
# interface for Sprint 3 / 5 / 6
async def get_estimate_for_proposal(db, ctx, estimate_id: UUID, *, include_line_ids: Collection[UUID] | None = None) -> ProposalEstimateSnapshot
    # FINANCIALS_VIEW or PROPOSALS_VIEW (if that permission exists; see S2-001 "_REF_READ_PERMS" pattern).
    # include_line_ids None: stored flags are used (optional counted iff is_included; alternates never).
    # include_line_ids given: the client's choice overrides for pricing the snapshot only (nothing is saved):
    #   an OPTIONAL line is counted iff its id is in the set; an ALTERNATE line in the set is priced as counted
    #   (passed to the engine as STANDARD for counting; no automatic swap of the line it replaces, S2-008 AC4).
    #   Ids that are not optional/alternate lines of this estimate → 422 "invalid_selection" (field "include_line_ids").
    #   Each line's `selected` reflects whether it is counted in this snapshot. Totals come from pricing.price_estimate.
async def get_budget_source_lines(db, ctx, estimate_id: UUID) -> BudgetSource                         # FINANCIALS_VIEW
async def system_get_budget_source_lines(db, *, organization_id: UUID, estimate_id: UUID) -> BudgetSource
    # documented system function (Sprint 3/5 automatic conversion on proposal acceptance, no user context):
    # row loaded WHERE organization_id = :org AND id = :id (no project-visibility filter; archived → NotFoundError);
    # organization_id must come from a server-side record. Same output as the ctx version (shared _build_budget_source).
# same-module helpers (S2-007, S2-009, S2-010)
async def begin_sheet_edit(db, ctx, estimate_id: UUID, *, base_version: int | None) -> SheetEdit      # _require_write + header.lock_estimate_for_update(require_draft=True); captures old grand_total
async def finish_sheet_edit(db, ctx, edit: SheetEdit, *, op: str, details: Mapping[str, object]) -> EstimateSheetOut
    # lock_version += 1, updated_by/at, totals.refresh_totals, audit "estimate.sheet_changed", commit, return get_estimate_sheet
async def insert_lines(db, ctx, edit: SheetEdit, group_id: UUID, rows: Sequence[NewLineValues]) -> list[UUID]   # appends in order; NewLineValues = dict of LINE_VALUE_FIELDS
async def ensure_group(db, ctx, edit: SheetEdit, *, group_id: UUID | None, new_group_name: str | None) -> UUID
async def validate_line_values(db, ctx, *, cost_code_id: UUID | None, previous_cost_code_id: UUID | None) -> None   # active code required unless unchanged
async def copy_estimate_contents(db, *, organization_id: UUID, source_estimate_id: UUID, target_estimate_id: UUID, actor_user_id: UUID | None) -> None
def build_sheet_body(groups, lines, settings: PricingSettings, cost_code_refs) -> tuple[list[SheetGroupOut], list[SheetLineOut], EstimateTotalsOut]   # reused by templates
# app/modules/estimates/totals.py (replaces the S2-001 no-op)
async def refresh_totals(db, *, organization_id: UUID, estimate_id: UUID) -> None   # loads lines, price_estimate(), writes cost/markup/price_subtotal/tax/grand totals and line_count
```
- **Every mutation** (AC2, AC7, AC8): `begin_sheet_edit` (404 foreign/archived; 403 without `estimates.manage`; 409 `estimate_locked` when not Draft; 409 `estimate_stale` on a version mismatch) → change rows → `finish_sheet_edit`. `refresh_totals` raises `PricingError` 422 `total_too_large` if a total would exceed the money limit; the transaction is rolled back so nothing is saved (AC13).
- Line/group ids in paths are loaded `WHERE organization_id = ctx.org AND id = :id` and then their `estimate_id` goes through `begin_sheet_edit` (so foreign ids are 404 before anything else).
- Cost code (AC1, AC6): `catalog.cost_codes.service.require_active_cost_codes` on create and whenever `cost_code_id` changes (foreign → 404, archived → 422 `cost_code_archived`); an existing archived code is kept on unrelated edits and still displays (`get_cost_code_refs` includes archived).
- Positions: insert appends `max(position)+1`; move/reorder renumber 0..n-1 in the affected group(s) inside the transaction (no unique index on position, ordered by `(position, id)`).
- **Audit (AC11):** one `estimate.sheet_changed` row per request: `{op: "line.update" | "line.add" | "group.delete" | …, line_id?, group_id?, changes: {field: [old, new]}, grand_total: [old, new]}` (all decimals as strings), `entity_type="estimate"`, `entity_id=estimate_id`.
- **`get_estimate_sheet`**: header via `header.to_estimate_out`, one query for groups, one for lines (ordered by group position, line position), one `get_cost_code_refs` call, then `build_sheet_body` → `pricing.price_estimate`. 300 lines is one ~150 KB response; every mutation returns the full sheet so the browser never computes.
- `copy_estimate_contents` (S2-009): inserts groups (`GROUP_VALUE_FIELDS`, same positions) and lines (`LINE_VALUE_FIELDS`, same positions, mapped group ids) with new ids, in bulk.

*Endpoints* (all `{id}` routes are tenant-checked as above)
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/estimates/{id}/sheet` | | 200 `EstimateSheetOut` | `FINANCIALS_VIEW` |
| `POST /api/v1/estimates/{id}/groups` | `GroupCreate` | 200 `EstimateSheetOut` | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimates/{id}/groups/reorder` | `ReorderGroupsIn` | 200 | `ESTIMATES_MANAGE` |
| `PATCH /api/v1/estimate-groups/{id}` | `GroupUpdate` | 200 | `ESTIMATES_MANAGE` |
| `DELETE /api/v1/estimate-groups/{id}` | query `base_version?` | 200 `EstimateSheetOut` | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimates/{id}/lines` | `LineCreate` | 200 | `ESTIMATES_MANAGE` |
| `PATCH /api/v1/estimate-lines/{id}` | `LineUpdate` | 200 | `ESTIMATES_MANAGE` |
| `DELETE /api/v1/estimate-lines/{id}` | query `base_version?` | 200 | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimate-lines/{id}/duplicate` | `BaseVersionIn` | 200 | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimate-lines/{id}/move` | `MoveLineIn` | 200 | `ESTIMATES_MANAGE` |

**Frontend**

*Generic sheet (reused by S2-010 templates)*, `features/estimates/sheet/`:
- `types.ts`: `SheetLine = components["schemas"]["SheetLineOut"]`, `SheetGroup`, `SheetTotals = components["schemas"]["EstimateTotalsOut"]`, `LinePatch = Omit<components["schemas"]["LineUpdate"], "base_version">`, `SheetView = {groups: SheetGroup[]; lines: SheetLine[]; totals: SheetTotals; globalMarkupPct: string; taxRatePct: string; lockVersion: number}`.
- `actions.ts`: `interface SheetActions { addGroup(input: {name?: string; costCodeId?: string}): Promise<void>; renameGroup(id, name); deleteGroup(id); reorderGroups(ids: string[]); addLine(input: LineDraft); updateLine(id, patch: LinePatch); deleteLine(id); duplicateLine(id); moveLine(id, groupId, position); setGlobalMarkup(v: string); setTaxRate(v: string) }`.
- `useEstimateSheet(estimateId)` (query key `["org", orgId, "estimates", estimateId, "sheet"]`) and `useEstimateSheetActions(estimateId): SheetActions`, in `sheet/useEstimateSheetActions.ts`, which also **exports** `enqueueSheetMutation(estimateId: string, run: (baseVersion: number) => Promise<EstimateSheetOut>): Promise<void>` (used by S2-007, S2-009 and S2-010 slots so their mutations join the same queue and cache update): every call goes through one **per-estimate promise queue** (serialised), sends `base_version` from the latest cached sheet, and on success `setQueryData` with the returned sheet and invalidates `["org", orgId, "estimates"]` (lists). `setGlobalMarkup`/`setTaxRate` call S2-005's header PATCH and then refetch the sheet. On 409 `estimate_stale` → toast "This estimate changed, reload to continue" + "Reload"; 409 `estimate_locked` → refetch (page turns read-only); 422 → field errors on the line being edited.
- `sections.ts` (pure): `partitionLines(lines)` → `{byGroup: Map<groupId, SheetLine[]> (standard + allowance), optional: SheetLine[], alternates: SheetLine[]}`.
- `SheetEditor.tsx` props `{view: SheetView; editable: boolean; actions: SheetActions; toolbar?: ReactNode; renderLineExtra?: (line: SheetLine) => ReactNode}`. Renders groups (rename, reorder up/down buttons, delete with `alert-dialog` when non-empty), their standard/allowance lines, then an "Optional items" section and an "Alternates" section (each only if non-empty; collapsible), then `TotalsPanel`. "Add your first group" empty state plus a one-tap "Add line" (creates "General", AC13). "Add group" offers "Custom name" or "By cost code" (`CostCodePicker topLevelOnly`).
- `LineRow.tsx` (table row at `md+`) / `LineCard.tsx` (below `md`: description, `qty × unit cost`, price, large `QuantityInput` first so a thumb can change it; AC12): inline-edit fields with S2-001 inputs (`QuantityInput`, `MoneyInput`, `PercentInput` for markup with a "custom" badge when `is_custom_markup` and a "Use global" button that sends `markup_pct: null`), `CostCodePicker` (shows an "archived" note), menu (Duplicate, Move to group, Move up/down, Delete). Each field saves on blur/Enter with `updateLine`. Renders `<LineOptionsSlot line editable onChange={(p) => actions.updateLine(line.id, p)} />` and `renderLineExtra?.(line)`.
- `TotalsPanel.tsx` `{totals: SheetTotals; globalMarkupPct; taxRatePct; editable; onGlobalMarkup; onTaxRate}`: cost total, markup total, markup %, margin %, price subtotal, `<TotalsExtrasSlot totals taxRatePct />`, grand total; global markup `PercentInput`; `<TaxSettingsSlot taxRatePct editable onChange={onTaxRate} />`. Desktop: right-hand `aside`; below `md`: sticky bottom bar showing the grand total, expanding to the full panel (`aria-expanded`). All values are server strings rendered with `formatMoney`/`formatPercent`; while a mutation is in flight an "Updating…" label shows next to the old values (AC2's "within one second" is the server round trip).
- **Finalised slot prop types** (bodies still `return null`; owners fill them later):
  - `sheet/slots/LineOptionsSlot.tsx` (S2-008): `{line: SheetLine; editable: boolean; onChange: (patch: LinePatch) => void}`
  - `sheet/slots/TaxSettingsSlot.tsx` (S2-008): `{taxRatePct: string; editable: boolean; onChange: (value: string) => void}`
  - `sheet/slots/TotalsExtrasSlot.tsx` (S2-008): `{totals: SheetTotals; taxRatePct: string}`
  - `editor/slots/CatalogPickerSlot.tsx` (S2-007): `{estimateId: string; groups: SheetGroup[]; editable: boolean}`
  - `editor/slots/LineCatalogInfoSlot.tsx` (S2-007): `{estimateId: string; line: SheetLine; editable: boolean}`
  - `editor/slots/VersionBarSlot.tsx` (S2-009): `{estimate: EstimateOut}` (`components["schemas"]["EstimateOut"]`)
  - `editor/slots/TemplateActionsSlot.tsx` (S2-010): `{estimate: EstimateOut}`
  - `owner/slots/StartFromTemplateSlot.tsx` (S2-010): `{owner: {type: "lead" | "project"; id: string}}`
  - `seeding/LoadStarterSetSlot.tsx` (S2-012): `{context: "cost_codes" | "items" | "templates" | "catalog_picker"}`

*Estimate page*, `features/estimates/editor/EstimateEditorPage.tsx` (taken over from S2-005, keeps its header form): back link, name, owner link, status chip, `<VersionBarSlot estimate />`, `<TemplateActionsSlot estimate />`, a status banner when not Draft ("This estimate is Sent. Create a new version to change it." / Accepted / Superseded) or when the user lacks `estimates.manage` ("Read-only"), then `<SheetEditor view editable={estimate.editable} actions={useEstimateSheetActions(id)} toolbar={<CatalogPickerSlot estimateId groups editable />} renderLineExtra={(line) => <LineCatalogInfoSlot estimateId line editable />} />`. With `editable=false` no inputs, menus or add buttons render (AC8).

**Security and tenancy:**
- Every route requires `financials.view` (read) or `estimates.manage` + `financials.view` (write), so no response with prices can reach a role without `financials.view` (AC9). Field, Client, Sub → 403.
- Group/line ids are always loaded with `organization_id = ctx.org` and their estimate passes `visible_estimates_clause`; foreign → 404 with no side effect. Cost codes validated through the catalog service (foreign → 404, never saved).
- Draft-only edits enforced server-side; locked estimates never change, so sent lines are never deleted. Every financial change writes `audit_log`.
- `get_estimate_for_proposal` is the only client-facing shape; it has its own schema with an explicit allow-list of fields.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/lines/`):
| AC | Tests |
|---|---|
| AC1 | `test_sheet_api.py::test_add_group_and_line_amounts` |
| AC2 | `::test_input_rules` (qty 4 decimals, cost 3 decimals, markup 1000, JSON numbers → 422 with field); `::test_edit_delete_duplicate_reorder_move`; `::test_delete_group_removes_lines`; `::test_rename_and_reorder_groups` |
| AC3 | `::test_custom_markup_survives_global_change`; `::test_clear_markup_inherits` (`markup_pct: null`) |
| AC4 | `::test_totals_match_engine` (sheet totals == `price_estimate` output on the same rows); FE `TotalsPanel.test.tsx` renders server strings, no arithmetic (spy on `Number.parseFloat` uncalled) |
| AC5 | `test_worked_example.py` (API: Demolition 2.500 x 19.99 @ 15% → 49.98/7.50/57.48; add 1 x 100.00 with global 10% → 149.98, 17.50, 167.48, 11.67, 10.45); stored `grand_total` on `estimates` equals it |
| AC6 | `::test_archived_code_rejected_on_create`, `::test_archived_code_still_displays`, `::test_group_by_cost_code_default_name`; FE `SheetEditor.test.tsx` "By cost code" |
| AC7 | `test_concurrency.py::test_stale_base_version_409_nothing_changed`, `::test_two_sessions_serialised` (two `asyncio.gather` updates with the same version: one 200, one 409); FE `useEstimateSheetActions.test.ts` (queue order; `base_version` always sent; stale toast) |
| AC8 | `::test_non_draft_409_on_every_mutation` (parametrised over the nine mutation routes); FE editor read-only banner and no edit controls for Office and for Sent |
| AC9 | `test_sheet_permissions.py`: Owner/PM write; Office GET 200, writes 403; Field/Client/Sub 403 on all ten routes |
| AC10 | section `estimates_lines.py`: resource `estimate_sheet` (table `estimates`, read via `ApiAction("GET /api/v1/estimates/{id}/sheet")` and service `get_estimate_sheet`); resource `estimate_group` (table `estimate_groups`; `create` returns `RecordRef(id, {"estimate_id": …})`; service list = groups of `get_estimate_sheet` on the parent; api update `("PATCH /api/v1/estimate-groups/{id}", lambda: {"name": "X"})`, delete `DELETE /api/v1/estimate-groups/{id}`); resource `estimate_line` (table `estimate_lines`; same `RecordRef`; update `("PATCH /api/v1/estimate-lines/{id}", lambda: {"quantity": "2"})`, delete; `actions=(ApiAction("POST /api/v1/estimate-lines/{id}/duplicate", lambda: {}),)`, plus the move route proved in `::test_move_to_foreign_group_404`); `ScopedRoute`s for `POST /api/v1/estimates/{id}/groups`, `POST /api/v1/estimates/{id}/groups/reorder`, `POST /api/v1/estimates/{id}/lines`, `POST /api/v1/estimate-lines/{id}/move`, each with proof `tests/estimates/lines/test_sheet_api.py::test_foreign_estimate_group_and_cost_code_404` (A on B's estimate, group or cost code → 404, B unchanged) |
| AC11 | `test_sheet_audit.py`: each op writes one `estimate.sheet_changed` row with changes and `grand_total [old, new]` |
| AC12 | FE `LineCard.test.tsx` (cards below md, `inputMode="decimal"`, `min-h-11`), `TotalsPanel.test.tsx` (sticky bar expands); manual 375 px check recorded |
| AC13 | `::test_add_line_without_group_creates_general`, `::test_qty_zero`, `::test_total_too_large_422_nothing_saved`, `::test_delete_last_line_zero_totals`, `::test_300_lines_sheet_under_500ms`; FE empty state |
| Contracts | `test_fields.py` (column classification); `test_interface.py`: `get_budget_source_lines` (optional only if included, no alternates, cost/price strings exact), `::test_system_budget_source_same_output_and_wrong_org_404`, `get_estimate_for_proposal` (key allow-list: recursively no `cost`, `unit_cost`, `markup*`, `margin*`, `cost_code*`, `catalog*`, no per-unit price; `::test_include_line_ids_prices_chosen_optional_and_alternate` (exact totals with tax, nothing saved, stored flags unchanged); `::test_include_line_ids_foreign_or_standard_422`), `copy_estimate_contents` copies every `LINE_VALUE_FIELDS` value |

**Risks / open questions:**
- **Size:** this ticket is at the top of M (backend: ten routes and the shared helpers). Splitting would recreate the shared-file problem; keep it whole and put it on the opus developer (money).
- Whole-sheet responses: fine to ~1,000 lines; revisit (delta responses) only if profiling shows it.
- **Decided (human, 2026-12-12):** Equipment and Other cost types are taxable by default, like Material and hand-typed lines; only Labor and Subcontractor default to not taxable (`default_taxable`). Settled by the orchestrator, 2026-12-12.

**Work split and order:** 1) backend-dev (opus): migration, models, `fields.py`, schemas, service and helpers, `totals.py`, router, section, tests. 2) frontend-dev: `make gen-api`; sheet types/actions/queue, `SheetEditor`, rows/cards, `TotalsPanel`, page, finalised slot prop types, tests.

**Parallel build:** with S2-004, S2-011, S2-013. Must merge before S2-007, S2-008, S2-009, S2-010.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (S2-006), built as designed.** Files: `backend/app/modules/estimates/lines/{models,fields,schemas,service,router}.py`, `backend/app/modules/estimates/totals.py` (`refresh_totals` implemented, plus the pure helpers `load_groups_and_lines`, `price_rows`, `pricing_line`, `ordered_lines`), migration `backend/migrations/versions/20261216_e1c508a9d9f3_estimate_lines.py` (down_revision `8a2efd825f33`; creates `estimate_groups` and `estimate_lines` with every Sprint 2 line column: `line_type`, `is_included`, `is_taxable`, `alternate_to`, `cost_type`, `catalog_item_id`), tenancy section `backend/tests/tenancy/sections/estimates_lines.py`, tests in `backend/tests/estimates/lines/`, regenerated `frontend/src/api/schema.d.ts`.

- Every edit: `begin_sheet_edit` (403 without `estimates.manage` + `financials.view`, `lock_estimate_for_update` with Draft and `base_version` checks) -> change rows -> `finish_sheet_edit` (`lock_version += 1`, `refresh_totals`, one `estimate.sheet_changed` audit row with `op`, ids, `changes`, `grand_total [old, new]`, one commit, returns the full sheet). A failure (including `total_too_large`) rolls the request back. A PATCH or rename that changes nothing commits without a version bump or audit row.
- Helpers for S2-007/S2-009/S2-010: `begin_sheet_edit`, `finish_sheet_edit`, `insert_lines` (also validates active cost codes and the 1,000-line limit), `ensure_group`, `validate_line_values`, `copy_estimate_contents` (also refreshes the target's totals; flushes, caller commits), `build_sheet_body`. `SheetEdit` is the handle (`estimate`, `old_grand_total`).
- Interfaces: `get_estimate_sheet`, `get_estimate_for_proposal` (client-safe allow-list schema `ProposalEstimateSnapshot`; permission `financials.view`, or `proposals.view` once that `Perm` exists), `get_budget_source_lines`, `system_get_budget_source_lines`.
- Money: all arithmetic is `pricing.price_estimate`; no rounding or float in this module. Request money/percent/quantity use the strict `MoneyInput`/`PercentInput`/`QuantityInput` (JSON strings only).
- Limits: 100 groups, 1,000 lines per estimate (422 `too_many_groups` / `too_many_lines`). New 422 codes: `invalid_group_order`, `invalid_selection`; 409 `estimate_locked` / `estimate_stale` come from S2-005.

**Deviations (smallest reasonable choices):**
1. Path parameter names are descriptive (`{estimate_id}`, `{group_id}`, `{line_id}`) instead of `{id}`, matching the S2-005 routes; the tenancy registry keys use the same names. The `GET .../sheet` route is registered as the `get` op of resource `estimate_sheet` (not an `ApiAction`), so it runs the standard get isolation test. The move route is a `ScopedRoute` (its body needs a group of the same estimate), proved by `test_move_to_foreign_group_404`; the service-level move is also an isolation action on `estimate_line`.
2. `cost_type` and `catalog_item_id` are not in the public `LineCreate`/`LineUpdate` bodies (hand-typed lines have none); S2-007 sets them through `insert_lines`. The flag fields (`line_type`, `is_included`, `is_taxable`, `alternate_to`) are accepted in create and PATCH as designed.
3. `MoveLineIn.position` is required (design: `int >= 0`); it is clamped to the end of the target group.
4. Group and line routes have no service-level `list`; the sheet is the list (tested through the `get` op of `estimate_sheet`, and the `get` ops of group and line, which read through the sheet).
5. `ProposalEstimateSnapshot.lines[].is_included` is the stored flag; `selected` says whether the line is counted in this snapshot.
6. `backend/tests/test_module_wiring.py::test_refresh_totals_stub_is_a_noop` (S2-001) asserted the stub's no-op; it is replaced by `test_refresh_totals_unknown_estimate_is_not_found` because `refresh_totals` is now real.
7. For the frontend developer: `frontend/src/api/schema.d.ts` is regenerated (new components `EstimateSheetOut`, `SheetLineOut`, `SheetGroupOut`, `LineCreate`, `LineUpdate`, `GroupCreate`, `GroupUpdate`, `ReorderGroupsIn`, `MoveLineIn`, `BaseVersionIn`; operation ids `sheet_get`, `sheet_add_group`, `sheet_reorder_groups`, `sheet_update_group`, `sheet_delete_group`, `sheet_add_line`, `sheet_update_line`, `sheet_delete_line`, `sheet_duplicate_line`, `sheet_move_line`). The diff also carries the S2-002/S2-005 routes that the worktree base had not yet generated. Quantities, money and percents are strings; DELETE routes take `?base_version=`. The frontend slot prop types are left to the frontend developer as agreed.

**Frontend (S2-006), built as designed with these choices.** Files: `frontend/src/features/estimates/sheet/*` (`types.ts`, `actions.ts` with `SheetActions`, `queries.ts` with `useEstimateSheet`, `useEstimateSheetActions.ts`, `sections.ts`, `errors.ts`, `lineFields.ts`, `SheetEditor.tsx`, `GroupSection.tsx` (`GroupHeader`), `LineItem.tsx`, `AddLineDialog.tsx`, `AddGroupDialog.tsx`, `TotalsPanel.tsx`, `testData.ts`), `editor/EstimateEditorBody.tsx` and `editor/readOnlyBanner.ts` (the page keeps the S2-005 header form; slots `VersionBarSlot` and `TemplateActionsSlot` now sit inside the loaded branch), and the finalised slot prop types.

- **Money:** every amount is the server's string, only formatted (`formatMoney`, `formatPercent`, `formatQuantity`); a test spies that `parseFloat` is never called. Fields validate with the S2-001 `moneyInputError`, `percentInputError` and `quantityInputError`.
- **Mutations:** all go through one per-estimate promise queue (`enqueueSheetMutation`). Each sends `base_version` from the cached sheet's `lock_version`, writes the returned sheet into `["org", orgId, "estimates", id, "sheet"]` and the estimate into the detail key, then invalidates `["org", orgId, "estimates"]` for everything else (not the two keys just written). No retries. 409 `estimate_stale` shows the toast with Reload; 409 `estimate_locked` refetches so the page turns read-only; other errors show plain wording (`errors.ts`), field-level messages from 422 details are mapped by code.
- **Finalised slot props:** `LineOptionsSlot {line, editable, onChange(patch)}`, `TaxSettingsSlot {taxRatePct, editable, onChange(value)}`, `TotalsExtrasSlot {totals, taxRatePct}` (rendered before the Grand total row), `CatalogPickerSlot {estimateId, groups, editable}` (in the sheet toolbar), `LineCatalogInfoSlot {estimateId, line, editable}` (via `renderLineExtra`), `VersionBarSlot {estimate}`, `TemplateActionsSlot {estimate}`, `StartFromTemplateSlot {owner}` (passed from `OwnerEstimatesList`, which serves both the lead and project lists).
- **Slot owner API:** `useEnqueueSheetMutation(estimateId)` returns `enqueue(run)`; `run(baseVersion)` must return the full `EstimateSheetOut`. S2-007 and S2-010 use it so their changes share the queue.

**Deviations:**
1. `enqueueSheetMutation` takes `(queryClient, orgId, estimateId, run)` and the hook `useEnqueueSheetMutation(estimateId)` binds them (the design's two-argument form has no way to reach the cache).
2. One `LineItem` component replaces `LineRow` and `LineCard`: a card below `md`, fields side by side in a 6-column grid from `md` (CSS only, no `matchMedia`). The totals panel is a single DOM node (sticky bar plus expand below `md`, side panel from `md`).
3. The global markup stays in the S2-005 header form; `TotalsPanel` shows it read-only (no second input with the same label). `setGlobalMarkup` and `setTaxRate` PATCH the header, then refetch the sheet inside the queue.
4. `LoadStarterSetSlot` is not in this ticket's file list, so its props are unchanged (S2-012 finalises them).
5. The S2-001 test `s2Placeholders.test.tsx` asserted the editor's "Coming soon" body; it now stubs the sheet and asserts the real body.
6. Not checked in a browser (no browser in this session): the 375 px layout is by construction (single column cards, `min-w-0`, 44 px inputs, `[overflow-wrap:anywhere]`) and needs a manual pass.


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Backend, all in Docker from `C:\Code\hb-wt\S2-006`:
- `docker compose run --rm api ruff check . --fix` and `ruff format .`: clean; `ruff check --extend-select RUF100 .`: clean.
- `docker compose run --rm api mypy app`: no issues in 179 source files.
- `docker compose run --rm api pytest` (full suite): 2388 passed, 1 failed (the obsolete S2-001 stub test, replaced afterwards; its replacement and `test_migrations.py`, `test_registry_coverage.py`, `test_registry_sections.py`, `test_module_wiring.py` re-run: 58 passed). The new tests in `backend/tests/estimates/lines/` are 92, plus the tenancy cases for `estimate_sheet`, `estimate_group` and `estimate_line` in `tests/tenancy/test_isolation.py`.
- `alembic upgrade head`, `alembic downgrade -1` (drops `estimate_lines` and `estimate_groups`), `alembic upgrade head`: all succeed; `test_single_head` and `test_upgrade_downgrade_upgrade` pass.
- `docker compose run --rm web npm run gen:api`: `frontend/src/api/schema.d.ts` regenerated.

AC to test mapping (backend):
| AC | Tests (`backend/tests/estimates/lines/`) |
|---|---|
| AC1 | `test_sheet_api.py::test_add_group_and_line_amounts` |
| AC2 | `test_sheet_api.py::test_input_rules` (28 cases), `::test_input_rules_on_update_and_edges`, `::test_edit_delete_duplicate_reorder_move`, `::test_delete_group_removes_lines`, `::test_rename_and_reorder_groups`, `::test_line_flags_are_normalised`, `::test_no_op_patch_does_not_bump_version` |
| AC3 | `::test_custom_markup_survives_global_change`, `::test_clear_markup_inherits` |
| AC4 | `::test_totals_match_engine`, `test_totals.py` (rounding, tax, group totals, `refresh_totals` recompute) |
| AC5 | `test_worked_example.py::test_worked_example` (also checks the stored header totals) |
| AC6 | `test_sheet_api.py::test_archived_code_rejected_on_create`, `::test_archived_code_still_displays`, `::test_group_by_cost_code_default_name` |
| AC7 | `test_concurrency.py::test_two_sessions_serialised`, `::test_stale_base_version_409_nothing_changed`, `::test_edit_and_delete_race_leaves_one_outcome` |
| AC8 | `test_sheet_permissions.py::test_non_draft_409_on_every_mutation` (sent, accepted, superseded; nine routes) |
| AC9 | `test_sheet_permissions.py` (Owner/PM write; Office reads, writes 403; Field/Client/Sub 403 on all ten routes; 401 anonymous) |
| AC10 | `tests/tenancy/sections/estimates_lines.py` (resources `estimate_sheet`, `estimate_group`, `estimate_line`; scoped routes), `test_sheet_api.py::test_foreign_estimate_group_and_cost_code_404`, `::test_move_to_foreign_group_404` |
| AC11 | `test_sheet_audit.py::test_each_op_writes_one_row`, `::test_failed_edit_writes_no_audit_row` |
| AC13 | `test_sheet_api.py::test_add_line_without_group_creates_general`, `::test_qty_zero`, `::test_total_too_large_422_nothing_saved`, `::test_delete_last_line_zero_totals`, `::test_300_lines_sheet_under_500ms`, `::test_limits` |
| Contracts | `test_fields.py`, `test_interface.py` (proposal key allow-list, stored flags, `include_line_ids`, 422 `invalid_selection`, budget source, system budget source, `copy_estimate_contents`, `insert_lines` validation) |

Frontend, in Docker from `C:\Code\hb-wt\S2-006`: `npm run lint` clean, `npm run typecheck` clean, `npm test` 92 files and 934 tests passed (new: `sheet/EstimateSheet.test.tsx` 24 tests, `sheet/sections.test.ts` 1; `s2Placeholders.test.tsx` updated).

| AC | Frontend tests (`frontend/src/features/estimates/sheet/EstimateSheet.test.tsx`) |
|---|---|
| AC1 | "an empty estimate offers Add your first group and a one-tap Add line" (POST body, group null), "validates a new line before sending it" |
| AC2 | "saves a quantity on blur with base_version...", "saves on Enter once", "rejects bad input with a field message and sends nothing", "duplicates, moves and deletes lines through the menu", "asks before deleting a group with lines...", "renames and reorders groups" |
| AC3 | "marks a custom markup...", "Use global sends markup_pct null" |
| AC4, AC5 | "shows the worked example exactly as the server sent it", "does no number parsing for money" |
| AC6 | "adds a group by cost code" |
| AC7 | "serialises edits: the second waits and uses the newer lock_version", "a stale save shows the reload toast and Reload refetches" |
| AC8, AC9 | "a Sent estimate shows a banner and no edit controls", "Office sees the read-only view", "a locked estimate refetches so the page turns read-only" |
| AC12 | "the phone totals bar expands and collapses", "lines use numeric keypads and 44 px fields"; 375 px visual check not done (no browser available) |
| AC13 | empty-state test; "lists optional items and alternates in their own sections"; error state "shows an error with Try again..."; plain-wording test for `total_too_large` |

AC12 visual check at 375 px is still to be done by hand.

---

## Review
*(code-reviewer)*

**Round 1, backend (2026-12-13): APPROVE.** 0 blocking, 7 advisory. Review: [`docs/reviews/S2-006-review-1.md`](../reviews/S2-006-review-1.md). Money goes through `price_estimate` only. The write protocol is lock, bump, one audit row, one commit, with rollback on failure. Tenancy, permissions, the client-safe snapshot allow-list and `include_line_ids` validation, the budget source, the copy contract and the add-only migration were all verified. 107 targeted tests pass. Advisories: model-level 422s point at `body` and not the field (A1); the helpers trust their callers' values (A2); duplicating a line can copy an archived cost code (A3); `group_ids` has no length cap (A4); no composite FK from group to estimate (A5); timing asserts may be flaky (A6); regenerate `schema.d.ts` after rebase (A7). The frontend is reviewed separately.

**Round 1, frontend and backend advisory fixes (2026-12-13): APPROVE.** 0 blocking, 4 advisory. Review: [`docs/reviews/S2-006-review-1-frontend.md`](../reviews/S2-006-review-1-frontend.md). Checked: no float money; `base_version` on every mutation through the per-estimate queue; cache written only from successful responses; stale and locked handling; plain error wording; Office and non-Draft read-only; slot prop types as designed; deviations 1–6 acceptable. Backend A1–A4 are fixed and tested (`test_advisories.py`). Reran: vitest `src/features/estimates` 56 passed, pytest `tests/estimates/lines` 96 passed. Advisories:
- A-F1: the header-form PATCH runs outside the sheet queue, so one user can get a false stale 409.
- A-F2: the add-line dialog can show server message text.
- A-F3: after a stale save the toast and an inline error both show, and the unsaved draft stays in the field.
- A-F4: the manual 375 px check still needs to be recorded in VERIFY.
