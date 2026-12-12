# S3-008: Send a proposal by email link, resend, revise, void and tracking

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals |
| Size | M |
| Dependencies | S3-006, S0-006, S1-003 |
| Branch | `ticket/S3-008-send-proposal-and-tracking` |

---

## User story
As a **project manager**, I want **to email the proposal to the homeowner as a secure link, see whether they opened and signed it, and safely correct it after sending**, so that **the client needs no password and I always know where the deal stands**.

## Context
MVP spec M5 ("Send by email link; the client doesn't need a password" and "Track sent, viewed (timestamp) and signed") and section 8 (signed, expiring links). The link is a **document-scoped access token, not a login**: it creates no session. S0-009's magic-link tokens are single-use sign-in tokens, so a multi-use, proposal-scoped token is needed; the architect decides whether to extend that mechanism. The document hash stored at send is what the client later signs (S3-010), so any edit after sending must revoke the old link and yield a new hash. Viewed, signed and declined times come from S3-009 and S3-010; this ticket builds the timeline that shows them. Lead stage: sending moves a lead to Proposal Sent (S1-003); Won comes with signing (S3-013). Full review applies (public links, financial documents).

**S2 interface needed:** `estimates.service.mark_sent` on send and `reopen` on revise or void.

## Acceptance criteria
- [ ] AC1: Send. A Draft that passes `check_ready_to_send` can be sent by a user with `proposals.manage`: choose a recipient among the lead's or project's contacts that have an email (default the primary; others without email are not offered), optionally edit the subject and a plain-text message (up to 1,000 characters). The status becomes Sent and sent time, recipient, sender and revision are stored. A Draft not ready returns 422 listing missing items.
- [ ] AC2: Email. A job sends through `EmailSender` (Mailpit) with organization name, the message, a button and plain-text link to `/p/<token>` and the expiry date; default subject "<Organization> sent you a proposal: <title>"; no prices or internal data beyond the title.
- [ ] AC3: Token. At least 256 bits of randomness, only its hash stored, valid for this proposal revision and recipient, expires 30 days after sending, creates no session, never written to logs (tests check the stored value and captured logs).
- [ ] AC4: Document hash. SHA-256 of the canonical proposal content (snapshot, detail level, sections, schedule, total; not dates or revision) is stored at send; identical when nothing changed, different when anything changed (unit tests).
- [ ] AC5: Side effects in one transaction. A lead in New, Contacted or Estimating moves to Proposal Sent through the leads service (a Won or Lost lead is unchanged; a project proposal changes no lead); the estimate is marked Sent through the S2 interface.
- [ ] AC6: Double send. Two quick presses or a retry with the same idempotency key queue exactly one email and return the existing result.
- [ ] AC7: Resend. "Resend email" sends the same link and revision again, at most 5 per proposal per 24 hours (429 after).
- [ ] AC8: Revise. On a Sent unsigned proposal, "Revise" with confirmation revokes the link immediately, returns the status to Draft, clears the hash and reopens the estimate; the old link then reports "This proposal has been updated" (S3-009). Sending again creates a **new token**, increments the revision and stores the new hash: after an edit the hash differs, and the old token never works again (tested in both orders). A Declined proposal can be revised and sent again.
- [ ] AC9: Void. An Owner or Project Manager can void a Sent proposal (optional reason): link revoked, status Voided, estimate reopened. A Signed proposal cannot be revised or voided (409).
- [ ] AC10: Expiry. A Sent proposal past expiry shows "Expired" for the builder; "Send a new link" issues a new token and revision for the same content (same hash) with a new 30-day expiry.
- [ ] AC11: Timeline. The detail slot shows Created, Sent (to whom, when), Viewed (first time, view count), Signed (signer, time) and Declined (time, reason) in the organization's time zone, "Not yet" where missing; Viewed, Signed and Declined fill in when S3-009 and S3-010 merge. The list shows the same dates.
- [ ] AC12: Delivery failure. If the email job fails after retries, the proposal stays Sent, shows "Email could not be delivered" with "Resend", and the error is logged.
- [ ] AC13: Audit. Send, resend, revise, void and new-link write `audit_log` entries (actor, proposal, revision, hash, recipient).
- [ ] AC14: Permissions: only Owner and Project Manager send, resend, revise, void (403 for Office, Field, Client, Sub); Office sees the timeline read-only.
- [ ] AC15: Tenancy: another organization cannot send, revise, void or read the timeline (404); a recipient contact from another organization is rejected. Tables registered (`proposals_send` section) with get, list and update tests plus action tests for send, revise and void.
- [ ] AC16: Mobile (375 px): the send dialog is a full-screen single-column sheet with 44 px controls; the timeline is a vertical list.

## Out of scope
- The client's page, viewed tracking, decline and signing (S3-009, S3-010).
- SMS sending, bounce feeds, scheduled sends, reminders, several recipients or CC, a custom link lifetime, PDF attached to the email.

## Dependencies
- **Depends on:** S3-006 (proposal, readiness check), S0-006 (email, queue), S1-003 (lead status).
- **Blocks:** S3-009.
- **Can be built in parallel with:** S3-007, S3-003, S3-004, S3-005, S3-012.

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/access_links/**` (new generic module, **DR-0011**), `backend/app/modules/proposals/sending/**`, `backend/app/templates/email/proposal_sent.*.j2`, `tests/tenancy/sections/proposals_send.py` and `access_links.py`, `frontend/src/features/proposals/sending/**`, `detail/slots/ProposalSendSlot.tsx`. Writes the S3-006 columns `revision`, `sent_*`, `recipient_*`, `expires_at`, `document_hash`, `branding`, `voided_*` through S3-006's `queries.lock_proposal`/`status.assert_transition`. Requires DR-0011 to be accepted; if rejected, Resend (AC7) would issue a new link each time and the product manager would reword AC7.

**Decision on the S0-009 question:** the S0-009 `auth_tokens` mechanism is not extended. It is single-use, global (no `organization_id`) and session-oriented. Proposal links are multi-use, revocable, extendable document capabilities that create no session, so they get the small `access_links` module, which S5 change orders and S6 invoices reuse.

### Data (one add-only migration `…_access_links_and_proposal_sends`)
`access_links`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `subject_type` | `varchar(40) NOT NULL` (`proposal`; later `change_order`, `invoice`) |
| `subject_id` | UUID NOT NULL |
| `recipient_email` | `varchar(320) NOT NULL`; `recipient_contact_id` UUID NULL FK `contacts.id` |
| `revision` | `int NOT NULL` |
| `salt` | `bytea NOT NULL` (32 random bytes) |
| `token_hash` | `bytea NOT NULL`, `uq_access_links_token_hash` |
| `expires_at` | `timestamptz NOT NULL` |
| `revoked_at` | `timestamptz NULL`; `revoked_reason varchar(30) NULL` (`revised`, `voided`, `replaced`) |
| `created_by_user_id` | UUID NULL; `created_at` |

Index `ix (organization_id, subject_type, subject_id, created_at DESC)`.

`proposal_sends` (one row per email of the proposal link)
| Column | Type / rule |
|---|---|
| `id`, `organization_id` (NOT NULL FK), `proposal_id` (NOT NULL FK) | |
| `kind` | `varchar(12) NOT NULL` CHECK in (`send`,`resend`,`new_link`) |
| `revision` | `int NOT NULL`; `link_id` UUID NOT NULL FK `access_links.id` |
| `recipient_name varchar(120)`, `recipient_email varchar(320) NOT NULL` | |
| `subject varchar(200) NOT NULL`, `message varchar(1000) NULL`, `document_hash char(64) NOT NULL` | |
| `sent_by_user_id` | UUID NULL |
| `idempotency_key` | `varchar(100) NULL` |
| `email_status` | `varchar(10) NOT NULL` CHECK in (`pending`,`sending`,`sent`,`failed`,`cancelled`); `email_attempts smallint default 0`; `email_sent_at NULL` |
| `created_at` | |

Unique `(organization_id, proposal_id, idempotency_key) WHERE idempotency_key IS NOT NULL`; `ix (organization_id, proposal_id, created_at DESC)`.

### Backend
**1. `access_links` service (generic, reusable).**
```python
@dataclass(frozen=True) class LinkRecord:
    id: UUID; organization_id: UUID; subject_type: str; subject_id: UUID; recipient_email: str; recipient_contact_id: UUID | None
    revision: int; created_at: datetime; expires_at: datetime; revoked_at: datetime | None; revoked_reason: str | None
    def state(self, now: datetime) -> Literal["active", "expired", "revoked"]
async def issue_link(db, *, organization_id: UUID, subject_type: str, subject_id: UUID, recipient_email: str,
                     recipient_contact_id: UUID | None, revision: int, ttl: timedelta, created_by_user_id: UUID | None) -> LinkRecord
async def link_token(db, *, organization_id: UUID, link_id: UUID) -> str     # rebuilds the token: base64url(HMAC-SHA256(derive_key("access-link"), id.bytes + salt)), 43 chars
def link_url(token: str, *, path_prefix: str) -> str                         # f"{APP_BASE_URL}{path_prefix}{token}", e.g. "/p/"
async def resolve_link(db, token: str, *, subject_type: str) -> LinkRecord   # malformed (not ^[A-Za-z0-9_-]{43}$), unknown or other subject type -> LinkInvalidError
async def revoke_links(db, *, organization_id: UUID, subject_type: str, subject_id: UUID, reason: str, except_link_id: UUID | None = None) -> int
async def extend_link(db, *, organization_id: UUID, link_id: UUID, expires_at: datetime) -> None   # S3-010: 90 days after signing
async def get_active_link(db, *, organization_id: UUID, subject_type: str, subject_id: UUID) -> LinkRecord | None   # latest non-revoked
```
- `errors.py`: `LinkInvalidError(NotFoundError)`, code `link_invalid`, "This link isn't valid." (the only error this module raises; subjects map expired/revoked to their own codes).
- All functions are documented system functions (no `ctx`): links are resolved by token for anonymous clients; the organization always comes from the link row. No commit inside. Tokens and token hashes are never logged or put in job payloads.

**2. Document hash (`sending/hashing.py`, AC4; S3-010 reuses).**
```python
def signable_content(p: ProposalRecord) -> dict[str, Any]
    # {"v": 1, "number", "title", "detail_level", "included_line_ids": sorted [str],
    #  "snapshot": p.snapshot (strings/ints/bools only), "sections": {"intro", "scope", "exclusions", "terms"} (sanitized JSON or None),
    #  "schedule": {"kind", "rows": [{"label", "percent", "amount"}]}, "subtotal", "tax", "total"}   (money as 2-decimal strings)
    # excludes dates, revision, ids of rows, status and branding
def compute_document_hash(p: ProposalRecord) -> str     # signatures.service.document_hash(signable_content(p))
```

**3. Sending service (`sending/service.py`).** All write functions `ctx.require(PROPOSALS_MANAGE)`, lock the proposal with `core.queries.lock_proposal`, check `base_version` where given, use `core.status.assert_transition`, bump `lock_version`, write audit, and finish with `commit_and_run_deferred`.
```python
async def get_send_options(db, ctx, proposal_id: UUID) -> SendOptionsOut     # recipients with email, default subject, readiness
async def send_proposal(db, ctx, proposal_id: UUID, data: SendIn, *, idempotency_key: str | None) -> SendResultOut
async def resend_email(db, ctx, proposal_id: UUID) -> SendResultOut
async def revise_proposal(db, ctx, proposal_id: UUID, data: ReviseIn) -> ProposalOut
async def void_proposal(db, ctx, proposal_id: UUID, data: VoidIn) -> ProposalOut
async def send_new_link(db, ctx, proposal_id: UUID) -> SendResultOut
async def get_timeline(db, ctx, proposal_id: UUID) -> TimelineOut              # PROPOSALS_VIEW
# system interface
async def system_void_proposal(db, *, organization_id: UUID, proposal_id: UUID, reason: str, commit: bool = False) -> bool   # S3-013 (competing proposals); only Sent; returns False otherwise
```
- **Recipients (AC1, AC15):** lead proposals: `leads.service.get_lead` contacts with an email; project proposals: `projects.service_people.get_people` clients with an email; primary (or first) is the default. `recipient_contact_id` not in that list (including another organization's contact) → 422 `invalid_recipient`, field `body.recipient_contact_id`.
- **Send (AC1–AC6, AC13):** `SendIn{recipient_contact_id: UUID, subject: str | None (≤200), message: str | None (≤1000, plain text), base_version: int | None}`; header `Idempotency-Key` (≤100 chars; the app sends one per dialog). (1) If a `proposal_sends` row with this key exists → return its result (AC6). (2) Lock; status must be `draft` (a second press without key while already Sent → 409 `already_sent`); `core.service.check_ready_to_send` not ready → 422 `not_ready` with one `details` item per missing code. (3) `revision += 1`; `document_hash = compute_document_hash(p)`; `branding = {organization_name: orgs.service.get_current_organization(ctx).name, time_zone: str(orgs.service.get_org_timezone(ctx)), reply_to_name, reply_to_email: auth.service.get_user_email(ctx.user_id)}`. (4) `link = access_links.issue_link(subject_type="proposal", …, revision, ttl=30 days)`. (5) Proposal: `status=sent`, `sent_at`, `sent_by_user_id`, `recipient_*`, `client_contact_id/client_name` = recipient, `expires_at = link.expires_at`, `first_viewed_at=NULL`, `view_count=0`, `declined_at/decline_reason=NULL`. (6) Insert `proposal_sends(kind="send", email_status="pending", idempotency_key)`. (7) **Same transaction (AC5):** lead proposals (`lead_id` set, `project_id` NULL): `leads.service.advance_to_proposal_sent(db, ctx, lead_id, commit=False)`; estimate: if `estimates.header.service.get_estimate(...).status == "draft"` → `estimates.versions.service.mark_sent(db, ctx, estimate_id, commit=False)` (already Sent → skip; see S2 gap). (8) Audit `proposal.sent {revision, document_hash, recipient_email, total}`. (9) `publish_proposal_event(db, ProposalEvent(kind=sent, revision))` (S3-007's subscriber generates the client PDF) and `defer(enqueue("proposals.send_email", SendEmailPayload{organization_id, send_id}))`. (10) `commit_and_run_deferred`.
- **Email job `proposals.send_email` (AC2, AC12):** claims the row (`pending|failed → sending`, commit); if the link is revoked or the proposal is no longer Sent → `cancelled`; token via `access_links.link_token` (rebuilt in the job, never in the payload); `render_email("proposal_sent", organization_name, title, message, url=link_url(token, path_prefix="/p/"), expires_on=formatted in the org time zone, sender_name, sender_email)`; default subject "{Organization} sent you a proposal: {title}"; no prices. Success → `sent`; failure → `failed`, commit, log `proposal_email_failed` (ids only), re-raise for QStash retries. After the last retry the row stays `failed` and the timeline shows "Email could not be delivered" with Resend (AC12); the proposal stays Sent.
- **Resend (AC7):** status Sent and link active; count `proposal_sends` of this proposal with `kind in (resend, new_link)` in the last 24 h; ≥ 5 → `RateLimitedError` (429, `Retry-After`); insert `kind="resend"` with the **same** `link_id` and revision; enqueue the email (same token); audit `proposal.resent`.
- **Revise (AC8):** Sent (not signed) or Declined → Draft: `access_links.revoke_links(reason="revised")`, `document_hash=NULL`, `expires_at=NULL`; estimate: if its status is `sent` → `estimates.versions.service.reopen_as_draft(db, ctx, estimate_id, commit=False)` (a newer version or another state → skip, see S2 gap); audit `proposal.revised {revision}`. The next send issues a new link, increments the revision and stores a new hash.
- **Void (AC9):** Sent → Voided (`voided_at`, `voided_by_user_id`, `void_reason ≤ 500`); revoke links (`voided`); reopen the estimate as above; audit `proposal.voided`. Signed → 409 `already_signed`; Draft → 409 (archive instead). `system_void_proposal` does the same without a user (actor NULL, metadata `{"actor": "system"}`).
- **New link (AC10):** only when Sent and `expires_at < now`; revoke the old link (`replaced`); `revision += 1`; new link (30 days); the recomputed hash must equal the stored one (else 409 `document_changed`; cannot happen while Sent); `proposal_sends(kind="new_link")`; email; audit `proposal.new_link`.
- **Timeline (AC11):** `TimelineOut{created: {at, by}, sends: [{kind, revision, at, by, recipient_name, recipient_email, email_status}], viewed: {first_at, count} | None, signed: {at, signer_name} | None, declined: {at, reason} | None, voided: {at, reason} | None, expires_at, effective_status, email_failed: bool, time_zone}` from the proposal columns and `proposal_sends`. Viewed/signed/declined fill in when S3-009/S3-010 write their columns.

**Endpoints** (`sending/router.py`, tag `proposals`, function names prefixed `send_`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/proposals/{id}/send-options` | | `SendOptionsOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/send` | `SendIn`, header `Idempotency-Key` | `SendResultOut{proposal_id, status, revision, send_id, expires_at}` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/resend` | | 202 `SendResultOut`; 429 | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/revise` | `ReviseIn{base_version}` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/void` | `VoidIn{reason, base_version}` | `ProposalOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/new-link` | | `SendResultOut` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposals/{id}/timeline` | | `TimelineOut` | `PROPOSALS_VIEW` |

### Frontend (`features/proposals/sending/`)
- `ProposalSendSlot.tsx` (fills the S3-001 slot): an action bar for managers by effective status: Draft → "Send" (disabled with the checklist link when not ready); Sent → "Resend email", "Revise" (`AlertDialog`: "The current link stops working. You can edit and send again."), "Void" (dialog with optional reason); Expired → "Send a new link"; Declined → "Revise". Below it `ProposalTimeline`.
- `SendProposalSheet.tsx`: full-screen single-column `Sheet` below `md` (AC16): recipient `RadioGroup` (name + email; contacts without email are not listed; empty → "Add an email address to a contact first"), subject `Input` (default shown), message `Textarea` with a 1,000-character counter, a note "The link expires in 30 days", "Send" with a per-open `crypto.randomUUID()` `Idempotency-Key`; 422 `not_ready` shows the missing items.
- `ProposalTimeline.tsx`: vertical `<ol>` (Created, Sent to whom/when, Viewed (first time, count), Signed (signer, time), Declined (time, reason), Voided) with times via `formatDateTime(iso, time_zone, {withZone: true})` and "Not yet" where missing; an `Alert` "Email could not be delivered" with "Resend" when `email_failed`.
- `api.ts` hooks; every mutation invalidates `["org", orgId, "proposals"]`.

### Security and tenancy
- **Token (AC3, DR-0011):** 256-bit HMAC-derived token, only its keyed hash stored; never in API paths, logs, job payloads or responses (the email is the only carrier); no session or cookie is created. A revoked or expired link never resolves to an active state.
- Every builder route is org-scoped and permission-checked; the recipient must be a contact of the proposal's own lead or project.
- Lead status and estimate status change inside the same transaction as the send (AC5).
- Audit for send, resend, revise, void, new link (AC13).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/sending/test_send.py::test_send_stores_status_recipient_sender_revision`, `::test_contacts_without_email_not_offered`, `::test_not_ready_422_lists_missing` |
| AC2 | `test_send_email_job.py::test_email_content` (MemoryEmailSender: org name, message, button and plain `/p/<token>` link, expiry date, default subject; no `$` amount or total string) |
| AC3 | `tests/access_links/test_tokens.py::test_token_256_bits_and_only_hash_stored` (stored `token_hash` ≠ token, no column contains it), `::test_token_not_in_logs` (capture structlog output and the email job payload during a full send), `::test_no_session_cookie`, `::test_expires_30_days`, `::test_resolve_rejects_malformed_and_other_subject` |
| AC4 | `test_hashing.py` (unit): identical content → same hash; each changed field (title, a section, a schedule amount, detail level, total) → different; dates/revision/status changes → same |
| AC5 | `test_send.py::test_lead_moves_to_proposal_sent_from_new_contacted_estimating`, `::test_won_or_lost_lead_unchanged`, `::test_project_proposal_changes_no_lead`, `::test_estimate_marked_sent_same_transaction` (forced failure after estimate step rolls back everything) |
| AC6 | `::test_same_idempotency_key_one_email` (two concurrent calls), `::test_second_press_without_key_409` |
| AC7 | `test_resend.py::test_same_link_same_revision`, `::test_sixth_resend_in_24h_429` |
| AC8 | `test_revise.py::test_revoke_status_draft_hash_cleared_estimate_reopened`, `::test_old_token_never_works_after_resend` (both orders: revise then send, send then revise), `::test_hash_differs_after_edit`, `::test_declined_can_be_revised` |
| AC9 | `test_void.py::test_void_sent`, `::test_signed_cannot_void_or_revise_409`, `::test_system_void_only_sent` |
| AC10 | `test_new_link.py::test_expired_effective_status`, `::test_new_link_same_hash_new_revision_30_days` |
| AC11 | `test_timeline.py` (fields, "not yet" as nulls, org time zone value); FE `ProposalTimeline.test.tsx` |
| AC12 | `test_send_email_job.py::test_failure_after_retries_marks_failed_proposal_stays_sent`, `::test_cancelled_when_revised_before_send`; FE alert + Resend |
| AC13 | `test_audit.py` (send, resend, revise, void, new-link entries with actor, revision, hash, recipient) |
| AC14 | `test_permissions.py` (Owner/PM 2xx; Office 403 on writes and 200 on timeline; Field/Client/Sub 403) |
| AC15 | `sections/proposals_send.py`: resource `proposal_sending` (table `proposals`; api get `GET /api/v1/proposals/{id}/timeline`; `actions` send (body with A's own recipient), revise, void, resend, new-link, send-options), resource `proposal_send` (table `proposal_sends`, service list via `get_timeline`, `no_access_path_reason`); `SCOPED_ROUTES` proof `test_isolation.py::test_foreign_recipient_contact_rejected`. `sections/access_links.py`: resource `access_link` (service `get_active_link` with A's org returns nothing for B's subject; `no_access_path_reason="resolved only by token on public routes (S3-009)"`) |
| AC16 | FE `SendProposalSheet.test.tsx` (full-screen below md, 44 px controls, counter, idempotency key reused on double click) |

### Risks and open questions
1. **S2 gaps:** `mark_sent` and `reopen_as_draft` must tolerate "already sent" / "newer version exists" (this design reads the estimate status first and skips, which works only if `get_estimate` exposes the status; a `system_reopen_as_draft` is needed by S3-009's public decline).
2. No `Reply-To` header in S0-006's `EmailMessage`; the email body names the sender and their address instead. Adding `reply_to` to `EmailMessage` is a small follow-up.

### Work split and order
1. backend-dev: migration, `access_links` (with tests first), hashing, sending service, email job and template, router, sections; `make gen-api`.
2. frontend-dev: send sheet, action bar, timeline.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
