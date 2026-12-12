# S5-007: Change orders: send for client approval, withdraw and edit after sending

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10 Change orders |
| Size | M |
| Dependencies | S5-005, S5-006, S5-002, S0-009, S3 notifications |
| Branch | `ticket/S5-007-change-order-send-for-approval-and-link-lifecycle` |

---

## User story
As a **project manager**, I want **to send a finished change order to the client for approval and pull it back if I need to fix it**, so that **the client only ever signs the exact numbers I meant, and I always know what state it is in**.

## Context
M10 status flow: Draft -> Pending client approval -> Approved / Declined. "The client sees the change order in the portal and by email link." This ticket owns the send step and the lifecycle around it; the client's decision is S5-011. **Reuses:** S0-009 magic-link mechanism (purpose `portal_access`, scope data with the change-order id and `revision`; Continue-button landing; single use) to carry the client straight to the change order, the S5-002 invitation service, and S3 notifications. **Key rule (signing integrity):** what the client approves is a frozen snapshot. Every send records a `revision` number and a hash of the snapshot (title, description, lines, totals, days, client-visible attachments). Changing a pending change order invalidates its link and any open signing screen. Withdrawing returns the change order to Draft with the revision increased (there is no separate "withdrawn" status). Full review (signature integrity).

## Acceptance criteria
- [ ] AC1: Given a Draft change order with a title, at least one line (or a flat fee with a price above 0) and a total above 0.00, when an Owner or Project Manager chooses "Send for approval" and picks the recipients (project clients that have a portal invitation or an email; at least one), then the status becomes Pending client approval, `sent_at`, sender and revision are recorded, and each recipient gets an email in Mailpit with a link whose text shows the change order number, title and total. A draft that fails these checks returns a 422 naming what is missing; the button explains why it is disabled.
- [ ] AC2: Given the email link, when the client opens it, then it follows S0-009 (landing with Continue, single use, 30-minute expiry, request-a-new-link path) and after Continue lands on that change order inside the portal; a client who is already signed in goes directly to it. A recipient who is not yet invited to the portal is invited as part of sending (S5-002 service) and the same email serves both purposes.
- [ ] AC3: Given a Pending change order, then it is read-only (title, lines, totals, notes, attachments, options); an edit attempt through the API returns 409 `change_order_locked`. The detail screen shows who it was sent to, when, and whether the client has opened it ("Viewed on ...", recorded the first time the client opens the portal page, see S5-011).
- [ ] AC4: Given a Pending change order, when the builder chooses "Withdraw and edit", then the status returns to Draft, the revision increases by 1, all outstanding links for the previous revision stop working, an open signing screen can no longer be submitted (the client sees "This change order was changed. Your builder will send a new version."), and an audit entry records who withdrew it and why (optional reason, up to 500 characters). The client is notified that it was withdrawn.
- [ ] AC5: Given a link or open page for revision N, when the change order has since moved to revision N+1 (or was withdrawn, approved or declined), then approving or declining with the old revision is rejected with 409 `change_order_changed`, no signature or decision is stored, and the portal shows the new state. A test covers: edit after send, link opened before and used after the edit, and two quick withdraw/resend cycles.
- [ ] AC6: Given the same Draft sent twice by double click or two users at once, then only one send takes effect (the second returns the current state without sending a second email).
- [ ] AC7: Given a **Declined** change order, when the builder chooses "Reopen as draft", then it returns to Draft with the revision increased and the previous decision kept in the history; an **Approved** change order cannot be reopened or withdrawn (409). The history list on the detail screen shows sent, viewed, withdrawn, declined and reopened entries with who and when.
- [ ] AC8: Given a send, then the builder's recipient picker lists only clients of this project; the email never contains costs, markup or internal notes (S5-015 checks the email body too: only title, number, total price and builder name); the builder gets an in-app notification when the client first views it.
- [ ] AC9: Permissions: only Owner and Project Manager can send, withdraw or reopen (403 for Office and Field; Client and Sub 403 on these routes); Office can see the status and history read-only.
- [ ] AC10: Audit: send, withdraw, reopen and first view write audit-log entries with revision, recipients (names, not email bodies) and the snapshot hash. Financial and signature records are never hard-deleted.
- [ ] AC11: Tenancy: another organization cannot send, withdraw or read these (404); a link issued for one change order or organization cannot open another (404, token scope check); new fields or tables are covered by the registry section `change_orders_send.py`.
- [ ] AC12: Mobile: the send dialog and status timeline work at 375 px with 44 px targets and a clear confirmation ("Send CO-003 for $1,234.50 to Jane Smith?").
- [ ] AC13: Edge cases: a client with no email cannot be selected (hint to add one); a project with no clients shows "Add a client to this project first" with a link to the people section; a recipient that bounces shows as "Not delivered" if S3 reports it, otherwise the sent status stays as is; resending a Pending change order to an additional recipient does not change the revision or invalidate other links.

## Out of scope
- The client's approve and decline actions and signature capture (S5-011); approval side effects (S5-012).
- Reminders for unanswered change orders; SMS; sending to people who are not project clients; printing or downloading a PDF before approval.

## Dependencies
- **Depends on:** S5-005 (draft), S5-006 (the snapshot includes schedule impact days and client-visible attachments), S5-002 (portal access and invitation service), S0-009 (link purpose and scope), S3 (notifications), S5-001 (event names).
- **Blocks:** S5-011, S5-016.
- **Can be built in parallel with:** the budget track (S5-003, S5-004, S5-013) and the portal read-only tabs (S5-008 to S5-010).

---

## Technical approach
*(cto-architect)*

Owns: `change_orders/send/**`, email templates `email/change_orders/{sent,withdrawn}.*`, section `change_orders_send.py`, seeder `seeders/change_orders_sent.py`, and the `SendBarSlot` and `HistorySlot` files handed over by S5-005. **Signing integrity:** the client only ever sees and signs the frozen snapshot of the current revision; the revision is carried by every approve/decline request and checked under a row lock.

### Data (one add-only migration `…_change_order_recipients`)
| Table | Columns | Indexes |
|---|---|---|
| `change_order_recipients` | `id`, `organization_id FK`, `change_order_id FK`, `revision int NOT NULL`, `contact_id FK contacts`, `user_id FK users`, `access_id UUID NOT NULL` (portal access), `added_at`, `added_by_user_id`, `email_status varchar(10) NOT NULL default 'queued'` CHECK in (`queued`,`sent`,`failed`), `email_sent_at NULL` | unique `(organization_id, change_order_id, revision, contact_id)` |
Snapshot, hash, `sent_*`, `viewed_at` and `revision` columns already exist on `change_orders` (S5-005). Recipients and history rows are append-only.

### Backend
**Snapshot (`send/snapshot.py`):**
```python
class SnapshotLine(BaseModel): description: str; quantity: Quantity; unit: str | None; price: Money
class SnapshotAttachment(BaseModel): file_id: UUID; name: str; kind: str      # from S5-006 client_visible_attachments
class ClientChangeOrderSnapshot(BaseModel):          # frozen; the signable document; client-safe by construction (no cost fields exist)
    change_order_id: UUID; number: str; title: str; description: str | None
    organization_name: str; project_name: str
    is_flat_fee: bool; lines: list[SnapshotLine]      # empty for flat fee
    total_price: Money; schedule_impact_days: int; schedule_item_title: str | None   # title only if the S4 item is visible_to_client (S5-006 AC7)
    attachments: list[SnapshotAttachment]             # client-visible attachments only
async def build_snapshot(db, ctx, co: ChangeOrder) -> ClientChangeOrderSnapshot
def snapshot_hash(s: ClientChangeOrderSnapshot) -> str   # signatures.service.document_hash(s.model_dump(mode="json")) (S3-003, canonical JSON via core.canonical; all values are strings, no Decimal/UUID objects); revision and dates excluded, so identical content gives an identical hash
```
**Service (`send/service.py`):**
```python
async def send_readiness(db, ctx, co_id) -> SendReadinessOut{ready: bool, problems: list[{code, message}]}   # any-of read
async def list_recipient_candidates(db, ctx, co_id) -> list[RecipientCandidateOut{contact_id, name, has_email, portal_status}]
async def send_change_order(db, ctx, co_id, data: SendIn) -> ChangeOrderDetailOut        # CHANGE_ORDERS_MANAGE
async def add_recipients(db, ctx, co_id, data: AddRecipientsIn) -> ChangeOrderDetailOut   # pending only; same revision
async def withdraw(db, ctx, co_id, data: WithdrawIn) -> ChangeOrderDetailOut              # pending → draft, revision + 1
async def reopen(db, ctx, co_id) -> ChangeOrderDetailOut                                  # declined → draft, revision + 1
async def list_history(db, ctx, co_id) -> list[HistoryEntryOut{kind, revision, at, actor_name, reason | None}]
async def list_recipients(db, ctx, co_id) -> list[RecipientOut{contact_id, name, email_status, viewed: bool}]
# called by S5-011's portal route (same module)
async def system_record_view(db, *, organization_id, change_order_id, revision: int, contact_id, user_id) -> bool   # True on first view
```
- **Send (AC1, AC2, AC6):** `lock_change_order(require_status=None)`. Already `pending` → return the current detail with no emails (double click or two users: the row lock serializes them, AC6). Not `draft` → 409 `change_order_locked`. `base_version` mismatch → 409 stale. Readiness: title present; at least one line or flat fee with price > 0; total > 0.00 → otherwise 422 `change_order_incomplete` with `details` naming each problem. `SendIn{recipient_contact_ids: list[UUID] (1..10), base_version?}`: each must be a client of this project (S1-009 `get_people`) with an email, else 422 `recipient_not_allowed` / `recipient_no_email`. For each: `portal.service.ensure_client_access(db, ctx, project_id=…, contact_id=…, commit=False)` (S5-002; invites as part of sending, no separate invitation email, AC2). Build snapshot + hash; set `status=pending`, `sent_at`, `sent_by_user_id`, `snapshot`, `snapshot_hash`, `viewed_at=NULL`, `lock_version += 1`; insert recipients; history `sent`; audit `change_order.sent {revision, recipients: [names], snapshot_hash, total_price}` (names only, AC10). Register `core.after_commit.defer(db, lambda: enqueue("change_orders.send_emails", {organization_id, change_order_id, revision}), name="co-send-emails")` and `subscribers.enqueue_after_commit(db, ChangeOrderSentPayload)`, then `commit_and_run_deferred(db)`. Emails to clients go through `EmailSender` in the job (not `notify`, which is team-only).
- **Email job:** skips unless the change order is still `pending` at that revision; per `queued` recipient: `portal.service.system_issue_client_link(…, redirect_path=f"/portal/{slug}/projects/{project_id}/change-orders/{co_id}?rev={revision}", extra_scope={"change_order_id": …, "revision": …})` and template `change_order_sent` (subject "<Company> sent change order CO-003 for your approval"; body: number, title, total price, builder name and the button only, AC8); `email_status=sent`; on exception `failed` and re-raise (QStash retries; "Not delivered" shows while `failed`).
- **Withdraw (AC4):** pending only (else 409); `WithdrawIn{reason: ≤500 | None}`; `status=draft`, `revision += 1`, `snapshot`/`snapshot_hash`/`viewed_at` cleared (old hash kept in the history `detail`); history `withdrawn`; audit `change_order.withdrawn {revision, previous_hash, reason}`; after commit email `change_order_withdrawn` to the previous revision's recipients ("Your builder is updating CO-003. You'll get a new version.") and `ChangeOrderWithdrawnPayload`.
- **Reopen (AC7):** declined only; approved → 409 `change_order_approved_final`; `status=draft`, `revision += 1`, decline columns cleared after copying them into the history `detail`; history `reopened`; audit.
- **Additional recipient (AC13):** `pending` only, same revision, new recipient rows and emails; no revision change, existing links unaffected.
- **Stale links (AC4, AC5):** links carry `change_order_id` and `revision`. Consuming one signs the client in (identity is still valid) and redirects with `?rev=N`; the portal page compares with the current revision and shows "This change order was changed. Your builder will send a new version." (or "being updated" when it is back to Draft). An old revision can never be approved or declined: S5-011 checks `revision` under the row lock and returns 409 `change_order_changed`.
- **Viewed (AC3, AC8):** `system_record_view` does `UPDATE change_orders SET viewed_at = now() WHERE id = :id AND organization_id = :org AND status = 'pending' AND revision = :rev AND viewed_at IS NULL RETURNING id`; on the first view: history `viewed` (actor contact), audit `change_order.viewed {revision}`, `notifications.service.notify(db, organization_id=org, event_key="change_order.viewed", recipient_user_ids=projects.service_portal.system_manager_user_ids(...)[:1], title=f"{client} opened {number}", body="", link_path=f"/projects/{p}/change-orders/{co}", dedupe_key=f"co-viewed-{co}-{rev}")` (no ctx; the caller commits with `commit_and_run_deferred`).

**Endpoints** (tag `change_orders`; reads any-of `CHANGE_ORDERS_MANAGE`/`FINANCIALS_VIEW`, writes `CHANGE_ORDERS_MANAGE`):
| Method, path | Body | Response |
|---|---|---|
| `GET /api/v1/change-orders/{id}/send-readiness` | | `SendReadinessOut` |
| `GET /api/v1/change-orders/{id}/recipient-candidates` | | `list[RecipientCandidateOut]` |
| `POST /api/v1/change-orders/{id}/send` | `SendIn` | `ChangeOrderDetailOut` |
| `POST /api/v1/change-orders/{id}/recipients` | `{contact_ids}` | `ChangeOrderDetailOut` |
| `GET /api/v1/change-orders/{id}/recipients` | | `list[RecipientOut]` |
| `POST /api/v1/change-orders/{id}/withdraw` | `WithdrawIn` | `ChangeOrderDetailOut` |
| `POST /api/v1/change-orders/{id}/reopen` | | `ChangeOrderDetailOut` |
| `GET /api/v1/change-orders/{id}/history` | | `list[HistoryEntryOut]` |
Office 403 on writes; Field/Client/Sub 403 (AC9).

### Frontend (fills `SendBarSlot`, `HistorySlot`)
- `SendBarSlot`: Draft → "Send for approval" (disabled with the readiness reason as visible helper text when not ready). `SendDialog` (full-screen sheet at 375 px): recipient checkboxes from candidates (no email → disabled with "Add an email to this client first"; none → "Add a client to this project first" linking to the Overview people section), confirmation "Send CO-003 for $1,234.50 to Jane Smith?", 44 px buttons; pending double submit guarded by disabling. Pending → "Withdraw and edit" (dialog with optional reason) and "Add recipient". Declined → "Reopen as draft". Approved → nothing.
- `HistorySlot`: timeline (`ol`) of sent, viewed ("Viewed on …"), withdrawn, declined, reopened, approved entries with who and when (org time zone via `formatDateTime`), recipients with "Not delivered" when `failed`. Office sees it read-only.

### Security and tenancy
Recipients are restricted to the project's clients; emails contain only title, number, total price and builder name (S5-015 scans them); tokens are issued inside the job and scoped to access, project, change order and revision; another organization's ids 404 everywhere. `seeders/change_orders_sent.py` adds a pending change order (with sentinel internal fields) to the client world.

### Tests to write (`backend/tests/change_orders/send/`)
| AC | Tests |
|---|---|
| AC1 | `test_send.py::test_send_sets_pending_and_emails` (outbox content), `::test_incomplete_422_names_problems` |
| AC2 | `::test_uninvited_recipient_gets_access_and_one_email`; link consumption lands on `/portal/<slug>/…/change-orders/<id>` (S5-002 consume) |
| AC3 | `::test_pending_edit_409` (PATCH, lines, options, attachments), `test_view.py::test_first_view_recorded_once_and_notifies` |
| AC4 | `test_withdraw.py::test_withdraw_increments_revision_and_emails_clients`, `::test_history_keeps_old_hash` |
| AC5 | `test_revisions.py::test_edit_after_send`, `::test_link_opened_before_used_after_edit` (approve with old revision 409, via S5-011 service once merged; before that through the `lock` check helper), `::test_two_quick_withdraw_resend_cycles` |
| AC6 | `::test_concurrent_send_one_email` (two sessions, `asyncio.gather`) |
| AC7 | `test_reopen.py` (declined → draft with revision + 1, history kept; approved → 409) |
| AC8 | `test_send_email_client_safe.py` (`assert_text_client_safe` on the rendered email); recipient picker limited to project clients |
| AC9 | `test_send_access.py` (Office/Field 403; Client/Sub 403) |
| AC10 | `test_send_audit.py` (send, withdraw, reopen, view with revision, names, hash) |
| AC11 | registry `change_orders_send.py`: resource `change_order_send` on `change_orders` with actions `GET …/send-readiness`, `GET …/history`, `GET …/recipients`; resource `change_order_recipients` (`no_access_path_reason` "read through GET …/recipients"); `ScopedRoute`s for send, withdraw, reopen, add recipients with proofs in `test_send_isolation.py`; token scope test: a link for CO A cannot approve CO B (S5-011 checks the path, not the token) |
| AC12 | FE `SendDialog.test.tsx` (confirmation text, disabled reasons, 44 px) |
| AC13 | `::test_client_without_email_not_selectable`, `::test_no_clients_message` (FE), `::test_add_recipient_keeps_revision`, `::test_failed_email_shows_not_delivered` |

### Risks / open questions
- Email bounces: only send failures are visible ("Not delivered"); real bounce tracking needs Resend webhooks (later).
- `document_hash` rejects floats, Decimals and datetimes (S3 `core.canonical`); the snapshot is dumped with `mode="json"` so money and dates are strings.

### Work split and order
1. backend-dev (opus, signature integrity): migration, snapshot, service, job, templates, router, registry, seeder, tests. 2. frontend-dev: `make gen-api`, send bar, dialog, history, tests.
**Parallel with:** S5-013, S5-004, portal tabs. After S5-006 and S5-002; blocks S5-011.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
