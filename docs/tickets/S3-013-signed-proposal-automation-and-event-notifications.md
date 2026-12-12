# S3-013: Signing automation and event notifications (auto-convert, viewed, signed, declined, new website lead)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals, M2 Leads, M15 Notifications |
| Size | M |
| Dependencies | S3-004, S3-009, S3-010, S3-012, S1-006 |
| Branch | `ticket/S3-013-signed-proposal-automation-and-event-notifications` |

---

## User story
As a **builder**, I want **a signed proposal to turn its lead into a project with the signed price, and to be told when a client views, signs or declines or when a website lead arrives**, so that **I can call while the client is still thinking and start the job the day they sign**.

## Context
MVP spec M5 ("On signing: the lead is marked Won and becomes a project, the contract value is set, and the team is notified"), M15 and the S1 deferrals of the new-lead notification (S1-003, S1-006, S1-007). It connects what the other tickets built, using the extension points from S3-001: the "proposal signed" subscribers (conversion via S3-012, notifications), the viewed and declined actions (S3-009) and the "lead created from public form" hook. It uses the notification service and event keys (S3-004, S3-001). A failure here must never undo a valid signature or break the public lead form. Full review applies (money, financial documents).

## Acceptance criteria
- [ ] AC1: Auto-convert. When a proposal attached to a lead is signed, the lead becomes Won and a project is created through S3-012: name from the lead title, clients from the lead's contacts, the estimate carried over, status Pre-construction, and **contract value equal to the signed proposal total as a string** (for example `249999.99`, tax included, excluded optional items left out, never recalculated).
- [ ] AC2: Idempotent. Running the subscriber twice (retry, parallel calls) leaves one project and changes nothing the second time.
- [ ] AC3: Already converted or project proposal. If the lead was converted manually before signing, no second project is created and the existing project's contract value is set to the signed total only when empty. For a proposal attached to an existing project, no project is created and the contract value is set only when empty. When a different value is kept, the audit entry records "signed total vs project value".
- [ ] AC4: Competing proposals. Other Sent proposals for the same lead become Voided (reason "Another proposal was signed", link revoked, audit entry); Drafts, Declined and Voided ones are untouched. A lead already Lost is set to Won and converted (the audit entry notes the previous status).
- [ ] AC5: Failure isolation. If conversion fails, the proposal stays Signed, the error is logged, nothing is half-saved, the job retries safely, and the proposal detail shows "The project could not be created automatically" with a "Convert to project" button for Owner and Project Manager (S3-012). On success the proposal detail links to the project and the lead shows "Converted to project P-0001". An audit entry links proposal, lead and project with actor "system" and the signer's name.
- [ ] AC6: Proposal notifications. First view of a Sent proposal notifies the sender and the lead's salesperson with "<Client name> viewed <title>" (later views, builder previews and invalid links send nothing). Signed notifies the sender, the salesperson and every Owner with "Proposal signed: <title>, $<total>" (2 decimals) naming the signer and time. Declined notifies the same people with a reason excerpt (up to 200 characters). Each links to the proposal detail. People without `proposals.view` are dropped; Owners still receive when the sender is no longer a member.
- [ ] AC7: New website lead. When the public form creates a lead, a `lead.new_from_form` notification "New lead: <title>" goes to the lead's salesperson if set, otherwise every Owner and Project Manager (people without `leads.manage` dropped), with project type, contact name and a message excerpt (up to 200 characters, escaped), linking to the lead. The email never includes the prospect's phone or email address. Spam-rejected submissions (honeypot, rate limit, validation) create no lead and no notification.
- [ ] AC8: Delivery rules. Defaults are in-app plus email (Mailpit) with no cost, margin or internal notes; preferences from S3-004 are honored; a job retry or double run sends one notification and one email per recipient and event (dedupe key); a failing notification or email never fails the view, signing, decline or public form response (the form still returns success and the lead is saved; test with a failing sender), and notifications queue after commit.
- [ ] AC9: Permissions and tenancy: the subscribers run as system actions with the organization taken from the stored record; no endpoint calls them. Notifications reach only members of the record's organization (tests with mismatched ids and two forms in two organizations); a signed proposal never converts another organization's lead or estimates.
- [ ] AC10: Mobile: tapping each notification in the bell opens the proposal or lead at 375 px.

## Out of scope
- Notifying the client (the signed-copy email is S3-011); SMS, push, digests, batching bursts of leads, reminders to unopened proposals.
- Notifications for lead status changes, comments (only mentions, S3-005) or manual leads.
- Schedule, budget or invoices from a signature (later sprints).

## Dependencies
- **Depends on:** S3-004 (notifications), S3-009 (viewed and decline actions), S3-010 (signed event), S3-012 (conversion service), S1-006 (public form).
- **Blocks:** S3-014.
- **Can be built in parallel with:** S3-011 (it owns its own subscriber files).

---

## Technical approach
*(cto-architect)*

Owns the handler bodies of `backend/app/modules/proposals/subscribers/signed_conversion.py` and `proposals/subscribers/notifications.py`, `backend/app/modules/leads/subscribers/new_lead_notify.py` (all stubs from S3-001), `frontend/src/features/proposals/detail/slots/ProposalAutomationSlot.tsx`, and tests under `backend/tests/proposals/subscribers/` and `backend/tests/leads/subscribers/`. No migration, no endpoint, no new event key (the five keys exist from S3-001). Every handler is a queued job (`enqueue()` after commit via `publish_after_commit`), so a failure here never affects the view, sign, decline or form response that published the event.

### Data
No schema change. Writes `proposals.post_sign_status` (`pending` set by S3-010 → `succeeded` / `failed`) and `post_sign_project_id` (S3-006 columns), projects' contract value through S3-012's service, and notifications through S3-004's `notify`.

### Backend
**1. Auto-convert (`signed_conversion.py`, job `proposals.on_signed.convert`, payload `ProposalEvent`).**
```python
async def handle(db, event: ProposalEvent) -> None
```
1. `p = core.service.system_get_proposal(db, organization_id=event.organization_id, proposal_id=event.proposal_id)`. Missing (wrong or mismatched organization), not Signed, `p.signature_id != event.signature_id`, or `post_sign_status == "succeeded"` → return without writing (AC2, AC9).
2. **Lock order is lead → proposal**, the same as S3-012's manual conversion (which locks the lead and then updates proposal rows), so a manual conversion racing the job can't deadlock.
3. **Lead proposals (`p.lead_id` set):** `res = leads.conversion.service.system_convert_lead(db, organization_id=p.organization_id, lead_id=p.lead_id, source="proposal_signed", proposal_id=p.id, proposal_sender_user_id=p.sent_by_user_id, contract_value=p.total, allow_lost=True, include_archived=True, audit_extra={"signer_name": p.signer_name, "proposal_number": p.number}, commit=False)` (AC1, AC4: a Lost lead becomes Won and S3-012's audit records the previous status). The contract value is the stored `proposals.total` (`Decimal`, NUMERIC(14,2)), never recalculated; it already includes tax and excludes non-included optional lines (AC1). If `res.already_converted` → step 5 on `res.project.id` (AC3).
4. **Project proposals (`p.lead_id` NULL):** no project is created; step 5 on `p.project_id` (AC3).
5. **Contract value when not freshly created:** `changed = projects.service_conversion.system_set_contract_value_if_empty(db, organization_id=…, project_id=…, value=p.total, actor_user_id=None, audit_metadata={"actor": "system", "proposal_id": str(p.id)}, commit=False)`. When `False` and the project's value differs from `p.total`, audit `proposal.contract_value_kept {signed_total: "249999.99", project_value: "240000.00", project_id}` (AC3; read through `projects.service_conversion.system_get_contract_value(...)`).
6. **Competing proposals (AC4), lead proposals only:** `SELECT id FROM proposals WHERE organization_id=:org AND lead_id=:lead AND status='sent' AND id <> :p ORDER BY id FOR UPDATE` (same module; ordered ids avoid deadlocks), then for each `sending.service.system_void_proposal(db, organization_id=…, proposal_id=…, reason="Another proposal was signed", commit=False)` (revokes the link, writes `proposal.voided` with actor system). Draft, Declined and Voided proposals are untouched.
7. `queries.lock_proposal(...)`; `post_sign_status = "succeeded"`, `post_sign_project_id = project id`; audit `proposal.post_sign_completed {proposal_id, lead_id, project_id, project_number, contract_value, signer_name}` with actor NULL and metadata `{"actor": "system"}` (AC5).
8. `commit_and_run_deferred(db)`.
- **Failure (AC5):** any exception → `rollback()` (nothing half-saved, because every call above is `commit=False` in one transaction), then in a fresh transaction `UPDATE proposals SET post_sign_status='failed' WHERE id=:id AND organization_id=:org AND post_sign_status <> 'succeeded'`, commit, log `post_sign_failed` (ids and error class only), re-raise so QStash retries. A later retry (or a manual conversion followed by a retry) runs the same steps and ends `succeeded`. The proposal stays Signed in every case.
- **Idempotence (AC2):** step 1 stops a re-run after success; parallel runs serialize on the lead lock, and the second gets `already_converted=True` from S3-012 and finds the contract value already set (no audit, because `changed` is `False` and values are equal).

**2. Proposal notifications (`notifications.py`; jobs `proposals.on_viewed.notify`, `proposals.on_signed.notify`, `proposals.on_declined.notify`).** Shared helpers in the same file:
```python
async def _recipients(db, p: ProposalRecord, *, include_owners: bool) -> set[UUID]
    # {p.sent_by_user_id} | {lead salesperson via leads.service.system_get_lead_brief(...)} | (every Owner via orgs.service.system_get_member_access if include_owners)
    # None values dropped; notify() then drops non-members, removed members and anyone without proposals.view (AC6)
def _usd(value: Decimal) -> str          # "$249,999.99" (quantize to 2 places, thousands separators; no float)
def _excerpt(text: str | None, limit: int = 200) -> str   # whitespace collapsed, cut at limit with "…"
```
Each handler: `p = system_get_proposal(...)` (missing or org mismatch → return); `tz = ZoneInfo(p.branding["time_zone"])`; build the message; `notify(db, organization_id=p.organization_id, event_key=…, recipient_user_ids=…, title=…, body=…, link_path=f"/proposals/{p.id}", dedupe_key=…, payload={"proposal_id": str(p.id)})`; `commit_and_run_deferred(db)`.
| Event | Recipients | Title | Body | Dedupe key |
|---|---|---|---|---|
| viewed (published by S3-009 on the first view only) | sender, salesperson | "{recipient_name} viewed {title}" | "First opened {local time with zone}." | `proposal.viewed:{id}:r{revision}` |
| signed | sender, salesperson, every Owner | "Proposal signed: {title}, {_usd(total)}" | "Signed by {signer_name} on {local time with zone}." | `proposal.signed:{id}` |
| declined | sender, salesperson, every Owner | "Proposal declined: {title}" | "{recipient_name} declined on {local time}." + (" Reason: " + `_excerpt(decline_reason)`) | `proposal.declined:{id}:r{revision}` |
Later views publish nothing (S3-009), builder previews have no event, and invalid links never reach a proposal (AC6). Messages contain only the title, client name, signer, times, the reason excerpt and (signed) the sell total: never cost, margin or internal notes (AC8). Emails escape all text (S3-004's Jinja templates autoescape; the bell renders text, never HTML).

**3. New website lead (`leads/subscribers/new_lead_notify.py`, job `leads.on_created_from_form.notify`, payload `LeadCreatedEvent{organization_id, lead_id}`).** Same module as the leads tables, so it reads its own models:
1. Load the lead by `(organization_id, lead_id)`; missing → return (AC9).
2. Recipients: the salesperson if set, otherwise every Owner and Project Manager (`orgs.service.system_get_member_access`); `notify` drops anyone without `leads.manage` (AC7).
3. Contact name: the lead's primary contact via `contacts.service.system_get_contact_summaries` (S3-012). Message excerpt: the text after the first blank line of the S1-006 composed notes (that is the visitor's message; the Name/Email/Phone lines before it are never used), `_excerpt(…, 200)`.
4. `notify(event_key="lead.new_from_form", title="New lead: {title}", body="{project type label or 'Project type not given'} · {contact name}" + "\n" + excerpt, link_path=f"/leads/{lead_id}", dedupe_key=f"lead.new_from_form:{lead_id}")`; `commit_and_run_deferred`.
- The prospect's phone and email never appear in the title, body or payload (AC7). Honeypot, rate-limited and invalid submissions create no lead, so S1-006 (as edited by S3-001) publishes nothing (AC7). A failing enqueue or email never changes the form response (S3-001 logs and continues; S3-004 email failures stay inside the email job) (AC8).

**Tenancy (AC9).** The organization always comes from the stored record that the payload's ids resolve to with **both** `organization_id` and id in the `WHERE` clause; a payload with mismatched ids finds nothing and writes nothing. There are no endpoints; the jobs are reachable only through the signed QStash callback (S0-004). Conversion only touches the proposal's own lead, estimates and proposals (S3-012 and S2 re-check the organization).

### Frontend
- `ProposalAutomationSlot.tsx` (Signed proposals; uses S3-006's `useProposal(proposalId)` data `post_sign` and the S1-008 project query for the number):
  - `pending` → "Creating the project…" with a spinner (`role="status"`); refetch every 3 s for up to 60 s.
  - `succeeded` → "Project {number} was created from this proposal" (or "Contract value set on project {number}" for project proposals) with a link to `/projects/{id}`.
  - `failed` → `Alert` "The project could not be created automatically." For users with `leads.manage` and `projects.manage`, a "Convert to project" button that opens S3-012's `ConvertLeadDialog` (imported from `features/leads/conversion/`, lead id from the proposal's lead parent, contract value prefilled from the signed total). After a manual conversion the slot reads `GET /api/v1/leads/{id}/conversion` and shows the project link even while `post_sign_status` is still `failed`.
- Bell items link to `/proposals/{id}` and `/leads/{id}` (AC10); S3-004 already navigates and closes the popover. No new components otherwise.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/subscribers/test_signed_conversion.py::test_signed_lead_proposal_creates_project` (name, clients, estimate attached, pre_construction, contract value `"249999.99"` string in the API, tax included, excluded optional left out) |
| AC2 | `::test_handler_twice_one_project_no_changes` (row counts and audit count unchanged), `::test_parallel_handlers_one_project` (`asyncio.gather` with two sessions) |
| AC3 | `::test_already_converted_value_set_when_empty`, `::test_already_converted_value_kept_audit_signed_vs_project`, `::test_project_proposal_no_project_created_value_if_empty` |
| AC4 | `::test_competing_sent_voided_with_reason_link_revoked_audit`, `::test_draft_declined_voided_untouched`, `::test_lost_lead_won_and_converted_previous_status_audited` |
| AC5 | `::test_conversion_failure_rolls_back_marks_failed_proposal_signed` (monkeypatch `system_convert_lead` to raise), `::test_retry_after_failure_succeeds`, `::test_manual_convert_then_retry_succeeds_without_second_project`, `::test_post_sign_completed_audit_system_actor_signer_name`; FE `ProposalAutomationSlot.test.tsx` (pending, succeeded link, failed alert with button only for Owner/PM, link after manual conversion) |
| AC6 | `test_proposal_notifications.py::test_first_view_notifies_sender_and_salesperson`, `::test_second_view_preview_invalid_link_no_notification` (with S3-009 endpoints and inline jobs), `::test_signed_title_total_two_decimals_signer_time`, `::test_declined_reason_excerpt_200`, `::test_without_proposals_view_dropped`, `::test_removed_sender_owners_still_notified`, `::test_link_path_to_detail` |
| AC7 | `tests/leads/subscribers/test_new_lead_notify.py::test_salesperson_else_owners_and_pms`, `::test_without_leads_manage_dropped`, `::test_content_type_contact_excerpt_escaped` (message with `<script>` renders escaped in the email HTML), `::test_no_phone_or_email_anywhere` (title, body, payload, rendered email), `::test_honeypot_ratelimit_validation_no_notification` |
| AC8 | `::test_defaults_inapp_and_email_mailpit` (MemoryEmailSender in tests), `::test_preferences_honored`, `::test_retry_one_notification_one_email` (dedupe), `::test_failing_sender_form_still_succeeds_lead_saved`, `::test_failing_notify_does_not_fail_view_sign_decline` (enqueue raising), `::test_no_cost_or_margin_in_bodies` (S3-006 `FORBIDDEN_KEYS` values) |
| AC9 | `test_tenancy.py::test_mismatched_org_payload_writes_nothing` (each handler), `::test_two_forms_two_orgs_notify_only_own_members`, `::test_signed_never_converts_other_org_lead`, `::test_no_route_reaches_handlers` (route table scan) |
| AC10 | FE `NotificationItem` link test for both kinds; Playwright step in S3-014 at 375 px |

### Risks and open questions
1. Step 5 reads the project's value with `projects.service_conversion.system_get_contract_value` (added by S3-012, so this ticket edits no S3-012 file). It also calls S3-008's `system_void_proposal` (merged before S3-009/S3-010, which this ticket depends on).
2. A signature on a lead that was archived still converts it (binding signature); flagged in S3-012 for the product manager.
3. Notification bursts (many website leads) are not batched (out of scope).

### Work split and order
1. backend-dev: the three handlers with tests (conversion first; it is the money path).
2. frontend-dev: `ProposalAutomationSlot`.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
