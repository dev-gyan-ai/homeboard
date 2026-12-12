# S3-011: Signed PDF with signature audit page

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 E-signature (audit page reused by M10 change orders) |
| Size | M |
| Dependencies | S3-007, S3-010 |
| Branch | `ticket/S3-011-signed-pdf-with-audit-page` |

---

## User story
As a **builder and as the homeowner**, I want **an unchangeable signed copy of the proposal with a page proving who signed, when and from where**, so that **either of us can show it later and no one can say it was altered**.

## Context
MVP spec M5 (signature record "with a PDF audit page") and section 8 ("an immutable signed PDF"); roadmap risk: the full audit trail is our answer to an e-signature challenge. This is a subscriber to the "proposal signed" extension point (S3-001) using the PDF helper (S3-007) and signatures data (S3-003). The certificate page is a **shared partial** reused by Sprint 5 change orders. The signed PDF is built from the **stored signed snapshot**, never live data. Full review applies (signatures, immutability).

## Acceptance criteria
- [ ] AC1: When a proposal becomes Signed, a background job generates the PDF of the signed content followed by a "Signature certificate" page with: signer name and email, method with the signature itself (drawn image, or typed name in a handwriting-style font), signing time in UTC and organization time zone, IP address, user agent, the full document SHA-256, consent version and full consent text, proposal number and title, organization name, and signature record id. A test extracts the text and finds each.
- [ ] AC2: Source of truth. Renaming the organization or editing a template after signing does not change the signed PDF (organization name and content captured at send).
- [ ] AC3: Immutable. The file is written once with its own SHA-256 recorded; re-running the job returns the existing file and changes nothing (stored hash compared before and after); no function overwrites or deletes it and the storage key is write-once; archiving or voiding never touches it (a Signed proposal cannot be voided).
- [ ] AC4: Delivery. When ready, the signer receives an email (Mailpit) linking to the client page, which then shows "Download signed copy" via a short-lived link; the builder detail shows "Signed PDF" with download for Owner, Project Manager and Office; Field and Sub get 403; another organization 404.
- [ ] AC5: Link life. After signing, the client link keeps working to view and download the signed copy for 90 days from signing (not the original 30); Owner or Project Manager can resend the signed-copy email (same link, at most 5 per 24 hours).
- [ ] AC6: Failure. If the job fails after retries, the proposal stays Signed and valid, the builder sees "Signed copy could not be generated" with "Retry", and the error is logged.
- [ ] AC7: Audit. Generation writes `proposal.signed_pdf_generated` with file hash and signature id.
- [ ] AC8: Reusable certificate. The partial takes a signature record and a document description; a test renders it for a fake non-proposal signable. Accented and typographic characters render correctly; a 200-line proposal with certificate generates within 15 seconds in the test environment.
- [ ] AC9: Tenancy: the signed PDF record is organization-scoped with isolation tests (`proposals_send` section or its own named section); a job payload with another organization's proposal id writes nothing.

## Out of scope
- Third-party timestamping, PKI certificates, long-term validation; counter-signature.
- Attaching the signed PDF to the project's Contracts folder (suggested follow-up); emailing the PDF as an attachment.

## Dependencies
- **Depends on:** S3-007 (PDF helper), S3-010 (signing and signed event), S3-003 (signature data).
- **Blocks:** S3-014.
- **Can be built in parallel with:** S3-013 (it owns its own subscriber file and the signed-document slot).

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/proposals/signed_copy/**`, `proposals/subscribers/signed_pdf.py`, `backend/app/modules/signatures/certificate.py` (new file in the S3-003 module, reusable by Sprint 5), `backend/app/templates/pdf/{_signature_certificate,proposal_signed}.html.j2` and the PDF font file (DR-0010), `backend/app/templates/email/signed_copy.*.j2`, `tests/tenancy/sections/proposals_signed_copy.py`, `frontend/src/features/proposals/signed-copy/**`, `detail/slots/ProposalSignedCopySlot.tsx`, `public/slots/PublicSignedCopySlot.tsx` (replaces S3-009's stub). Uses S3-007's `core/pdf.py` and `_proposal_body.html.j2`.

### Data (one add-only migration `…_proposal_signed_documents`)
`proposal_signed_documents`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `proposal_id` | UUID NOT NULL FK; unique `(organization_id, proposal_id)` |
| `signature_id` | UUID NOT NULL FK `signatures.id`, unique |
| `status` | `varchar(10) NOT NULL` CHECK in (`pending`,`ready`,`failed`) |
| `storage_key` | `varchar(300) NULL`; `size_bytes int NULL`; `file_sha256 char(64) NULL` |
| `attempts` | `smallint NOT NULL default 0`; `error_code varchar(40) NULL` |
| `generated_at` | `timestamptz NULL`; `created_at`, `updated_at` |

**Immutability (AC3):** trigger `proposal_signed_documents_guard()`: `BEFORE DELETE` always raises; `BEFORE UPDATE` raises when `OLD.status = 'ready'` and any of `status`, `storage_key`, `size_bytes`, `file_sha256`, `signature_id`, `generated_at` would change. The object key `org/{org}/proposals/{proposal_id}/signed-{signature_id}.pdf` is written with `put_object_if_absent` (write-once); no code calls `delete_object` on it.

`proposal_signed_copy_emails`: `id`, `organization_id`, `signed_document_id` FK, `kind varchar(10)` CHECK in (`initial`,`resend`), `email_status varchar(10)` CHECK in (`pending`,`sending`,`sent`,`failed`,`cancelled`), `email_attempts`, `email_sent_at`, `requested_by_user_id NULL`, `created_at`; partial unique `(signed_document_id) WHERE kind = 'initial'`; `ix (organization_id, signed_document_id, created_at)`.

### Backend
**Reusable certificate (`signatures/certificate.py`, AC8).**
```python
@dataclass(frozen=True) class CertificateDocument: kind_label: str; number: str; title: str; organization_name: str
@dataclass(frozen=True) class SignatureCertificateData:
    signer_name: str; signer_email: str; method: str; typed_text: str | None; image_data_uri: str | None   # "data:image/png;base64,..."
    signed_at_utc: str; signed_at_local: str; time_zone: str; ip: str | None; user_agent: str | None
    document_hash: str; consent_version: str; consent_text: str; signature_id: str; document: CertificateDocument
def build_certificate(record: SignatureRecord, image: bytes | None, *, document: CertificateDocument, time_zone: ZoneInfo) -> SignatureCertificateData
```
This file and the partial are the **public certificate interface** for other modules (S5 change orders: `build_certificate(...)` + `{% from "_signature_certificate.html.j2" import signature_certificate %}` in their own template, rendered with `core.pdf.render_and_store_pdf`). Partial `templates/pdf/_signature_certificate.html.j2`: macro `signature_certificate(cert)` starting on a new page ("Signature certificate"), a two-column table of every field of AC1, the drawn image (data URI) or the typed name in the "Signature" font (`@font-face` with `DancingScript-Regular.ttf`, DR-0010), and the full consent text. Change orders (Sprint 5) call `build_certificate` + the macro with their own `CertificateDocument`.

**Generation (`subscribers/signed_pdf.py` handler + `signed_copy/service.py`).** Job `proposals.on_signed.signed_pdf` (payload `ProposalEvent`):
1. `p = core.service.system_get_proposal(db, organization_id=event.organization_id, proposal_id=…)`; missing, not Signed, or `p.signature_id != event.signature_id` → return without writing (AC9: another organization's id finds nothing).
2. `INSERT … ON CONFLICT (organization_id, proposal_id) DO NOTHING`; then `SELECT … FOR UPDATE SKIP LOCKED` (another run in progress → return). `ready` → ensure the initial email exists (step 6) and return: the file and hash are unchanged (AC3).
3. **Source of truth (AC2):** the document is `document.builder.build_document(p, organization_name=p.branding["organization_name"], as_of=signed date)`, i.e. the frozen snapshot and content plus the organization name captured at send; no live organization, template or estimate data.
4. `cert = build_certificate(signatures.service.system_get_signature_record(...), system_get_signature_image(...), document=CertificateDocument("Proposal", p.number, p.title, org_name), time_zone=ZoneInfo(p.branding["time_zone"]))`; `data = await render_pdf_async("proposal_signed.html.j2", {"doc": …, "cert": cert})` (body via `_proposal_body`, then the certificate).
5. `stored = core.pdf.store_pdf(key, data)` (write-once); when `stored.created` is `False` (an earlier attempt stored it before crashing) `stored` already describes the existing file, so **its** SHA-256 is recorded. Mark `ready` with key, size, SHA-256, `generated_at`; audit `proposal.signed_pdf_generated {file_sha256, signature_id}` (AC7); commit.
6. Insert the `initial` email row (`ON CONFLICT DO NOTHING`) and defer `enqueue("proposals.signed_copy_email", {organization_id, email_id})`; `commit_and_run_deferred`.
- **Failure (AC6):** any exception → in a fresh transaction `status='failed'`, `attempts += 1`, `error_code` (`render_error` / `storage_error`), log `signed_pdf_failed` (ids only), then re-raise so QStash retries. The proposal stays Signed and valid.
- **Email job `proposals.signed_copy_email` (AC4):** claim (`pending|failed → sending`); link = `access_links.get_active_link(subject_type="proposal", subject_id=p.id)` → `link_token` → `/p/<token>` (the client page now shows "Download signed copy"); `render_email("signed_copy", organization_name, title, url)`; no prices; `sent`/`failed` as in S3-008.

**Service and endpoints.**
```python
async def get_signed_copy(db, ctx, proposal_id: UUID) -> SignedCopyOut | None          # PROPOSALS_VIEW
async def signed_copy_download_link(db, ctx, proposal_id: UUID) -> DownloadLinkOut     # PROPOSALS_VIEW; ready only, else 409 "signed_copy_not_ready"
async def retry_signed_copy(db, ctx, proposal_id: UUID) -> SignedCopyOut               # PROPOSALS_MANAGE; failed only; re-enqueues the job
async def resend_signed_copy_email(db, ctx, proposal_id: UUID) -> None                 # PROPOSALS_MANAGE; ready only; > 5 resends in 24 h -> 429
async def system_public_signed_copy_link(db, *, organization_id: UUID, proposal_id: UUID) -> DownloadLinkOut | None
```
| Method, path | Response | Permission |
|---|---|---|
| `GET /api/v1/proposals/{id}/signed-copy` | `SignedCopyOut{status, generated_at, size_bytes, file_sha256, email_status} \| null` | `PROPOSALS_VIEW` |
| `POST /api/v1/proposals/{id}/signed-copy/download-link` | `DownloadLinkOut` | `PROPOSALS_VIEW` |
| `POST /api/v1/proposals/{id}/signed-copy/retry` | 202 `SignedCopyOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposals/{id}/signed-copy/resend-email` | 202; 429 | `PROPOSALS_MANAGE` |
| `GET /api/v1/public/proposal/signed-copy` (public, Bearer token) | `{available: bool}` (state `signed` only) | link |
| `POST /api/v1/public/proposal/signed-copy/download-link` (public) | `DownloadLinkOut`; 404 `signed_copy_not_ready` | link |
Public routes use S3-009's `resolve_public_proposal` (so the 90-day window set by S3-010 applies, AC5) and go in `GLOBAL_ROUTES` ("token-scoped signed-copy download; organization from the link row"). Download names: `"{number} signed.pdf"`; links live 5 minutes; the storage key is never returned.

### Frontend (`features/proposals/signed-copy/`)
- `detail/slots/ProposalSignedCopySlot.tsx` (Signed proposals): "Signed PDF" card: pending → "Preparing the signed copy…" (polls every 3 s while pending); ready → "Download signed PDF", file size, SHA-256 (monospace, wrapping), "Resend to client" (managers; 429 shows "You can resend up to 5 times a day"); failed → `Alert` "Signed copy could not be generated" + "Retry" (managers).
- `public/slots/PublicSignedCopySlot.tsx`: when available, "Download signed copy" (requests the public link, then navigates); otherwise "Your signed copy is being prepared; we will email it", polling `GET …/signed-copy` every 5 s for up to 2 minutes after signing.

### Security and tenancy
- The signed file is produced only from stored, frozen data; it is write-once in storage and guarded by a database trigger once ready; nothing deletes it; voiding a Signed proposal is impossible (S3-006 transitions).
- Job payloads carry ids only; the job requires the proposal to belong to the payload's organization and the signature to match.
- Builder routes need `proposals.view` (Field and Sub 403; other organizations 404); public routes resolve the org only from the link.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/signed_copy/test_signed_pdf.py::test_certificate_text_contains_every_field` (pypdf: name, email, method, typed name, UTC and local time, IP, UA, full hash, consent version and full text, number, title, organization, signature id), `::test_drawn_signature_image_embedded` (page has an image XObject) |
| AC2 | `::test_rename_org_and_edit_template_after_signing_do_not_change_pdf` |
| AC3 | `::test_rerun_returns_existing_hash_unchanged`, `::test_trigger_blocks_update_and_delete_of_ready_row`, `::test_put_if_absent_existing_object_hash_recorded` (simulated crash after upload), `::test_no_delete_object_calls` (module scan) |
| AC4 | `test_delivery.py::test_signer_email_links_client_page`, `::test_builder_download_roles` (Owner/PM/Office 200, Field/Sub 403, other org 404), `::test_public_download_after_ready` |
| AC5 | `::test_link_valid_90_days_after_signing_not_30`, `::test_resend_same_link_max_5_per_24h` |
| AC6 | `::test_job_failure_marks_failed_proposal_still_signed`, `::test_retry_endpoint_regenerates`; FE failed alert + Retry |
| AC7 | `::test_audit_signed_pdf_generated` |
| AC8 | `tests/signatures/test_certificate.py::test_render_for_fake_signable` (selftest wrapper template + macro), `::test_accented_and_typographic_characters`, `test_signed_pdf.py::test_200_lines_with_certificate_under_15_seconds` |
| AC9 | `sections/proposals_signed_copy.py`: resource `proposal_signed_copy` (table `proposal_signed_documents`; api get via `GET /api/v1/proposals/{id}/signed-copy` on a `RecordRef` to the proposal, `actions` download-link, retry, resend-email), resource `proposal_signed_copy_email` (`no_access_path_reason`), `GLOBAL_ROUTES` for the two public routes; `test_signed_pdf.py::test_foreign_org_payload_writes_nothing` |

### Risks and open questions
1. The certificate shows the time zone captured at send; if the organization changes its zone afterwards, the PDF keeps the old one (intended: it reflects what the signer saw).
2. Attaching the signed PDF to the project's Contracts folder stays a follow-up (out of scope).

### Work split and order
1. backend-dev: migration and trigger, certificate builder and partial, job, email job, service, routes, section, tests; `make gen-api`.
2. frontend-dev: builder and public slots.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
