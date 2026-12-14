# S2-010: Estimate templates: save as template and start from template

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001, S2-005, S2-006 |
| Branch | `ticket/S2-010-estimate-templates` |

---

## User story
As a **project manager**, I want **to save a finished estimate as a reusable template and start new estimates from templates**, so that **pricing a kitchen, bath or addition takes minutes, not hours**.

## Context
MVP spec M4: estimate templates (save as / start from). Templates are the heart of "start in minutes" and of the sprint demo: a kitchen-remodel estimate built from a template in under 15 minutes. Starter templates per business type arrive through seeding (S2-011, S2-012), which use the service delivered here. Templates are internal pricing data (with costs and markups): Field, Client and Sub never see them.

## Acceptance criteria
- [ ] AC1: Save as template: given an estimate the user can see and a user with `estimates.manage`, when they choose "Save as template" and enter a name (required, up to 120 characters, unique among active templates in the organization, case-insensitive) and an optional description (up to 500), then a template is saved with the estimate's global markup %, tax rate %, groups, and every line field (description, cost code, quantity, unit, unit cost, markup, type, taxable, cost type, source item reference). It never carries owner, status, version, client or lead data. Works from any status, including Accepted.
- [ ] AC2: Template list: the Templates screen shows name, description, number of lines and the grand total of the template computed by the S2-003 rules (2 decimals), sorted by name; it can search by name. Owner and Project Manager can rename, edit the description and archive (soft delete; never hard-deleted) a template. Office can see the list and open a template read-only.
- [ ] AC3: Start from template: given a lead or project the user can see, when they choose "Start from template" and pick one, then a new **v1 Draft estimate** is created on that owner with the template's markup, tax rate, groups and lines copied, named after the template by default (editable). Quantities, prices and flags are copied exactly; the template itself is unchanged. A test enumerates all line-schema fields and fails if one is not copied.
- [ ] AC4: Cost code safety: when a template line's cost code is archived or missing, the line is still created, keeps displaying its code and is flagged "cost code archived" so the user can fix it; starting from a template never fails because of archived codes. Lines never reference another organization's cost codes (a template cannot be started in another organization, 404).
- [ ] AC5: Edit a template's contents: opening a template shows its groups and lines in the same layout as the editor, and Owner and Project Manager can change lines and groups with the same rules and totals as S2-006 and S2-008 (a template has no status or version). Changing a template never changes estimates already started from it.
- [ ] AC6: Service interface: other modules can create a template from structured data and start an estimate from a template for a lead or project, through the estimates service (used by S2-012 seeding and Sprint 3), without touching the tables; creating the same template name twice through the interface is rejected cleanly so seeding can detect it.
- [ ] AC7: Permissions: Owner and Project Manager (`estimates.manage`) can create, edit, archive templates and start from them. Office has read-only access to the list and contents. Field, Client and Sub get 403 on all template endpoints and see no Templates entry.
- [ ] AC8: Tenancy: another organization cannot list, read, edit, archive or start from these templates (404). The new tables are registered with get, list, update and delete isolation tests, and the start-from-template route has a scoped-route proof test.
- [ ] AC9: Audit: creating, editing, archiving a template and starting an estimate from one write audit-log entries (money content).
- [ ] AC10: Mobile: at 375 px the template list is cards with 44 px targets, "Start from template" is a full-screen sheet with search, and the save dialog is a single column. Starting an estimate from a template takes no more than 3 taps after choosing the owner.
- [ ] AC11: Edge cases: saving an empty estimate as a template is allowed (shows `0.00`); an organization with no templates shows "No templates yet. Save an estimate as a template to reuse it" (and, for Owner, a hint toward the starter set once S2-012 exists); a template with 300 lines starts in under 3 seconds; duplicate names are rejected with 422 naming the field.

## Out of scope
- Starter templates content and applying them (S2-011, S2-012); schedule and proposal templates (other sprints); template sharing between organizations or a marketplace; versioning of templates.

## Dependencies
- **Depends on:** S2-001, S2-005 (estimate owner and creation), S2-006 (lines and groups).
- **Blocks:** S2-012, S2-014.
- **Can be built in parallel with:** S2-004, S2-007, S2-008, S2-009, S2-011, S2-013. It owns the templates sub-package, its sub-router, the Templates screens and the template actions slot (and the `StartFromTemplateSlot`). The template editor reuses S2-006's generic `SheetEditor` and S2-008's generic line slots without editing them.

---

## Technical approach
*(cto-architect)*

Ownership: `backend/app/modules/estimates/templates/*`, `tests/tenancy/sections/estimates_templates.py`, `backend/tests/estimates/templates/`, `frontend/src/features/estimates/templates/*`, `editor/slots/TemplateActionsSlot.tsx`, `owner/slots/StartFromTemplateSlot.tsx`.

**Data / migrations:** one add-only migration `…_estimate_templates`.

| Table | Columns | Indexes / constraints |
|---|---|---|
| `estimate_templates` | `id`, `organization_id` FK, `name varchar(120) NOT NULL`, `description varchar(500) NULL`, `global_markup_pct NUMERIC(5,2) NOT NULL default 0`, `tax_rate_pct NUMERIC(5,2) NOT NULL default 0` (CHECK 0..999.99), `line_count int NOT NULL default 0`, `grand_total NUMERIC(14,2) NOT NULL default 0` (stored, refreshed by the engine on every change), `lock_version int NOT NULL default 1`, `seed_key varchar(80) NULL`, `source_estimate_id UUID NULL` (informational, no FK), `created_by_user_id`, `updated_by_user_id`, timestamps, `deleted_at` (archive) | unique `(organization_id, lower(name)) WHERE deleted_at IS NULL` (AC1); unique `(organization_id, seed_key) WHERE seed_key IS NOT NULL`; `ix (organization_id, lower(name), id) WHERE deleted_at IS NULL` |
| `estimate_template_groups` | `id`, `organization_id`, `template_id` FK, `name varchar(120)`, `position int`, `cost_code_id UUID NULL` FK `cost_codes`, timestamps | `ix (organization_id, template_id, position)` |
| `estimate_template_lines` | `id`, `organization_id`, `template_id` FK, `group_id` FK `estimate_template_groups`, `position int`, **every column in `LINE_VALUE_FIELDS` with the same type, nullability and CHECKs as `estimate_lines`** (`description`, `cost_code_id` NULL FK `cost_codes`, `quantity NUMERIC(12,3)`, `unit`, `unit_cost NUMERIC(14,2)`, `markup_pct NUMERIC(5,2) NULL`, `line_type`, `is_included`, `is_taxable`, `alternate_to`, `cost_type`, `catalog_item_id` (no FK)), `created_by_user_id`, `updated_by_user_id`, timestamps | `ix (organization_id, template_id, group_id, position)` |

Template groups and lines are really deleted when edited (the template is not a financial record; templates themselves are only archived).

**Backend** (`estimates/templates/`, tag `estimates`, paths `/estimate-templates…` and `/estimate-template-groups|lines/{id}`, function names prefixed `templates_`). Reuses S2-006 schemas (`GroupCreate`, `GroupUpdate`, `ReorderGroupsIn`, `LineCreate`, `LineUpdate`, `MoveLineIn`, `BaseVersionIn`, `SheetGroupOut`, `SheetLineOut`), `build_sheet_body`, `validate_line_values`, `fields.LINE_VALUE_FIELDS`, and S2-003's engine.

*Schemas*
- `TemplateFromEstimateIn{estimate_id: UUID, name: str 1..120 strip, description: str ≤500 | None}`.
- `TemplateUpdate{name?, description?, global_markup_pct?: PercentInput, tax_rate_pct?: PercentInput, base_version}`.
- `TemplateOut{id, name, description, global_markup_pct: Percent, tax_rate_pct: Percent, line_count, grand_total: Money, lock_version, editable: bool, archived: bool, created_at, updated_at}`; `class TemplatePage(CursorPage[TemplateOut])`.
- `TemplateSheetOut{template: TemplateOut, groups: list[SheetGroupOut], lines: list[SheetLineOut], totals: EstimateTotalsOut}`.
- `StartFromTemplateIn{lead_id: UUID | None, project_id: UUID | None, name: str 1..120 | None}`.
- `TemplateData{name, description, global_markup_pct: Decimal, tax_rate_pct: Decimal, groups: list[TemplateGroupData{name, cost_code_id: UUID | None, lines: list[TemplateLineData]}]}` where `TemplateLineData` has exactly the `LINE_VALUE_FIELDS` (Decimals, not strings: service-level input for seeding).

*Service*
```python
async def list_templates(db, ctx, *, q: str | None, cursor: str | None, limit: int = 50) -> TemplatePage    # FINANCIALS_VIEW; sort lower(name), id
async def get_template(db, ctx, template_id: UUID) -> TemplateOut
async def get_template_sheet(db, ctx, template_id: UUID) -> TemplateSheetOut
async def save_estimate_as_template(db, ctx, data: TemplateFromEstimateIn) -> TemplateOut    # any status, incl. accepted
async def update_template(db, ctx, template_id: UUID, data: TemplateUpdate) -> TemplateSheetOut
async def archive_template(db, ctx, template_id: UUID) -> None
# template contents: mirror S2-006 one for one, all returning TemplateSheetOut:
#   add_group, update_group, delete_group, reorder_groups, add_line, update_line, delete_line, duplicate_line, move_line
# interface (AC6) for S2-012 and Sprint 3
async def create_template_from_data(db, ctx, data: TemplateData, *, seed_key: str | None = None,
                                    origin: SeedOrigin | None = None, commit: bool = True) -> TemplateOut    # raises TemplateNameTakenError (422 "template_name_taken", field "name") before any insert
async def start_estimate_from_template(db, ctx, template_id: UUID, *, lead_id: UUID | None = None, project_id: UUID | None = None,
                                       name: str | None = None, commit: bool = True) -> EstimateOut
async def find_templates_by_seed_keys(db, ctx, keys: Collection[str]) -> dict[str, UUID]   # incl. archived
async def is_template_name_available(db, ctx, name: str) -> bool
```
- **Permissions:** reads `FINANCIALS_VIEW`; writes and start `ESTIMATES_MANAGE` + `FINANCIALS_VIEW`.
- **Save as template (AC1):** estimate read via `visible_estimates_clause` (foreign → 404); name check (pre-check + `IntegrityError` → 422 `template_name_taken`, field `body.name`); copy percents, groups (`GROUP_VALUE_FIELDS`) and lines (`LINE_VALUE_FIELDS`) in bulk; **never** owner, status, version, lead/project or client data (the template tables have no such columns). `grand_total`/`line_count` via `_refresh_template_totals` (engine). Audit `estimate_template.created {source_estimate_id, grand_total}`.
- **Edit contents (AC5):** same rules as S2-006 (validation through `validate_line_values`, normalisation, limits) with template-level `lock_version` (409 `template_stale`), `_refresh_template_totals`, audit `estimate_template.sheet_changed {op, changes, grand_total: [old, new]}`; header edit audit `estimate_template.updated`; archive `estimate_template.archived`. Estimates started earlier are separate rows, so they never change.
- **Start (AC3, AC4):** template loaded in org (archived → 404); `header.service.create_estimate(..., source_template_id=…, commit=False)` (validates the owner: foreign/invisible lead or project → 404); copy groups and lines; **cost code safety**: one `get_cost_code_refs` call; lines whose code is archived keep it (the sheet shows `cost_code.archived = true`, the UI flags "cost code archived"); a code that no longer resolves in this org becomes `NULL` (UI: "No cost code"); never fails because of codes. Then `totals.refresh_totals`, audit `estimate_template.started {template_id, estimate_id}` + S2-005's `estimate.created`, one commit. 300 lines: bulk `insert().values([...])`, well under 3 s.
- **`create_template_from_data` (AC6):** validates cost codes in bulk (must belong to the org; archived allowed so seeding never fails), name availability, inserts template + groups + lines, refreshes totals, audit with `origin.audit_metadata()` when seeded.

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/estimate-templates` | `q`, `cursor`, `limit` | 200 `TemplatePage` | `FINANCIALS_VIEW` |
| `POST /api/v1/estimate-templates/from-estimate` | `TemplateFromEstimateIn` | 201 `TemplateOut` | `ESTIMATES_MANAGE` |
| `GET /api/v1/estimate-templates/{id}` | | 200 `TemplateOut` | `FINANCIALS_VIEW` |
| `GET /api/v1/estimate-templates/{id}/sheet` | | 200 `TemplateSheetOut` | `FINANCIALS_VIEW` |
| `PATCH /api/v1/estimate-templates/{id}` | `TemplateUpdate` | 200 `TemplateSheetOut` | `ESTIMATES_MANAGE` |
| `DELETE /api/v1/estimate-templates/{id}` | | 204 archive | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimate-templates/{id}/start` | `StartFromTemplateIn` | 201 `EstimateOut` | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimate-templates/{id}/groups`, `…/groups/reorder`, `…/lines` | as S2-006 | 200 `TemplateSheetOut` | `ESTIMATES_MANAGE` |
| `PATCH`/`DELETE /api/v1/estimate-template-groups/{id}` | as S2-006 | 200 | `ESTIMATES_MANAGE` |
| `PATCH`/`DELETE /api/v1/estimate-template-lines/{id}`, `POST …/{id}/duplicate`, `POST …/{id}/move` | as S2-006 | 200 | `ESTIMATES_MANAGE` |

**Frontend** (`features/estimates/templates/`):
- `queries.ts`: `templatesInfiniteQuery(q)` key `["org", orgId, "estimate-templates", "list", q]`, `templateSheetQuery(id)` `["org", orgId, "estimate-templates", id, "sheet"]`; `useTemplateSheetActions(templateId): SheetActions` (same serialised-queue pattern as S2-006, its own queue; `setGlobalMarkup`/`setTaxRate` use the template PATCH).
- `TemplatesPage.tsx` (replaces placeholder; keeps `EstimatesSubNav`): search, list (table at `md+`, cards below: name, description, line count, `formatMoney(grand_total)`), row actions Rename/Edit description/Archive for `estimates.manage`. Empty state (AC11): "No templates yet. Save an estimate as a template to reuse it" + `<LoadStarterSetSlot context="templates" />`.
- `TemplateEditorPage.tsx` (replaces placeholder): name/description header, then S2-006's `SheetEditor` with `useTemplateSheetActions` (no catalog toolbar, no version bar); `editable = template.editable`. S2-008's generic `LineOptionsSlot`/`TaxSettingsSlot`/`TotalsExtrasSlot` render automatically inside `SheetEditor`.
- `SaveAsTemplateDialog.tsx` + `editor/slots/TemplateActionsSlot.tsx` (`{estimate}`): "Save as template" button for `estimates.manage` (any status), dialog with name (defaults to the estimate name) and description, single column.
- `StartFromTemplateSheet.tsx` + `owner/slots/StartFromTemplateSlot.tsx` (`{owner}`): "Start from template" button for `estimates.manage`; full-screen sheet below `md` with search and template cards; tapping a card shows a confirm row with the editable name prefilled and a "Create estimate" button (owner already known: tap 1 opens, tap 2 picks, tap 3 creates, AC10); on success navigate to `/estimates/$estimateId`.

**Security and tenancy:** org from `TenantContext` on every template, group and line query (foreign → 404); start validates the owner through S2-005 and the projects/leads services; template lines may reference only this org's cost codes (bulk check; foreign → 404 in user routes, `NotFoundError` in `create_template_from_data`). Field/Client/Sub 403; Office read-only. Template changes and starts are audited (AC9).

**Tests to write (mapped to ACs)** (`backend/tests/estimates/templates/`):
| AC | Tests |
|---|---|
| AC1 | `test_templates_api.py::test_save_as_template_copies_everything` (iterates `LINE_VALUE_FIELDS`), `::test_from_accepted_estimate`, `::test_no_owner_status_version_columns` (template table column set excludes them), `::test_name_unique_case_insensitive_active_only` |
| AC2 | `::test_list_sorted_search_total`; `::test_rename_describe_archive`; `::test_office_read_only` |
| AC3 | `test_start.py::test_start_creates_v1_draft_exact_copy` (every `LINE_VALUE_FIELDS` value, group order, percents, name default and override; template unchanged), `::test_on_project_and_on_lead` |
| AC4 | `::test_archived_cost_code_kept_and_flagged`, `::test_unresolvable_code_becomes_null`, `::test_start_foreign_template_404` |
| AC5 | `test_template_sheet.py`: add/update/delete/duplicate/move/reorder with totals; `::test_template_edit_does_not_change_started_estimates`; `::test_stale_409` |
| AC6 | `test_interface.py::test_create_from_data_and_start`, `::test_duplicate_name_raises_clean_error_no_rows`, `::test_find_by_seed_keys`, `::test_commit_false` |
| AC7 | `test_permissions.py`: Owner/PM all; Office GETs 200, writes 403; Field/Client/Sub 403 on every route |
| AC8 | section `estimates_templates.py`: resources `estimate_template` (list/get/update `{"name": "X"}`/delete + `ApiAction("GET /api/v1/estimate-templates/{id}/sheet")`), `estimate_template_group`, `estimate_template_line` (update/delete/duplicate like S2-006); `ScopedRoute`s: `POST /api/v1/estimate-templates/from-estimate` (proof `::test_save_foreign_estimate_404`), `POST /api/v1/estimate-templates/{id}/start` (proof `test_start.py::test_start_foreign_template_or_owner_404`), the three template content create routes and `…/lines/{id}/move` (proof `test_template_sheet.py::test_foreign_ids_404`) |
| AC9 | `test_template_audit.py`: create, edit, archive, start each write a row |
| AC10 | FE `StartFromTemplateSheet.test.tsx` (three taps; full-screen below md), `SaveAsTemplateDialog.test.tsx`, `TemplatesPage.test.tsx` (cards below md) |
| AC11 | `::test_save_empty_estimate_total_zero`, `::test_start_300_lines_under_3s`, `::test_duplicate_name_422_field`; FE empty state with starter slot |

**Risks / open questions:**
- Template content endpoints duplicate S2-006's route set (nine routes) on separate tables. Chosen over a polymorphic "sheet" table to keep estimates (financial records) and templates (editable content) apart and to keep S2-006 unblocked; the shared schemas and `build_sheet_body` keep the logic in one place.
- Size: M on the upper edge; acceptable.

**Work split and order:** 1) backend-dev: migration, models, schemas, service, router, section, tests. 2) frontend-dev: `make gen-api`; queries, actions hook, pages, dialogs, slots, tests.

---

## Build notes
*(backend-dev / frontend-dev)*
**Backend (backend-dev, 2026-12-13)**

- **Migration** `backend/migrations/versions/20261213_062651eda1ca_estimate_templates.py` (revision `062651eda1ca`, down_revision `e1c508a9d9f3`, add-only; upgrade, downgrade and upgrade again verified): tables `estimate_templates`, `estimate_template_groups`, `estimate_template_lines`, with the unique `(organization_id, lower(name)) WHERE deleted_at IS NULL`, unique `(organization_id, seed_key) WHERE seed_key IS NOT NULL`, the list index and the line CHECKs copied from `estimate_lines`.
- **Files**: `backend/app/modules/estimates/templates/{models,schemas,service,router}.py` (filled), `backend/tests/tenancy/sections/estimates_templates.py`, `backend/tests/estimates/templates/` (new), `frontend/src/api/schema.d.ts` (regenerated).
- **Endpoints** (tag `estimates`, function names `templates_*`): `GET /estimate-templates` (`q`, `cursor`, `limit`), `POST /estimate-templates/from-estimate` (201), `GET|PATCH|DELETE /estimate-templates/{id}` (PATCH returns the sheet, DELETE archives, 204), `GET /estimate-templates/{id}/sheet`, `POST /estimate-templates/{id}/start` (201, `EstimateOut`), `POST /estimate-templates/{id}/groups|groups/reorder|lines`, `PATCH|DELETE /estimate-template-groups/{id}`, `PATCH|DELETE /estimate-template-lines/{id}`, `POST /estimate-template-lines/{id}/duplicate|move`. Content routes return `TemplateSheetOut` (`template`, `groups`, `lines`, `totals`) built by S2-006's `build_sheet_body`.
- **Errors**: 422 `template_name_taken` (field `body.name`), 409 `template_stale` (template `lock_version`), 409 `template_seed_key_taken` (service only), plus S2-006's `too_many_groups`, `too_many_lines`, `invalid_group_order`, `cost_code_archived`.
- **Service interface** (AC6): `create_template_from_data(db, ctx, TemplateData, *, seed_key, origin, commit)`, `start_estimate_from_template(...)`, `find_templates_by_seed_keys`, `is_template_name_available`; `TemplateData/TemplateGroupData/TemplateLineData` are frozen dataclasses (`TemplateLineData` fields are exactly `LINE_VALUE_FIELDS`, tested).
- **Start**: one `create_estimate(commit=False)` plus bulk `insert()` of groups and lines (chunks of 500), one `get_cost_code_refs` call; archived codes are kept (the sheet shows `cost_code.archived`), codes not in the org become NULL; percents copied; `estimate.created` and `estimate_template.started` audit rows; one commit.
- **Deviations / choices**:
  1. Reuses S2-006 private helpers (`_line_values`, `_normalise`, `_text`, `_check_text`, `_renumber`) and `pricing._check_decimal` through the module (`sheet._x`), because S2-006's files are not mine to edit; template rows are passed to `build_sheet_body`, `ordered_lines` and `pricing_line` with `cast(Any, ...)` (they only read attributes both row kinds share).
  2. `create_template_from_data(commit=False)` runs in a savepoint, so a duplicate-name error does not abort the caller's transaction (seeding can detect it and go on). `start_estimate_from_template(commit=False)` rolls back the caller's whole transaction on failure, like `header.create_estimate`.
  3. `DELETE /estimate-templates/{id}` has no `base_version` (archiving is not a content edit). `TemplateOut.archived` is always false on the API (archived templates are 404).
  4. `TemplateUpdate.description` of `null` or empty clears the description.
  5. Seed keys are not shown in any API output.
- **Review round 1 fixes**: A3 start locks the template row (`_load(lock=True)`) and save-as-template takes `FOR SHARE` on the estimate row, so groups and lines are one consistent snapshot (test `test_start.py::test_start_and_save_lock_their_source`); A8 `TemplateOut.archived` is documented in the schema (always false, archived are 404) and the API client regenerated.
- **Frontend note**: `lock_version` of the template is the `base_version` token for every template edit; `editable` is false for Office and for users without `estimates.manage`. Starting needs exactly one of `lead_id` / `project_id`; owner errors are 404 (not yours) or 422 `owner_required`.

**Frontend (frontend-dev, 2026-12-13)**

- **Files**: `frontend/src/features/estimates/templates/` (`queries.ts`, `useTemplateSheetActions.ts` with its own per-template serialised queue and `template_stale` toast, `schema.ts`, `types.ts`, `TemplatesPage.tsx`, `TemplateEditorPage.tsx`, `TemplateHeaderForm.tsx`, `EditTemplateDialog.tsx`, `ArchiveTemplateButton.tsx`, `SaveAsTemplateDialog.tsx`, `StartFromTemplateSheet.tsx`, `testData.ts`, 4 test files), `editor/slots/TemplateActionsSlot.tsx`, `owner/slots/StartFromTemplateSlot.tsx`.
- The template editor reuses S2-006's `SheetEditor` unchanged, with template actions and a `SheetView` built from `TemplateSheetOut`. Edits send the template `lock_version` as `base_version`; `editable` comes from the server (false for Office).
- Start from template: Sheet (full screen below `md`), search, card tap shows the prefilled name and "Create estimate" (3 taps after choosing the owner), then navigates to the new estimate.
- Errors are mapped to plain wording (`template_name_taken` shown on the name field, `template_stale`, 403, 404).
- **Deviations (outside S2-010-owned files, minimal)**: (1) `sheet/LineItem.tsx` (S2-006) now shows "Cost code archived. Choose an active one." when `cost_code.archived` is true, in read-only and editable lines, so AC4 holds in estimates and templates. (2) `s2Placeholders.test.tsx` (S2-001): removed the two template placeholder entries, because those screens are no longer placeholders.
- `LoadStarterSetSlot` is rendered without a `context` prop (the stub's props type is `Record<string, never>`); S2-012 can add it.
- Review round 1 fixes: A6 (server 422 on `body.name` is shown inline under "Estimate name" in `StartFromTemplateSheet`), A7 (`useUpdateTemplateDetails` now lives in `useTemplateSheetActions.ts` and runs through the per-template queue with the current `lock_version`); tests added for both. No frontend use of `TemplateOut.archived` (A8).
- No API gaps found.


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
**Backend (backend-dev, 2026-12-13)**, all in Docker (`docker compose -p hb-s2010 ...`):
- `ruff check --extend-select RUF100 .`: pass. `ruff format --check .`: pass. `mypy app`: pass (179 files). `mypy --explicit-package-bases -p tests.tenancy`: pass (33 files). `npm run format:check` (web): pass.
- `alembic upgrade head`, `downgrade -1`, `upgrade head`: pass (head `062651eda1ca`).
- `pytest` (full backend): 2598 passed, 1 failed. The one failure, `tests/estimates/lines/test_sheet_api.py::test_300_lines_sheet_under_500ms` (S2-006, 0.61 s against 0.5 s), is load-sensitive (six worktrees were running suites on the same machine); it passes alone (re-run: 2 passed together with the 300-line start test). `tests/estimates/templates/`: 49 tests, all pass; tenancy suite passes with the three new resources and six scoped routes.
- `docker compose run --rm web npm run gen:api`: `frontend/src/api/schema.d.ts` regenerated (8 template path entries).

AC to test map (`backend/tests/estimates/templates/` unless noted):

| AC | Tests |
|---|---|
| AC1 | `test_templates_api.py::test_save_as_template_copies_everything`, `::test_from_accepted_estimate`, `::test_no_owner_status_version_columns`, `::test_template_line_columns_mirror_estimate_lines`, `::test_name_unique_case_insensitive_active_only`, `::test_save_input_edge_cases_are_422` |
| AC2 | `::test_list_sorted_search_total`, `::test_list_input_edge_cases_are_422`, `::test_rename_describe_archive`, `test_permissions.py::test_office_reads_but_cannot_write` |
| AC3 | `test_start.py::test_start_creates_v1_draft_exact_copy` (enumerates `LINE_VALUE_FIELDS` and `GROUP_VALUE_FIELDS`), `::test_on_project_and_on_lead`, `::test_start_owner_rules`, `::test_start_archived_template_404` |
| AC4 | `::test_archived_cost_code_kept_and_flagged`, `::test_unresolvable_code_becomes_null`, `::test_start_foreign_template_or_owner_404` |
| AC5 | `test_template_sheet.py::test_add_update_delete_duplicate_move_reorder_with_totals`, `::test_money_rounding_half_up`, `::test_no_op_edits_do_not_bump_version_or_audit`, `::test_template_edit_does_not_change_started_estimates`, `::test_stale_409`, `::test_content_validation_is_422_never_500`, `::test_archived_cost_code_rules`, `::test_group_and_line_limits`; `test_concurrency.py` (two sessions serialised, concurrent adds keep total and positions, rename race) |
| AC6 | `test_interface.py::test_create_from_data_and_start`, `::test_duplicate_name_raises_clean_error_no_rows`, `::test_find_by_seed_keys`, `::test_commit_false`, `::test_invalid_data_is_422_or_404_with_no_rows`, `::test_interface_permissions`, `::test_template_line_data_has_exactly_the_line_value_fields` |
| AC7 | `test_permissions.py` (Owner and PM on every route, Office reads and gets 403 on writes, Field/Client/Sub 403 on every route, unauthenticated) |
| AC8 | `backend/tests/tenancy/sections/estimates_templates.py` (resources `estimate_template`, `estimate_template_group`, `estimate_template_line` with get/list/update/delete; scoped routes `from-estimate` -> `test_save_foreign_estimate_404`, `/start` -> `test_start_foreign_template_or_owner_404`, groups, reorder, lines and line move -> `test_template_sheet.py::test_foreign_ids_404`) |
| AC9 | `test_template_audit.py::test_create_edit_archive_start_each_write_a_row`, `::test_failed_requests_write_no_audit_row`, `test_start.py::test_start_writes_audit_rows` |
| AC10 | frontend ticket part |
| AC11 | `test_templates_api.py::test_save_empty_estimate_total_zero`, `test_start.py::test_start_300_lines_under_3s`, `test_templates_api.py::test_duplicate_name_422_field`; empty-state text is frontend |

**Frontend (frontend-dev, 2026-12-13)**, in Docker (`-p hb-s2010`): `npm run lint`, `typecheck`, `format:check` pass; full `npm test`: 100 files, 991 tests pass.

| AC | Tests (`frontend/src/features/estimates/templates/`) |
|---|---|
| AC1 | `SaveAsTemplateDialog.test.tsx` (name prefilled and posted with description, offered on Accepted, hidden for Office, name required and description max 500, taken name shown on the field) |
| AC2 | `TemplatesPage.test.tsx` (name, description, line count, server total, search `q`, Office has no edit or archive, rename with `base_version`, archive after confirmation) |
| AC3 | `StartFromTemplateSheet.test.tsx` (open, pick, create posts `project_id` and name, editable name, blank name refused, failure wording, Office hidden) |
| AC4 | `TemplateEditorPage.test.tsx` (archived cost code keeps its code and shows "Cost code archived") |
| AC5 | `TemplateEditorPage.test.tsx` (sheet layout without status or version, line save with template `lock_version`, stale toast, header save, Office read-only, not found) |
| AC7 | Office/Office-hidden cases above; route guard is the existing `ESTIMATES_AREA` |
| AC10 | `StartFromTemplateSheet.test.tsx` (three taps, full-screen classes, search), `TemplatesPage.test.tsx` (44 px targets), `SaveAsTemplateDialog.test.tsx` |
| AC11 | `TemplatesPage.test.tsx` (empty state text with the starter slot, error with Try again), taken-name test above |

---

## Review
*(code-reviewer)*

**Round 1 (code-reviewer, 2026-12-13): APPROVE.** 0 blocking, 9 advisory. See [`docs/reviews/S2-010-review-1.md`](../reviews/S2-010-review-1.md). Tenancy, the template write protocol (lock, `template_stale`, audit), copy fidelity both ways (tests iterate `LINE_VALUE_FIELDS`/`GROUP_VALUE_FIELDS`), Decimal money and permissions verified; 435 backend tests (templates, tenancy, lines), ruff, mypy, 97 estimate FE tests, typecheck and lint pass in Docker. Deviation 1 (S2-006 private helpers and `cast(Any, ...)`) accepted for now with a follow-up chore to expose public helpers and row Protocols (A1); deviation 2 (savepoint vs full rollback with `commit=False`) accepted, S2-012 must note that a failed start discards the caller's transaction (A2). Recommended before merge: lock the template in start / the estimate in save so a concurrent edit cannot cause a 500 (A3).
