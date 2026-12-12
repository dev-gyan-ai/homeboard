# S3-003: Signatures module and signature capture (reusable)

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 E-signature (reused by M10 change orders in Sprint 5) |
| Size | L |
| Dependencies | S3-001, S0-004, S0-010 |
| Branch | `ticket/S3-003-signatures-module-and-capture` |

---

## User story
As a **homeowner on my phone**, I want **to sign by typing my name or drawing with my finger after reading what I am agreeing to**, and as a **builder**, I want **every signature stored with who, when, where and exactly what was signed, never changed or deleted**, so that **signed contracts hold up if anyone disputes them**.

## Context
MVP spec M5 ("typed or drawn signature, name, IP address, timestamp and document hash, stored as a signature record with a PDF audit page") and section 8 (E-signature validity: intent, identity by email, timestamp, IP, document hash; US ESIGN/UETA approach). CLAUDE.md rule 8: signatures write to `audit_log` and are never hard-deleted. This is a **reusable module** that knows nothing about proposals: S3-010 uses it for proposals and Sprint 5 for change orders. It has a backend part (service, one table, a public consent-text endpoint) and a frontend part (the capture component, tech stack `signature_pad`). Because the signer is a client with no account, the recording function takes the organization from a server-resolved record, never from request input. Full review applies (signatures, public endpoint).

## Acceptance criteria
- [ ] AC1: Record. Given a valid request, when a signature is recorded for a signable (type and id), then a row stores: organization, signable type and id, signer name, signer email (lowercased), method (typed or drawn), typed text or drawn image, consent version and the exact consent text shown, document hash (64 hex characters, SHA-256), IP address, user agent (truncated to 500 characters) and a **server-generated** UTC signing time (any client time is ignored). One test per stored field.
- [ ] AC2: Document hash. The same content in any key order gives the same canonical bytes and hash; any changed value (including a money string) changes it; money is hashed as 2-decimal strings. `verify` is true only when the hash recomputed from the given content equals the stored one.
- [ ] AC3: Validation. Name 2 to 120 characters after trimming; valid email; consent must be accepted (422 `consent_required`); unknown consent version rejected; typed needs non-empty text; drawn must be a PNG of at most 200 KB that decodes, at most 1200 by 400 pixels and not blank (an all-transparent image is rejected). Errors are 422 naming the field.
- [ ] AC4: Signing twice. A second signature by the same email on the same signable raises "already signed" and creates no row (also under two concurrent calls: exactly one row); a different email may sign the same record (model supports it; no UI uses it).
- [ ] AC5: Immutable. No function updates or deletes a signature, and an UPDATE or DELETE at the database level fails (test tries both). A signed record is voided by its owner's status, never by removing the signature.
- [ ] AC6: Audit. Recording writes an `audit_log` entry `signature.recorded` (signable, signer email, hash, IP) in the same transaction; a rollback leaves no audit row.
- [ ] AC7: Reading. Service functions return a signable's signatures (name, email, method, time, IP, hash, consent version) and the drawn image bytes for PDFs, scoped to the organization (another organization's signable returns nothing; the image call returns 404).
- [ ] AC8: Consent text. Version 1 exists and covers agreeing to sign electronically, equal effect to a handwritten signature, the right to a paper copy and how to ask, and confirmation that the signer read the document. `GET /api/v1/public/signatures/consent` returns the current version and text with no login (listed in `GLOBAL_ROUTES` with a reason). The text stored with a signature equals the registry text for its version.
- [ ] AC9: Module is generic. A test uses a fake non-proposal signable end to end (Sprint 5 guard). The `signatures` table is registered in the isolation registry (service-level get and list tests: organization A cannot read B's signatures). No builder or client endpoint records signatures in this ticket (callers add routes).
- [ ] AC10: Capture component. Given a name, a read-only email, the consent text and version, the component shows a Type and Draw option (Type default), a name field, the consent text with a required checkbox, and a "Sign and accept" button (label configurable). Typed mode shows a live handwriting-style preview. Drawn mode accepts mouse, finger or pen, has a Clear button, a canvas at least 120 px tall and full width, keeps strokes on rotation or resize, does not scroll the page while drawing, and exports a PNG of at most 200 KB (scaled down if larger).
- [ ] AC11: Capture gating and submit. Submit stays disabled until the name is valid, a signature exists (typed text or non-blank drawing) and consent is ticked; switching modes keeps name and consent. `onSubmit` receives a payload matching the AC1 request type; while pending the button is disabled with a spinner (a double click submits once); a rejected promise shows the error in an alert region without losing input. Messages: "Enter your full name", "Draw your signature or switch to Type", "You must agree to sign electronically".
- [ ] AC12: Capture accessibility (WCAG 2.1 AA). Visible labels, errors tied to fields and announced (`role="alert"`), logical visible focus, text contrast at least 4.5:1 and canvas border at least 3:1, usable at 200% zoom, no reliance on color alone, **signing never requires drawing** (the typed option completes by keyboard and screen reader), and an axe check reports no violations.
- [ ] AC13: Capture mobile (375 px): single column, targets at least 44 px, no horizontal scroll, the submit button stays reachable above the soft keyboard.

## Out of scope
- Putting the component on the proposal page, the signing endpoint and proposal status (S3-010); the PDF audit page (S3-011).
- Builder counter-signature, several signers in order, initials, SMS identity verification, certificate-based signatures.
- Counsel-approved final consent wording (roadmap Phase 2).

## Dependencies
- **Depends on:** S3-001, S0-004 (audit log, errors), S0-010 (registry).
- **Blocks:** S3-010, S3-011.
- **Can be built in parallel with:** S3-002, S3-004, S3-012 (backend-dev and frontend-dev can split inside this ticket once the AC1 request type is agreed).

---

## Technical approach
*(cto-architect)*

Size L, kept as one ticket with **two independent halves** that start the same day: Part A (backend-dev) and Part B (frontend-dev). The contract between them is `SignatureCaptureIn` below; nothing else is shared. Owns `backend/app/modules/signatures/**`, `tests/tenancy/sections/signatures.py`, `frontend/src/features/signatures/**`, the font files from DR-0010. Requires **DR-0010** (handwriting font, `vitest-axe`); if DR-0010 is rejected, use its fallback.

### The request contract (agreed first)
```python
class SignatureCaptureIn(BaseModel):            # signatures/schemas.py; S3-010 uses it as its request body
    signer_name: str                            # strip; 2..120 -> "Enter your full name" (code name_invalid)
    method: Literal["typed", "drawn"]
    typed_text: str | None = None               # strip; 1..120; required when typed (code typed_signature_required)
    drawn_png_base64: str | None = None         # standard base64, no data: prefix, <= 280_000 chars; required when drawn
    consent_accepted: bool                      # must be true -> 422 consent_required, field body.consent_accepted
    consent_version: str                        # must be in CONSENT_TEXTS -> 422 unknown_consent_version
```
Frontend mirror: `features/signatures/types.ts` `SignatureCapturePayload` with exactly these keys; S3-010 adds a type test that it is assignable to the generated `components["schemas"]["SignatureCaptureIn"]`. The signer's email is never in the request: callers pass it from a server-resolved record.

### Part A: backend
**Data (one add-only migration `…_signatures`).** `signatures`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK `organizations.id` (RESTRICT) |
| `signable_type` | `varchar(40) NOT NULL`, CHECK `~ '^[a-z][a-z_]*$'` |
| `signable_id` | UUID NOT NULL (no FK: polymorphic) |
| `signer_name` | `varchar(120) NOT NULL` |
| `signer_email` | `varchar(320) NOT NULL` (lower-cased) |
| `signer_contact_id` | UUID NULL FK `contacts.id` |
| `signer_user_id` | UUID NULL FK `users.id` (set when a signed-in portal client signs, e.g. S5 change orders under DR-0021; NULL for account-less access-link signing such as S3 proposals) |
| `method` | `varchar(10) NOT NULL` CHECK in (`typed`,`drawn`) |
| `typed_text` | `varchar(120) NULL` |
| `drawn_png` | `bytea NULL`, CHECK `octet_length(drawn_png) <= 204800` |
| `consent_version` | `varchar(20) NOT NULL` |
| `consent_text` | `text NOT NULL` (exact text shown) |
| `document_hash` | `char(64) NOT NULL`, CHECK `~ '^[0-9a-f]{64}$'` |
| `ip` | `varchar(45) NULL` |
| `user_agent` | `varchar(500) NULL` |
| `signed_at` | `timestamptz NOT NULL default now()` (server time only) |

Constraints: CHECK `(method='typed' AND typed_text IS NOT NULL AND drawn_png IS NULL) OR (method='drawn' AND drawn_png IS NOT NULL AND typed_text IS NULL)`; `uq_signatures_signer` unique `(organization_id, signable_type, signable_id, signer_email)`; `ix (organization_id, signable_type, signable_id)`.
**Immutability (AC5):** the migration creates `signatures_immutable()` (plpgsql, `RAISE EXCEPTION 'signatures are immutable' USING ERRCODE = 'restrict_violation'`) and triggers `BEFORE UPDATE OR DELETE … FOR EACH ROW` and `BEFORE TRUNCATE … FOR EACH STATEMENT`. Downgrade drops triggers, function and table. No service function updates or deletes.

**Consent (`consent.py`, AC8).** `CONSENT_TEXTS: Mapping[str, str]` with `"v1"`; `CURRENT_CONSENT_VERSION = "v1"`. v1 text (plain text, about 120 words, shipped for counsel review in Phase 2) covers: you agree to sign electronically and to receive this document electronically; your electronic signature has the same effect as a handwritten one; you can ask the sender for a paper copy at no charge by replying to their email; you confirm you have read the document you are signing.

**Service (`service.py`).**
```python
def document_hash(content: Mapping[str, Any]) -> str               # THE public hash for every signable type (S5 change orders call it); core.canonical.content_hash; money must already be 2-decimal strings
def verify(signature: SignatureOut, content: Mapping[str, Any]) -> bool   # hmac.compare_digest(document_hash(content), signature.document_hash)
async def system_record_signature(
    db, *, organization_id: UUID, signable: SignableRef, signer_email: str, signer_contact_id: UUID | None,
    capture: SignatureCaptureIn, content: Mapping[str, Any], expected_document_hash: str | None,
    ip: str | None, user_agent: str | None, signer_user_id: UUID | None = None, commit: bool = False,
) -> SignatureRecord
    # signer_user_id: the signed-in portal client (S5); the audit actor is then that user, else NULL with metadata {"actor": "client"}
async def list_signatures(db, ctx, signable: SignableRef) -> list[SignatureOut]           # APP_ACCESS; the caller has already checked access to the signable
async def get_signature_record(db, ctx, signature_id: UUID) -> SignatureRecord           # NotFoundError if foreign
async def get_signature_image(db, ctx, signature_id: UUID) -> bytes                      # NotFoundError if foreign or typed
async def system_get_signature_record(db, *, organization_id: UUID, signature_id: UUID) -> SignatureRecord | None
async def system_get_signature_image(db, *, organization_id: UUID, signature_id: UUID) -> bytes | None
```
- `SignableRef{type: str, id: UUID}` is generic: any `^[a-z][a-z_]*$` type (`proposal`, `change_order`, …) with no FK, so S5 needs no change here. The caller resolves the signable and the signer (from an access link in S3, from the portal session's user and client contact in S5) and passes them; the request body never chooses them.
- `SignatureOut{id, signable_type, signable_id, signer_user_id, signer_contact_id, signer_name, signer_email, method, signed_at, ip, user_agent, document_hash, consent_version, has_image}`; `SignatureRecord(SignatureOut){typed_text, consent_text}`.
- **`system_record_signature`** (documented system function; the org comes from the caller's server-resolved record): (1) `validation.validate_capture(capture)` → normalized name, typed text or PNG bytes; (2) `signer_email` validated as `EmailStr` and lower-cased (AC3); (3) `hash = document_hash(content)`; if `expected_document_hash` is given and differs → `DocumentChangedError` (ConflictError, 409 `document_changed`), nothing written; (4) `INSERT … ON CONFLICT ON CONSTRAINT uq_signatures_signer DO NOTHING RETURNING *` with `consent_text = CONSENT_TEXTS[version]`, `user_agent[:500]`; no row → `AlreadySignedError` (409 `already_signed`). A concurrent second insert blocks on the unique index and then returns no row, so exactly one row exists (AC4). (5) `audit.service.record(action="signature.recorded", organization_id, entity_type="signature", entity_id, ip, user_agent, metadata={signable_type, signable_id, signer_email, document_hash, method, consent_version})` in the same transaction (AC6). (6) Commit only if `commit=True` (callers normally pass False and commit once).
- **`validation.py` (AC3):** name 2..120 after trim; typed text required for `typed`; for `drawn`: strict base64 decode (`validate=True`), ≤ 204,800 bytes (`signature_image_too_large`), Pillow `Image.open` must report `format == "PNG"` (`signature_image_invalid`), `size` ≤ 1200×400 checked **before** `load()` (`signature_image_dimensions`), `load()` inside try (decode errors → invalid), blank check: alpha channel `getbbox() is None`, or for images without alpha the inverted greyscale `getbbox() is None` (`signature_blank`, "Draw your signature or switch to Type"). All are `BusinessRuleError` with `details[0].field` set (`body.signer_name`, `body.typed_text`, `body.drawn_png_base64`, `body.consent_accepted`, `body.consent_version`).
- Client time is never accepted; `signed_at` is the database `now()`.

**Endpoint** (`public_router.py`, tag `public`): `GET /api/v1/public/signatures/consent` → `ConsentOut{version, text}`, `Cache-Control: public, max-age=300`, function `signature_consent_get`. `GLOBAL_ROUTES`: "static consent text shown before signing; no tenant data". No route records signatures in this ticket (AC9).

### Part B: frontend (`features/signatures/`)
- Package: `signature_pad` (tech stack §2). Font: `DancingScript-Regular.woff2` (DR-0010) in `src/assets/fonts/`, `@font-face { font-family: "Signature"; font-display: swap }` in `signature-font.css`, imported by the component only.
- `SignatureCapture.tsx`:
```ts
type SignatureCaptureProps = {
  defaultName: string; email: string; consent: { version: string; text: string };
  summary?: ReactNode;                 // e.g. "By signing you accept this proposal for $X" (S3-010)
  submitLabel?: string;                // default "Sign and accept"
  onSubmit(payload: SignatureCapturePayload): Promise<void>;   // a rejection with ApiError maps details to fields
};
```
  Layout (single column): name `Input` (`autoComplete="name"`), email shown read-only (`readOnly`, labelled "Email"), shadcn `RadioGroup` "Signature style" with **Type** (default) and **Draw**, the typed preview (`font-family: Signature`, ≥ 32 px, `aria-hidden`, with the typed text field labelled "Type your signature", prefilled from the name until edited) or the drawing pad, the consent text in a bordered region (`id` used by `aria-describedby` on the checkbox), a required `Checkbox` "I agree to sign electronically", and the submit `Button` in a bar that is `sticky bottom-0` on mobile with safe-area padding.
- `SignaturePad.tsx` (internal): wraps `signature_pad` on a canvas `w-full h-40` (≥ 120 px) with `touch-action: none` (drawing never scrolls the page), border with ≥ 3:1 contrast, `role="img"` and `aria-label="Signature drawing area. Draw with your finger, pen or mouse."`, a "Clear" button (`size` 44 px). A `ResizeObserver` and `orientationchange` handler save `toData()`, resize the canvas for `devicePixelRatio` and restore with `fromData()` (strokes kept, AC10). Export: draw the trimmed strokes onto an offscreen canvas no larger than 1200×400, `toDataURL("image/png")`; while the PNG exceeds 200 KB, scale by 0.75 (at most 4 times), else show "Your drawing is too detailed, please clear and try again".
- Gating (AC11): submit disabled until name valid, typed text non-empty or pad not empty, and consent ticked; switching modes keeps name, typed text, strokes and consent. Pending: button disabled with spinner and `aria-busy`, guarded by a ref so a double click submits once. A rejected promise renders the message in `role="alert"` above the button and maps `details` to the matching field; inputs are kept. Messages exactly: "Enter your full name", "Draw your signature or switch to Type", "You must agree to sign electronically".
- Accessibility (AC12): visible labels, errors linked with `aria-describedby` and announced, logical focus order, visible focus rings, typed path fully keyboard/screen-reader operable, no colour-only state. `vitest-axe` check in tests (contrast verified in S3-009/S3-014 Playwright scans).
- `types.ts` (`SignatureCapturePayload`), `useConsent.ts` (query `["public", "signature-consent"]` → `GET /api/v1/public/signatures/consent`, `staleTime` 5 min).

### Security and tenancy
- One table, organization-scoped; reads filter `organization_id = ctx.organization_id`; system functions take the org from a server-resolved record (S3-010 resolves it from the link). The module is generic: no import of proposals.
- Immutable at three levels: no update/delete code, database triggers, and audit entry per signature. Signatures are never hard-deleted (CLAUDE.md rule 8).
- Image decoding is bounded (size before decode, dimensions before load, Pillow's decompression-bomb guard).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/signatures/test_record.py::test_stores_each_field` (one assertion per column; `signed_at` within the DB transaction time; a client time in the payload is ignored as an unknown field), `::test_email_lowercased`, `::test_user_agent_truncated_500` |
| AC2 | `test_hashing.py::test_key_order_independent`, `::test_value_change_changes_hash` (incl. `"100.00"` → `"100.01"`), `::test_float_rejected`, `::test_verify_true_false` |
| AC3 | `test_validation.py`: name 1 and 121 chars, invalid email, consent false → `consent_required`, unknown version, typed empty, drawn: not base64, JPEG bytes, 200 KB + 1, 1201×400, all-transparent, all-white RGB; each checks `details[0].field` |
| AC4 | `test_record.py::test_same_email_twice_409_no_row`, `::test_concurrent_same_signer_one_row` (two sessions, `asyncio.gather`), `::test_other_email_may_sign` |
| AC5 | `test_immutability.py::test_raw_update_fails`, `::test_raw_delete_fails` (SQL through the session raises), `::test_service_has_no_update_or_delete` (module attribute scan) |
| AC6 | `test_record.py::test_audit_written`, `::test_rollback_leaves_no_audit_or_signature` |
| AC7 | `test_read.py` (list fields; foreign org list empty; image for foreign id 404; typed signature image 404) |
| AC8 | `test_consent.py` (v1 contains the four points; public endpoint 200 without cookies; stored `consent_text == CONSENT_TEXTS["v1"]`); registry `GLOBAL_ROUTES` entry |
| AC9 | `test_generic.py::test_fake_signable_end_to_end` (type `test_widget`); `sections/signatures.py`: resource `signature` (service `create` via a test helper calling `system_record_signature`, `get` via `get_signature_record`, `list` via `list_signatures`; `no_update_reason`/`no_delete_reason`: "immutable"); no builder or client route records signatures (route scan) |
| AC10 | FE `SignatureCapture.test.tsx` (Type default, preview uses the Signature font, Draw shows canvas ≥ 120 px with Clear, mode switch keeps values), `SignaturePad.test.tsx` (resize restores `fromData`, `touch-action: none`, export scaling loop with a mocked `toDataURL` size) |
| AC11 | FE gating matrix, payload shape equals `SignatureCapturePayload`, double click submits once, rejected promise shows alert and keeps input, exact messages |
| AC12 | FE `vitest-axe` no violations in Type and Draw modes and with errors shown; keyboard-only typed completion test |
| AC13 | FE at 375 px (`matchMedia` mock): single column, sticky submit bar; manual phone check recorded in Build notes |

### Risks and open questions
1. Consent wording is a placeholder pending counsel review (roadmap Phase 2); a new version is a new key in `CONSENT_TEXTS`, never an edit of v1.
2. `drawn_png` in Postgres (≤ 200 KB per signature) keeps the image immutable with its row; volume is small.

### Work split and order
- Part A (backend-dev) and Part B (frontend-dev) in parallel from day one; Part B uses `types.ts` until S3-010 exposes the generated schema. Both must be done before S3-010 starts.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
