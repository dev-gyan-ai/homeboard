# S6-009: Sub access by magic link (send, expire, revoke) and the sub portal shell

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M14 Sub/vendor access |
| Size | M |
| Dependencies | S6-001, S1-002, S0-009 |
| Branch | `ticket/S6-009-sub-access-magic-links` |

---

## User story
As a **subcontractor**, I want **to open my work from an emailed link on my phone with no password and no account**, so that **I see what I am supposed to do without learning another app**. As a **project manager**, I want **to send, renew and revoke a sub's access in one click**, so that **only people I trust can see my jobs**.

## Context
MVP spec M14: "The sub gets an email or SMS with a magic link to a lightweight portal... No password in the MVP. Links are signed, expire, and can be revoked." Mission: subs get what they need without being forced to create an account; subs are free. S0-009 provides single-use signed expiring tokens with purpose and scope, the "Continue" landing pattern (so email scanners do not consume a link) and a reusable landing route; its design says portals add a purpose such as `portal_access` with scope `sub` and `scope_data {contact_id, organization_id}`. Spec §6 models a sub as a contact; S0-007 left open whether portal people are users or contact-scoped sessions. This ticket assumes **contact-scoped sessions** (no user row, no builder permissions). SMS is Phase 4. The sub portal route tree and placeholders exist from S6-001 AC7. Authentication-sensitive: full review, developer agents on opus.

## Acceptance criteria
- [ ] AC1: Given a sub contact with an email, when a user with `contacts.manage` presses "Send access link", then the sub receives an email (visible in Mailpit locally) naming the builder company with a "Open my work" link; the sub contact shows access status "Invited" with date and who sent it.
- [ ] AC2: Given the emailed link, when opened, then a landing page with a "Continue" button is shown and nothing is consumed (S0-009 pattern); pressing Continue creates a sub session for that contact and organization only and opens "My work". The same link cannot be used again after Continue; the sub can ask for a new link with their email on the expired or used page.
- [ ] AC3: Expiry: the link is valid for 14 days (configurable) before first use; the sub session lasts 30 days on that device from last activity (configurable) and then needs a new link. An expired, tampered or unknown link shows a clear message and creates no session. Tokens are stored only as hashes.
- [ ] AC4: Self-service renewal: on the expired page the sub can enter their email to get a new link; the answer is identical whether or not the email exists or has access; it is rate-limited (more than 5 requests per email in 15 minutes returns 429 and sends nothing); a link is sent only if that email belongs to an active, not-revoked sub contact.
- [ ] AC5: Revoke: given an invited or active sub, when a user with `contacts.manage` revokes access (or archives the contact), then pending links stop working and every active session of that sub for this organization is ended at the next request ("Your access was removed. Contact your builder."), within one request, not at expiry. Revoked status shows with who and when; sending a new link later re-enables access.
- [ ] AC6: Scope: a sub session can only call sub-portal endpoints for its own contact; it cannot call builder endpoints (403/401), cannot read another sub's data or another organization's data (404), and carries no builder permissions (only `portal.sub`). A sub working for two builders has separate access per builder (separate links, one session per builder).
- [ ] AC7: A sub with no email on file cannot be sent a link (clear message "Add an email first"); a contact that is not type sub cannot be invited.
- [ ] AC8: The portal shell: after sign-in the sub sees a mobile-first layout with the builder's name, the sub's company name, and three entries, "My schedule", "My tasks" and "Files" (filled by S6-010), plus "Sign out of this device". No password fields exist anywhere.
- [ ] AC9: Audit: link sent, link opened (first time), revoked, and session ended by revoke are written to `audit_log` with contact, actor and IP where available.
- [ ] AC10: Permissions: only `contacts.manage` roles (Owner, Project Manager, Office) can send, resend, renew or revoke; Field, Client get 403. The sub never sees the builder's other subs, clients or financials.
- [ ] AC11: Tenancy: another organization cannot send, revoke or read access records for these subs (404); registered with isolation tests; a link for organization A never grants access to organization B's data.
- [ ] AC12: Mobile: the landing, expired and shell screens are usable at 375 px, 44 px targets, loading, expired and used states, and are accessible (WCAG 2.1 AA).
- [ ] AC13: Plan gate hook: sending a link goes through an entitlement check (S6-014 turns it on for plans without sub access); until then it is always allowed.

## Out of scope
- SMS delivery (Phase 4), automatic link on assignment (see S6-001 Notes), passwords or social login for subs, multiple people per sub link, sub-to-builder messaging, bulk invite.
- The content of the three portal sections (S6-010).

## Dependencies
- **Depends on:** S6-001 (route tree), S1-002 (contacts), S0-009 (token service and landing pattern); S6-008 for the directory screen (soft).
- **Blocks:** S6-010, S6-014, S6-017 (optional sub scenario).
- **Can be built in parallel with:** the invoices track, Stripe tracks, billing track, S6-008.

---

## Technical approach
*(cto-architect)*

Implements **DR-0026 (proposed; must be accepted before merge)**: subs are contacts with contact-scoped sessions, not users. Owns `app/modules/sub_portal/access/**`, the body of `app/core/sub_context.py`, `templates/email/sub_access_link.*`, FE `features/subs/slots/SubAccessSlot.tsx`, `features/sub-portal/{SubPortalShell,MagicLandingPage,ExpiredPage}.tsx` (+ `api.ts` sub query helpers), section `sub_access.py`. Auth-sensitive: full review, both developers on opus. Wave 1, parallel with S6-008.

### Data / migrations
Migration `…_sub_access` (add-only):

| Table | Columns | Constraints / indexes |
|---|---|---|
| `sub_access` | `id`, `organization_id` FK, `contact_id` FK contacts, `status varchar(8)` (`invited`, `active`, `revoked`), `version int NOT NULL DEFAULT 1`, `invited_at`, `invited_by_user_id`, `last_link_sent_at`, `last_link_expires_at`, `first_opened_at NULL`, `last_seen_at NULL`, `revoked_at NULL`, `revoked_by_user_id NULL`, `revoked_reason varchar(20) NULL` (`manual`, `archived`), `created_at`, `updated_at` | `uq (organization_id, contact_id)` |
| `sub_sessions` | `id`, `organization_id`, `access_id` FK `sub_access`, `contact_id`, `token_hash char(64)` (HMAC-SHA256 with `SECRET_KEY`), `access_version int`, `created_at`, `last_seen_at`, `expires_at`, `ended_at NULL`, `end_reason varchar(16) NULL` (`signed_out`, `access_revoked`, `replaced`, `expired`), `ip varchar(45)`, `user_agent varchar(300)` | `uq (token_hash)`; `ix (organization_id, access_id) WHERE ended_at IS NULL` |

Link tokens reuse S0-009 `auth_tokens` (no schema change): purpose `sub_access` (added to `TokenPurpose`), scope `"sub"`, `user_id NULL`, `email` = the contact's email, `scope_data {organization_id, contact_id, access_id, access_version}`, TTL `SUB_LINK_TTL_DAYS` (default 14). Settings `SUB_LINK_TTL_DAYS` (1..30) and `SUB_SESSION_DAYS` (1..90) come from S6-001.

### Backend
**`sub_portal/access/service.py`** (replaces the S6-001 stubs):
```python
# builder side, all ctx.require(Perm.CONTACTS_MANAGE)
async def send_access_link(db, ctx, jobs, contact_id) -> SubAccessStatusOut
async def revoke_access(db, ctx, contact_id) -> SubAccessStatusOut
async def get_access_statuses(db, ctx, contact_ids: Collection[UUID]) -> dict[UUID, SubAccessStatusOut]
async def system_revoke_for_contact(db, *, organization_id, contact_id, actor_user_id, reason: str) -> None   # S6-008 archive
# public
async def consume_link(db, *, token: str, ip: str | None, user_agent: str | None) -> tuple[ConsumedSubLink, str]   # (result, raw session token)
async def request_new_link(db, rl: RateLimiter, jobs, *, email: str, ip: str | None) -> None
# session
async def resolve_sub_session(db, *, organization_id: UUID, raw_token: str | None, now: datetime) -> SubContext   # raises SubAuthError(code)
async def sign_out(db, sub: SubContext) -> None
async def get_me(db, sub: SubContext) -> SubMeOut
```
- **Send (AC1, AC7, AC13):** contact must be in the org, type `sub`, not archived (404 / 409 `not_a_sub`); no email -> 422 `email_required` "Add an email first". `billing.entitlements.require_feature(db, organization_id=…, feature=Feature.SUB_ACCESS)` (no-op until S6-014). Upsert `sub_access` (lock the row): a `revoked` row becomes `invited` (version unchanged, revoked fields kept in audit only); set `invited_at` on first, `last_link_sent_at`, `last_link_expires_at`, `invited_by_user_id`. RateLimiter `hit("sub_link_send", contact_id, 3600) > 10` -> 429. Audit `sub_access.link_sent {contact_id}`; commit; enqueue `sub_portal.send_access_link {organization_id, access_id}`. The job re-reads the row (still not revoked, contact still a sub with an email), issues the token **inside the job** (`issue_token(purpose=sub_access, …, scope_data=…version…)`), and sends `sub_access_link`: "<Builder> shared your work on HomeBoard", button "Open my work" -> `{APP_BASE_URL}/sub/magic#token=<token>`, "This link works for 14 days", builder contact line. Token never in the payload or logs.
- **Consume (AC2, AC3, AC5):** `consume_token(purpose=sub_access, scope="sub")` (single use; unknown, expired, used or tampered -> `token_invalid`). Then in the same transaction: load `sub_access` by `scope_data.access_id` and `organization_id` `FOR UPDATE`; reject (`token_invalid`, no session) if status `revoked`, `version != scope_data.access_version`, or the contact is missing, archived, not type `sub`, or its email changed from the token's email. Create a session: `secrets.token_urlsafe(32)`, store HMAC hash, `expires_at = now + SUB_SESSION_DAYS`; end other open sessions of this access on the **same device** only if the request carries this org's old cookie (`end_reason=replaced`). Status -> `active`; `first_opened_at` (and audit `sub_access.link_opened {contact_id, ip}`) only the first time. Response `SubConsumeOut{organization_id, redirect: f"/sub/{organization_id}"}` and `Set-Cookie: hb_sub_<org hex>=<raw>; HttpOnly; Secure (not local/test); SameSite=Lax; Path=/api/v1/sub/<org>; Max-Age=SUB_SESSION_DAYS*86400`.
- **Session check (`core/sub_context.get_sub_context`)**, used by every `/api/v1/sub/{organization_id}/…` route: reads cookie `hb_sub_<org hex>` (absent -> 401 `sub_session_required`, or 403 `sub_session_required` when the request carries a builder session cookie instead, S6-010 AC7); looks up by hash with `organization_id` from the path; then: `ended_at` set with `access_revoked` -> 401 `sub_access_revoked` ("Your access was removed. Contact your builder."); otherwise ended or `expires_at < now` -> 401 `sub_session_expired`; `sub_access.status == revoked` or `version != session.access_version` or contact archived or not type `sub` -> end the session (`access_revoked`) and 401 `sub_access_revoked` (AC5: effective on the very next request). Sliding expiry: when `last_seen_at` is older than 5 minutes, update `last_seen_at`, `expires_at`, and `sub_access.last_seen_at` (no write on every request). Returns `SubContext(organization_id, contact_id, access_id, session_id)`; no `TenantContext`, no permissions besides the implicit `portal.sub` meaning.
- **Revoke (AC5, AC9):** lock row; status `revoked`, `version += 1` (outstanding links fail the version check), `revoked_at/by`, `revoked_reason`; end every open session of the access (`end_reason=access_revoked`); audit `sub_access.revoked {contact_id, reason}` and `sub_access.sessions_ended {contact_id, count}`. Revoking a never-invited sub -> 409 `not_invited`. `system_revoke_for_contact` does the same without a user and is a no-op when there is no row.
- **Request a new link (AC4):** normalize email; `hit("sub_link_email", email, 900) > 5` or `hit("sub_link_ip", ip, 900) > 20` -> 429 with nothing enqueued; otherwise always enqueue `sub_portal.renew_links {email}` and return 202 with the same body. The job finds `sub_access` rows (any organization) whose contact has that email, is type `sub`, not archived, and status is not `revoked`; for each (max 10) it issues a token and sends one email naming that builder. Never-invited subs get nothing (the builder must invite first).
- **Statuses for the builder (`get_access_statuses`)**: no row -> `never_invited`; status revoked or contact archived -> `revoked`; an open, unexpired session -> `active`; `last_link_expires_at > now` -> `invited`; else `expired`. `SubAccessStatusOut{status, invited_at, invited_by_name, last_link_sent_at, last_seen_at, revoked_at, revoked_by_name}`. One query per call (max 500 ids).
- **Me:** `SubMeOut{builder_name, builder_logo_url | None, contact_display_name, company}` (via `orgs.service.system_get_org_name`, logo via the S1 org branding getter if present).

**Endpoints**

| Method and path | Body | Response | Auth |
|---|---|---|---|
| `POST /api/v1/subcontractors/{contact_id}/access/send` | | `SubAccessStatusOut`; 409, 422, 429 | `contacts.manage` |
| `POST /api/v1/subcontractors/{contact_id}/access/revoke` | | `SubAccessStatusOut` | `contacts.manage` |
| `GET /api/v1/subcontractors/{contact_id}/access` | | `SubAccessStatusOut` | `contacts.manage` |
| `POST /api/v1/sub-auth/consume` | `{token}` | `SubConsumeOut` + cookie; 400 `token_invalid` | public, CSRF |
| `POST /api/v1/sub-auth/request-link` | `{email}` | 202 `{status: "sent_if_eligible"}`; 429 | public, CSRF |
| `GET /api/v1/sub/{organization_id}/me` | | `SubMeOut` | `get_sub_context` |
| `POST /api/v1/sub/{organization_id}/sign-out` | | 204, cookie cleared | `get_sub_context`, CSRF |

`router.py` holds the builder routes (in the `subcontractors` tag, `require_permission(CONTACTS_MANAGE)`), `public_router.py` the `sub-auth` routes, the sub routes are in `sub_portal/access/router.py` under the S6-001 `/sub/{organization_id}` prefix. All are POST for state changes and pass the S0-006 CSRF double-submit (the sub SPA gets the `csrf_token` cookie the same way the sign-in pages do). `vercel.json` (S6-001) sends `Referrer-Policy: no-referrer` and `Cache-Control: no-store` for `/sub/(.*)`.

### Frontend
- `SubAccessSlot.tsx` (on `SubDetailPage`): status text ("Never invited", "Invited 12 Dec by Ana", "Active, last seen 2 days ago", "Expired", "Revoked 12 Dec by Ana"), "Send access link" / "Send a new link" / "Revoke access" (confirm dialog); disabled with "Add an email first" when no email; 429 message.
- `MagicLandingPage.tsx` at `/sub/magic`: reads the fragment, immediately removes it with `history.replaceState`, shows "Open your work" and a "Continue" button (nothing is called until pressed); on success navigates to `redirect`; on `token_invalid` shows the expired/used page.
- `ExpiredPage.tsx` (`/sub/$orgId/expired` and the invalid-token state): "This link has expired or was already used", email field, "Send me a new link"; always the same confirmation text; 429 text "Too many requests, try again in 15 minutes".
- `SubPortalShell.tsx` (layout of `/sub/$orgId`): `GET /sub/{org}/me` for builder name and the sub's company; three large entries "My schedule", "My tasks", "Files" (content from S6-010), "Sign out of this device". A shared query error handler: 401 `sub_access_revoked` shows "Your access was removed. Contact your builder."; `sub_session_expired` / `sub_session_required` go to the expired page. No password fields anywhere.
- Mobile first at 375 px, 44 px targets, loading states, WCAG 2.1 AA (headings, focus order, `aria-live` for results). Query keys `["sub", orgId, …]`.

### Security and tenancy
- Tokens and sessions: 256-bit random, stored only as hashes; token only in the URL fragment and the consume body; nothing secret in logs, job payloads or audit data.
- A session is bound to one organization and one contact: lookup uses the path's `organization_id` and the hash, so org A's cookie never resolves under org B (and the cookie path differs per org). Builder routes never read `hb_sub_*` cookies; sub routes never read builder cookies; a builder session calling a sub route gets 403, a sub cookie calling a builder route gets 401 (AC6).
- Every request re-checks access status, version and contact state (AC5).
- Builder routes: `contacts.manage` (Owner, PM, Office); Field and Client 403 (AC10); foreign contact ids 404 (AC11).
- Enumeration: request-link always answers the same and is rate-limited; consume errors are one generic `token_invalid`.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/sub_portal/test_access_send.py::test_send_emails_link_and_status_invited` (memory outbox: builder name, `/sub/magic#token=`) |
| AC2 | `test_access_consume.py::test_continue_creates_session_cookie_scoped`, `::test_reuse_after_consume_invalid`; FE `MagicLandingPage.test.tsx` (no API call before Continue, fragment removed) |
| AC3 | `::test_link_expires_after_ttl`, `::test_session_slides_and_expires`, `::test_tampered_and_unknown_token_no_session`, `::test_only_hashes_stored` (no raw token in `auth_tokens` or `sub_sessions`) |
| AC4 | `test_request_link.py` (same response for unknown, revoked, eligible; 6th request 429 with no job; job sends only for non-revoked invited subs; two builders -> two emails) |
| AC5 | `test_revoke.py` (pending link fails; active session gets `sub_access_revoked` on the next request; archive via S6-008 does the same; send again re-enables) |
| AC6 | `test_sub_scope.py` (sub cookie on builder routes 401; builder session on sub routes 403; org A cookie with org B path 401; two builders two independent sessions) and the S6-010 route walk |
| AC7 | `::test_no_email_422`, `::test_not_sub_409` |
| AC8, AC12 | FE `SubPortalShell.test.tsx`, `ExpiredPage.test.tsx` (375 px, axe check, no password input) |
| AC9 | `test_access_audit.py` (sent, first open with IP, revoked, sessions ended) |
| AC10 | `test_access_permissions.py` (Owner/PM/Office 200; Field, Client 403) |
| AC11 | section `sub_access.py` (resource `sub_access` via `RecordRef(contact)`: get, `ApiAction` send and revoke; `sub_sessions` no API with reason; `ScopedRoute` `GET /sub/{org}/me` with proof `test_sub_scope.py::test_org_a_cookie_never_reads_org_b`) |
| AC13 | `::test_send_calls_entitlement_hook` (spy) |

### Risks / open questions
1. **DR-0026 must be accepted by the human** (sub identity differs from S5 clients).
2. A sub's email change in Contacts invalidates outstanding links (by design) but not open sessions; acceptable since the contact is the same person record.
3. Cookies with per-org paths: the sub SPA must call only `/api/v1/sub/{orgId}/…` for authenticated calls; the generated client handles this because the org id is a path parameter.

### Work split and order
1. backend-dev (opus): migration, access service, sub context, routers, jobs and template, section, tests.
2. frontend-dev (opus): `make gen-api`; access slot, landing, expired page, shell, tests.
3. Blocks S6-010 and S6-014; parallel with S6-008 (S6-008 owns the detail page; this ticket only fills the slot).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
