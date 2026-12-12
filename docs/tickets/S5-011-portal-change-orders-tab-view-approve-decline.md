# S5-011: Client portal Change orders tab: read, approve with signature, or decline

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10 Change orders, M13 Client portal |
| Size | M |
| Dependencies | S5-007, S5-002, S5-001, S3 signatures module |
| Branch | `ticket/S5-011-portal-change-orders-tab-view-approve-decline` |

---

## User story
As a **homeowner**, I want **to see each change my builder asks me to approve, what it costs and how it affects the schedule, and then approve it by signing on my phone or decline it with a reason**, so that **I decide with full information, my decision is recorded and legally sound, and my builder knows where we stand**.

## Context
M10: "The client sees the change order in the portal and by email link. Client approval uses the same e-signature as M5." M13 tab "Change orders (approve/decline)". Roadmap risk "E-signature legal challenge": store identity, IP, timestamp and document hash with an immutable signed PDF. **Reuses the S3 signatures module** (typed or drawn, signer name, IP, user agent, timestamp, document hash, PDF audit page, `audit_log`) and the S3 PDF job and notifications; the signable document is the **frozen snapshot of the sent revision** (S5-007), so the hash is stable. This ticket records the decision and the status change **only**: contract value, budget, schedule and invoice effects are S5-012, driven by the `change_order.approved` event defined in S5-001. Approval must be atomic with its signature record and idempotent. **Client sees:** number, title, description, status, dates, line descriptions, quantities, units and **line prices**, total price, schedule impact in days, client-visible attachments, and their own decision. **Client never sees:** unit cost, cost, markup, margin, internal notes, internal attachments, approval options (invoice draft, linked schedule item), other clients' details, or Draft change orders. Flat-fee change orders show one price. Full review (signatures, money-adjacent, client visibility), opus.

## Acceptance criteria
**Read (list and detail)**
- [ ] AC1: Given a client linked to the project, when they open the Change orders tab, then they see the project's change orders with status **Pending, Approved or Declined** (never Draft), newest first, each showing number, title, total price (2 decimals, thousands separators) and status, with Pending ones at the top and a "Needs your approval" label.
- [ ] AC2: Given a change order in Draft, then it does not appear in the list or by id (404); a withdrawn change order (back to Draft) disappears from the client's list and its old link shows "This change order is being updated".
- [ ] AC3: Given a change order, when the client opens it, then the detail shows the fields listed in Context; line prices add up to the shown total to the cent (test with a rounding case: three lines of 33.33 at 10 % markup).
- [ ] AC4: Given the responses, then they contain no cost, markup, margin, internal notes, internal attachments or builder options; the S5-001 helper `assert_client_safe` passes on the list and detail responses with sentinel values in all internal fields, including a flat-fee change order with a hidden estimated cost.
- [ ] AC5: Given the client opens a Pending change order for the first time, then the "viewed" time is recorded once (S5-007 AC3) and the builder is notified in-app.
- [ ] AC6: Given client-visible attachments, then they open through short-lived signed links from the change order's own route; an internal attachment id returns 404; a link for another change order's attachment does not work.
- [ ] AC7: Given an Approved change order, then the detail also shows who approved it and when, and offers the signed PDF for download once generated.
- [ ] AC8: Given the email link from S5-007, when the client has no session, then Continue signs them in and lands on this detail (S0-009 redirect); a link for a change order that is no longer Pending lands on its current state with an explanation.
- [ ] AC9: Read edge cases: no change orders shows "No change orders yet. If your builder proposes a change, it will appear here."; a flat-fee change order shows the single price; a very long description wraps without horizontal scroll.

**Approve with signature**
- [ ] AC10: Given a Pending change order shown in the portal, when the client chooses Approve, then a signing step shows the change order's number, title, total and days impact, an agreement statement ("By signing I approve change order CO-003 for $1,234.50"), the signer name (prefilled from the contact, editable), and a typed or drawn signature (S3 module), with an unticked consent box that must be ticked before the Sign button works.
- [ ] AC11: Given a valid signature, when the client submits it with the revision shown, then in one transaction the signature record is stored (name, signature, IP, user agent, timestamp, document hash of the snapshot, signer contact), the status becomes Approved with `approved_at` and approver, the `change_order.approved` event is emitted, an audit-log entry is written, and the screen shows "Approved. Thank you." with the signed PDF available (generated by the S3 PDF job with an audit page; it may appear a moment later, with a "Preparing your copy" state).
- [ ] AC12: Given the signature requirements, then a blank or one-character typed name, an empty drawn signature or an unticked consent is rejected with field errors; a typed name that does not contain the signer's last name is only a warning, not a block.
- [ ] AC13: Given a stale revision (S5-007 AC5), then the submit is rejected with 409 `change_order_changed`, no signature or status change is stored, and the screen reloads the current state with an explanation. A test also covers a builder withdrawing between page load and submit.

**Decline**
- [ ] AC14: Given the client chooses Decline, then they may enter a reason (optional, up to 1000 characters) and confirm; the status becomes Declined with `declined_at`, the decision-maker and reason, the `change_order.declined` event is emitted and an audit entry is written. No signature is required to decline, but the decision records IP, user agent and timestamp.
- [ ] AC15: Given a decision, then the builder (Owner, Project Manager of record) is notified in-app and by email ("Jane Smith approved CO-003, $1,234.50" or "declined, with her reason"), and the builder's change-order detail shows the signer, time and (for decline) the reason; the reason is never shown to other clients.

**Concurrency, integrity and access**
- [ ] AC16: Given two submits at the same moment (double click, two household members, two tabs), then exactly one decision is recorded; the other receives the current decision (409 or the same state) and no duplicate signature, event or notification exists (test with concurrent requests).
- [ ] AC17: Given an already Approved or Declined change order, then approving or declining again is rejected (409) and the original decision is unchanged; a Declined change order cannot be approved from the old screen (the builder must reopen and resend, S5-007).
- [ ] AC18: Given several clients on a project (for example both spouses), then **any one** linked client can decide, the decision shows who decided, and other clients see the result. Whether all must sign is out of scope (open question).
- [ ] AC19: Permissions: only a client linked to this project can view, approve or decline (404 otherwise); builder roles (including Owner) get 403 on the client routes and cannot sign for the client in this sprint; Sub gets 403; another organization returns 404; a client of the same organization but another project gets 404. Routes are in the portal registry.
- [ ] AC20: Audit and immutability: the signature record, document hash and decision cannot be edited or deleted (no update or delete route; a test confirms none exists); every decision writes an audit-log entry including IP and hash; a re-download of the signed PDF always returns the same bytes hash.
- [ ] AC21: Tenancy and visibility: signature, decision and portal rows are registered in the tenant-isolation registry (`portal_change_orders.py` and `change_orders_decision.py`) with isolation tests; the approval response, the PDF and the confirmation email contain no cost, markup, margin or internal notes (S5-001 helper and a PDF text check).
- [ ] AC22: Mobile and accessibility: single column at 375 px with the total and primary actions visible without long scrolling; lines as stacked cards; the signing step works one-handed (drawn area at least 160 px high, "Clear" and "Sign" buttons 44 px, typed alternative always available); status shown as text plus icon (not color alone); focus moves to the dialog and returns after, errors are announced; an automated accessibility check reports no serious violations (WCAG 2.1 AA).
- [ ] AC23: Edge cases: a decision on a project whose budget does not exist yet still succeeds (the budget effect is handled by S5-012); a failed PDF job does not undo the approval, shows "We are preparing your copy" and retries; a lost connection after submit is safe to retry (idempotent by revision).

## Out of scope
- Contract value, budget, schedule and invoice effects (S5-012).
- Comments or questions on a change order (use Messages, S5-008); printing.
- Builder-side "approve on behalf of client" (for example a signed paper copy); partial approval of selected lines; negotiation threads; multi-signer and builder counter-signature.
- The Invoices tab (S6).

## Dependencies
- **Depends on:** S5-007 (statuses, snapshot, revisions, links), S5-002 (client access), S5-001 (helper, registry, event contract), S5-005/S5-006 (data), S3 (signatures module, PDF job, notifications).
- **Blocks:** S5-012, S5-015, S5-016.
- **Can be built in parallel with:** the budget track (S5-003, S5-004, S5-013) and the portal read-only tabs (S5-008 to S5-010). Not with S5-012 (same module).

---

## Technical approach
*(cto-architect)*

Owns: `change_orders/decision/**`, `change_orders/portal/**` (incl. `pdf.py`, `jobs.py`, `builder_router.py`), `portal/sections/change_orders.py` (registers the portal router), template `pdf/change_order_signed.html.j2`, email templates `email/change_orders/{decided_builder,approved_client}.*`, sections `portal_change_orders.py`, `change_orders_decision.py`, seeder `seeders/change_orders_decided.py`, `features/portal/change-orders/**`, and the `DecisionSlot` file handed over by S5-005. No migration: decision and PDF columns exist on `change_orders` (S5-005); signatures live in the S3 table. **Client data comes only from the frozen snapshot of the current revision** (S5-007), never from live line rows, so cost fields cannot reach a client response by construction.

### Backend
**Decision service (`decision/service.py`):**
```python
async def approve(db, pctx: PortalContext, co_id: UUID, data: ApproveIn, *, ip: str | None, user_agent: str | None) -> PortalChangeOrderDetailOut
async def decline(db, pctx: PortalContext, co_id: UUID, data: DeclineIn, *, ip, user_agent) -> PortalChangeOrderDetailOut
class ApproveIn(BaseModel): revision: int; signature: SignatureCaptureIn (S3-003: signer name, typed|drawn, consent, validated by S3); consent: Literal[True]
class DeclineIn(BaseModel): revision: int; reason: str | None (≤1000, trimmed, blank → None); confirm: Literal[True]
```
Approve, **one transaction**:
1. `core.service.lock_change_order(organization_id=pctx.organization_id, change_order_id=co_id, ctx=None, require_status=None, base_version=None)` (`SELECT … FOR UPDATE`) and the row's `project_id` must equal `pctx.project_id`, else 404.
2. State checks (in this order): `draft` → 404 (`change_order_being_updated` if it was ever sent, else `not_found`); `approved` by this same user at this same revision → return the current detail with 200 (safe retry, AC23); `approved`/`declined` otherwise → 409 `change_order_decided` with the current detail in `details` (AC16, AC17); `revision != data.revision` → 409 `change_order_changed` ("This change order was changed. Please review the new version.", AC13).
3. `signatures.service.system_record_signature(db, organization_id=pctx.organization_id, signable=SignableRef(type="change_order", id=co.id), signer_email=<session user's email via auth.service.get_user_email>, signer_contact_id=<the caller's contact on this project>, capture=data.signature (`SignatureCaptureIn`, carries the signer name and typed/drawn data), content=co.snapshot, expected_document_hash=co.snapshot_hash, ip=ip, user_agent=user_agent, signer_user_id=pctx.user_id, commit=False) -> SignatureRecord` (S3-003). S3 recomputes `document_hash(content)` and raises 409 `document_changed` on mismatch (mapped to `change_order_changed`) or `already_signed`; capture validation errors are field errors (AC12).
4. Set `status=approved`, `approved_at=signed_at`, `approved_by_user_id`, `approved_by_contact_id`, `signature_id`, `decision_ip`, `decision_user_agent`, `signed_pdf_status=pending`; history event `approved`; audit `change_order.approved {revision, signature_id, document_hash, ip, total_price}` (actor = client user).
5. `subscribers.dispatch_in_transaction(db, ChangeOrderApprovedPayload(...))`: S5-012's money subscribers (contract value, budget, invoice marker) run here; any exception rolls back everything including the signature (S5-012 AC5).
6. In the same transaction register after-commit work with `core.after_commit.defer` (enqueue `change_orders.render_signed_pdf {organization_id, change_order_id}`, the client confirmation email job), call `subscribers.enqueue_after_commit(db, payload)` and `notify(...)` (below, never commits), then `commit_and_run_deferred(db)`.
Decline: same steps 1–2, no signature; sets `declined_*`, `decline_reason`, `decision_ip`, `decision_user_agent`; history `declined`; audit `change_order.declined {revision, reason, ip}`; `ChangeOrderDeclinedPayload` dispatched in-transaction and after commit. A second decline by the same user at the same revision returns 200 (retry).
- Concurrency (AC16): the row lock serializes simultaneous approve/decline calls; the loser sees the decided state in step 2. One signature, one event, one notification.
- The caller's contact: `pctx.contact_ids ∩ project clients` (S1-009); several (unusual) → the first by name.
- Notifications (AC15): `notifications.service.notify(db, organization_id=…, event_key="change_order.approved" | "change_order.declined", recipient_user_ids=system_manager_user_ids(project)[:1] ∪ system_member_user_ids(roles=[owner]), title="Jane Smith approved CO-003, $1,234.50" / "Jane Smith declined CO-003", body=<reason for decline or "">, link_path=<builder detail>, dedupe_key=f"co-decision-{co}-{rev}")` (no ctx; S3 filters by `required_any`). Client email `approved_client` ("You approved CO-003. Your signed copy will be in the portal.") is sent by a job with `EmailSender` (S6 convention: `notify` is team-only), no amounts beyond the total, no attachment.

**Portal read service (`portal/service.py`):**
```python
async def list_for_client(db, pctx) -> list[PortalChangeOrderSummaryOut{id, number, title, status, total_price, sent_at, decided_at, needs_approval}]   # pending first, then newest; drafts excluded in SQL
async def get_for_client(db, pctx, co_id, *, link_revision: int | None) -> PortalChangeOrderDetailOut
async def record_view(db, pctx, co_id, *, revision: int) -> None                                     # S5-007 system_record_view (AC5)
async def get_attachment_link(db, pctx, co_id, file_id) -> SignedLinkOut
async def get_signed_pdf_link(db, pctx, co_id) -> SignedLinkOut
class PortalChangeOrderDetailOut(BaseModel):
    id; number; title; description; status; revision; sent_at
    is_flat_fee: bool; lines: list[{description, quantity, unit, price}]; total_price: Money
    schedule_impact_days: int; schedule_item_title: str | None
    attachments: list[{id, name, kind}]
    decision: {status, decided_at, decided_by_name, reason: str | None, signed_pdf_status} | None   # reason only when the caller made the decision (AC15)
    notice: Literal["changed", "decided"] | None      # link_revision older than current → "changed"; link revision pending but now decided → "decided"
```
Built only from `co.snapshot` plus decision columns; an explicit mapping, never `model_dump` of a builder schema. Attachment link: the `file_id` must be in the current snapshot's `attachments` and the change order non-draft, then `files.service_shared_links.sign_shared_file(project_id=pctx.project_id, file_id=file_id)`; internal files, files of another change order and files detached since sending → 404 (AC6). Signed PDF link: `approved` and `signed_pdf_status=ready` → `core.pdf.pdf_download_url(signed_pdf_key, filename="CO-003-signed.pdf", ttl_s=300)`; pending/failed → 409 `pdf_not_ready`.

**Signed PDF (`portal/pdf.py`, `portal/jobs.py`):** job `change_orders.render_signed_pdf`: lock the row; skip if `signed_pdf_status == ready` (write-once); build the certificate with `signatures.certificate.build_certificate(record, image, document=CertificateDocument(...), time_zone=<org zone>)` from `system_get_signature_record` / `system_get_signature_image` (S3-011), render `templates/pdf/change_order_signed.html.j2` (extends `_layout.html.j2`; snapshot content, organization header, the `signature_certificate(cert)` macro from `_signature_certificate.html.j2`) with `core.pdf.render_and_store_pdf(template_name, context, key=core.pdf.pdf_key(organization_id=…, owner_type="change_order", owner_id=co.id, name=f"signed-r{revision}"))` (write-once via `put_object_if_absent`); store `StoredPdf.key` and `.sha256` in `signed_pdf_key`, `signed_pdf_sha256`, status `ready`. Exception → `failed`, log, re-raise (QStash retries). The stored object is never re-rendered after `ready`, so every download has the same SHA-256 (AC20). Builder routes (`change_orders/portal/builder_router.py`, included by the change-orders module router, tag `change_orders`): `GET /api/v1/change-orders/{id}/signed-pdf/link` (any of CO manage, financials view) and `POST /api/v1/change-orders/{id}/signed-pdf/retry` (CO manage; failed only, re-enqueues).

**Portal endpoints** (tag `portal`, `CurrentPortalProject`; prefix `/api/v1/portal/orgs/{organization_id}/projects/{project_id}/change-orders`):
| Method, path | Body / query | Response |
|---|---|---|
| `GET …` | | `list[PortalChangeOrderSummaryOut]` |
| `GET …/{co_id}` | `rev?` | `PortalChangeOrderDetailOut` |
| `POST …/{co_id}/view` | `{revision}` | 204 |
| `POST …/{co_id}/approve` | `ApproveIn` | `PortalChangeOrderDetailOut`; 409 `change_order_changed` / `change_order_decided` |
| `POST …/{co_id}/decline` | `DeclineIn` | same |
| `GET …/{co_id}/attachments/{file_id}/link` | | `SignedLinkOut` |
| `GET …/{co_id}/signed-pdf/link` | | `SignedLinkOut`; 409 `pdf_not_ready` |
No update or delete route exists for decisions or signatures (AC20). Builder roles get 403 from `get_portal_context` (AC19).

### Frontend
- `features/portal/change-orders/ChangeOrdersList.tsx`: pending first with a "Needs your approval" text + icon badge, number, title, total (`formatMoney`), status text + icon; empty state from AC9.
- `ChangeOrderDetail.tsx`: reads `rev` from the URL (S5-007 links), calls `view` once on mount for pending, shows `notice` banners ("This change order was changed…", "This change order is being updated" from the 404 code, "Already approved by Pat on …"). Stacked line cards (description, "2 x each", price), total row, "Adds 3 working days", attachments list (opens via link), decision block, sticky bottom bar with Approve and Decline (44 px) visible at 375 px; long text `break-words`.
- `ApproveSheet.tsx`: full-screen dialog: summary (number, title, total, days), agreement text "By signing I approve change order CO-003 for $1,234.50", signer name (prefilled from `portal/me`), the S3 `features/signatures/SignatureCapture` (`defaultName`, `email`, `consent`, `submitLabel="Sign and approve"`, `onSubmit(payload)` → approve with `{revision, signature: payload, consent: true}`) (typed default, drawn ≥ 160 px high, Clear 44 px), unticked consent checkbox; Sign disabled until consent and a valid capture; last-name warning (client-side, non-blocking text) when the typed name lacks the contact's last name; submit sends the `revision` shown; 409 `change_order_changed` → close, refetch, banner; success → "Approved. Thank you." and "Preparing your copy" until `signed_pdf_status=ready` (polls the detail every 5 s up to 1 min, then shows "We are preparing your copy. Check back soon."). Network error after submit → "Try again" resubmits the same body (server idempotent).
- `DeclineDialog.tsx`: optional reason (1000 chars, counter), confirm.
- Builder `DecisionSlot.tsx`: approver or decliner name, time, reason, signature method, document hash (shortened, copy button), signed PDF download / "Preparing" / "Failed – Retry".
- Focus moves into dialogs and back; errors in a `role="alert"` summary.

### Security and tenancy
Client identity and project link from `CurrentPortalProject`; the change order must belong to that org and project; all client output from the snapshot; revision checked under the row lock; signature, status and money effects in one transaction; decline reason shown only to its author on the portal; builder roles cannot sign. `seeders/change_orders_decided.py` adds approved and declined change orders with sentinel costs, notes, internal attachments and a flat-fee one with a sentinel `flat_cost`.

### Tests to write (`backend/tests/change_orders/portal/`)
| AC | Tests |
|---|---|
| AC1, AC2, AC9 | `test_portal_list.py` (no drafts, pending first, withdrawn disappears, never-sent draft id 404 `not_found`, withdrawn id 404 `change_order_being_updated`); FE empty state |
| AC3 | `::test_rounding_case_lines_sum_to_total` (33.33 x 3 at 10 %) |
| AC4, AC21 | `test_portal_client_safe.py` (list, detail, approve and decline responses with `assert_client_safe` on `client_world`; flat-fee with hidden cost); `test_signed_pdf_text.py` (`assert_text_client_safe` on the rendered HTML) and the confirmation email |
| AC5 | `::test_view_recorded_once_and_notifies` |
| AC6 | `test_portal_attachments.py` (shared ok; internal id 404; other change order's attachment 404; attachment added after send not served) |
| AC7 | `::test_approved_shows_approver_and_pdf_link`, `::test_pdf_not_ready_409` |
| AC8 | `::test_old_rev_notice_changed`, `::test_decided_notice` (+ S5-002 consume redirect) |
| AC10, AC12 | `test_approve.py::test_consent_required_422`, `::test_one_char_name_422`, `::test_empty_drawn_422`; FE `ApproveSheet.test.tsx` (Sign disabled, last-name warning non-blocking) |
| AC11 | `::test_approve_one_transaction` (signature row with hash = snapshot hash, status, audit, in-transaction subscriber called once); `test_signed_pdf_job.py` (renders, stores, ready, hash) |
| AC13 | `::test_stale_revision_409_nothing_stored`, `::test_withdraw_between_load_and_submit` |
| AC14, AC15 | `test_decline.py` (reason optional ≤1000, IP/UA stored, event, audit, notification text; other client of the project does not see the reason) |
| AC16 | `test_decision_concurrency.py` (two sessions approve together → one signature, one event, one notification; approve vs decline race) |
| AC17 | `::test_reapprove_409_unchanged`, `::test_declined_cannot_be_approved` |
| AC18 | `::test_either_spouse_can_decide_and_both_see_result` |
| AC19 | sections `portal_change_orders.py` (`PORTAL_ROUTES`), `change_orders_decision.py` (builder PDF link and retry as `ScopedRoute`s with proofs); `test_portal_co_access.py` (Owner 403 on approve, Sub 403, other org 404, other project's client 404) |
| AC20 | `::test_no_update_or_delete_routes` (route table scan), `::test_pdf_bytes_stable` (two downloads, same SHA-256 as stored), audit includes IP and hash |
| AC22 | FE `vitest-axe` on list, detail, sheets; S5-015 Playwright at 375 px (drawn area ≥ 160 px) |
| AC23 | `::test_approve_without_budget_ok`, `::test_pdf_failure_keeps_approval_and_retries`, `::test_retry_same_request_returns_200` |

### Risks / open questions
1. S3 names are now fixed (`system_record_signature`, `document_hash`, `core.pdf.render_and_store_pdf`, `build_certificate` and the certificate macro, ctx-less `notify`). The snapshot passed as `content` must contain only strings, ints and bools (it is dumped with `mode="json"` in S5-007).
2. The signed PDF is stored with the change order, not as a project file, so it does not appear in the client's Files tab automatically (S5-009 Context). The builder can download it and share it in Files. Auto-filing could come later.
3. One signer (settled, S5-001 Notes): any one linked client decides; one signature per revision.

### Work split and order
1. backend-dev (opus: signatures, client visibility): decision service, portal read service, PDF job and template, emails, routers, sections, seeder, tests. 2. frontend-dev (opus): `make gen-api`, list, detail, approve and decline flows, builder decision slot, tests.
**After:** S5-007. **Parallel with:** S5-013, S5-004 and the portal tabs. Not with S5-012.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
