# S2-001: Sprint 2 module wiring, navigation, slots and shared number inputs

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | Groundwork for M4 |
| Size | S |
| Dependencies | S1-001, S1-003, S1-008 (merged) |
| Branch | `ticket/S2-001-sprint2-module-wiring-and-shared-inputs` |

---

## User story
As a **developer on the Sprint 2 team**, I want **the shared plumbing for the cost catalog, estimates and starter data laid down once**, so that **several developers can build those areas at the same time without editing the same shared files**. As a **builder team member**, I want **to see Catalog and Estimates in the navigation, an Estimate tab on every project and an estimates area on every lead**, so that **the new screens feel like part of one app from the first merge**.

## Context
Sprint 2 ("Estimate", roadmap Phase 1) delivers M4: cost codes, catalog items, the estimate builder, templates, version history and starter data per business type. Like S1-001, this ticket is the **only S2 ticket allowed to edit shared files** (API router list, model registry, tenancy registry sections, navigation, project tabs, the lead detail page, shared input components). Every later S2 ticket adds files only inside its own module, feature folder or slot. It also adds the three number types the sprint needs everywhere (money exists from S1-001; percent and quantity are new). Pure groundwork: it adds navigation and placeholders only. MVP spec M4, §4 (roles), §6.

## Acceptance criteria
- [ ] AC1: Navigation: given a signed-in builder user, when the shell renders, then it shows a **Catalog** entry (visible to roles with `financials.view` or `catalog.manage`) and an **Estimates** entry (visible to roles with `estimates.manage` or `financials.view`). Owner, Project Manager and Office see both; a Field user sees neither. No new permission is introduced: read access to estimates and the catalog uses `financials.view`, writing uses `estimates.manage` (estimates, templates) and `catalog.manage` (cost codes, catalog items).
- [ ] AC2: Placeholders: each new entry opens a placeholder screen with a heading and "Coming soon in this sprint" and no console errors. Catalog has an in-page sub-navigation (Cost codes, Items) and Estimates has one (Estimates, Templates); each sub-page is its own placeholder a later ticket replaces. A user without the permission who opens the address directly sees the standard "not allowed" screen.
- [ ] AC3: Project tab: given a project the user can see, when the project detail frame renders, then an **Estimate** tab appears after Files for roles with `estimates.manage` or `financials.view`, and is absent for Field. The tab is its own placeholder screen. The tab list supports an optional per-tab permission (`anyOf`) without changing the frame for other tabs.
- [ ] AC4: Lead slot: given a lead detail page, when it renders for a role with `estimates.manage` or `financials.view`, then a clearly labelled "Estimates" placeholder section is shown on it, implemented as one component a later ticket replaces; Office users do not currently reach leads (S1-003), so this is exercised for Owner and Project Manager.
- [ ] AC5: Backend packages: given the API starts, then empty module packages for `catalog` (cost codes and catalog items), `estimates` and `seeding` (starter packs) are registered with the API and visible as tags in the OpenAPI document, with their models included in migration discovery. The estimates and seeding packages include empty sub-router and slot files named for the later ticket that fills them (S2-005, S2-006, S2-007, S2-008, S2-009, S2-010, S2-012), so no later ticket edits `main.py`, the module registry or the models registry.
- [ ] AC6: Tenancy registry: later tickets add one section file each (catalog cost codes, catalog items, estimates core, estimate lines, estimate versions, estimate templates, seeding), appended without editing another ticket's section. The registry coverage test still passes with the new empty sections.
- [ ] AC7: Frontend slots: the estimate editor screen frame (heading, back link, a body area and a totals area) exists as placeholders with named slot components for catalog picker (S2-007), line options and tax settings (S2-008), version bar (S2-009) and template actions (S2-010), so those tickets replace one slot file each.
- [ ] AC8: Shared number types, server: a percent input type accepts only a JSON string with at most 2 decimal places between `0` and `999.99`, and a quantity input type accepts only a JSON string with at most 3 decimal places, not negative, at most 9 digits before the decimal point. Numbers, negatives, extra decimals and exponents are rejected with a readable message naming the limit, and nothing is silently rounded. Both return `Decimal`. A shared half-up rounding helper to 2 decimal places exists for money (0.005 becomes 0.01, never banker's rounding). Unit tests cover valid and invalid values and the rounding helper.
- [ ] AC9: Shared number types, browser: a money input, a percent input and a quantity input component exist. Each shows a numeric keypad on a phone, is at least 44 px tall, keeps the value as a string (never a JavaScript float), blocks more decimals than allowed and shows the same messages as the server. Display helpers format percent (`"12.50%"`) and quantity (`"2.500"` trimmed of trailing zeros to a minimum of 0 decimals) from strings without parsing to float. Unit tests cover them.
- [ ] AC10: Mobile: at 375 px the new entries are reachable through the mobile navigation, tap targets are at least 44 px, the project tab bar scrolls inside itself and the page has no horizontal scroll.

## Notes (decided by the human, 2026-12-12)
All recommended answers to this sprint's open product questions are decided; the full list is in [DR-0028](../decisions/0028-sprint2-6-product-decisions.md).
- No new permission is added: `financials.view` (Owner, Project Manager, Office) reads estimates and the catalog; `estimates.manage` (Owner, Project Manager) writes estimates and templates; `catalog.manage` (Owner, Office) writes cost codes and catalog items. Field never sees any of it. Clients and subs never see estimates in the builder app.
- Estimates live in an area of their own plus a project tab and a lead section, not as a separate top-level "Estimating" product.
- Percent fields have 2 decimal places and a maximum of 999.99; quantities have up to 3 decimal places; unit costs and all money have 2 decimal places.

## Out of scope
- Any real cost code, catalog, estimate, template or seeding behavior (S2-002 onward).
- A "view estimates" permission separate from `financials.view`.
- Changing the organization's default markup or tax rate settings (M1 settings, Sprint 6).

## Dependencies
- **Depends on:** S1-001 (module wiring pattern, nav, project frame, money type), S1-003 (lead detail page), S1-008 (project frame header). All of Sprint 1 is expected to be merged.
- **Blocks:** every other S2 ticket. Merge this first.
- **Can be built in parallel with:** nothing in S2; it should land within the first day. (Sprint 3 planning can happen alongside.)

---

## Technical approach
*(cto-architect)*

This ticket is the **Sprint 2 contract**, the S2 counterpart of S1-001. The full ownership map, build waves and the cross-sprint interface list are in `docs/architecture/sprint2-estimates-layout.md`; this section specifies what S2-001 itself builds. S2-001 is the **only S2 ticket allowed to edit files frozen by S1-001** (`app/modules/registry.py`, `models_registry.py`, `nav.ts`, `ProjectFrame.tsx`) and files owned by finished S1 tickets (`projectTabs.ts`, `LeadDetail.tsx`, `leads/service.py`, `projects/service.py`). After it merges those files are frozen again for the sprint.

### Data / migrations
No tables, no migration.

### Backend

**1. Module packages (AC5).** Create `catalog`, `estimates`, `seeding` exactly as in the layout doc. Each sub-package stub has `__init__.py`, `models.py` (docstring only), `schemas.py`/`service.py` (docstring only) and `router.py` with `router = APIRouter(tags=["<module>"])` (no prefix; routes declare full paths). Module-level files:
- `catalog/router.py`, `estimates/router.py`: the module router, which `include_router`s every sub-router **in the order listed in the layout doc** (static paths such as `/estimates/{id}/groups/reorder` never conflict because every route is fully spelled out). `seeding/router.py` is itself the stub S2-012 fills.
- `catalog/models.py`, `estimates/models.py`: aggregators importing each sub-package `models` (`# noqa: F401`). `seeding/models.py` is a stub S2-012 fills.
- `jobs.py` in each module: `JOBS: dict[str, JobSpec] = {}`.
- Enums (frozen, shared by parallel tickets and by S2-011 content):
  ```python
  # catalog/enums.py
  class CostType(StrEnum): LABOR="labor"; MATERIAL="material"; SUBCONTRACTOR="subcontractor"; EQUIPMENT="equipment"; OTHER="other"
  # estimates/enums.py
  class EstimateStatus(StrEnum): DRAFT="draft"; SENT="sent"; ACCEPTED="accepted"; SUPERSEDED="superseded"
  class LineType(StrEnum): STANDARD="standard"; ALLOWANCE="allowance"; OPTIONAL="optional"; ALTERNATE="alternate"
  class OwnerType(StrEnum): LEAD="lead"; PROJECT="project"
  ```
- `estimates/totals.py` stub (owned by S2-006 afterwards):
  ```python
  async def refresh_totals(db: AsyncSession, *, organization_id: UUID, estimate_id: UUID) -> None:
      """Recompute and store the estimate's totals. No-op until S2-006."""
  ```
- `app/modules/registry.py`: add the three module routers to `V1_MODULE_ROUTERS` and tags `catalog` ("Cost codes and catalog items"), `estimates` ("Estimates, versions and templates"), `seeding` ("Starter packs") to `MODULE_TAGS`; merge their `JOBS` into `MODULE_JOBS`. `models_registry.py`: import `app.modules.{catalog,estimates,seeding}.models`. `main.py` is **not** edited (S1-001 made the registry the single list).

**2. Shared number types (AC8): new `app/core/numbers.py`** (new core file; existing `core/*` stay frozen).
```python
def round_half_up(value: Decimal, places: int = 2) -> Decimal      # quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP); rejects non-Decimal with TypeError
PERCENT_SQL = Numeric(5, 2, asdecimal=True)                         # 0.00 .. 999.99
QUANTITY_SQL = Numeric(12, 3, asdecimal=True)                       # 0.000 .. 999,999,999.999
PercentInput   # request-only: JSON string ^\d{1,3}(\.\d{1,2})?$, value <= 999.99, returns Decimal quantized to 0.01 (no rounding: extra decimals are rejected)
QuantityInput  # request-only: JSON string ^\d{1,9}(\.\d{1,3})?$, returns Decimal quantized to 0.001
Percent        # response: Decimal serialized f"{d:.2f}", JSON schema {"type":"string","format":"decimal","pattern":"^\\d{1,7}\\.\\d{2}$"}
               #   (wider than input: a computed markup % on a tiny cost can exceed 999.99, see S2-003)
Quantity       # response: Decimal serialized f"{d:.3f}", pattern ^\d{1,9}\.\d{3}$
```
- Built like S1-001's `MoneyInput` (`BeforeValidator` that accepts only `str`; JSON numbers, ints, floats, negatives, exponents, `+`, whitespace and non-ASCII digits are rejected). Messages (also used verbatim by the browser): percent "Enter a percent like 12.50", "Percent must be between 0 and 999.99", "Use at most 2 decimal places"; quantity "Enter a quantity like 2.5", "Quantity can't be negative", "Use at most 3 decimal places", "Quantity must be less than 1,000,000,000". The money rounding helper for 2 places is `round_half_up(v)` (equivalent to S0-004 `quantize_money`, which stays); the pricing engine (S2-003) uses `round_half_up` only.
- **`app/core/seed_origin.py`**: `@dataclass(frozen=True) class SeedOrigin: pack_id: str; pack_version: int; def audit_metadata(self) -> dict[str, str | int]` (returns `{"source": "starter_pack", "pack_id": …, "pack_version": …}`). Catalog and estimates import functions take `origin: SeedOrigin | None` so seeding never has to be imported by them.

**3. Cross-module read helpers for estimates** (appended to S1 services; each with tests):
```python
# app/modules/leads/service.py
class LeadRef(BaseModel): id: UUID; title: str; status: LeadStatus; archived: bool
async def get_lead_refs(db, ctx, lead_ids: Collection[UUID]) -> dict[UUID, LeadRef]     # ctx.has_any(*_REF_READ_PERMS) else PermissionDeniedError; includes archived; foreign ids absent
async def require_active_lead(db, ctx, lead_id: UUID) -> LeadRef                       # same perms; missing, foreign or archived -> NotFoundError
async def search_lead_ids(db, ctx, q: str, *, limit: int = 500) -> list[UUID]          # same perms; search_text ILIKE (incl. archived, for list search)
async def system_lead_in_org(db, *, organization_id: UUID, lead_id: UUID) -> bool      # system: no ctx (S2-005 system attach)
# app/modules/projects/service.py
async def get_project_refs(db, ctx, project_ids: Collection[UUID]) -> dict[UUID, ProjectRefOut]   # ProjectRefOut{id, name, number, archived}; only projects visible to ctx (visible_projects_clause without the deleted_at filter)
async def search_project_ids(db, ctx, q: str, *, limit: int = 500) -> list[UUID]       # visible incl. archived; search_text ILIKE
def visible_project_ids_select(ctx, *, include_archived: bool = False) -> Select[tuple[UUID]]   # SELECT projects.id WHERE visibility rule; embedded by estimates queries as `project_id IN (…)`
async def system_project_in_org(db, *, organization_id: UUID, project_id: UUID) -> bool  # system: no ctx; archived projects return False
```
Why: Office (`financials.view`, no `leads.manage`) must see lead names on estimate lists (S2-013 AC3); estimates never query leads or projects tables directly (layering).

**Permission set for the ref helpers (`get_lead_refs`, `require_active_lead`, `search_lead_ids`, `get_project_refs`, `search_project_ids`):** each module defines
```python
_REF_READ_PERMS: tuple[Perm, ...] = (Perm.LEADS_MANAGE, Perm.FINANCIALS_VIEW, *_optional_perms("proposals.view"))
def _optional_perms(*values: str) -> tuple[Perm, ...]   # returns the Perm members whose value exists, so this works before and after S3 adds proposals.view
```
and checks `ctx.has_any(*_REF_READ_PERMS)` (projects helpers also keep S1-008's project-visibility rule). So an Office user holding only `proposals.view` (added by Sprint 3's wiring) can read lead and project names; before Sprint 3, `financials.view` or `leads.manage` is accepted. No S3 file is edited by this ticket. Test: `::test_ref_helpers_accept_proposals_view_when_defined` (monkeypatched `Perm` member).

**4. Tenancy sections (AC6).** New empty files under `backend/tests/tenancy/sections/`, each exporting `RESOURCES = []`, `GLOBAL_TABLES = {}`, `GLOBAL_ROUTES = {}`, `SCOPED_ROUTES = []`: `catalog_cost_codes.py`, `catalog_items.py`, `estimates_core.py`, `estimates_lines.py`, `estimates_catalog_lines.py`, `estimates_versions.py`, `estimates_templates.py`, `estimates_listing.py`, `seeding.py`. Owners per the layout doc.

### Frontend

**Permissions constants** (`features/estimates/perms.ts`): `ESTIMATES_AREA = [PERM.estimatesManage, PERM.financialsView] as const`, `CATALOG_AREA = [PERM.financialsView, PERM.catalogManage] as const`.

**Navigation (AC1, AC10).** `nav.ts` adds, after Projects: `{label: "Estimates", to: "/estimates", icon: Calculator, anyOf: ESTIMATES_AREA}`, `{label: "Catalog", to: "/catalog", icon: BookOpen, anyOf: CATALOG_AREA}`. Owner, PM and Office see both (they all hold `financials.view`); Field sees neither.

**Project tab (AC3).** `projectTabs.ts`: `ProjectTab = {label; to; exact?: boolean; anyOf?: readonly Perm[]}`; append `{label: "Estimate", to: "/projects/$projectId/estimate", anyOf: ESTIMATES_AREA}` after Files. `ProjectFrame.tsx` renders only tabs without `anyOf` or whose `anyOf` matches (`hasAnyPermission(current.permissions, anyOf)`, a pure helper added next to `useAnyPermission`). Later sprints append tabs with `anyOf`; nothing else in the frame changes.

**Lead slot (AC4).** `LeadDetail.tsx` renders `<LeadEstimatesSlot leadId={lead.id} />` just above `LeadTimelineSlot`. The stub (`features/estimates/owner/LeadEstimatesSlot.tsx`) returns `null` unless `useAnyPermission(...ESTIMATES_AREA)`; otherwise a `section` with heading "Estimates" and "Coming soon in this sprint". S2-005 replaces the component.

**Routes and placeholders (AC2).** Thin route files (`RequirePermission anyOf` + feature component), never edited later:

| Route file | anyOf | Renders (placeholder here) | Later owner |
|---|---|---|---|
| `_builder/catalog/index.tsx` | CATALOG_AREA | redirect to `/catalog/cost-codes` | — |
| `_builder/catalog/cost-codes.tsx` | CATALOG_AREA | `features/catalog/cost-codes/CostCodesPage.tsx` | S2-002 |
| `_builder/catalog/items.tsx` | CATALOG_AREA | `features/catalog/items/ItemsPage.tsx` | S2-004 |
| `_builder/catalog/starter-sets.tsx` | CATALOG_AREA | `features/seeding/StarterSetsPage.tsx` | S2-012 |
| `_builder/estimates/index.tsx` | ESTIMATES_AREA | `features/estimates/list/EstimatesListPage.tsx` | S2-013 |
| `_builder/estimates/$estimateId.tsx` | ESTIMATES_AREA | `features/estimates/editor/EstimateEditorPage.tsx` (`{estimateId}`) | S2-005, then S2-006 |
| `_builder/estimates/templates/index.tsx` | ESTIMATES_AREA | `features/estimates/templates/TemplatesPage.tsx` | S2-010 |
| `_builder/estimates/templates/$templateId.tsx` | ESTIMATES_AREA | `features/estimates/templates/TemplateEditorPage.tsx` (`{templateId}`) | S2-010 |
| `_builder/projects/$projectId/estimate.tsx` | ESTIMATES_AREA | `features/estimates/owner/ProjectEstimatesTab.tsx` (`{projectId}`) | S2-005 |

- `CatalogSubNav.tsx` (Cost codes · Items · Starter sets) and `EstimatesSubNav.tsx` (Estimates · Templates): rows of links, `min-h-11`, `overflow-x-auto` inside the row, rendered by each placeholder page and kept by the replacing pages.
- `EstimateEditorPage.tsx` frame (AC7): back link ("Back to estimates"), heading, a body `div` and a totals `aside` (sticky bottom bar below `md`), with the slot components rendered in place.
- **Slot stubs (AC7), each returns `null`:** `editor/slots/CatalogPickerSlot.tsx` (S2-007), `editor/slots/LineCatalogInfoSlot.tsx` (S2-007), `editor/slots/VersionBarSlot.tsx` (S2-009), `editor/slots/TemplateActionsSlot.tsx` (S2-010), `sheet/slots/LineOptionsSlot.tsx`, `sheet/slots/TaxSettingsSlot.tsx`, `sheet/slots/TotalsExtrasSlot.tsx` (S2-008), `owner/slots/StartFromTemplateSlot.tsx` (S2-010), `features/seeding/LoadStarterSetSlot.tsx` (S2-012). Props here are provisional (`{estimateId: string}` or `{}`); **S2-006 finalises their prop types** (still returning `null`) before any slot owner starts, as listed in S2-006.

**Number inputs and helpers (AC9).**
- `lib/numbers.ts`: `formatPercent("12.5") -> "12.50%"`, `formatQuantity("2.500") -> "2.5"`, `formatQuantity("3.000") -> "3"`, `formatMoneyDelta("4250.00") -> "+$4,250.00"`, `("-12.30") -> "-$12.30"`, `("0.00") -> "$0.00"` (all string manipulation over `formatMoney`; never `Number()`/`parseFloat` on a value); Zod `percentInputSchema`, `quantityInputSchema` with the server's messages; `moneyInputSchema` stays in `lib/money.ts`.
- `components/inputs/DecimalInput.tsx`: shadcn `Input`, `type="text"`, `inputMode="decimal"`, `autoComplete="off"`, `h-11`; props `{value: string; onChange(v: string); scale: number; maxIntegerDigits: number; label; error?; id?}`. `onChange` accepts the new text only if it matches `^\d{0,maxInt}(\.\d{0,scale})?$` (so a 3rd money decimal or a minus sign can't be typed; pasted invalid text is refused). `MoneyInput` (scale 2, 12 digits), `PercentInput` (scale 2, 3 digits; suffix "%"), `QuantityInput` (scale 3, 9 digits) wrap it. Values stay strings end to end.
- ESLint guard (`frontend/eslint.config.*` is S0 config; adding one `no-restricted-syntax` rule is in scope here): forbid `parseFloat` and `Number(` in `src/features/{catalog,estimates,seeding}/**` so money math can't creep into the browser.

### Security and tenancy
- Every S2 endpoint will use `require_permission` / `require_any_permission` **and** `ctx.require`/`has_any` in services (S1 rule). Read: `financials.view` (catalog read also `catalog.manage`); write: `estimates.manage` (estimates, templates), `catalog.manage` (cost codes, items), `org.manage` (starter packs).
- New leads/projects helpers are tenant-scoped by `ctx.organization_id`; `get_project_refs` and `visible_project_ids_select` reuse S1-008's visibility rule, so a PM (or a future restricted role) never learns of projects they can't see. The two `system_*_in_org` helpers take an explicit `organization_id` and return only a boolean.
- Placeholders hide by permission in the UI only; the server enforces.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | FE `NavLinks.test.tsx` (extended): Owner, PM, Office see Estimates and Catalog; Field sees neither |
| AC2 | FE `s2Placeholders.test.tsx`: each route in the table renders its heading and "Coming soon in this sprint" and its sub-nav; Field on `/catalog/items`, `/estimates`, `/estimates/templates` gets `NotAllowedPage`; `/catalog` redirects to `/catalog/cost-codes` |
| AC3 | FE `projectFrame.test.tsx` (extended): Owner sees Overview, Files, Estimate in order; Field sees Overview, Files; a tab without `anyOf` is always shown |
| AC4 | FE `LeadDetail.test.tsx` (extended): Owner and PM see the "Estimates" section; with permissions lacking both perms it is absent |
| AC5 | `tests/test_module_wiring.py` (extended): OpenAPI tags include `catalog`, `estimates`, `seeding`; `models_registry` imports the three aggregators; `MODULE_JOBS` still unique |
| AC6 | existing `tests/tenancy/test_registry_coverage.py` passes with the nine empty sections; `test_registry_sections.py` discovers them |
| AC8 | `tests/core/test_numbers.py`: percent `"0"`, `"12.5"`, `"999.99"` OK; `12.5` (JSON number), `"-1"`, `"1000"`, `"12.345"`, `"1e2"`, `" 5"` rejected with the messages; quantity `"2.5"`, `"0"`, `"999999999.999"` OK; `"1.0001"`, `"-0.5"`, `"1000000000"`, JSON `2` rejected; `round_half_up`: `0.005 -> 0.01`, `0.015 -> 0.02`, `0.025 -> 0.03`, `2.675 -> 2.68`, `-1.005 -> -1.01`, `round_half_up(1.5)` (float) raises `TypeError`; `Percent`/`Quantity` serialize `"12.50"`, `"2.500"`; `SeedOrigin.audit_metadata()` shape |
| helpers | `tests/leads/test_lead_refs.py` (Office ctx reads refs; Field ctx denied; foreign ids absent; archived flagged; `require_active_lead` 404 on archived/foreign; `system_lead_in_org`); `tests/projects/test_project_refs.py` (visibility with a Field-only custom ctx; archived flagged; `visible_project_ids_select` used in a query; `system_project_in_org`) |
| AC9 | FE `numbers.test.ts` (format helpers incl. trimming, deltas, no float: a spy on `Number.parseFloat` stays uncalled); `DecimalInput.test.tsx` (`inputMode="decimal"`, `h-11`, third decimal refused, minus refused, value is a string, schema messages match the server's) |
| AC10 | FE nav and tab bar at 375 px (`min-h-11`, `overflow-x-auto` on the tab row only); manual 375 px check recorded |

### Interfaces for later sprints
The exact functions Sprint 3 (proposals, lead-to-project conversion), Sprint 5 (budget, change-order lines) and Sprint 6 (onboarding, invoices) call are listed, with signatures and the S2 ticket that delivers each, in `docs/architecture/sprint2-estimates-layout.md` § "Interfaces for later sprints". Each delivering ticket repeats its functions in its own design and tests them.

### Risks and open questions
1. **Slot props are finalised by S2-006** (it defines the sheet types). This is a deliberate one-time hand-off; after S2-006 merges, slot files belong only to their owners.
2. `financials.view` doubles as "read estimates". If the human later wants Office not to see margins, that needs a new permission (out of scope, noted by PM).
3. The `no-restricted-syntax` lint rule may flag legitimate non-money parsing (e.g. pagination limits); scope it to the three feature folders only.

### Work split and order
1. backend-dev: packages, enums, stubs, `registry.py`, `models_registry.py`, `core/numbers.py`, `core/seed_origin.py`, leads/projects helpers, empty tenancy sections, tests. `make gen-api`-ready (only tags change).
2. frontend-dev: `make gen-api`; perms constants, nav, project tab `anyOf`, lead slot, routes and placeholders, sub-navs, editor frame and slot stubs, `lib/numbers.ts`, input components, lint rule, tests.
3. **Parallel:** none. Merge first (day 1).

---

## Build notes
*(backend-dev / frontend-dev)*
**Backend (backend-dev, 2026-12-13)**
- New packages `catalog` (cost_codes, items), `estimates` (header, lines, catalog_lines, versions, templates, listing) and `seeding` as laid out in `docs/architecture/sprint2-estimates-layout.md`: stub sub-packages, module routers including sub-routers in the layout order, `jobs.py` (empty `JOBS`), `enums.py` (CostType; EstimateStatus, LineType, OwnerType), model aggregators, `estimates/totals.py::refresh_totals` no-op. Registered in `modules/registry.py` (routers, tags, jobs) and `models_registry.py`; `main.py` untouched.
- `app/core/numbers.py` (`round_half_up`, `PercentInput`, `QuantityInput`, `Percent`, `Quantity`, `PERCENT_SQL`, `QUANTITY_SQL`) and `app/core/seed_origin.py` (`SeedOrigin`).
- `leads/service.py`: `LeadRef`, `get_lead_refs`, `require_active_lead`, `search_lead_ids`, `system_lead_in_org`. `projects/service.py`: `get_project_refs`, `search_project_ids`, `visible_project_ids_select`, `system_project_in_org` (visibility rule refactored into `_visibility_clause`; `visible_projects_clause` behaves as before); `ProjectRefOut` added to `projects/schemas.py`. Both modules define `_optional_perms` and `_REF_READ_PERMS`.
- Nine empty tenancy section files under `backend/tests/tenancy/sections/`.
- Decisions: `system_lead_in_org` counts archived leads (org check only; the design says archived returns False only for projects). `round_half_up` also turns negative zero into `0`. Percent input out-of-range messages are used for negatives too (design lists only one percent range message). No migration. OpenAPI changes are tags only, so `npm run gen:api` left `schema.d.ts` unchanged.


**Frontend (frontend-dev, 2026-12-13)**
- `features/estimates/perms.ts` (`ESTIMATES_AREA`, `CATALOG_AREA`); `nav.ts` adds Estimates and Catalog; `projectTabs.ts` gets optional `anyOf` and the Estimate tab, `ProjectFrame.tsx` filters tabs with `hasAnyPermission`; `LeadDetail.tsx` renders `LeadEstimatesSlot` above the timeline.
- Nine thin routes under `routes/_builder/{catalog,estimates}` and `projects/$projectId/estimate.tsx` (`RequirePermission`); `/catalog` redirects to `/catalog/cost-codes`. Placeholder pages, `CatalogSubNav`, `EstimatesSubNav`, the editor frame and all slot stubs as in the design (slot props provisional `{estimateId}` or `{}`).
- `lib/numbers.ts` (format helpers, `NUMBER_MESSAGES` copied verbatim from `backend/app/core/numbers.py`, Zod schemas) and `components/inputs/{DecimalInput,MoneyInput,PercentInput,QuantityInput}.tsx`. Inputs validate on blur and refuse bad text while typing or pasting.
- ESLint `no-restricted-syntax` forbids `parseFloat`, `Number(` and `Number.parseFloat` in `src/features/{catalog,estimates,seeding}`.
- Deviations: `PERM` keys are upper-case (`PERM.ESTIMATES_MANAGE`); the editor placeholder uses `EmptyState` instead of `PlaceholderPage`. 375 px was not checked in a browser (classes asserted in tests: `min-h-11`, `overflow-x-auto` on the tab rows only).


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
- `docker compose run --rm api ruff check .` and `ruff format --check .`: clean (361 files). `mypy app`: clean.
- Full `pytest -q`: 2090 passed, 3 failed on the first run (bugs in my new tests: TenantContext is a slots dataclass, a search term that matched nothing); fixed, then re-ran `tests/projects/test_project_refs.py`, `tests/leads/test_lead_refs.py`, `tests/core/test_numbers.py`, `tests/test_module_wiring.py`, `tests/tenancy`: 298 passed.
- AC5 -> `tests/test_module_wiring.py` (tags, routers, models registry, S2 package layout, jobs, enums, totals stub). AC6 -> `tests/tenancy` (registry coverage and section discovery pass with the nine empty sections). AC8 -> `tests/core/test_numbers.py` (valid/invalid values, messages, half-up rounding, serialization, real route 422, `SeedOrigin`). Helpers -> `tests/leads/test_lead_refs.py`, `tests/projects/test_project_refs.py` (including `::test_ref_helpers_accept_proposals_view_when_defined`).

- Frontend: `npm run lint`, `npm run typecheck` clean; `npm test` 85 files, 870 tests passed.
- AC1 -> `NavLinks.test.tsx` (Owner, PM, Office see Estimates and Catalog; Field neither; order and addresses). AC2, AC7 -> `features/estimates/s2Placeholders.test.tsx` (headings, Coming soon, sub-navs, editor frame, redirect, Field gets not-allowed). AC3 -> `projectFrame.test.tsx` (tab order per role, direct-open denial, tabs without `anyOf` always shown). AC4 -> `LeadDetail.test.tsx` (Owner and PM see Estimates; absent without both perms). AC9 -> `lib/numbers.test.ts` (formats, trimming, deltas, no `parseFloat`/`Number` calls, server messages) and `components/inputs/DecimalInput.test.tsx` (keypad, `h-11`, refused decimals and minus, string values, blur messages). AC10 -> class assertions above; manual 375 px check pending.


---

## Review
*(code-reviewer)*
**Round 1 (code-reviewer, 2026-12-13): CHANGES REQUESTED.** 1 blocking, 5 advisory. See [S2-001-review-1.md](../reviews/S2-001-review-1.md).
- B1: the `Percent`/`Quantity` (and `*Input`) serializers in `core/numbers.py` format with `f"{d:.2f}"`, which uses banker's rounding (`Decimal("0.125")` gives `"0.12"`). Serialize through `round_half_up`, decide how negative values fit the response pattern, and add tests.

**Round 2 (code-reviewer, 2026-12-13): APPROVE.** B1 is resolved: the serializers round half-up and refuse negative values, and both are tested. No blocking findings. New advisory A6: the browser's leading-zero messages in `lib/numbers.ts` no longer match the server's. A2 to A5 stay open as advisory, and the AC10 manual 375 px check is still pending. See [S2-001-review-2.md](../reviews/S2-001-review-2.md).
