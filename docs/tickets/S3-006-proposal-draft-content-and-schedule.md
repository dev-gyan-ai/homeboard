# S3-006: Proposals: draft from an estimate, content and payment schedule

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals |
| Size | L |
| Dependencies | S3-001, S3-002, S1-003, S1-008, S2 estimates interface |
| Branch | `ticket/S3-006-proposal-draft-content-and-schedule` |

---

## User story
As a **project manager**, I want **to turn an estimate into a proposal, choose how much detail the client sees, fill it from my template and set payments that add up to the price**, so that **a proposal is ready to send in minutes without exposing my costs and margins**.

## Context
MVP spec M5: generate from an estimate; detail level (line items, groups only, total only); rich-text sections and payment schedule from templates; `Proposal(estimate_id, content_json, status, ...)` in section 6. Mission principle 5: budgets and margins are never exposed to clients. The proposal holds a **frozen, client-safe copy** of the estimate so later estimate edits cannot change what a client signs. The payment schedule later drives milestone invoices (M12, Sprint 6), so amounts must add up exactly. Money is `NUMERIC(14,2)`. Full review applies (money, financial documents).

**S2 interface needed (architect reconciles names):** `estimates.service.list_estimates_for_parent` (id, name, version, status, total for a lead or project) and `estimates.service.get_estimate_for_proposal(estimate_id)` returning **sell prices only**: groups, lines (description, quantity, unit, sell unit price, sell total), optional, alternate and allowance flags, group totals, tax rate and amount, grand total, all 2-decimal strings, **never cost, markup or margin**.

## Acceptance criteria
- [ ] AC1: Create. A user with `proposals.manage` chooses "New proposal" on a lead (slot from S3-001), a project's Proposals tab or the Proposals page, picks one of that lead's or project's estimates, a detail level (default "Groups only") and which optional and alternate items to include; a Draft proposal is created titled "Proposal for <lead or project name>" with the next per-organization number (`PR-0001`, race-safe, never reused).
- [ ] AC2: Frozen copy. The draft stores a snapshot from `get_estimate_for_proposal`; later estimate edits do not change it. In Draft only, "Refresh from estimate" retakes it after confirmation and audits old and new totals; refresh is unavailable once Sent, Signed, Declined or Voided.
- [ ] AC3: No cost leakage. With an estimate whose lines have known cost, markup and margin, no proposal API response contains those field names or values (a test walks the serialized JSON).
- [ ] AC4: Totals. The proposal total equals the estimate's grand total for the same inclusion (included optional items add, excluded add nothing), is stored `NUMERIC(14,2)`, returned as a 2-decimal string; a unit test covers tax of 8.25% on `333.33` to the cent.
- [ ] AC5: Readiness and detail. An estimate with no lines or a zero total returns 422 `estimate_not_ready`; an estimate of another lead, project or organization returns 404. The detail level (`line_items`, `groups`, `total_only`) is changeable in Draft; other values 422.
- [ ] AC6: Status model. Statuses: Draft, Sent, Signed, Declined, Voided; "Expired" is derived for a Sent proposal past its link expiry. Invalid transitions return 409 (for example Signed to Draft). Only Draft and Voided can be archived (soft delete). Create, archive, refresh and every transition write `audit_log` entries with actor, proposal and total.
- [ ] AC7: Lists. The Proposals page lists number, title, lead or project, client name, total, status badge and sent, viewed and signed dates (empty until later tickets); filter by status; search number, title or client name; cursor pagination. The lead slot and project tab show only their own. Empty: "No proposals yet" with "New proposal" (plain text for Office).
- [ ] AC8: Content. In Draft, the user edits title, intro, scope, exclusions and terms (rich text from S3-002, sanitized) and saves; a reload shows the same content. A Sent, Signed, Declined or Voided proposal returns 409 `proposal_not_editable` and shows read-only content with a note on how to revise (S3-008).
- [ ] AC9: Templates. Picking a template **copies** its four sections and schedule into the draft (after confirmation if content exists); later template edits or archiving do not change the proposal. An organization with a default template and an empty draft gets the default applied when the editor opens. An Owner or Project Manager can "Save as template" with a unique name.
- [ ] AC10: Payment schedule. Rows have a label and either a percent or a fixed amount (one type per schedule); the screen shows each row's amount and the schedule total beside the proposal total. Percent rows round to the cent and the **last row takes the remainder** so amounts add up exactly (tests: total `100000.01` with 33.33, 33.33, 33.34 percent; total `0.10` with three rows). Percent rows must total 100.00; fixed rows must equal the total; labels required. A draft with an invalid schedule can be saved with the message "Schedule totals $X, but the proposal total is $Y". Schedule changes after creation audit old and new rows.
- [ ] AC11: Readiness check. `check_ready_to_send` returns the missing items (title, empty scope, zero total, missing or invalid schedule) and the editor shows a checklist ("Ready to send" when empty). S3-008 uses it.
- [ ] AC12: Concurrency. Two users saving the same draft: the stale one gets a 409 conflict message instead of overwriting.
- [ ] AC13: Permissions: Owner and Project Manager create, edit, refresh, archive; Office (`proposals.view`) lists and opens read-only (403 on writes) and sees the lead or project name as plain text; Field, Client and Sub get 403 with no navigation.
- [ ] AC14: Tenancy: another organization cannot list, read, update or archive proposals (404) nor reference this organization's estimate, lead, project or templates. Tables are registered (`proposals_core` and `proposals_content` sections) with get, list, update and delete tests.
- [ ] AC15: Service interface for later tickets: get a proposal (with the permission check), list by lead or project, fetch the signed proposal for a lead.
- [ ] AC16: Mobile (375 px): list as cards; the creation flow is a single-column sheet; sections stack; schedule rows are cards with 44 px controls; unsaved-changes warning; money uses the shared formatter.

## Out of scope
- Client-safe document view, preview and PDF (S3-007); sending, revising and voiding (S3-008).
- Revising a signed proposal (changes after signing are change orders, Sprint 5); multiple signers; client-side choice of optional items.
- Merge fields, attachments, creating invoices from the schedule (Sprint 6).

## Dependencies
- **Depends on:** S3-001, S3-002 (editor, sanitizer, template service), S1-003, S1-008, and the S2 interface above.
- **Blocks:** S3-007, S3-008.
- **Can be built in parallel with:** S3-003, S3-004, S3-005, S3-012.

---

## Technical approach
*(cto-architect)*

Size L, kept as one ticket with an explicit split: **Part A backend** (one developer), then **Part B1 frontend list and create** and **Part B2 frontend editor and schedule** (two developers in parallel, disjoint folders). Owns `backend/app/modules/proposals/core/**`, `tests/tenancy/sections/proposals_core.py` and `proposals_content.py`, `frontend/src/features/proposals/{api.ts,list/**,lead/**,project/**,detail/ProposalHeaderSlot.tsx,detail/slots/ProposalContentSlot.tsx,editor/**,shared/**}`. **Dependency change:** S3-012 now depends on this ticket (it calls `get_signed_proposal_for_lead` and `system_attach_lead_proposals_to_project`); see the layout doc.

### Data (one add-only migration `…_proposals`)
This migration creates **every** `proposals` column used in Sprint 3, including the ones S3-008..S3-013 fill, so those tickets never edit `core/models.py` (same rule as S2-006's line columns).

`proposals`
| Column | Type / rule | Written by |
|---|---|---|
| `id` | UUID PK | |
| `organization_id` | UUID NOT NULL FK | |
| `number` | `varchar(20) NOT NULL` (`PR-0001`) | S3-006 |
| `title` | `varchar(200) NOT NULL` | S3-006 |
| `lead_id` | UUID NULL FK `leads.id` | S3-006 |
| `project_id` | UUID NULL FK `projects.id` (set at creation for project proposals, or by S3-012 after conversion; then both are set) | S3-006, S3-012 |
| `estimate_id` | UUID NOT NULL FK `estimates.id` | S3-006 |
| `estimate_name` | `varchar(120) NOT NULL`, `estimate_version int NOT NULL` | S3-006 |
| `detail_level` | `varchar(12) NOT NULL default 'groups'` CHECK in (`line_items`,`groups`,`total_only`) | S3-006 |
| `included_line_ids` | `uuid[] NOT NULL default '{}'` (optional/alternate lines the builder chose to include) | S3-006 |
| `snapshot` | `jsonb NOT NULL` (client-safe estimate copy, `ProposalSnapshot`) | S3-006 |
| `subtotal`, `tax`, `total` | `NUMERIC(14,2) NOT NULL`, CHECK `>= 0` | S3-006 |
| `intro`, `scope`, `exclusions`, `terms` | `jsonb NULL` (sanitized rich text, S3-002) | S3-006 |
| `schedule_kind` | `varchar(10) NULL` CHECK in (`percent`,`amount`) | S3-006 |
| `status` | `varchar(10) NOT NULL default 'draft'` CHECK in (`draft`,`sent`,`signed`,`declined`,`voided`) | all |
| `revision` | `int NOT NULL default 0` (incremented by each send / new link) | S3-008 |
| `lock_version` | `int NOT NULL default 1` | all writers |
| `client_contact_id` | UUID NULL FK `contacts.id`; `client_name varchar(120) NULL` | S3-006, S3-008 |
| `template_id` | UUID NULL (last template applied; plain UUID) | S3-006 |
| `sent_at`, `sent_by_user_id`, `recipient_contact_id`, `recipient_name varchar(120)`, `recipient_email varchar(320)`, `expires_at` | NULL | S3-008 |
| `document_hash` | `char(64) NULL` | S3-008 |
| `branding` | `jsonb NULL`: `{organization_name, time_zone, reply_to_email, reply_to_name}` captured at send | S3-008 |
| `first_viewed_at`, `last_viewed_at` | timestamptz NULL; `view_count int NOT NULL default 0` | S3-009 |
| `declined_at`, `decline_reason varchar(1000)` | NULL | S3-009 |
| `signed_at`, `signed_revision int`, `signature_id UUID`, `signer_name varchar(120)` | NULL (`signature_id` FK `signatures.id`) | S3-010 |
| `voided_at`, `voided_by_user_id`, `void_reason varchar(500)` | NULL | S3-008, S3-013 |
| `post_sign_status` | `varchar(20) NULL` CHECK in (`pending`,`succeeded`,`failed`,`not_applicable`); `post_sign_project_id UUID NULL` | S3-010, S3-013 |
| `created_by_user_id`, `updated_by_user_id` | UUID | |
| `created_at`, `updated_at`, `archived_at` | timestamps; `archived_at` = soft delete | |
| `search_text` | generated STORED `lower(number || ' ' || title || ' ' || coalesce(client_name, ''))` | |

Constraints and indexes: CHECK `lead_id IS NOT NULL OR project_id IS NOT NULL`; `uq_proposals_org_number` unique `(organization_id, number)` (archived included, numbers never reused); `ix (organization_id, status, created_at DESC, id DESC) WHERE archived_at IS NULL`; `ix (organization_id, lead_id)`; `ix (organization_id, project_id)`; GIN trigram on `search_text`.

`proposal_schedule_rows`: `id`, `organization_id` NOT NULL FK, `proposal_id` NOT NULL FK, `position smallint NOT NULL`, `label varchar(100) NOT NULL`, `percent NUMERIC(5,2) NULL` CHECK `percent > 0 AND percent <= 100`, `amount NUMERIC(14,2) NOT NULL` CHECK `amount >= 0`, `created_at`; unique `(proposal_id, position)`; `ix (organization_id, proposal_id)`. Replaced as a set while Draft; frozen once sent. Sprint 6 milestone invoices reference row ids of **signed** proposals.

`proposal_number_sequences`: `organization_id UUID PK FK`, `last_value int NOT NULL` (same pattern as S1-008 projects).

### Part A: backend (`proposals/core/`: `models.py`, `schemas.py`, `snapshot.py`, `schedule.py`, `status.py`, `queries.py`, `service.py`, `router.py`)

**Estimate interface (S2 names, `docs/architecture/sprint2-estimates-layout.md`):** `estimates.header.service.list_estimates_for_parent(db, ctx, *, lead_id | project_id)`, `estimates.lines.service.get_estimate_for_proposal(db, ctx, estimate_id, include_line_ids=…)`. The `include_line_ids` argument is an **S2 gap** (listed in the sprint report): the snapshot must price the builder's chosen optional/alternate lines with S2's engine. Fallback if S2 does not add it before this ticket starts: the proposal uses the estimate's own "include" flags (`is_included`), alternates are never counted, and the creation sheet tells the user to change options in the estimate.

**Snapshot (`snapshot.py`, AC2, AC3).** `ProposalSnapshot` (Pydantic, `extra="forbid"`) is rebuilt field by field from S2's `ProposalEstimateSnapshot`: `estimate {id, name, version}`, `tax_rate_pct`, `groups [{id, name, position, price_subtotal}]`, `lines [{id, group_id, position, description, quantity, unit, price, line_type, counted: bool, is_taxable, alternate_to}]`, `totals {price_subtotal, allowance_subtotal, optional_total, alternates_total, taxable_subtotal, tax, grand_total}`; all money as 2-decimal strings, quantity as up to 3 decimals. There is **no** field for cost, unit cost, markup, margin, cost code or catalog item; `extra="forbid"` makes any unknown field fail loudly. `FORBIDDEN_KEYS = {"cost", "unit_cost", "cost_total", "markup", "markup_pct", "markup_total", "margin", "margin_pct", "cost_code", "cost_code_id", "catalog_item_id", "cost_type"}` is shared with the leak tests (S3-007, S3-009 reuse it).

**Schedule money (`schedule.py`, AC10; pure functions, unit-tested).**
```python
def allocate_percent_schedule(total: Decimal, percents: Sequence[Decimal]) -> list[Decimal]
    # every row but the last: round_half_up(total * p / 100) (S2 core/numbers.round_half_up, 2 places);
    # last row: total - sum(previous). A negative remainder (tiny totals with many rows) raises ScheduleError("schedule_cannot_split").
def check_schedule(kind: ScheduleKind | None, rows: Sequence[ScheduleRow], total: Decimal) -> ScheduleCheck
    # ScheduleCheck{ok, code: None|"schedule_missing"|"percent_total_not_100"|"amount_total_mismatch"|"schedule_cannot_split",
    #               message ("Schedule totals $X, but the proposal total is $Y"), schedule_total: Decimal}
```
Examples tested: total `100000.01` with 33.33/33.33/33.34 → `33333.33`, `33333.33`, `33333.35` (sum exact); total `0.10` with three rows 33.33/33.33/33.34 → `0.03`, `0.03`, `0.04`; total `0.00` → all `0.00`.

**Status (`status.py`, AC6).**
```python
TRANSITIONS = {draft: {sent}, sent: {draft, signed, declined, voided}, declined: {draft}, signed: set(), voided: set()}
def assert_transition(current: ProposalStatus, target: ProposalStatus) -> None   # ConflictError code "invalid_transition" (409)
def effective_status(p: Proposal, now: datetime) -> str                         # "expired" when status == sent and expires_at < now
def assert_editable(p: Proposal) -> None                                         # draft only, else 409 "proposal_not_editable"
```
`queries.py`: `async def lock_proposal(db, *, organization_id, proposal_id) -> Proposal` (`SELECT … FOR UPDATE`, archived or foreign → `NotFoundError`), `check_base_version(p, base_version)` (mismatch → 409 `proposal_stale`, "Someone else changed this proposal. Reload to continue."), `bump(p, ctx_or_none)` (increments `lock_version`, sets `updated_by`). These are the **same-module helpers** S3-007..S3-013 use; they never edit this file.

**Service (`service.py`).** Reads `ctx.require(PROPOSALS_VIEW)`, writes `ctx.require(PROPOSALS_MANAGE)`.
```python
async def list_estimate_options(db, ctx, *, lead_id: UUID | None, project_id: UUID | None) -> list[EstimateOptionOut]   # for the create sheet
async def get_estimate_choices(db, ctx, estimate_id: UUID) -> EstimateChoicesOut       # optional/alternate lines (id, description, price, line_type, included by default)
async def create_proposal(db, ctx, data: ProposalCreate) -> ProposalOut
async def get_proposal(db, ctx, proposal_id: UUID) -> ProposalOut
async def list_proposals(db, ctx, f: ProposalFilters, *, cursor: str | None, limit: int = 50) -> ProposalPage
async def update_proposal(db, ctx, proposal_id: UUID, data: ProposalUpdate) -> ProposalOut
async def refresh_from_estimate(db, ctx, proposal_id: UUID, data: ProposalRefreshIn) -> ProposalOut
async def save_schedule(db, ctx, proposal_id: UUID, data: ScheduleIn) -> ProposalOut
async def preview_schedule(db, ctx, proposal_id: UUID, data: ScheduleIn) -> SchedulePreviewOut   # no write; amounts and check for the editor
async def apply_template(db, ctx, proposal_id: UUID, data: ApplyTemplateIn) -> ProposalOut
async def save_as_template(db, ctx, proposal_id: UUID, data: SaveAsTemplateIn) -> ProposalTemplateOut
async def check_ready_to_send(db, ctx, proposal_id: UUID) -> ReadinessOut
async def archive_proposal(db, ctx, proposal_id: UUID) -> None
# interface for other modules and later sprints (AC15)
async def get_signed_proposal_for_lead(db, ctx, lead_id: UUID) -> SignedProposalRef | None     # latest signed; {id, number, title, total, signed_at, estimate_id}
async def get_signed_payment_schedule(db, ctx, *, project_id: UUID) -> list[PaymentMilestoneOut]   # S6-002: rows of signed proposals of the project
    # PROPOSALS_VIEW; PaymentMilestoneOut{id (the proposal_schedule_rows.id: stable once Signed, because signed proposals are never edited), proposal_id, proposal_number, position, label, percent: str | None, amount: Money}; stored amounts, never recalculated; S6 invoices reference a milestone by this id
async def system_get_proposal(db, *, organization_id: UUID, proposal_id: UUID) -> ProposalRecord | None   # full row (dataclass) for jobs and public code
async def system_attach_lead_proposals_to_project(db, *, organization_id: UUID, lead_id: UUID, project_id: UUID, commit: bool = False) -> int
```
- **Create (AC1, AC2, AC4, AC5, AC9):** `ProposalCreate{lead_id: UUID | None, project_id: UUID | None (exactly one), estimate_id: UUID, detail_level: DetailLevel = groups, include_line_ids: list[UUID] = [], title: str | None (1..200)}`. Parent: lead via `leads.service.require_active_lead` (S2-001; archived/foreign → 404), project via `projects.service.require_visible_project`. The estimate must be in `list_estimates_for_parent(...)` for that parent (else 404). `include_line_ids` must be optional/alternate line ids of that estimate (else 422 `invalid_line_choice`). Snapshot → `ProposalSnapshot`; no counted lines or `grand_total == 0.00` → 422 `estimate_not_ready` ("Add priced lines to the estimate first"). Number: `INSERT INTO proposal_number_sequences … ON CONFLICT (organization_id) DO UPDATE SET last_value = last_value + 1 RETURNING last_value`, format `PR-%04d` (race-safe, never reused). Title default "Proposal for {lead title | project name}". `client_contact_id/client_name`: lead primary contact (`leads.service.get_lead`) or the project's first client (`projects.service_people.get_people`). Totals from the snapshot. If the organization has a default template (`templates.service.get_default_template`), its sections and schedule are copied now (AC9: the draft is empty at creation, so "applied when the editor opens" happens server-side, once). Audit `proposal.created {number, estimate_id, estimate_version, total}`. One commit.
- **Update (AC8, AC12):** `ProposalUpdate{base_version: int | None, title?, detail_level?, intro?, scope?, exclusions?, terms?}` (rich text via `RichTextIn`). `lock_proposal`, `assert_editable`, `check_base_version`, apply, `bump`. Not editable → 409 `proposal_not_editable`. No audit (content is not financial); `detail_level` changes are audited (`proposal.detail_level_changed`) because they change what the client sees.
- **Refresh (AC2):** Draft only. `ProposalRefreshIn{base_version, estimate_id: UUID | None (another estimate of the same parent), include_line_ids: list[UUID] | None}`; retakes the snapshot, recomputes totals and percent-row amounts; audit `proposal.refreshed {old_total, new_total, estimate_id, estimate_version}`.
- **Schedule (AC10):** `ScheduleIn{base_version, kind: ScheduleKind | None, rows: list[ScheduleRowIn{label: str (strip, 1..100), percent: PercentInput | None (≤ 100.00), amount: MoneyInput | None}] (0..20)}`. Hard 422 errors: a missing label, a row whose value does not match `kind`, percent > 100. Then `check_schedule`; the schedule is saved even when `ok` is false (the response's `schedule_check` carries the message). Rows replaced as a set with computed amounts; audit `proposal.schedule_changed {old: [...], new: [...]}` (strings). When totals change (refresh), percent-row amounts are recomputed in the same transaction.
- **Templates (AC9):** `apply_template` copies the template's four sections and its percent schedule (amounts computed) into the Draft (`template_id` set); later template edits never touch the proposal (copied values). `save_as_template` calls `templates.service.create_template(db, ctx, ProposalTemplateIn(name, sections, schedule if kind == percent else []))`; duplicate name → the 422 from S3-002.
- **Readiness (AC11):** `ReadinessOut{ready: bool, missing: list[{code, message}]}` with codes `title_missing`, `scope_empty` (`richtext.is_empty`), `total_zero`, `schedule_missing`, `schedule_invalid` (+ the check message). Also embedded in `ProposalOut.readiness` for Drafts.
- **List (AC7):** `ProposalFilters{statuses: list[ProposalStatus], q: str | None (1..100), lead_id, project_id}`; org filter, `archived_at IS NULL`, and for project proposals `project_id IN projects.service.visible_project_ids_select(ctx)` (S2-001). Keyset on `(created_at DESC, id DESC)`. `ProposalListItem{id, number, title, parent: ParentRef{type: "lead"|"project", id, name}, client_name, total: Money, status, effective_status, sent_at, first_viewed_at, signed_at, created_at}`; parent names from `leads.service.get_lead_refs` / `projects.service.get_project_refs` (S2-001), one call each per page. `ProposalPage(CursorPage[ProposalListItem])`.
- **Archive (AC6):** Draft or Voided only (else 409); sets `archived_at`; audit `proposal.archived`.
- **`system_attach_lead_proposals_to_project`:** `UPDATE proposals SET project_id=:p WHERE organization_id=:org AND lead_id=:l AND project_id IS NULL` (idempotent; S3-012 calls it inside the conversion transaction).
- `ProposalOut{id, number, title, parent, client_name, estimate: {id, name, version}, detail_level, included_line_ids, totals: {subtotal, tax, total}, sections: {intro, scope, exclusions, terms}, schedule: {kind, rows: [{id, label, percent, amount}], check: ScheduleCheckOut}, status, effective_status, revision, lock_version, readiness: ReadinessOut | None, tracking: {sent_at, sent_by: PersonRef | None, recipient_name, recipient_email, expires_at, first_viewed_at, view_count, signed_at, signer_name, declined_at, decline_reason, voided_at, void_reason}, post_sign: {status, project_id} | None, can_manage: bool, created_at, updated_at}`. `ProposalOut` never contains the snapshot's lines (the client-safe document is S3-007).

**Endpoints** (`core/router.py`, tag `proposals`, function names prefixed `proposal_`; path parameter `id`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/proposals` | `status` (repeatable), `q`, `lead_id`, `project_id`, `cursor`, `limit` | `ProposalPage` | `PROPOSALS_VIEW` |
| `POST /api/v1/proposals` | `ProposalCreate` | 201 `ProposalOut` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposals/estimate-options` | `lead_id` or `project_id` | `list[EstimateOptionOut]` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposals/estimate-options/{estimate_id}/choices` | | `EstimateChoicesOut` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposals/{id}` | | `ProposalOut` | `PROPOSALS_VIEW` |
| `PATCH /api/v1/proposals/{id}` | `ProposalUpdate` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/refresh` | `ProposalRefreshIn` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `PUT /api/v1/proposals/{id}/schedule` | `ScheduleIn` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/schedule/preview` | `ScheduleIn` | `SchedulePreviewOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/apply-template` | `{template_id, base_version}` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/save-as-template` | `{name}` | 201 `ProposalTemplateOut` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposals/{id}/readiness` | | `ReadinessOut` | `PROPOSALS_VIEW` |
| `DELETE /api/v1/proposals/{id}` | | 204 (archive) | `PROPOSALS_MANAGE` |

### Part B1: frontend list and create (`features/proposals/list/`, `lead/`, `project/`, `shared/`, `api.ts`)
- `api.ts`: keys `["org", orgId, "proposals", "list", filters]`, `["org", orgId, "proposals", id]`; every mutation invalidates `["org", orgId, "proposals"]`. Later S3 tickets add their own hooks in their own folders.
- `shared/ProposalStatusBadge.tsx` (draft, sent, expired, signed, declined, voided; text, not colour alone), `shared/ParentLabel.tsx` (link for users with `leads.manage` / project visibility, plain text for Office), reused by S3-007..S3-013.
- `list/ProposalsPage.tsx` (replaces placeholder): `ProposalsSubNav` (S3-002), status filter chips and debounced search in the URL (Zod), table at `md+` (number, title, lead or project, client, total via `formatMoney`, status, sent/viewed/signed dates via `formatDate`), cards below `md`, `LoadMoreButton`, empty state "No proposals yet" with "New proposal" for managers (plain text for Office).
- `list/NewProposalSheet.tsx` (single-column `Sheet`, full screen below `md`): parent (fixed when opened from a lead or project; otherwise native selects of leads and projects), estimate (from `estimate-options`, showing name, version, status, total), detail level (`RadioGroup`, default "Groups only"), optional/alternate choices (checkboxes from `choices`), then create and navigate to `/proposals/<id>`. 422 `estimate_not_ready` shown inline.
- `lead/LeadProposalsSlot.tsx` and `project/ProjectProposalsTab.tsx`: the same list filtered by `lead_id` / `project_id`, compact cards, "New proposal" prefilled with the parent.

### Part B2: frontend editor and schedule (`detail/ProposalHeaderSlot.tsx`, `detail/slots/ProposalContentSlot.tsx`, `editor/`)
- `ProposalHeaderSlot`: number, title, `ProposalStatusBadge` (effective status), parent label, totals (`formatMoney`), menu (managers): "Refresh from estimate" (Draft, confirmation shows that content stays and totals may change), "Archive" (Draft/Voided, confirmation).
- `ProposalContentSlot` → `editor/ProposalEditor.tsx` for Draft + `can_manage`: title, detail level, the four `RichTextEditor`s (lazy), "Apply template" (`ApplyTemplateDialog`, confirmation when content exists), "Save as template" (name dialog), `PaymentScheduleEditor`, `ReadinessChecklist` ("Ready to send" when empty), Save button sending `base_version`. Otherwise `ProposalContentView` (read-only `RichTextView`, schedule table) with "This proposal was sent. To change it, use Revise." for Sent/Declined.
- `editor/PaymentScheduleEditor.tsx`: kind toggle (Percent / Fixed amounts), rows as cards at 375 px (label, `PercentInput` or `MoneyInput` from S2-001, 44 px controls, move up/down, remove), amounts and the "Schedule totals $X, but the proposal total is $Y" message come from `schedule/preview` (debounced 300 ms); **no money arithmetic in the browser**.
- Unsaved-changes warning with TanStack Router's `useBlocker`; a 409 `proposal_stale` shows a toast with "Reload".

### Security and tenancy
- **No cost leakage by construction:** the only estimate read is S2's client-safe snapshot, rebuilt into `ProposalSnapshot(extra="forbid")`; `ProposalOut` and list items carry only sell totals.
- Organization from `TenantContext`; parent, estimate and template are each validated through their owning module's service in the caller's org; `include_line_ids` validated against the estimate.
- Money: `NUMERIC(14,2)`, `Decimal`, `Money` strings; schedule allocation is pure and unit-tested; audit on create, refresh, schedule change, detail level change, archive and every status change.
- Office reads (403 on writes); Field, Client, Sub 403 on every route.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/core/test_create.py::test_create_from_lead`, `::test_create_from_project`, `::test_number_sequence_and_concurrency` (two sessions → PR-0001/PR-0002), `::test_number_not_reused_after_archive`, `::test_default_title` |
| AC2 | `::test_snapshot_frozen_after_estimate_edit` (edit via S2 new version), `::test_refresh_in_draft_audits_old_new_totals`, `::test_refresh_409_when_sent_signed_declined_voided` |
| AC3 | `test_no_cost_leak.py::test_api_json_has_no_forbidden_keys_or_values` (estimate fixture with unique cost/markup values such as `"123.17"`, `"17.89"`, `"12.34"`; walk every JSON body of every proposals GET/POST; assert none of `FORBIDDEN_KEYS` as keys and none of the cost/markup/margin values as strings), `::test_openapi_proposal_schemas_have_no_forbidden_properties` (recursive walk of every component reachable from `/api/v1/proposals*`), `::test_snapshot_rejects_extra_field` |
| AC4 | `test_totals.py::test_total_equals_estimate_grand_total_same_inclusion` (optional included/excluded), `::test_tax_8_25_on_333_33` (`27.50`, total `360.83`), `::test_money_strings_two_decimals` |
| AC5 | `::test_empty_or_zero_estimate_422`, `::test_estimate_of_other_parent_404`, `::test_detail_level_invalid_422`, `::test_invalid_line_choice_422` |
| AC6 | `test_status.py` (unit: transition table, `effective_status` expired), `::test_archive_only_draft_voided`, `::test_audit_entries_create_archive_refresh` |
| AC7 | `test_list.py` (status filter, search number/title/client, cursor pages, lead/project filters, Office sees list with parent names); FE `ProposalsPage.test.tsx` (cards below md, empty states both variants) |
| AC8 | `test_content.py::test_save_and_reload_sanitized`, `::test_not_editable_409_when_sent` ; FE read-only view with revise note |
| AC9 | `test_templates_apply.py::test_apply_copies_and_is_not_live`, `::test_default_applied_on_create`, `::test_save_as_template_unique_name` |
| AC10 | `tests/proposals/core/test_schedule_unit.py` (no DB): `100000.01` with 33.33/33.33/33.34; `0.10` three rows; `0.00`; negative remainder raises; fixed-amount equality; mixed kinds rejected; `test_schedule_api.py::test_invalid_schedule_saved_with_message`, `::test_schedule_change_audited_old_new` ; FE `PaymentScheduleEditor.test.tsx` (amounts shown from preview, no float math) |
| AC11 | `test_readiness.py` (each missing item; ready when complete); FE checklist |
| AC12 | `test_concurrency.py::test_stale_base_version_409` ; FE stale toast |
| AC13 | `test_permissions.py` (Owner/PM write; Office read + 403 on each write; Field/Client/Sub 403 everywhere) |
| AC14 | `sections/proposals_core.py`: resource `proposal` (api list (items)/get/update PATCH `{"title": "X"}`/delete; `actions` refresh, schedule PUT, schedule preview, apply-template (proof uses the org's own template), readiness, save-as-template; service get/list); `SCOPED_ROUTES` `POST /api/v1/proposals` (proof `test_isolation.py::test_create_with_foreign_estimate_lead_project_404`), `GET …/estimate-options` and `…/choices` (proof `::test_estimate_options_foreign_404`), apply-template with a foreign template (proof `::test_apply_foreign_template_404`). `sections/proposals_content.py`: `proposal_schedule_rows` (`RecordRef` to the proposal; read via `get_proposal`), `proposal_number_sequences` (`no_access_path_reason="internal counter"`) |
| AC15 | `test_interface.py` (`get_signed_proposal_for_lead`, `get_signed_payment_schedule`, `system_attach_lead_proposals_to_project` idempotent, `system_get_proposal` foreign org None) |
| AC16 | FE editor at 375 px (stacked sections, schedule cards, unsaved-changes blocker); manual phone check |

### Risks and open questions
1. **S2 gap:** `get_estimate_for_proposal(..., include_line_ids=...)` (and pricing included alternates). Fallback above.
2. **Included alternates** are added to the total like included optional items (no automatic swap of the line they replace, as in S2). Recommendation for the product manager: limit the AC1 choice to optional items in Sprint 3 and list alternates under "Not included in the total".
3. Office reads parent names through S2-001's `get_lead_refs`; it must accept a caller with `proposals.view` or `financials.view` (S2 interface assumption).

### Work split and order
1. Part A backend-dev: migration, snapshot, schedule (unit tests first), status helpers, service, router, sections, tests; `make gen-api`.
2. Then in parallel: Part B1 frontend-dev (list, create sheet, lead slot, project tab, shared badge) and Part B2 frontend-dev (header slot, editor, schedule editor, readiness).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
