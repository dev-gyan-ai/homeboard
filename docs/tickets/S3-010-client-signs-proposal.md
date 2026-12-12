# S3-010: Client signs a proposal

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals, e-signature |
| Size | M |
| Dependencies | S3-003, S3-009 |
| Branch | `ticket/S3-010-client-signs-proposal` |

---

## User story
As a **homeowner**, I want **to accept the proposal by typing or drawing my signature on my phone**, so that **the job can start without printing, scanning or driving to an office**.

## Context
The heart of the sprint demo. MVP spec M5 ("On signing: the lead is marked Won and becomes a project, the contract value is set, and the team is notified") and section 8 (intent, identity by email, timestamp, IP, document hash, immutable signed PDF). It puts the capture component and signatures service (S3-003) on the client page (S3-009) behind a public signing endpoint. After a successful signature, other modules react through the "proposal signed" extension point from S3-001: signed PDF (S3-011), conversion and notifications (S3-013). Mobile signing at 375 px and WCAG 2.1 AA are hard requirements. Full review applies (signatures, public endpoint, money).

**S2 interface needed:** `estimates.service.mark_accepted`.

## Acceptance criteria
- [ ] AC1: Sign. From a valid link to a Sent proposal, "Review and sign" shows the capture component with the name (prefilled from the recipient contact, editable), the recipient email (read-only), "By signing you accept this proposal for $X", the current consent text and "Sign and accept". Submitting a valid typed or drawn signature records one signature (S3-003) for the proposal with IP and user agent from the request and returns a confirmation.
- [ ] AC2: Integrity. The server recomputes the hash of the proposal's current content and requires it to equal the hash stored at send; otherwise 409 `document_changed` and no signature. The signature stores the hash of what was shown and signed.
- [ ] AC3: State change. In one transaction the proposal becomes Signed with signed time, signed revision and signature id; the estimate is marked accepted through the S2 interface; `audit_log` has the signature entry (S3-003) and `proposal.signed` (total, hash, signer). The "proposal signed" subscribers then run; a failing subscriber never undoes the signature.
- [ ] AC4: Signing twice. A second submission from the same or another device (double click, two tabs) returns 409 `already_signed`, exactly one signature exists, and the page shows "This proposal was already signed on <date>" without a sign button.
- [ ] AC5: Concurrency. Two simultaneous signing requests (parallel calls in a test) give exactly one 200 and one 409, one signature row and one status change.
- [ ] AC6: Not signable. An expired, revoked, revised, voided or declined proposal is refused with the same specific codes as S3-009 and creates no signature or audit row.
- [ ] AC7: Validation. Missing consent returns 422 `consent_required`; blank drawing, name under 2 characters or image over 200 KB returns 422; the UI shows errors next to fields and keeps input.
- [ ] AC8: Confirmation. The page shows "Thank you, <name>", signing time with time zone, proposal number, a short fingerprint (first 12 characters of the hash) and what happens next, and moves focus to that heading. "Download signed copy" appears once S3-011's PDF exists; until then "Your signed copy is being prepared; we will email it".
- [ ] AC9: Builder view. The proposal detail shows signer name and email, method, time, IP, user agent and hash for Owner, Project Manager and Office; signed content is read-only.
- [ ] AC10: Abuse limits. More than 10 signing attempts per minute from one address to one token return 429.
- [ ] AC11: Mobile (375 px): read, sign and confirm work by touch only; a sticky "Review and sign" button reaches the sign section; drawing does not scroll the page; submit stays reachable above the soft keyboard; targets at least 44 px; no horizontal scroll.
- [ ] AC12: Accessibility (WCAG 2.1 AA): the typed option completes by keyboard and screen reader; errors announced; focus moves to the confirmation; zero axe violations in sign and confirmation states.
- [ ] AC13: Security and tenancy: the organization comes only from the token; another organization's token never signs this proposal; the route is in `GLOBAL_ROUTES` with a reason and covered by `proposals_public` isolation tests. Money: every total shown comes from the stored snapshot's 2-decimal strings; nothing is recalculated in the browser.

## Out of scope
- Signed PDF and certificate (S3-011); Won and project creation, notifications (S3-013).
- Builder counter-signature, several signers, initials.

## Dependencies
- **Depends on:** S3-003 (signatures service and capture component), S3-009 (client page, public endpoints).
- **Blocks:** S3-011, S3-013, S3-014.
- **Can be built in parallel with:** S3-012.

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/proposals/signing/{__init__,schemas,service,router,public_router}.py`, `tests/tenancy/sections/proposals_signing.py`, `frontend/src/features/proposals/public/slots/PublicSignSlot.tsx` (replaces S3-009's stub), `frontend/src/features/proposals/public/signing/**`, `frontend/src/features/proposals/detail/slots/ProposalSignatureSlot.tsx`. Uses S3-003 (`signatures.service.system_record_signature`, `SignatureCaptureIn`, `SignatureCapture`), S3-009 (`public.service.resolve_public_proposal`), S3-008 (`sending.hashing`, `access_links.extend_link`) and the S3-001 `signed` event.

### Data
No new table. Writes the S3-006 columns `status`, `signed_at`, `signed_revision`, `signature_id`, `signer_name`, `post_sign_status`, `lock_version`; extends the link's `expires_at`.

### Backend
**Public endpoint** (`signing/public_router.py`, tag `public`, `GLOBAL_ROUTES` reason "token-scoped client signing; organization resolved only from the link row; no session"):
`POST /api/v1/public/proposal/sign`, body `SignatureCaptureIn` (S3-003), header `Authorization: Bearer <token>` → 200 `SignResultOut{signer_name, signed_at, time_zone, number, fingerprint (first 12 hex characters of the document hash), total: Money}`; 409 `already_signed` / `already_declined` / `document_changed`; 410 (S3-009 codes); 422 (S3-003 validation codes); 429. Function `proposal_public_sign`.

**Service (`signing/service.py`).**
```python
async def sign_proposal(db, rl, *, token: str, capture: SignatureCaptureIn, ip: str | None, user_agent: str | None) -> SignResultOut
async def get_proposal_signature(db, ctx, proposal_id: UUID) -> ProposalSignatureOut | None      # PROPOSALS_VIEW (AC9)
async def get_proposal_signature_image(db, ctx, proposal_id: UUID) -> bytes                     # PROPOSALS_VIEW; typed -> NotFoundError
```
`sign_proposal`, one transaction:
1. **Abuse limit (AC10):** after the token resolves, `rl.hit("proposal_sign", f"{ip}:{link.id}", 60)`; above 10 → 429 (in addition to S3-009's limits; unknown tokens fall under S3-009's per-IP limit).
2. `pc = resolve_public_proposal(db, rl, token=…, ip=…, for_update=True)` (row lock on the proposal: concurrent signers serialize here). State `signed` → 409 `already_signed` ("This proposal was already signed on {date}"); `declined` → 409 `already_declined`; expired, revised, voided → the same 410 codes as S3-009 (AC6). No signature or audit row in any of these cases.
3. **Integrity (AC2):** `content = sending.hashing.signable_content(p)`; `compute_document_hash(p) != p.document_hash` → 409 `document_changed`.
4. `sig = signatures.service.system_record_signature(db, organization_id=link.organization_id, signable=SignableRef("proposal", p.id), signer_email=link.recipient_email, signer_contact_id=link.recipient_contact_id, capture=capture, content=content, expected_document_hash=p.document_hash, ip=ip, user_agent=user_agent, commit=False)` (writes `signature.recorded` audit; a duplicate signer → 409 `already_signed`).
5. Proposal: `assert_transition(sent → signed)`; `signed_at = sig.signed_at`, `signed_revision = p.revision`, `signature_id`, `signer_name`, `post_sign_status = "pending"`, bump `lock_version`.
6. **Estimate (AC3):** inside a SAVEPOINT (`async with db.begin_nested()`), `estimates.versions.service.system_mark_accepted(db, organization_id=…, estimate_id=p.estimate_id, commit=False)`. A `ConflictError` (estimate no longer Sent, e.g. superseded by a new version) rolls back only the savepoint and is recorded as audit `proposal.estimate_not_accepted {estimate_id, reason}` plus a warning log; **the signature never fails because of the estimate** (see S2 gap).
7. `access_links.extend_link(…, expires_at = signed_at + 90 days)` (S3-011 AC5).
8. Audit `proposal.signed {total, document_hash, signer_name, signer_email, signature_id, revision}` (actor NULL, `ip`, `user_agent`, metadata `{"actor": "client"}`).
9. `publish_proposal_event(db, ProposalEvent(kind=signed, revision, signature_id))` → after commit: S3-011 signed PDF, S3-013 conversion and notifications. Each is its own queued job; a failing or unqueued subscriber never undoes the signature (AC3).
10. `commit_and_run_deferred(db)`.
- `ip` from `core.security.client_ip(request, settings)`; `user_agent` from the request header (truncated by S3-003).
- **Concurrency (AC4, AC5):** the row lock plus the S3-003 unique index give exactly one 200, one 409, one signature row and one status change.

**Builder view (AC9)** (`signing/router.py`, tag `proposals`):
| Method, path | Response | Permission |
|---|---|---|
| `GET /api/v1/proposals/{id}/signature` | `ProposalSignatureOut{signer_name, signer_email, method, signed_at, ip, user_agent, document_hash, consent_version, has_image} \| null` | `PROPOSALS_VIEW` |
| `GET /api/v1/proposals/{id}/signature/image` | `image/png` bytes, `Cache-Control: private, no-store` | `PROPOSALS_VIEW` |
Both resolve the proposal through `core.service.get_proposal` (org-scoped) and read through `signatures.service.list_signatures` / `get_signature_image`.

### Frontend
- **Type contract:** `features/proposals/public/signing/types.test.ts` asserts `SignatureCapturePayload` (S3-003) is assignable to `components["schemas"]["SignatureCaptureIn"]` and back.
- `public/slots/PublicSignSlot.tsx` (replaces the stub; props `{ token, proposal: PublicProposalOut }`): for `state === "open"`, a primary **"Review and sign"** button in S3-009's sticky bottom bar (AC11) that opens `SignSheet`.
- `public/signing/SignSheet.tsx`: full-height bottom `Sheet` (focus trapped) with "By signing you accept this proposal for {formatMoney(total)}" (the stored 2-decimal string, AC13), and S3-003's `SignatureCapture` (`defaultName = recipient_name`, `email = recipient_email` read-only, `consent` from `useConsent`, `submitLabel` "Sign and accept"). `onSubmit` → `useSignProposal(token)` (`api.POST("/api/v1/public/proposal/sign", { headers: { Authorization }, body })`); 422 errors map to fields (inputs kept, AC7); 409 `already_signed` closes the sheet, refetches and shows "This proposal was already signed on {date}" (AC4).
- `public/signing/SignedConfirmation.tsx`: replaces the page body after success: `h1` "Thank you, {name}" focused on mount (`tabIndex={-1}`), signing time with the org zone name, proposal number, "Fingerprint: {first 12}", what happens next ("{Organization} has been notified. We'll email you a signed copy."), and `<PublicSignedCopySlot/>` (S3-011; until then "Your signed copy is being prepared; we will email it").
- `detail/slots/ProposalSignatureSlot.tsx` (builder; Signed proposals only): a card with signer name and email, method, time (org zone), IP, user agent, full hash (monospace, wraps) and, for drawn signatures, the image fetched as a blob through the generated client (object URL; `alt="Signature of {name}"`).
- Mobile and accessibility (AC11, AC12): touch-only flow; the capture component already prevents scroll while drawing and keeps the submit bar above the keyboard; 44 px targets; `vitest-axe` on the sheet and the confirmation; Playwright axe scans in S3-014.

### Security and tenancy
- Organization, proposal, signer email and contact come only from the link row (AC13); the request can't choose any of them. The signature stores the hash of the content that was sent and shown.
- Signatures are immutable and audited (S3-003); the proposal's signed state is final (S3-006 transition table has no exit from `signed`).
- Money shown to the signer is the stored snapshot string; the browser computes nothing.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/signing/test_sign.py::test_typed_sign_records_signature_with_ip_and_ua`, `::test_drawn_sign`; FE `SignSheet.test.tsx` (prefilled name, read-only email, amount sentence, consent text) |
| AC2 | `::test_hash_mismatch_409_document_changed_no_signature` (tamper the stored snapshot in the test DB), `::test_signature_hash_equals_send_hash` |
| AC3 | `::test_one_transaction_status_signed_estimate_accepted_audits`, `::test_superseded_estimate_does_not_block_signature` (audit `proposal.estimate_not_accepted`), `::test_failing_subscriber_keeps_signature` (inline job raising), `::test_signed_event_published_once` |
| AC4 | `::test_second_submission_409_one_signature` ; FE already-signed message |
| AC5 | `test_concurrency.py::test_parallel_signing_one_200_one_409` (two sessions, `asyncio.gather`; one signature row, one `proposal.signed` audit) |
| AC6 | `::test_expired_revoked_revised_voided_declined_refused_no_rows` (parametrized; counts signatures and audit rows before/after) |
| AC7 | `::test_consent_missing_422`, `::test_blank_drawing_short_name_large_image_422` ; FE errors next to fields, input kept |
| AC8 | FE `SignedConfirmation.test.tsx` (heading focused, time with zone, number, 12-char fingerprint, preparing message) |
| AC9 | `test_builder_signature.py` (Owner/PM/Office 200 with all fields; Field/Client/Sub 403; image for drawn, 404 for typed; foreign proposal 404) ; FE slot |
| AC10 | `test_rate_limits.py::test_11th_sign_attempt_per_minute_429` |
| AC11 | FE at 375 px: sticky "Review and sign", sheet full height; Playwright touch flow in S3-014 |
| AC12 | FE keyboard-only typed signing; `vitest-axe` sheet and confirmation; Playwright axe in S3-014 |
| AC13 | `sections/proposals_signing.py`: `GLOBAL_ROUTES` entry; resource `proposal_signature` (table `proposals`; api get `GET /api/v1/proposals/{id}/signature`, `actions=(ApiAction("GET /api/v1/proposals/{id}/signature/image"),)`); `test_public_isolation.py::test_org_a_token_cannot_sign_org_b` ; FE money test (displayed total equals the API string) |

### Risks and open questions
1. **S2 gap (soft):** `system_mark_accepted` should return a result instead of raising when the estimate is no longer Sent; the savepoint fallback above works either way.
2. "Contract value equals the signed total" relies on S3-013; this ticket only stores the signed proposal.

### Work split and order
1. backend-dev: service, public and builder routes, section, tests; `make gen-api`.
2. frontend-dev: sign slot and sheet, confirmation, builder signature slot, type test.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
