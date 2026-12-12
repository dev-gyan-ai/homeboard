# S3-012: Lead to project conversion (service and manual convert)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M2 Leads (convert to project), M3 Projects |
| Size | M |
| Dependencies | S3-001, S3-006, S1-003, S1-008, S1-009, S2 estimates interface |
| Branch | `ticket/S3-012-lead-to-project-conversion` |

---

## User story
As a **project manager**, I want **to turn a won lead into a project in one step, carrying over its contacts and its estimate**, so that **I do not retype anything and the job starts from what I already sold**.

## Context
MVP spec M2: "Convert to project: when a proposal is signed (or manually), the lead becomes a project. Contacts become the project's clients, and the estimate carries over." S1 left it out (S1-003 AC5, S1-008 `lead_id` deferred). This builds the **conversion service** and the **manual path**; S3-013 calls the same service when a proposal is signed. It must be **idempotent** and **atomic**, and runnable without a signed-in user (a client's signature triggers it). Full review applies (financial figures, permissions).

**S2 interface needed:** `estimates.service.attach_to_project(lead_id, project_id)` moving all of a lead's estimates to the project, idempotent.

## Acceptance criteria
- [ ] AC1: Manual convert. On a lead that is not converted and not Lost, an Owner or Project Manager presses "Convert to project" (lead slot from S3-001); the dialog is prefilled with name (lead title), address (lead address line as street), optional contract type, optional contract value and start date; confirming creates the project with the next number and status Pre-construction.
- [ ] AC2: Contract value default. Prefilled with the total of the lead's signed proposal when one exists (2-decimal string), else empty; S1-008 money rules and audit entry apply.
- [ ] AC3: Clients and team. The project's clients are the lead's contacts of type client (S1-009 service); other types are skipped and the result says how many. Manual team: the converting user and the lead's salesperson (if a team member). System conversion team: the proposal's sender if Owner or Project Manager, else the lead's salesperson if Owner or Project Manager, else every Owner; a project always has at least one Owner or Project Manager.
- [ ] AC4: Estimate carried over. After conversion the lead's estimates belong to the project (S2 interface); the lead shows "Moved to project P-0001"; the lead's proposals appear on the project's Proposals tab.
- [ ] AC5: Lead state. The lead becomes Won (leads service, with status history), stores its project, and shows "Converted to project P-0001" with a link; the project shows "Created from lead <title>" (link for Owner and Project Manager). The lead timeline (S1-005, if present) records who converted it.
- [ ] AC6: One project per lead. The project stores its source lead with a database uniqueness constraint. Converting an already converted lead returns the existing project with `already_converted: true`, creating nothing and leaving the contract value unchanged. Two simultaneous requests create exactly one project (parallel-call test).
- [ ] AC7: Rules. A Lost lead returns 409 `lead_lost` (move it first); an archived lead or another organization's lead returns 404.
- [ ] AC8: Atomic. If any step fails (estimate move, client link, status change) nothing is saved (injected failure after each step).
- [ ] AC9: System path. A service function runs without a signed-in user, given an organization id from a server-resolved record, a source (`manual` or `proposal_signed`), optional contract value and proposal id; its audit entries name the system as actor with the proposal reference. Conversion writes an `audit_log` entry with lead, project, source and contract value.
- [ ] AC10: Permissions: only Owner and Project Manager convert manually; Office, Field, Client, Sub get 403 and no button.
- [ ] AC11: Tenancy: another organization cannot convert, see or move this lead's contacts and estimates (404). The new link is in the isolation registry (`lead_conversion` section) with an action test for convert.
- [ ] AC12: Mobile (375 px): the dialog is a full-screen single-column sheet with 44 px targets and native date pickers.

## Out of scope
- Automatic conversion on signing (S3-013); project templates, schedule or budget from the estimate (Sprints 4 and 5); copying lead files or activity; un-converting; client portal invitation.

## Dependencies
- **Depends on:** S3-001, S3-006 (signed total, proposal attach), S1-003, S1-008 (adds `lead_id`), S1-009, and the S2 attach interface.
- **Blocks:** S3-013.
- **Can be built in parallel with:** S3-007, S3-008 (and later S3-009 to S3-011); it owns the convert slot and the conversion service only.

---

## Technical approach
*(cto-architect)*

**Dependency change:** this ticket now also depends on **S3-006** (it reads the signed proposal total for AC2 and moves the lead's proposals for AC4 through S3-006's service). It can still be built in parallel with S3-007, S3-008, S3-009, S3-010 and S3-011. Owns `backend/app/modules/leads/conversion/**` (S3-001 created the router stub), `backend/app/modules/projects/service_conversion.py` (new), the `projects.lead_id` column in `projects/models.py`, one addition to `contacts/service.py`, `tests/tenancy/sections/lead_conversion.py`, `frontend/src/features/leads/conversion/**`, `frontend/src/features/projects/frame/slots/ProjectSourceLeadSlot.tsx`.

### Data (one add-only migration `…_project_lead_link`)
- `projects.lead_id UUID NULL FK leads.id` and `uq_projects_org_lead` unique `(organization_id, lead_id) WHERE lead_id IS NOT NULL` (archived projects included, so a lead can never get a second project, AC6). This is "the lead stores its project": the link is read in both directions through services; `leads` gets no column.
- If `lead_status_changes.origin` has a CHECK constraint (S1-003), replace it with one that also allows `proposal_signed`.

### Backend
**Projects (`projects/service_conversion.py`, same module as S1-008, may use its private helpers such as the numbering upsert):**
```python
async def system_create_project_for_lead(db, *, organization_id: UUID, lead_id: UUID, data: ProjectCreate,
        team_user_ids: Sequence[UUID], client_contact_ids: Sequence[UUID], created_by_user_id: UUID,
        actor_user_id: UUID | None, audit_metadata: Mapping[str, str], commit: bool = False) -> ProjectRef
    # number via the S1-008 sequence (P-%04d), status pre_construction, lead_id set, team rows and project_clients
    # insert-if-absent; audit project.created_from_lead and, when set, project.contract_value_changed {from: null, to: "..."}
async def system_get_project_for_lead(db, *, organization_id: UUID, lead_id: UUID) -> ProjectRef | None   # includes archived
async def system_set_contract_value_if_empty(db, *, organization_id: UUID, project_id: UUID, value: Decimal,
        actor_user_id: UUID | None, audit_metadata: Mapping[str, str], commit: bool = False) -> bool         # for S3-013; FOR UPDATE; False if already set
async def system_get_contract_value(db, *, organization_id: UUID, project_id: UUID) -> Decimal | None       # for S3-013's "signed total vs project value" audit
async def get_source_lead_id(db, ctx, project_id: UUID) -> UUID | None                                       # require_visible_project first
```
`created_by_user_id` is the converting user (manual) or the first team member chosen below (system), because `projects.created_by_user_id` is NOT NULL; the audit actor stays NULL with `{"actor": "system"}` for system conversions.

**Contacts (`contacts/service.py` addition):** `async def system_get_contact_summaries(db, *, organization_id: UUID, ids: Collection[UUID]) -> dict[UUID, ContactSummary]` (same shape as the ctx version; foreign ids absent).

**Conversion (`leads/conversion/schemas.py`, `service.py`, `router.py`).**
```python
class ConvertLeadIn(BaseModel):
    name: str (strip, 1..120); street: str | None (≤200); contract_type: ContractType | None
    contract_value: MoneyInput | None; start_date: date | None
class ConversionResult(BaseModel):
    project: ProjectBrief{id, number, name}; already_converted: bool; clients_added: int; contacts_skipped: int
    estimates_moved: int; proposals_moved: int
async def get_conversion(db, ctx, lead_id: UUID) -> LeadConversionOut
    # LEADS_MANAGE; {converted_project: ProjectBrief | None, can_convert: bool, blocked_reason: "lead_lost" | None,
    #  prefill: {name: lead title, street: lead address, contract_value: Money | None (signed proposal total), signed_proposal: {id, number} | None}}
async def convert_lead(db, ctx, lead_id: UUID, data: ConvertLeadIn) -> ConversionResult        # LEADS_MANAGE and PROJECTS_MANAGE
async def system_convert_lead(db, *, organization_id: UUID, lead_id: UUID, source: Literal["manual", "proposal_signed"],
        actor_user_id: UUID | None = None, team_user_ids: Sequence[UUID] | None = None, proposal_id: UUID | None = None,
        proposal_sender_user_id: UUID | None = None, name: str | None = None, street: str | None = None,
        contract_type: ContractType | None = None, contract_value: Decimal | None = None, start_date: date | None = None,
        allow_lost: bool = False, include_archived: bool = False, audit_extra: Mapping[str, str] | None = None,
        commit: bool = True) -> ConversionResult
async def get_source_lead(db, ctx, project_id: UUID) -> SourceLeadOut | None                 # {lead_id, title, can_open: ctx.has(LEADS_MANAGE)}
```
- **Manual path (AC1, AC2, AC3, AC7, AC10):** `ctx.require(LEADS_MANAGE)` and `ctx.require(PROJECTS_MANAGE)`; `leads.service.get_lead_target` (archived → 404 unless already converted; foreign → 404); Lost → 409 `lead_lost` ("Move this lead out of Lost before converting it"). Team = the current user plus the lead's salesperson when they are a current team member (`orgs.service.system_get_member_access`). Prefill contract value = `proposals.core.service.get_signed_proposal_for_lead(...).total` (2-decimal string) else empty. Calls `system_convert_lead(source="manual", actor_user_id=ctx.user_id, team_user_ids=…, …)`.
- **`system_convert_lead` (AC3–AC9), one transaction, documented system function (the organization comes from a server-resolved record: the lead for manual, the signed proposal for S3-013):**
  1. `SELECT … FROM leads WHERE id=:lead AND organization_id=:org FOR UPDATE` (missing → `NotFoundError`; archived → 404 unless `include_archived`). The row lock serializes concurrent conversions of the same lead.
  2. `existing = projects.service_conversion.system_get_project_for_lead(...)` → return `already_converted=True` with that project; nothing is written and the contract value is unchanged (AC6).
  3. Lost and not `allow_lost` → `ConflictError("lead_lost")`.
  4. Clients: the lead's `lead_contacts` rows → `contacts.service.system_get_contact_summaries` → `type == "client"` are added; others counted in `contacts_skipped` (AC3).
  5. Team (system path when `team_user_ids is None`): the proposal sender if their current role is Owner or Project Manager, else the lead's salesperson if Owner or Project Manager, else every Owner (`orgs.service.system_get_member_access`); a project always gets at least one Owner/Project Manager.
  6. `system_create_project_for_lead(...)` with name (default lead title), street (default lead address), contract type/value/start date.
  7. Estimates: `estimates.header.service.system_attach_lead_estimates_to_project(db, organization_id=…, lead_id=…, project_id=…, actor_user_id=…, commit=False)` (S2-005; ids kept, idempotent) (AC4).
  8. Proposals: `proposals.core.service.system_attach_lead_proposals_to_project(..., commit=False)` (AC4).
  9. Lead: `status = won`, a `lead_status_changes` row (`from_status`, `to_status=won`, `origin = "user"` (manual) or `"proposal_signed"`, `changed_by_user_id = actor`), `acknowledged_at = coalesce(…, now())`, `updated_by` (AC5; S1-005's timeline reads this history).
  9b. **Hook (later sprints):** `await leads.conversion.hooks.run_project_converted_hooks(db, ProjectConverted(organization_id, lead_id, project_id, estimate_id, source, proposal_id, actor_user_id))` (S3-001 collector; only when a project was created, never on `already_converted`). `estimate_id`: the signed proposal's estimate (`proposal_id` given, via `proposals.core.service.system_get_proposal`), else the latest signed proposal's estimate for the lead (`SignedProposalRef.estimate_id`), else the newest Accepted estimate of the lead (`estimates.header.service.get_accepted_estimates`; system path: the proposal's estimate only), else `None`. A hook exception rolls back the whole conversion (AC8); for the signed path S3-013 marks `failed` and retries. Sprint 5 registers the original-budget hook; S3 has none, so no import of `budget` exists anywhere in leads.
  10. Audit `lead.converted {lead_id, project_id, project_number, source, contract_value (string or null), proposal_id, previous_status}`; actor = `actor_user_id`, metadata `{"actor": "system"}` plus `audit_extra` (e.g. signer name) when there is no user (AC9).
  11. Commit when `commit=True`. An `IntegrityError` on `uq_projects_org_lead` (a racing transaction that didn't lock the lead) rolls back and returns the existing project with `already_converted=True`.
- **Atomic (AC8):** every step uses `commit=False` functions in one session; any exception rolls everything back.

**Endpoints** (`leads/conversion/router.py`, tag `leads`; function names prefixed `conversion_`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/leads/{id}/conversion` | | `LeadConversionOut` | `LEADS_MANAGE` |
| `POST /api/v1/leads/{id}/convert` | `ConvertLeadIn` | 200 `ConversionResult` | `LEADS_MANAGE` (+ `PROJECTS_MANAGE` in the service) |
| `GET /api/v1/projects/{id}/source-lead` | | `SourceLeadOut \| null` | `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)` |

### Frontend
- `features/leads/conversion/LeadConvertSlot.tsx` (fills the S3-001 slot; uses `GET …/conversion`): converted → an `Alert` "Converted to project P-0001" (link) and "Its estimates and proposals are now on the project." (AC4, AC5); not converted and the user has `projects.manage` → "Convert to project" button; Lost → the button disabled with the hint "Move this lead out of Lost to convert it". Office never reaches leads; Field and others see nothing (AC10).
- `ConvertLeadDialog.tsx`: full-screen single-column `Sheet` below `md` (AC12): name, street, contract type (native select), contract value (S2 `MoneyInput`, prefilled string), start date (`<input type="date">`), confirm. Success → toast "Project P-0001 created. 2 clients added; 1 contact skipped because it isn't a client." and navigate to the project; `already_converted` → navigate to the existing project with an info toast. Invalidates `["org", orgId, "leads"]`, `["org", orgId, "projects"]`, `["org", orgId, "proposals"]`.
- `features/projects/frame/slots/ProjectSourceLeadSlot.tsx`: "Created from lead {title}", a link when `can_open`, plain text otherwise.

### Security and tenancy
- Manual conversion needs both `leads.manage` and `projects.manage` (Owner, Project Manager). The lead, its contacts, its estimates and proposals are all reached by `organization_id` from the lead row; S2's attach function re-checks that lead and project share the organization.
- One project per lead is enforced by the lead row lock and the partial unique index.
- Contract value is `NUMERIC(14,2)`/`Decimal`, audited when set.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/leads/conversion/test_convert.py::test_manual_convert_creates_project_with_number_and_preconstruction` |
| AC2 | `::test_prefill_signed_total_string`, `::test_prefill_empty_without_signed_proposal`, `::test_contract_value_audited` |
| AC3 | `::test_only_client_contacts_become_clients_and_skipped_count`, `::test_manual_team_user_and_salesperson`, `test_system_team.py::test_sender_then_salesperson_then_owners`, `::test_always_one_owner_or_pm` |
| AC4 | `::test_estimates_moved_same_ids` (S2 list on the project), `::test_proposals_appear_on_project_tab` |
| AC5 | `::test_lead_won_with_history_and_converted_link`, `::test_project_shows_source_lead` (link only for leads.manage) |
| AC6 | `::test_second_convert_returns_existing_already_converted_value_unchanged`, `test_concurrency.py::test_parallel_converts_one_project` (two sessions, `asyncio.gather`) |
| AC7 | `::test_lost_409_lead_lost`, `::test_archived_or_foreign_lead_404` |
| AC8 | `test_atomic.py::test_failure_after_each_step_rolls_back` (parametrized monkeypatch raising after project create, client link, estimate move, proposal move, status change), `test_hooks.py::test_hook_called_once_in_transaction_with_estimate_id`, `::test_hook_error_rolls_back_conversion`, `::test_hook_not_called_when_already_converted` (fake hook registered by monkeypatching `project_converted_hooks`) |
| AC9 | `test_system_path.py::test_no_user_org_from_record_audit_actor_system_with_proposal_ref`, `::test_allow_lost_for_signed` |
| AC10 | `test_permissions.py` (Owner/PM 200; Office, Field, Client, Sub 403) ; FE no button without `projects.manage` |
| AC11 | `sections/lead_conversion.py`: resource `lead_conversion` (table `leads`; api get `GET /api/v1/leads/{id}/conversion`; `actions=(ApiAction("POST /api/v1/leads/{id}/convert", lambda: {"name": "Converted"}),)`), `SCOPED_ROUTES` `GET /api/v1/projects/{id}/source-lead` (proof `test_isolation.py::test_source_lead_foreign_project_404`); `test_isolation.py::test_cannot_move_other_org_contacts_or_estimates` |
| AC12 | FE `ConvertLeadDialog.test.tsx` (full-screen below md, native date input, 44 px) |

### Risks and open questions
0. **Sequential edit after this ticket:** S4-001 will extend `ProjectBrief` (defined here, `{id, number, name}`) with `end_date`. S4-001 must start after S3-012 merges; it is not a parallel edit.
1. The new-project team rule for system conversions follows AC3 exactly; an organization whose only Owner was removed cannot exist (S0-007 last-owner rule), so the fallback always finds someone.
2. Archived leads: the manual path refuses them (AC7); the system path (S3-013) converts them anyway with `include_archived=True`, because a signature is binding. Flag for the product manager to confirm.

### Work split and order
1. backend-dev: migration, projects and contacts additions, conversion service and routes, section, tests; `make gen-api`.
2. frontend-dev: convert slot and dialog, project source-lead slot.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
