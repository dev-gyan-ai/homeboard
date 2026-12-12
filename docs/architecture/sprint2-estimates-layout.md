# Sprint 2: Catalog, estimates and starter packs, module layout and file ownership

*cto-architect, 2026-12-12. Applies to S2-001 .. S2-014. Builds on the S1-001 contract (module registry, tenancy sections, `RecordRef`/`ScopedRoute`/`ApiAction`, `core/money.MoneyInput`, `core/pagination`, `RequirePermission`, `lib/money.ts`, merge rules for generated files and Alembic heads).*

The goal: after S2-001, S2-005 and S2-006 have merged, S2-007, S2-008, S2-009, S2-010, S2-012 and S2-013 can be built in parallel without two branches editing the same file. S2-001 lays down every shared file and every slot; S2-005 and S2-006 own the estimate header and the sheet (groups, lines, totals) and expose same-module helpers the later tickets call instead of editing.

## Build order (waves)

| Wave | Tickets (parallel inside a wave) | Needs merged |
|---|---|---|
| 0 | S2-001 | Sprint 1 |
| 1 | S2-002, S2-003, S2-005, S2-011 (content; its total test waits for S2-003) | S2-001 |
| 2 | S2-004 (needs S2-002), S2-006 (needs S2-002, S2-003, S2-005), S2-013 (needs S2-005) | wave 1 as listed |
| 3 | S2-007 (needs S2-004, S2-006), S2-008, S2-009, S2-010 (need S2-006) | wave 2 |
| 4 | S2-012 (needs S2-002, S2-004, S2-010, S2-011) | S2-010 |
| 5 | S2-014 | all |

## Backend

```
backend/app/core/numbers.py            # S2-001 (new core file): PercentInput, Percent, QuantityInput, Quantity, round_half_up, PERCENT_SQL, QUANTITY_SQL
backend/app/core/seed_origin.py        # S2-001: SeedOrigin(pack_id, pack_version) dataclass, audit_metadata()
backend/app/modules/registry.py        # S2-001 adds catalog, estimates, seeding routers + tags (frozen again after)
backend/app/models_registry.py         # S2-001 adds the three module models aggregators (frozen again after)
backend/app/modules/leads/service.py   # S2-001 appends get_lead_refs, require_active_lead, search_lead_ids, system_lead_in_org
backend/app/modules/projects/service.py# S2-001 appends get_project_refs, search_project_ids, visible_project_ids_select, system_project_in_org

backend/app/modules/catalog/           # tag "catalog"; all paths start with /catalog/...
  __init__.py  jobs.py                 # S2-001
  enums.py                             # S2-001 (frozen): CostType StrEnum (labor, material, subcontractor, equipment, other)
  models.py                            # S2-001 aggregator (frozen): imports cost_codes.models, items.models
  router.py                            # S2-001 (frozen): APIRouter(tags=["catalog"]) including cost_codes.router, items.router
  cost_codes/{__init__,models,schemas,service,router,sorting}.py   # stubs by S2-001 -> S2-002
  items/{__init__,models,schemas,service,router}.py                # stubs by S2-001 -> S2-004

backend/app/modules/estimates/         # tag "estimates"
  __init__.py  jobs.py                 # S2-001
  enums.py                             # S2-001 (frozen): EstimateStatus, LineType, OwnerType
  models.py                            # S2-001 aggregator (frozen): imports header, lines, versions, templates models
  router.py                            # S2-001 (frozen): includes header, lines, catalog_lines, versions, templates, listing routers
  totals.py                            # S2-001 stub `refresh_totals(...) -> None` (no-op) -> S2-006 implements
  pricing.py  pricing_schemas.py       # S2-003 (new files; pure engine + EstimateTotalsOut/GroupTotalsOut)
  header/{__init__,models,schemas,service,router}.py         # stubs by S2-001 -> S2-005
  lines/{__init__,models,schemas,service,router,fields}.py   # stubs by S2-001 -> S2-006
  catalog_lines/{__init__,schemas,service,router}.py         # stubs by S2-001 -> S2-007
  versions/{__init__,models,schemas,service,router}.py       # stubs by S2-001 -> S2-009
  templates/{__init__,models,schemas,service,router}.py      # stubs by S2-001 -> S2-010
  listing/{__init__,schemas,service,router}.py               # stubs by S2-001 -> S2-013

backend/app/modules/seeding/           # tag "seeding"
  __init__.py  jobs.py                 # S2-001
  models.py  router.py                 # stubs by S2-001 -> S2-012
  service.py  schemas.py               # S2-012 (new)
  packs/                               # S2-011 (new): __init__.py (PackId, PACKS, get_pack), schema.py,
                                       #   home_builder.py, remodeler.py, specialty.py, expected_totals.json, released_keys.json
```

Rules (in addition to S1):
- **Same module, shared models.** Sub-packages of one module may import each other's models and same-module helpers (e.g. `catalog.items` joins `CostCode`; `estimates.versions` uses `Estimate`). They never edit each other's files. Across modules: services only.
- **No FK to a table another parallel ticket creates.** `estimate_lines.catalog_item_id` and `estimates.source_template_id` are plain UUID columns (validated in services; catalog items and templates are never hard-deleted).
- **Every estimate write** goes through `estimates.header.service.lock_estimate_for_update` (S2-005; `SELECT … FOR UPDATE`, draft and `lock_version` checks) and ends by bumping `lock_version`, calling `estimates.totals.refresh_totals`, writing `audit_log`, then one commit. S2-006 wraps this as `lines.service.begin_sheet_edit` / `finish_sheet_edit` for S2-007.
- **Optimistic concurrency:** mutation bodies carry `base_version: int | None` (DELETE: query param). The app always sends it (frontend test), service callers may omit it. Mismatch gives 409 `estimate_stale`. Kept optional so the tenancy harness can call routes without knowing versions.
- **Line columns are complete in S2-006.** All line fields used in Sprint 2 (`line_type`, `is_included`, `is_taxable`, `alternate_to`, `cost_type`, `catalog_item_id`) are created by S2-006's migration, so S2-007 and S2-008 add no line columns. `lines/fields.py` (`LINE_VALUE_FIELDS`, `GROUP_VALUE_FIELDS`) is the copy contract used by versions (S2-009) and templates (S2-010).
- **Audit actions:** `cost_code.{created,updated,archived,restored}`, `catalog_item.{created,updated,archived,restored}`, `estimate.{created,updated,archived,repointed,sheet_changed,status_changed,version_created}`, `estimate_template.{created,updated,sheet_changed,archived,started}`, `starter_pack.applied`. Decimal values in metadata are strings. Records created by seeding carry `metadata.source = "starter_pack"` plus pack id and version (`SeedOrigin.audit_metadata()`).

Tenancy sections (S2-001 creates each as an empty file exporting the four standard names; each later ticket owns one):
`catalog_cost_codes.py` (S2-002), `catalog_items.py` (S2-004), `estimates_core.py` (S2-005), `estimates_lines.py` (S2-006), `estimates_catalog_lines.py` (S2-007), `estimates_versions.py` (S2-009), `estimates_templates.py` (S2-010), `estimates_listing.py` (S2-013), `seeding.py` (S2-012). S2-008 adds no route, so no section.

## Frontend

```
src/app/nav.ts                                  # S2-001 adds Catalog, Estimates (frozen again)
src/features/projects/frame/projectTabs.ts      # S2-001 adds optional anyOf + Estimate tab
src/features/projects/frame/ProjectFrame.tsx    # S2-001: filters tabs by anyOf
src/features/leads/LeadDetail.tsx               # S2-001: renders <LeadEstimatesSlot leadId/>
src/lib/numbers.ts                              # S2-001: formatPercent, formatQuantity, formatMoneyDelta, percentInputSchema, quantityInputSchema
src/components/inputs/{DecimalInput,MoneyInput,PercentInput,QuantityInput}.tsx   # S2-001

src/features/catalog/CatalogSubNav.tsx          # S2-001 (Cost codes · Items · Starter sets)
src/features/catalog/cost-codes/CostCodesPage.tsx   # S2-001 placeholder -> S2-002 (+ CostCodePicker, tree, form)
src/features/catalog/items/ItemsPage.tsx        # S2-001 placeholder -> S2-004
src/features/seeding/StarterSetsPage.tsx        # S2-001 placeholder -> S2-012
src/features/seeding/LoadStarterSetSlot.tsx     # S2-001 stub (null) -> S2-012; rendered in empty states by S2-002, S2-004, S2-007, S2-010

src/features/estimates/EstimatesSubNav.tsx      # S2-001 (Estimates · Templates)
src/features/estimates/list/EstimatesListPage.tsx         # S2-001 placeholder -> S2-013
src/features/estimates/header/*                           # S2-005 (queries, EstimateHeaderForm)
src/features/estimates/owner/LeadEstimatesSlot.tsx        # S2-001 placeholder section -> S2-005 (+ OwnerEstimatesList, CreateEstimateDialog)
src/features/estimates/owner/ProjectEstimatesTab.tsx      # S2-001 placeholder -> S2-005
src/features/estimates/owner/slots/StartFromTemplateSlot.tsx  # S2-001 stub -> S2-010
src/features/estimates/editor/EstimateEditorPage.tsx      # S2-001 frame -> S2-005 (header form) -> S2-006 (editor)
src/features/estimates/editor/slots/CatalogPickerSlot.tsx     # stub -> S2-007
src/features/estimates/editor/slots/LineCatalogInfoSlot.tsx   # stub -> S2-007
src/features/estimates/editor/slots/VersionBarSlot.tsx        # stub -> S2-009
src/features/estimates/editor/slots/TemplateActionsSlot.tsx   # stub -> S2-010
src/features/estimates/sheet/slots/LineOptionsSlot.tsx        # stub -> S2-008 (generic: estimates and templates)
src/features/estimates/sheet/slots/TaxSettingsSlot.tsx        # stub -> S2-008
src/features/estimates/sheet/slots/TotalsExtrasSlot.tsx       # stub -> S2-008
src/features/estimates/sheet/*                  # S2-006: SheetEditor, TotalsPanel, actions.ts (SheetActions), useEstimateSheetActions
src/features/estimates/templates/TemplatesPage.tsx, TemplateEditorPage.tsx   # S2-001 placeholders -> S2-010
src/features/estimates/catalog-picker/*         # S2-007 (CatalogPickerSheet reusable by S5-010 change orders)
src/features/estimates/versions/*               # S2-009

src/routes/_builder/catalog/{index,cost-codes,items,starter-sets}.tsx                 # S2-001 (thin; never edited later)
src/routes/_builder/estimates/{index,$estimateId}.tsx, templates/{index,$templateId}.tsx   # S2-001
src/routes/_builder/projects/$projectId/estimate.tsx                                  # S2-001
```

- **Slot prop contracts:** S2-001 creates the slot stubs with provisional props; **S2-006 finalises their prop types** (still returning `null`) because it defines the sheet types, and it merges before any slot owner starts. After S2-006, each slot file belongs only to its owner.
- **No floating-point money in the browser.** All totals, line amounts, deltas and price hints come from the server as strings. The browser only validates and formats strings (`lib/money.ts`, `lib/numbers.ts`). No decimal library is added. Playwright (S2-014) uses a small BigInt helper for expected values.
- Query keys: `["org", orgId, "catalog", "cost-codes", …]`, `["org", orgId, "catalog", "items", …]`, `["org", orgId, "estimates", …]`, `["org", orgId, "estimate-templates", …]`, `["org", orgId, "starter-packs", …]`. Estimate mutations update the sheet cache from the response and invalidate `["org", orgId, "estimates"]`.

## Interfaces for later sprints

All take `db: AsyncSession` first and `ctx: TenantContext` second unless marked `system_`. Each is delivered and tested by the ticket in brackets.

**Sprint 3 (proposals, lead → project conversion)**

| Need (S3 draft) | Provided by | Function |
|---|---|---|
| (a) list estimates of a lead or project | S2-005 | `header.service.list_estimates_for_parent` |
| (b) client-safe proposal snapshot | S2-006 | `lines.service.get_estimate_for_proposal` |
| (c) status transitions | S2-009 | `versions.service.mark_sent / mark_accepted / reopen_as_draft / create_new_version` (+ `system_mark_sent / system_mark_accepted / system_reopen_as_draft`), tolerant where noted |
| (d) system move of a lead's estimates to a project, idempotent | S2-005 | `header.service.system_attach_lead_estimates_to_project` (ctx variant `attach_lead_estimates_to_project`) |

```python
# app/modules/estimates/header/service.py  [S2-005]
async def list_estimates_for_parent(db, ctx, *, lead_id: UUID | None = None, project_id: UUID | None = None) -> list[EstimateSummaryOut]   # exactly one of the two; latest version per chain, not archived
    # EstimateSummaryOut{id, chain_id, name, version, status, grand_total, line_count, updated_at}
async def get_estimate(db, ctx, estimate_id: UUID) -> EstimateOut
async def get_accepted_estimates(db, ctx, *, lead_id: UUID | None = None, project_id: UUID | None = None) -> list[EstimateOut]
async def attach_lead_estimates_to_project(db, ctx, *, lead_id: UUID, project_id: UUID, commit: bool = True) -> list[UUID]
async def system_attach_lead_estimates_to_project(db, *, organization_id: UUID, lead_id: UUID, project_id: UUID,
                                                  actor_user_id: UUID | None = None, commit: bool = True) -> list[UUID]
    # moves every version of every estimate of the lead (ids kept, origin_lead_id set); idempotent: a second call moves nothing and returns [];
    # lead and project must both belong to organization_id (checked through leads/projects system_* helpers from S2-001), else NotFoundError
# app/modules/estimates/lines/service.py  [S2-006]
async def get_estimate_sheet(db, ctx, estimate_id: UUID) -> EstimateSheetOut            # internal (costs, markup, margin)
async def get_estimate_for_proposal(db, ctx, estimate_id: UUID, *, include_line_ids: Collection[UUID] | None = None) -> ProposalEstimateSnapshot
    # client-safe: estimate id/name/version/status/line_count, tax_rate_pct, groups (name, price of counted lines),
    # lines (description, quantity, unit, price, line_type, is_included, selected, is_taxable, alternate_to),
    # totals (price_subtotal, allowance_subtotal, optional_total, alternates_total, taxable_subtotal, tax, grand_total), all 2-decimal strings.
    # include_line_ids: the client's chosen optional/alternate lines are priced as counted in the snapshot totals (nothing saved);
    #   None = stored flags; ids that aren't optional/alternate lines of this estimate -> 422 "invalid_selection".
    # NO cost, unit_cost, markup, markup_pct, margin, cost_code or catalog fields (test asserts the key set).
    # Decision: NO per-line sell unit price (price/quantity would need its own rounding and not multiply back); quantity, unit, line price only.
    # Permission: FINANCIALS_VIEW or PROPOSALS_VIEW (when Sprint 3 defines it).
async def get_budget_source_lines(db, ctx, estimate_id: UUID) -> BudgetSource
async def system_get_budget_source_lines(db, *, organization_id: UUID, estimate_id: UUID) -> BudgetSource   # no ctx; automatic conversion
# app/modules/estimates/versions/service.py  [S2-009]
async def mark_sent(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut          # already Sent → no-op
async def mark_accepted(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut
async def reopen_as_draft(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> TransitionResult
    # never raises for "not Sent" or "newer version exists": outcome reopened | already_draft | not_sent | newer_version_exists
async def create_new_version(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut
async def system_mark_sent(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = True) -> TransitionResult      # already Sent → already_in_state
async def system_mark_accepted(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = True) -> TransitionResult  # Superseded → superseded, Accepted → already_accepted (no raise); Draft → 409
async def system_reopen_as_draft(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = False) -> TransitionResult  # public decline; tolerant
# TransitionResult(outcome: TransitionOutcome, estimate_id, status)
async def list_status_history(db, ctx, estimate_id: UUID) -> list[EstimateStatusChangeOut]
# app/modules/estimates/templates/service.py  [S2-010]
async def start_estimate_from_template(db, ctx, template_id: UUID, *, lead_id: UUID | None = None, project_id: UUID | None = None, name: str | None = None, commit: bool = True) -> EstimateOut
```

**Sprint 5 (budget from the accepted estimate, change-order lines)**
```python
# app/modules/estimates/pricing.py  [S2-003]  (pure, no DB, no ctx)
def line_price(quantity: Decimal, unit_cost: Decimal, markup_pct: Decimal) -> LineAmounts      # LineAmounts(cost, markup, price)
def price_estimate(lines: Sequence[PricingLine], settings: PricingSettings) -> PricingResult
class PricingError(BusinessRuleError)
# app/modules/estimates/lines/service.py  [S2-006]
async def get_budget_source_lines(db, ctx, estimate_id: UUID) -> BudgetSource   # counted lines only (optional only if included; no alternates)
async def system_get_budget_source_lines(db, *, organization_id: UUID, estimate_id: UUID) -> BudgetSource   # no user context (automatic conversion)
# BudgetSourceLine{line_id (stable), group_id, group_name, group_position, position, cost_code_id, description, line_type,
#                  is_allowance, quantity, unit, unit_cost, cost, markup, price}; also used by S6 invoices from estimate lines
# app/modules/catalog/cost_codes/service.py  [S2-002]
async def list_cost_codes(db, ctx, *, include_archived: bool = False) -> list[CostCodeOut]
async def require_active_cost_codes(db, ctx, ids: Collection[UUID]) -> dict[UUID, CostCodeRef]
async def get_cost_code_refs(db, ctx, ids: Collection[UUID]) -> dict[UUID, CostCodeRef]   # always includes archived codes
# CostCodeRef{id, code, name, parent_id: UUID | None, archived: bool}
# app/modules/catalog/items/service.py  [S2-004]
async def search_items(db, ctx, f: ItemFilters, *, cursor: str | None = None, limit: int = 50) -> CatalogItemPage
async def get_item_snapshots(db, ctx, ids: Collection[UUID]) -> dict[UUID, CatalogItemSnapshot]
```
Frontend reuse for change orders: `components/inputs/*`, `lib/numbers.ts`, `features/catalog/cost-codes/CostCodePicker.tsx` (S2-002, props `{value: string | null; onChange(id: string | null): void; label: string; allowEmpty?: boolean; excludeIds?: ReadonlySet<string>; topLevelOnly?: boolean}`), and `features/estimates/catalog-picker/CatalogPickerSheet.tsx` (S2-007), whose props are:
```ts
type CatalogPickerSheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  groups: ReadonlyArray<{ id: string; name: string }>;   // pass [] for change orders (no groups): the group picker is hidden
  allowNewGroup?: boolean;                               // default true; change orders pass false
  confirmLabel?: (count: number) => string;              // default n => `Add ${n} items`
  onConfirm: (selection: {
    groupId: string | null;
    newGroupName: string | null;
    items: ReadonlyArray<{ catalogItemId: string; quantity: string }>;   // quantity is a QuantityInput string, never a number
  }) => Promise<void>;                                   // the caller posts to its own endpoint; the sheet stays open and shows the error if it rejects
};
```
The sheet only reads `GET /api/v1/catalog/items` (active items) and never computes prices.

**Sprint 6 (onboarding wizard, invoices from estimate lines)**
```python
# app/modules/seeding/service.py  [S2-012]
async def apply_pack_for_new_organization(db, ctx, *, business_type: PackId, commit: bool = True) -> PackApplyResult
async def apply_starter_pack(db, ctx, pack_id: PackId, *, commit: bool = True) -> PackApplyResult
def list_starter_packs() -> list[StarterPackOut]
# PackId = StrEnum("home_builder", "remodeler", "specialty") in app/modules/seeding/packs/__init__.py  [S2-011]
```
Invoices from estimate lines (S6-004) use `get_budget_source_lines` (it carries `price`) or, for client-facing text, `get_estimate_for_proposal`.

`apply_*` is idempotent (matched by stable seed keys) and returns counts (`added`/`skipped` per kind). **Sprint 2 defines no organization default tax rate or markup**: a new estimate starts at `0.00` / `0.00` (S2-005 AC1) and templates carry their own. If S6/M1 adds org defaults, `estimates.header.service.create_estimate` is the single place to read them (through an `orgs.service` getter), so no Sprint 2 table changes.

S5 need mapping: (e) `get_budget_source_lines` and `system_get_budget_source_lines` [S2-006], (f) `pricing.line_price` [S2-003], (g) cost-code and item read/search [S2-002, S2-004], with `get_cost_code_refs` returning `parent_id` and archived codes.

**Ref-helper permissions** (S2-001): `leads.service.get_lead_refs / require_active_lead / search_lead_ids` and `projects.service.get_project_refs / search_project_ids` accept `leads.manage`, `financials.view`, or `proposals.view` when Sprint 3 defines it (resolved at import through `_optional_perms`, so no S2 file changes when S3 lands).

**Assumptions settled 2026-12-12 (the human can override):** Equipment and Other cost types are taxable by default (S2-006/S2-008); only a Draft v1 can be archived (S2-005); starter templates have tax rate 0.00 (S2-011).
