# S2-005: Estimates: create, list on a lead or project, and archive

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001 |
| Branch | `ticket/S2-005-estimate-record-and-attachment-to-lead-or-project` |

---

## User story
As a **project manager**, I want **to create an estimate for a lead (before the sale) or for a project, and see the estimates on each**, so that **pricing the job starts where the job already lives**.

## Context
MVP spec M4 and §6: an estimate belongs to a lead **or** a project. Sprint 3 converts a lead to a project and must carry the estimate over, so the owner must be re-pointable from lead to project without copying. The estimate's status (Draft, Sent, Accepted, Superseded) is defined here as a record field; Sprint 3 proposals and Sprint 5 budget read it ("the accepted estimate becomes the original budget"); the transitions are built in S2-009. This ticket delivers the estimate header only (name, owner, status, version number, global markup, tax rate); lines and the editor are S2-006. Estimates are financial and internal: only `estimates.manage` (Owner, Project Manager) creates and edits; `financials.view` (adds Office) reads.

## Acceptance criteria
- [ ] AC1: Given a lead the user can see and a user with `estimates.manage`, when they create an estimate from the lead's Estimates section with a name (required, up to 120 characters, default "Estimate"), then it is saved as **version 1 with status Draft**, owned by that lead, with global markup % (default `0.00`) and tax rate % (default `0.00`), and appears in that lead's Estimates section. The same works from a project's Estimate tab for a project the user can see.
- [ ] AC2: Ownership: an estimate belongs to exactly one lead or exactly one project, never both and never neither (rejected otherwise). A lead or project can have several estimates (for example "Kitchen" and "Bath"); each has its own versions (S2-009).
- [ ] AC3: Re-pointing: an estimates service function moves **all versions of all estimates of a lead to a project** in one transaction (used by Sprint 3's lead-to-project conversion), keeping ids, lines, versions and status; it refuses a project from another organization, and writes an audit-log entry per estimate. After the move the estimates appear on the project and no longer on the lead. A test proves nothing is copied (same ids).
- [ ] AC4: Service interface for later sprints: other modules can list the estimates of a lead or project, read an estimate's header and its totals, and read the **accepted** estimate of a lead or project (none if there is none), through the estimates service, never through its tables.
- [ ] AC5: Lists: a lead's Estimates section and a project's Estimate tab show, per estimate, name, version, status, grand total (2 decimals; `0.00` until lines exist) and last updated, newest first; archived estimates are hidden. Opening one goes to the editor (S2-006).
- [ ] AC6: Header edit: name, global markup % and tax rate % can be edited while the estimate is Draft (percent rules from S2-001: 2 decimals, 0.00 to 999.99); editing a Sent, Accepted or Superseded estimate's header is rejected with a clear message (409). Header changes write an audit-log entry with old and new values.
- [ ] AC7: Archive: a Draft estimate can be archived (soft delete, hidden from lists, never hard-deleted); Sent, Accepted and Superseded estimates cannot be archived.
- [ ] AC8: Permissions: Owner and Project Manager can create, edit and archive. Office can see the lists and open estimates read-only (no create, edit or archive controls; 403 from the API). Field, Client and Sub get 403 on every estimate endpoint and never see the lead section, tab or navigation entry. A project manager sees an estimate only for leads and projects they can see (projects follow S1-008 visibility; unseen ones return 404).
- [ ] AC9: Tenancy: another organization cannot list, read, edit, archive or re-point these estimates (404), and an estimate cannot be attached to a lead or project of another organization (rejected, never saved). The new table is registered with get, list, update and delete isolation tests, and the re-point operation has a scoped-route proof test.
- [ ] AC10: Mobile: at 375 px the lists render as cards with name, status and total, 44 px tap targets, and the create dialog is a single column.
- [ ] AC11: Empty states: a lead or project with no estimates shows "No estimates yet" and, for Owner and Project Manager, a "Create estimate" action; Office sees the empty state without the action.

## Out of scope
- Lines, groups and the editor (S2-006); status transitions and versions (S2-009); starting from a template (S2-010); organization-wide estimates list (S2-013).
- Lead-to-project conversion itself, proposals and client visibility (Sprint 3).
- Duplicating an estimate other than as a new version.

## Dependencies
- **Depends on:** S2-001; uses S1-003 (lead service: fetch a visible lead) and S1-008 (project service: fetch a visible project).
- **Blocks:** S2-006, S2-009, S2-010, S2-013, S2-014; Sprint 3 conversion.
- **Can be built in parallel with:** S2-002, S2-003, S2-004, S2-011. It owns the estimate header files and the lead and project estimate lists.

---

## Technical approach
*(cto-architect)*

Ownership: `docs/architecture/sprint2-estimates-layout.md`. Owns `backend/app/modules/estimates/header/*`, `tests/tenancy/sections/estimates_core.py`, `backend/tests/estimates/header/`, `frontend/src/features/estimates/owner/*` (except `owner/slots/`), `frontend/src/features/estimates/header/*`, and `features/estimates/editor/EstimateEditorPage.tsx` **until S2-006 takes it over**. This ticket also defines the version columns (S2-009) and stored totals (S2-006) so no parallel ticket alters `estimates`.

**Data / migrations:** one add-only migration `…_estimates`.

`estimates` (one row **per version**; versions of the same estimate share `chain_id`)
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `chain_id` | UUID NOT NULL FK `estimates.id` (v1's own id; all versions point to it) |
| `version` | `smallint NOT NULL default 1`, CHECK `version BETWEEN 1 AND 999` |
| `is_latest` | `bool NOT NULL default true` |
| `name` | `varchar(120) NOT NULL`, CHECK `name <> ''` |
| `lead_id` | UUID NULL FK `leads.id` |
| `project_id` | UUID NULL FK `projects.id` |
| `origin_lead_id` | UUID NULL FK `leads.id` (set when moved from a lead to a project) |
| `status` | `varchar(20) NOT NULL default 'draft'`, CHECK in (`draft`,`sent`,`accepted`,`superseded`) |
| `global_markup_pct`, `tax_rate_pct` | `NUMERIC(5,2) NOT NULL default 0`, CHECK `BETWEEN 0 AND 999.99` |
| `cost_total`, `markup_total`, `price_subtotal`, `tax_total`, `grand_total` | `NUMERIC(14,2) NOT NULL default 0` (written only by `estimates.totals.refresh_totals`, S2-006) |
| `line_count` | `int NOT NULL default 0` |
| `lock_version` | `int NOT NULL default 1` (optimistic concurrency) |
| `source_template_id` | UUID NULL (no FK: templates arrive in parallel in S2-010 and are never hard-deleted) |
| `sent_at`, `accepted_at`, `superseded_at`, `status_changed_at` | `timestamptz NULL` (written by S2-009) |
| `status_changed_by_user_id` | UUID NULL FK `users.id` |
| `created_by_user_id`, `updated_by_user_id` | UUID NULL FK `users.id` |
| `created_at`, `updated_at`, `deleted_at` | timestamps; `deleted_at` = archived |
| `search_text` | generated STORED `lower(name)` |

Constraints and indexes: CHECK `num_nonnulls(lead_id, project_id) = 1` (AC2); `uq_estimates_chain_version (chain_id, version)`; `uq_estimates_chain_latest (chain_id) WHERE is_latest`; `uq_estimates_chain_accepted (chain_id) WHERE status = 'accepted'`; `ix_estimates_org_lead (organization_id, lead_id) WHERE deleted_at IS NULL`; `ix_estimates_org_project (organization_id, project_id) WHERE deleted_at IS NULL`; `ix_estimates_org_latest_updated (organization_id, updated_at DESC, id) WHERE is_latest AND deleted_at IS NULL` (S2-013); GIN `(search_text gin_trgm_ops)`.

Archive is per chain: setting `deleted_at` on every row of the chain (only possible while the chain is a single Draft v1, see below).

**Backend** (`estimates/header/`, tag `estimates`, function names prefixed `estimates_`).

*Schemas*
- `EstimateCreate{name: str 1..120 strip = "Estimate", lead_id: UUID | None, project_id: UUID | None}`; model validator: exactly one of `lead_id`/`project_id` → else 422 `owner_required`, field `body.lead_id`.
- `EstimateHeaderUpdate{name?: str 1..120, global_markup_pct?: PercentInput, tax_rate_pct?: PercentInput, base_version: int | None = None}`.
- `EstimateOwnerOut{type: OwnerType, id: UUID, name: str, archived: bool}` (lead title or project name, from `leads.service.get_lead_refs` / `projects.service.get_project_refs`).
- `EstimateOut{id, chain_id, version, is_latest, name, owner: EstimateOwnerOut, origin_lead_id, status, global_markup_pct: Percent, tax_rate_pct: Percent, cost_total, markup_total, price_subtotal, tax_total, grand_total: Money, line_count, lock_version, editable: bool, source_template_id, sent_at, accepted_at, superseded_at, created_at, created_by: PersonRef | None, updated_at, updated_by: PersonRef | None}`. `editable = status == draft and not archived and ctx.has(ESTIMATES_MANAGE)`.
- `EstimateSummaryOut{id, chain_id, name, version, status, grand_total: Money, line_count: int, updated_at}` (`line_count` from the stored column, used by Sprint 3's proposal picker).

*Service* (reads: `ctx.require(FINANCIALS_VIEW)`; writes: `ctx.require(ESTIMATES_MANAGE)` and `ctx.require(FINANCIALS_VIEW)`, wrapped as `_require_write(ctx)`):
```python
async def create_estimate(db, ctx, data: EstimateCreate, *, source_template_id: UUID | None = None, commit: bool = True) -> EstimateOut
async def get_estimate(db, ctx, estimate_id: UUID) -> EstimateOut
async def update_estimate_header(db, ctx, estimate_id: UUID, data: EstimateHeaderUpdate) -> EstimateOut
async def archive_estimate(db, ctx, estimate_id: UUID, *, base_version: int | None = None) -> None
# interface for Sprint 3 / Sprint 5 (AC3, AC4)
async def list_estimates_for_parent(db, ctx, *, lead_id: UUID | None = None, project_id: UUID | None = None) -> list[EstimateSummaryOut]
async def get_accepted_estimates(db, ctx, *, lead_id: UUID | None = None, project_id: UUID | None = None) -> list[EstimateOut]
async def attach_lead_estimates_to_project(db, ctx, *, lead_id: UUID, project_id: UUID, commit: bool = True) -> list[UUID]
async def system_attach_lead_estimates_to_project(db, *, organization_id: UUID, lead_id: UUID, project_id: UUID,
                                                  actor_user_id: UUID | None = None, commit: bool = True) -> list[UUID]
# same-module helpers for S2-006, S2-007, S2-009, S2-010, S2-013
def visible_estimates_clause(ctx) -> ColumnElement[bool]
    # Estimate.organization_id == ctx.org AND (Estimate.lead_id IS NOT NULL OR Estimate.project_id IN visible_project_ids_select(ctx, include_archived=True))
async def lock_estimate_for_update(db, ctx, estimate_id: UUID, *, base_version: int | None, require_draft: bool) -> Estimate
    # SELECT … FOR UPDATE with visible_estimates_clause and deleted_at IS NULL; missing → NotFoundError;
    # require_draft and status != draft → ConflictError "estimate_locked" ("This estimate is <status> and can't be changed");
    # base_version not None and != lock_version → ConflictError "estimate_stale" ("This estimate changed, reload to continue")
async def to_estimate_out(db, ctx, rows: Sequence[Estimate]) -> list[EstimateOut]   # one get_lead_refs + one get_project_refs + one get_display_names call
```
- **Defaults are read in one place:** `create_estimate` is the single place where a new estimate's `global_markup_pct` and `tax_rate_pct` defaults are set (`0.00` / `0.00` in Sprint 2). Sprint 6 (S6-001 stores org default tax rate and markup in org settings; S6-015) will edit this function to read them through an `orgs.service` getter; no other code path sets defaults. Template starts (S2-010) use the template's own values.
- **Create (AC1, AC2):** owner validated first: `leads.service.require_active_lead(db, ctx, lead_id)` or `projects.service.require_visible_project(db, ctx, project_id)` (foreign/archived/invisible → 404, nothing saved). Insert with `id = uuid7()`, `chain_id = id`, `version = 1`, `status = draft`, percents `0.00`, totals zero; audit `estimate.created {name, owner_type, owner_id, source_template_id}`. `commit=False` for S2-010 start-from-template and S2-013.
- **Header update (AC6):** `lock_estimate_for_update(require_draft=True)`; apply changed fields; if a percent changed call `estimates.totals.refresh_totals(db, organization_id=…, estimate_id=…)` (no-op until S2-006); `lock_version += 1`; audit `estimate.updated {changes: {field: [old, new]}, grand_total: [old, new]}` (strings); commit. Non-draft → 409.
- **Archive (AC7):** lock; allowed only if the chain has exactly one row and it is Draft (i.e. a Draft v1). A Draft v2+ means earlier versions were sent → 409 `estimate_not_archivable` "Earlier versions of this estimate were sent, so it can't be archived". Sent/Accepted/Superseded → same 409. Sets `deleted_at`; audit `estimate.archived`. Never hard-deleted.
- **Lists (AC5):** `list_estimates_for_parent`: exactly one of the two ids (else `ValueError`); the parent is checked (`require_active_lead` is too strict for archived leads, so leads use `get_lead_refs` presence; projects `get_project_refs` presence → else `NotFoundError`); rows `is_latest AND deleted_at IS NULL`, ordered `updated_at DESC, id DESC`. No pagination (bounded per owner; cap 200).
- **Accepted (AC4):** `get_accepted_estimates` = `status = 'accepted' AND deleted_at IS NULL` for the owner (several chains may each have one).
- **Attach / re-point (AC3):** `attach_lead_estimates_to_project` → `_require_write`, `require_active_lead`-like check allowing Won leads (`get_lead_refs`), `require_visible_project`; then `_attach(...)`. `system_attach…` checks `leads.service.system_lead_in_org` and `projects.service.system_project_in_org` (either false → `NotFoundError`). `_attach`: `SELECT … FOR UPDATE` all rows `WHERE organization_id = :org AND lead_id = :lead` (archived included, so nothing is left behind), `UPDATE SET project_id = :project, lead_id = NULL, origin_lead_id = :lead, updated_at = now()`; one audit `estimate.repointed {from_lead_id, to_project_id}` per chain; returns the moved row ids. **Idempotent**: a second call finds no rows and returns `[]`. IDs, versions, lines and status are untouched (nothing copied).

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `GET /api/v1/leads/{lead_id}/estimates` | | 200 `list[EstimateSummaryOut]` | `FINANCIALS_VIEW` |
| `GET /api/v1/projects/{project_id}/estimates` | | 200 `list[EstimateSummaryOut]` | `FINANCIALS_VIEW` |
| `POST /api/v1/estimates` | `EstimateCreate` | 201 `EstimateOut` | `ESTIMATES_MANAGE` |
| `GET /api/v1/estimates/{id}` | | 200 `EstimateOut` | `FINANCIALS_VIEW` |
| `PATCH /api/v1/estimates/{id}` | `EstimateHeaderUpdate` | 200 `EstimateOut`; 409 | `ESTIMATES_MANAGE` |
| `DELETE /api/v1/estimates/{id}` | query `base_version?` | 204; 409 | `ESTIMATES_MANAGE` |

No HTTP route for re-pointing (Sprint 3 calls the service inside its conversion transaction).

**Frontend**
- `features/estimates/header/queries.ts`: `estimateQuery(id)` key `["org", orgId, "estimates", id]`; `ownerEstimatesQuery({leadId}|{projectId})` key `["org", orgId, "estimates", "owner", owner]`; mutations `useCreateEstimate`, `useUpdateEstimateHeader` (always sends `base_version` from the cached `lock_version`), `useArchiveEstimate`; all invalidate `["org", orgId, "estimates"]`.
- `features/estimates/owner/OwnerEstimatesList.tsx` (`{owner: {type: "lead" | "project"; id: string}}`): rows at `md+`, cards below (name, `v{n}`, status chip, `formatMoney(grand_total)`, relative "updated"), each a link to `/estimates/$estimateId` (`min-h-11`). Header actions for `estimates.manage`: "Create estimate" (opens `CreateEstimateDialog`) and `<StartFromTemplateSlot owner={owner} />` (stub until S2-010). Empty state (AC11): "No estimates yet" with the actions only for `estimates.manage`.
- `CreateEstimateDialog.tsx` (RHF + Zod; single column, full-screen Sheet below `md`): name defaulting to "Estimate"; on success navigates to the editor. Exported for S2-013's "New estimate".
- `LeadEstimatesSlot.tsx` (replaces the S2-001 placeholder): section "Estimates" with `OwnerEstimatesList` for the lead (still hidden without `ESTIMATES_AREA`).
- `ProjectEstimatesTab.tsx` (replaces placeholder): `OwnerEstimatesList` for the project.
- `EstimateEditorPage.tsx` (S2-001 frame; this ticket fills the header area only, S2-006 later owns the page): heading with name, owner link (lead → `/leads/$leadId`, project → `/projects/$projectId/estimate`), status chip, `EstimateHeaderForm` (name, global markup `PercentInput`; read-only text when not `editable`), "Archive" (confirm) for Draft v1 with `estimates.manage`. Slots in the frame stay as rendered by S2-001. Tax rate input is **not** placed here (S2-008 owns `TaxSettingsSlot`).
- Server errors: 409 `estimate_stale` shows a toast "This estimate changed, reload to continue" with a "Reload" action (refetch).

**Security and tenancy:**
- Org only from `TenantContext`; every query uses `visible_estimates_clause(ctx)` (org + project visibility through the projects service, never a join on project tables); foreign, archived or invisible estimates → 404.
- Owner validation through the leads/projects services (AC9: foreign lead/project → 404, never saved). The DB CHECK enforces exactly one owner.
- Writes need `estimates.manage` **and** `financials.view`; reads `financials.view` (Office read-only, Field/Client/Sub 403). Estimates are internal: no portal route.
- `system_attach…` takes `organization_id` from the caller's server-side record (Sprint 3's proposal/lead), never from request input; it is the only system function here.
- Financial changes (header percents, archive, re-point) write `audit_log`; estimates are never hard-deleted.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/header/`):
| AC | Tests |
|---|---|
| AC1 | `test_estimates_api.py::test_create_on_lead_is_v1_draft_defaults`, `::test_create_on_project`, `::test_name_default_and_120` |
| AC2 | `::test_owner_exactly_one` (none or both → 422); DB-level `::test_check_constraint` (direct insert with both fails); `::test_several_estimates_per_owner` |
| AC3 | `test_attach.py::test_moves_all_versions_same_ids` (two chains, one with v1+v2 rows inserted via factory; ids unchanged, `lead_id` NULL, `origin_lead_id` set, line rows untouched once S2-006 exists via row count), `::test_idempotent_second_call_empty`, `::test_foreign_project_404`, `::test_audit_per_chain`, `::test_system_variant_checks_org`, `::test_commit_false_rolls_back` |
| AC4 | `test_estimates_interface.py`: `list_estimates_for_parent`, `get_estimate`, `get_accepted_estimates` (none → `[]`; one accepted row set by factory → returned) |
| AC5 | `::test_owner_lists_latest_newest_first_hides_archived` (API, totals `"0.00"`, `line_count` present) |
| AC6 | `::test_header_update_draft_only` (409 on sent row from factory), `::test_percent_rules` (`"999.99"` ok; `"1000"`, `"1.234"`, JSON number 422), `::test_header_audit_old_new`, `::test_stale_base_version_409` |
| AC7 | `::test_archive_draft_v1`, `::test_archive_sent_409`, `::test_archive_draft_v2_409`, `::test_archived_row_kept` |
| AC8 | `test_estimates_permissions.py`: Owner/PM all; Office reads 200, writes 403; Field/Client/Sub 403 on all six routes; a ctx with view_assigned only (custom) gets 404 on an unassigned project's estimate |
| AC9 | section `estimates_core.py`: resource `estimate` (table `estimates`; `create` returns `RecordRef(id, {"lead_id": …})`; api `list="GET /api/v1/leads/{lead_id}/estimates"`, `get`, `update=("PATCH /api/v1/estimates/{id}", lambda: {"name": "Changed"})`, `delete`; service get/list/update/delete); resource `estimate_by_project` (same table, list `GET /api/v1/projects/{project_id}/estimates`); `ScopedRoute("POST /api/v1/estimates", proof="tests/estimates/header/test_estimates_api.py::test_create_on_foreign_lead_or_project_404")`; `ServiceOps.actions` for `attach_lead_estimates_to_project` with proof `tests/estimates/header/test_attach.py::test_foreign_project_404` (A's ctx with B's lead → nothing moved, B unchanged) |
| AC10, AC11 | FE `OwnerEstimatesList.test.tsx` (cards below md, 44 px, empty state with/without action for Office), `CreateEstimateDialog.test.tsx`, `LeadEstimatesSlot.test.tsx`, `EstimateEditorPage.test.tsx` (header read-only for Office; stale toast); manual 375 px check |

**Risks / open questions:**
- **Decided (human, 2026-12-12):** only a Draft v1 can be archived (AC7 read strictly); a Draft v2+ cannot, because earlier versions were sent. Settled by the orchestrator, 2026-12-12.
- Lead estimates are visible to every `financials.view` holder (Office included) even though Office can't open leads; S2-013 AC3 asks for this.

**Work split and order:** 1) backend-dev: migration, model, schemas, service (incl. lock helper, visibility clause, attach), router, section, tests. 2) frontend-dev: `make gen-api`; header queries, owner list, create dialog, lead slot, project tab, editor header area, tests.

**Parallel build:** with S2-002, S2-003, S2-004, S2-011. Blocks S2-006, S2-009, S2-010, S2-013.

---

## Build notes
*(backend-dev / frontend-dev)*
**Backend (backend-dev, 2026-12-13)**
- Migration `20261215_a2b4c6d8e0f1_estimates.py` (down_revision `e5f1a2b3c4d6`, the head at build time; the orchestrator re-points it at merge). Add-only: table `estimates` with every column, CHECK, unique and partial index from the design; `alembic check` clean, downgrade drops the table.
- `estimates/header/{models,schemas,service,router}.py`: six routes, service functions and helpers as designed (`visible_estimates_clause`, `lock_estimate_for_update`, `to_estimate_out`, `attach_lead_estimates_to_project`, `system_attach_lead_estimates_to_project`, `list_estimates_for_parent`, `get_accepted_estimates`, `get_estimate`). Error codes `estimate_locked`, `estimate_stale`, `estimate_not_archivable` (409) and `owner_required` (422, `body.lead_id`).
- Tenancy section `tests/tenancy/sections/estimates_core.py` (resources `estimate`, `estimate_by_project`, scoped route proof, attach action). API client regenerated (`frontend/src/api/schema.d.ts`).
- Deviations: (1) the "exactly one owner" rule is checked in the service (422 `owner_required`, field `body.lead_id`) instead of a schema model validator, so service callers get it too. (2) `base_version` is strict positive int up to 2^31-1 (422 otherwise). (3) A header edit that changes nothing writes no audit row and does not bump `lock_version`. (4) Archiving also bumps `lock_version`. (5) Attach lets archived and Won leads through (`get_lead_refs` presence); archived estimate rows move too.
- For frontend: editor path `/estimates/{id}` returns `editable`, `lock_version` (send as `base_version`), 409 codes above; `owner.type` is `lead` or `project`.

**Frontend (frontend-dev, 2026-12-13)**
- `features/estimates/header/`: `queries.ts` (estimate, owner list, create, header update, archive; update and archive always send `base_version` from the cached `lock_version`; a 409 `estimate_stale` shows a toast "This estimate changed, reload to continue" with a Reload action that refetches; `estimateErrorMessage` maps `estimate_locked`, `estimate_not_archivable`, 403 and 404 to plain wording), `schema.ts` (name 1..120, percent via `percentInputSchema`), `EstimateHeaderForm` (name and global markup; read-only text when `editable` is false; sends changed fields only), `ArchiveEstimateButton` (confirm dialog), `EstimateStatusChip`, `testData.ts`.
- `owner/OwnerEstimatesList` (loading, error with Try again, empty "No estimates yet", cards below `md` and aligned rows from `md`, 44 px links, create actions only with `estimates.manage`), `CreateEstimateDialog` (name defaults to "Estimate", full screen below `md`, opens the editor on success), `LeadEstimatesSlot`, `ProjectEstimatesTab`.
- `editor/EstimateEditorPage`: heading with the estimate name, owner link (lead or project), version, status chip, header form and Archive (editable Draft v1 with `estimates.manage`). Body, totals and slots untouched. Tax rate is not placed here (S2-008).
- Deviations: `StartFromTemplateSlot` is rendered without the `owner` prop because its S2-001 stub type is `Record<string, never>`; S2-010 adds the prop and passes it. Updated three S2-001/S1-003 tests that asserted the old placeholders (`s2Placeholders.test.tsx` editor frame, `projectFrame.test.tsx` Estimate tab, `LeadDetail.test.tsx` Estimates section) and gave `LeadDetail.test.tsx` a default empty estimates list. 375 px layout is by classes only: not checked in a browser.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
- Docker: `ruff check .` and `ruff format .` clean; `mypy app` clean; `alembic upgrade head`, `downgrade -1`, `upgrade head` ok; `alembic check` no drift.
- Full `pytest` before the final fixes: 2146 passed, 5 failed (all in my new tests and the tenancy route registration, fixed), 1 setup error in `tests/contacts/test_contacts_api.py` (unrelated flake). Final run of `tests/estimates tests/tenancy tests/contacts/test_contacts_api.py tests/test_migrations.py tests/test_module_wiring.py`: 338 passed.
- AC1 -> `test_estimates_api.py::test_create_on_lead_is_v1_draft_defaults`, `::test_create_on_project`, `::test_name_default_and_120`. AC2 -> `::test_owner_exactly_one`, `::test_check_constraint`, `::test_several_estimates_per_owner`. AC3 -> `test_attach.py` (all). AC4 -> `test_estimates_interface.py`. AC5 -> `::test_owner_lists_latest_newest_first_hides_archived`, `::test_list_unknown_parent_404`. AC6 -> `::test_header_update_draft_only`, `::test_percent_rules`, `::test_header_audit_old_new`, `::test_stale_base_version_409`, `::test_service_percent_change_calls_totals`, `test_estimates_concurrency.py`. AC7 -> `::test_archive_draft_v1`, `::test_archive_sent_409`, `::test_archive_draft_v2_409`, `::test_archived_row_kept`. AC8 -> `test_estimates_permissions.py`. AC9 -> `::test_other_org_gets_404_everywhere`, `::test_create_on_foreign_lead_or_project_404`, tenancy `estimate*` resources. AC10, AC11 -> frontend.
- Frontend (Docker): `npm run lint` clean, `npm run typecheck` clean, `npm test` 890 tests: the last full run had only the 4 `LeadDetail.test.tsx` failures (old placeholder text, unstubbed estimates list), fixed and re-run (estimates 33 passed, `LeadDetail.test.tsx` 18 passed, `projectFrame.test.tsx` and `s2Placeholders.test.tsx` passed). A first full run under load showed unrelated timing failures (for example `PhotosView`) that did not recur.
- AC1 -> `OwnerEstimatesList.test.tsx` "defaults the name to Estimate, posts the project owner and opens the editor", `LeadEstimatesSlot.test.tsx`. AC5 -> `OwnerEstimatesList.test.tsx` (name, version, status, total, updated, links). AC6 -> `EstimateEditorPage.test.tsx` (changed fields and `base_version`, markup validation, stale toast with Reload, locked wording, read-only for sent and Office). AC7 -> `EstimateEditorPage.test.tsx` (archive with `base_version`, refused archive, no Archive on sent). AC8 -> Office read-only and no create controls; no Estimates section without permission (`LeadEstimatesSlot.test.tsx`). AC10 -> 44 px links and single-column full-screen dialog (class assertions; manual 375 px check not done). AC11 -> `OwnerEstimatesList.test.tsx` empty state with and without the action.

---

## Review
*(code-reviewer)*
**Round 1 (code-reviewer, 2026-12-13): APPROVE.** 0 blocking, 8 advisory. See [`docs/reviews/S2-005-review-1.md`](../reviews/S2-005-review-1.md). The tenancy, permission, money, locking, attach and audit checks hold, and `tests/estimates/header` passes again in Docker (41 passed). Worth deciding before S2-006: whether estimates on archived projects should stay editable (A1), and the `base_version` fallback when the cache is missing (A2). Before the merge: the manual 375 px check (A8).
