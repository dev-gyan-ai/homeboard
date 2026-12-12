# S5-002: Client portal invitation, sign-in and branding

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M13 Client portal |
| Size | M |
| Dependencies | S5-001, S0-009, S0-006, S1-009, S1-011 |
| Branch | `ticket/S5-002-client-portal-sign-in-and-branding` |

---

## User story
As a **project manager**, I want **to invite a project's client to the portal by email**, so that **the homeowner can follow the job and approve changes without me chasing them**. As a **homeowner**, I want **to open one emailed link and be signed in, optionally set a password, and see my builder's logo and colors**, so that **I can come back easily, including for a second project, and trust that this is my builder's portal**. As a **builder owner**, I want **the portal to carry my logo and color**, so that **I look professional**.

## Context
M13: "Branded with the builder's logo and colors. Login by magic link or password. A client can belong to several projects (repeat customers)." Mission promise 4. S1-009 links contacts of type client to a project but sends no email and gives no access. S0-009 built the magic-link mechanism (purpose and scope, Continue button, single use, 30-minute expiry, rate limits) and the reusable `/auth/magic` landing page; it names a `portal_access` purpose with `scope_data {contact_id, project_id, organization_id}` for this ticket. S0-007 has the `client` role with `portal.client` and left open whether a client is a membership or a contact-scoped session. **Assumption:** invitation creates (or reuses) a user for the contact's email and a `client` membership in the builder's organization; which projects they can open is decided only by project-client links (S1-009). Password setting reuses the S0-006 password services.

Branding: S0-005 prepared the portal shell to take colors from CSS variables (`--brand`). No logo or portal settings exist yet (M1 onboarding adds the logo later), so this ticket adds a small "Client portal" settings screen. The logo is a brand asset served by signed link (S1-011 storage pattern) and must be readable on the portal sign-in screen and by clients of that organization.

This is the **auth-sensitive** portal ticket (full review, opus). Sections of the registry: `portal_access.py` and `portal_branding.py`.

## Acceptance criteria
**Invitation and sign-in**
- [ ] AC1: Given a project with a client contact that has an email, when a user with `projects.manage` (Owner, Project Manager) chooses "Invite to portal" on that client in the project's people section, then an email appears in Mailpit addressed to the contact, from the builder's name, containing a single sign-in link that opens the portal landing for that project. The client's row then shows "Invited" with the date.
- [ ] AC2: Given the invitation link, when the client opens it, then the S0-009 landing with a "Continue" button is shown (no session until Continue; email scanners do not use the link up); after Continue the client is signed in and lands on that project's portal Overview. Expiry, single use, tampering and rate limits follow S0-009 (a used or expired link offers "Email me a new link", which only ever emails the address on file).
- [ ] AC3: Given a signed-out client, when they ask for a new sign-in link from the portal sign-in screen with their email, then the response is identical whether or not the email belongs to a client (no account disclosure), and a link is sent only if a client portal access exists for that email.
- [ ] AC4: Given a signed-in client, then they can open "Set a password" in the portal account menu (minimum rules from S0-006) and afterwards sign in with email and password on the portal sign-in screen. Setting a password is optional; a wrong password shows the standard error and counts toward the S0-006 rate limit.
- [ ] AC5: Given a contact who is client on several projects of the same organization (and possibly of a second organization), when they sign in, then they see a project picker listing only the projects they are linked to, and with exactly one project they go straight to it. A project they are not linked to returns 404 even if the project exists in the same organization.
- [ ] AC6: Given a client linked to a new project later (repeat customer), then no second invitation is needed; the project appears in their picker after the link is added.
- [ ] AC7: Given the builder, when a user with `projects.manage` chooses "Revoke access" for a client, then the client's portal access ends immediately: existing sessions get 403/404 on portal routes, and outstanding links stop working. Re-inviting later works.
- [ ] AC8: Permissions: only Owner and Project Manager can invite, resend or revoke (Office, Field get 403; Client and Sub get 403). A contact without an email, or of type sub or vendor, cannot be invited (422 with a message "Add an email address first" or "Only clients can be invited").
- [ ] AC9: Audit: invitation, resend, revocation, first sign-in through an invitation and password set write audit-log entries (permission-relevant changes) with actor, organization, project and contact.
- [ ] AC10: Tenancy: an organization cannot invite another organization's contact (404); a client of organization A cannot see projects of organization B even if the same email is a client there (the picker lists both organizations' projects separately and each is scoped by its own membership); portal access tables are registered in the tenant-isolation registry (`portal_access.py` section) with isolation tests.
- [ ] AC11: Responses to a client contain none of the builder-only fields; the client-visibility helper from S5-001 passes on the picker and `me` responses (no other contacts, no team emails, no contract value).
- [ ] AC12: Mobile and accessibility: the sign-in, "set a password" and project picker screens work at 375 px with 44 px targets; forms have labels and error messages announced to screen readers (WCAG 2.1 AA), verified by an automated accessibility check with no serious violations.
- [ ] AC13: Edge cases: inviting the same client twice resends (one access record, a new link, the old link still follows S0-009 rules); an invitation to an email that is already a builder-team user in the same organization is refused with a clear message; email addresses are matched case-insensitively.

**Branding and portal address**
- [ ] AC14: Given the Owner, when they open "Client portal" settings, then they can upload a logo (PNG or JPG only, no SVG; up to 2 MB), choose a brand color from a color picker or hex field, and see a live preview of the portal header. Saving shows the new branding immediately.
- [ ] AC15: Given a color, when it is saved, then it must be a valid 6-digit hex; the portal uses it for header and buttons only if it meets a text contrast ratio of at least 4.5:1 against its text color, otherwise the settings screen warns and the portal falls back to an accessible text color (white or near-black) chosen automatically. A test covers a very light and a very dark color.
- [ ] AC16: Given an organization, then it has a portal address segment (`orgSlug`): generated from the company name on first use (lowercase letters, numbers, hyphens, unique across all organizations with a numeric suffix on conflict), editable by the Owner (3 to 40 characters, unique, reserved words rejected), and the old address stops working after a change except for a redirect that is kept for already-sent links (the redirect is tested for one previous slug).
- [ ] AC17: Given a client (or a signed-out visitor on the portal sign-in screen for that organization), then the portal shows the builder's logo, company name and brand color; with no logo it shows the company name as text. No other organization's branding is ever shown.
- [ ] AC18: Given the branding endpoint used before sign-in, then it returns only the company name, logo link and brand color for the given slug (nothing else about the organization), and a slug that does not exist returns the same generic "portal not found" page as a wrong address, without confirming whether an organization exists.
- [ ] AC19: Permissions: only the Owner can change branding or the slug (403 for Project Manager, Office, Field, Client, Sub). Changes write an audit-log entry with old and new slug and color.
- [ ] AC20: Tenancy: another organization cannot read or change this branding or logo (404); a logo link issued for one organization does not open another organization's logo. The settings table or columns are covered by the registry (`portal_branding.py` section).
- [ ] AC21: Upload validation: a wrong file type, a file over 2 MB or an image over 4000 px on either side is rejected with a clear message; replacing the logo keeps the previous file for audit but stops serving it.
- [ ] AC22: Mobile and accessibility: the portal header at 375 px keeps the logo to a maximum height of 40 px, the logo has alt text equal to the company name, and the screen passes an automated accessibility check for color contrast and labels (WCAG 2.1 AA). The settings screen is usable at 375 px.

## Out of scope
- The portal tabs' content (S5-008 to S5-011).
- Notifications other than the invitation email; bulk invitations; social login for clients; password-reset email flow beyond what S0-006 provides.
- Custom domains, branded emails (the invitation keeps the builder's name only), favicon, fonts, per-project branding, the wider M1 company profile.
- Sub invitations (S6).

## Dependencies
- **Depends on:** S5-001 (portal tree, helper), S0-009 (magic-link purpose and scope, landing page), S0-006 (password services), S0-007 (client role), S1-009 (project clients), S1-002 (contacts), S1-011 (storage pattern for the logo).
- **Blocks:** every portal screen's real use (S5-008, S5-009, S5-010, S5-011), S5-007 (sending invites clients), S5-015, S5-016.
- **Can be built in parallel with:** the budget track (S5-003, S5-004) and the change-order track up to S5-006 (S5-005, S5-006). Its builder-side part touches only the project people section's client row (a slot S1-009 leaves), one new settings screen and the portal module.

---

## Technical approach
*(cto-architect)*

**Portal identity decision (DR-0021, proposed):** a client is a **user plus a `client` membership** in the builder's organization plus a `portal_accesses` row (S5-001), not a contact-scoped session. Why, against S0-007/S0-009: S0-007 already defines the `client` role and `portal.client`, its `memberships` table is per (org, user) so a repeat customer of two builders is two memberships with no new mechanism (AC5, AC10); S0-006 sessions, refresh rotation, CSRF, rate limits, revocation and audit apply unchanged; S0-009 `issue_token` carries `user_id` and `scope_data`, so the portal adds only a purpose and a consume endpoint (its own risk note anticipated this); "set a password" (AC4) is the S0-006 credential table; AC13 ("already a team user in the same org") falls out of the unique `(organization_id, user_id)` membership. A contact-scoped session would need a second principal type, cookie, CSRF and refresh path. Owns: `portal/access/**`, `portal/auth/**`, `portal/branding/**`, `portal/public_router.py`, auth additions below, `orgs.service.system_remove_membership`, sections `portal_access.py` and `portal_branding.py`, `features/portal/{auth,account,picker,branding}/**`, `features/portal-admin/**`, `lib/contrast.ts`, email templates `email/portal/*`.

### Data (one add-only migration `…_portal_branding`)
| Table | Columns | Indexes |
|---|---|---|
| `portal_logos` | `id`, `organization_id FK`, `storage_key varchar(300) UNIQUE` (`org/{org}/branding/logo/{id}`), `content_type varchar(20)` (`image/png`, `image/jpeg`), `size_bytes int CHECK (size_bytes > 0 AND size_bytes <= 2097152)`, `width int NULL`, `height int NULL`, `status varchar(10)` CHECK in (`pending`,`ready`,`rejected`), `uploaded_by_user_id`, `created_at`, `replaced_at NULL` | `ix (organization_id, created_at)` |
| `portal_slug_history` | `old_slug varchar(40) PK`, `organization_id FK`, `replaced_at`, `replaced_by_user_id` | `ix (organization_id, old_slug)` |
`portal_branding` (S5-001) gets its `brand_color`, `logo_id`, `contact_phone`, `contact_email` values from this ticket; no column changes. Logos are never deleted (AC21).

### Backend
**Auth additions (`auth` module).** `TokenPurpose.PORTAL_ACCESS = "portal_access"`. `async def set_password(db, principal, *, new_password: str, ip, user_agent) -> None`: only when the user has no `password_credentials` row (else 409 `password_already_set`; changing a password is out of scope), S0-006 password rules and hashing, audit `auth.password_set`. Route `POST /api/v1/auth/password/set {new_password}` → 204 (principal; `GLOBAL_ROUTES`). `async def find_user_id_by_email(db, email) -> UUID | None` (lower-case match). Password sign-in for clients is the existing `POST /api/v1/auth/sign-in` (S0-006 rate limit and error, AC4).

**Access service (`portal/access/service.py`):**
```python
class PortalAccessOut(BaseModel): contact_id: UUID; status: Literal["not_invited","invited","active","revoked"]; invited_at: datetime | None; last_invited_at: datetime | None; first_signed_in_at: datetime | None
class PortalAccessRef(BaseModel): access_id: UUID; user_id: UUID; contact_id: UUID; created: bool
async def list_project_client_access(db, ctx, project_id) -> list[PortalAccessOut]              # PROJECTS_MANAGE
async def invite_client(db, ctx, project_id, contact_id) -> PortalAccessOut                     # PROJECTS_MANAGE; invite or resend
async def revoke_client(db, ctx, project_id, contact_id) -> PortalAccessOut                     # PROJECTS_MANAGE
async def ensure_client_access(db, ctx, *, project_id, contact_id, commit: bool = True) -> PortalAccessRef   # shared by invite and S5-007 send; no email
async def system_ensure_client_access(db, *, organization_id, project_id, contact_id, actor_user_id: UUID | None, commit: bool = False) -> PortalAccessRef
    # same steps without the permission check (caller: the S5-016 e2e seed; available to later system callers); organization_id from a server-resolved record
async def system_issue_client_link(db, *, organization_id, access_id, project_id, redirect_path: str, extra_scope: Mapping[str, str | int] | None = None) -> str
```
`ensure_client_access` steps (one transaction; the `system_` variant skips the first two and checks the project by org): `ctx.require(PROJECTS_MANAGE)`; `projects.service.require_visible_project`; the contact must be a client of this project (S1-009 people) else 404; `contacts.service.get_contact`: type not `client` → 422 `contact_not_client` ("Only clients can be invited"); no email → 422 `contact_email_missing` ("Add an email address first"). User: `find_user_id_by_email` (case-insensitive) or `auth.service.create_user(email, name=contact name, password=None, verified=False)`. Membership: `orgs.service.resolve_membership`; a non-client role → 422 `email_is_team_member` ("This email belongs to someone on your team."); none → `orgs.service.system_add_member(role=client)` + audit `membership.added {role: "client", contact_id}`. Access row upsert on `(org, contact)`: new → `invited`; `revoked` → `invited` again (epoch keeps its post-revoke value); if the contact's email now maps to a different user, repoint `user_id`, increment `link_epoch`, and remove the old user's client membership if it has no other access. `ensure_org_slug`. Audit `portal.client_invited` or `portal.client_reinvited {project_id, contact_id}`.
- `invite_client` = `ensure_client_access(commit=False)` + `last_invited_at` + commit + `enqueue("portal.send_invitation", {organization_id, access_id, project_id})`. Rate limit 10 invites per contact per hour (429). The job skips revoked accesses, calls `system_issue_client_link(redirect_path=f"/portal/{slug}/projects/{project_id}")` and sends template `portal_invitation` ("<Company> invited you to your project portal", from-name = company name, button, expiry text). Resend (AC13) issues a new link; earlier links still follow S0-009 rules.
- `system_issue_client_link`: `auth.service.issue_token(purpose=PORTAL_ACCESS, email=<user email>, user_id, ttl=portal_link_ttl_minutes (72 h), scope="client", scope_data={organization_id, access_id, project_id, link_epoch, redirect, **extra_scope})`; returns `{APP_BASE_URL}/portal/{slug}/magic?next=<urlencoded redirect>#token=<token>`. The token exists only inside the job (never in QStash payloads). `next` is not secret; it lets an already signed-in client skip consuming the token (see Landing), so a second click on the same email does not hit "link already used".
- **Relation to DR-0011 (document access links):** DR-0011 expects S5 change orders to reuse `access_links`. The S5 ACs instead require that the change-order email link **signs the client into the portal** (S5-011 AC8, S5-007 AC2) and that decisions run under a client identity with a revision check, so change-order emails use these portal sign-in links. `access_links` stays the mechanism for account-less documents (S3 proposals, S6 invoice links if S6 keeps them). Recorded in DR-0021.
- `revoke_client`: access `revoked`, `revoked_at/by`, `link_epoch += 1`; if the user has no other non-revoked client access in this org, `orgs.service.system_remove_membership(db, *, organization_id, user_id, expected_role=Role.CLIENT)` (new, hard-deletes the membership as S0-007 does, audit `membership.removed`). Audit `portal.client_revoked`. Effect is immediate: `get_portal_context` checks membership and access on every request (AC7).

**Portal sign-in (`portal/auth/service.py`):**
```python
async def request_sign_in_link(db, rl, *, slug: str, email: str, redirect: str | None, ip: str | None) -> None   # always 202
async def consume_portal_link(db, *, token: str, ip, user_agent) -> tuple[IssuedSession, str]
```
- Request (AC3): rate limits as S0-009 (5 per email and 20 per IP per 15 min → 429, no enqueue); always `enqueue("portal.send_sign_in_link", {slug, email, redirect})` and 202. The job resolves the slug (history included), finds a non-revoked client access for (org, user with that email) with at least one linked project, and only then issues a link (`redirect` passed through `safe_redirect` and required to start with `/portal/{slug}`, default `/portal/{slug}`) and sends `portal_sign_in_link`. Identical response and code path otherwise.
- Consume (AC2): `auth.service.consume_token(purpose=PORTAL_ACCESS, scope="client")` (S0-009 `token_used`/`token_expired`/`token_invalid`); load the access by id and org from `scope_data`; revoked, epoch mismatch, user mismatch or membership missing → `token_invalid` ("This link is no longer valid. Ask your builder for a new one."). Set `email_verified_at` if null, access `active`, `last_signed_in_at`, `first_signed_in_at` (+ audit `portal.first_sign_in {project_id, contact_id}` the first time, AC9), `auth.service.create_session(method=magic_link)`, audit `auth.sign_in.succeeded {method: "portal_link"}`. Return the stored redirect.

**Branding (`portal/branding/`):**
```python
# colors.py (pure)
def contrast_ratio(a_hex: str, b_hex: str) -> Decimal                 # WCAG relative luminance, 2 decimals
def choose_brand_colors(brand_hex: str | None) -> BrandColors         # BrandColors{effective_brand: str, text: "#ffffff" | "#111827", ratio: Decimal, meets_aa: bool}
    # text = whichever of white / #111827 has the higher ratio; if that ratio < 4.5, effective_brand = DEFAULT_BRAND "#1f2937" (white text) and meets_aa = False
# service.py
async def get_settings(db, ctx) -> PortalSettingsOut                                          # ORG_MANAGE; ensure_org_slug
async def update_settings(db, ctx, data: PortalSettingsUpdate) -> PortalSettingsOut           # ORG_MANAGE
async def create_logo_upload(db, ctx, data: LogoUploadIn) -> LogoUploadOut                   # ORG_MANAGE
async def complete_logo_upload(db, ctx, logo_id: UUID) -> PortalSettingsOut                  # ORG_MANAGE
async def remove_logo(db, ctx) -> PortalSettingsOut                                           # ORG_MANAGE; stops serving, keeps file
async def system_public_branding(db, *, slug: str) -> PublicBrandingOut                      # no ctx
async def resolve_slug_with_history(db, slug: str) -> tuple[UUID, str] | None                # (org id, canonical slug)
```
- `PortalSettingsUpdate{brand_color?: str | None (^#[0-9a-fA-F]{6}$, stored lower-case), slug?: str, contact_phone?: str | None (≤30), contact_email?: EmailStr | None}`. Slug: 3..40, pattern from S5-001, not in `RESERVED_SLUGS`, not another org's current slug or history entry (own history may be reclaimed: remove that history row); the old slug goes to `portal_slug_history`; unique violations → 422 `slug_taken`. Audit `portal.settings_changed {slug: {from, to}, brand_color: {from, to}}` (AC19).
- Logo: `LogoUploadIn{file_name, size_bytes (1..2097152), content_type: Literal["image/png","image/jpeg"]}` → `portal_logos` row `pending` + `core.storage.presign_put(content_type, ttl 15 min)`. Complete: `head_object` (missing → 409 `upload_incomplete`; size differs or > 2 MB → reject), `download_to_temp(max_bytes=2 MB)`, Pillow `open` + `verify` + reopen for size: format must be PNG or JPEG and match the declared type; width and height ≤ 4000 → else row `rejected`, object deleted, 422 with "Use a PNG or JPG up to 2 MB and 4000 px on each side." (AC21). On success the previous logo gets `replaced_at` (kept, no longer served) and `logo_id` points to the new one. Audit `portal.logo_changed`.
- `PortalSettingsOut{slug, portal_url, company_name, brand_color, effective_brand_color, brand_text_color, contrast_ratio: str, contrast_ok: bool, logo_url: str | None, contact_phone, contact_email}`. `PublicBrandingOut{slug (canonical), company_name, brand_color (effective), brand_text_color, logo_url: str | None}`, nothing else (AC18). Logo links are `presign_get(inline=True, ttl 3600 s)` for the current logo key only (a link is bound to one key, AC20).

**Endpoints** (tag `portal`, handler names prefixed by area; routers registered through `portal/sections/{access,auth,branding}.py`, the public branding router through `portal/public_router.py`):
| Method, path | Body | Response | Auth |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/portal-access` | | `list[PortalAccessOut]` | `PROJECTS_MANAGE` |
| `POST /api/v1/projects/{project_id}/portal-access/{contact_id}/invite` | | `PortalAccessOut` | `PROJECTS_MANAGE` |
| `POST /api/v1/projects/{project_id}/portal-access/{contact_id}/revoke` | | `PortalAccessOut` | `PROJECTS_MANAGE` |
| `GET /api/v1/portal-settings`, `PATCH …` | `PortalSettingsUpdate` | `PortalSettingsOut` | `ORG_MANAGE` |
| `POST /api/v1/portal-settings/logo/uploads` | `LogoUploadIn` | 201 `LogoUploadOut{logo_id, upload}` | `ORG_MANAGE` |
| `POST /api/v1/portal-settings/logo/{logo_id}/complete` | | `PortalSettingsOut` | `ORG_MANAGE` |
| `DELETE /api/v1/portal-settings/logo` | | `PortalSettingsOut` | `ORG_MANAGE` |
| `POST /api/v1/portal/sign-in-link` | `{slug, email, redirect?}` | 202 | none (CSRF) |
| `POST /api/v1/portal/links/consume` | `{token}` | `{redirect}` + cookies; 400 `token_*` | none (CSRF) |
| `GET /api/v1/public/portal/branding/{slug}` | | `PublicBrandingOut`; 404 `portal_not_found` ("Portal not found.") | public (rate limit 120 per IP per 10 min, `Cache-Control: no-store`) |

### Frontend
- **`PortalBrandProvider`** (fills the S5-001 stub): `usePortalBranding(slug)` (key `["portal-branding", slug]`, `staleTime` 30 min) sets `--brand` and `--brand-foreground` on the portal root; canonical slug differs → `navigate` to the same path with the canonical slug (`replace`); 404 → generic "Portal not found" page (same as a wrong address). **`PortalBrandSlot`**: logo `img` with `alt={company_name}` and `max-h-10` (40 px), else company name text.
- **Sign-in** `features/portal/auth/PortalSignInPage.tsx`: email + password form (labels, `aria-describedby` errors, `role="alert"` summary) calling `/auth/sign-in`, then `/portal/me`; a user without access for this slug sees "You don't have access to this builder's portal"; second form "Email me a sign-in link" (`/portal/sign-in-link`, same confirmation text for every email, 429 message).
- **Landing** `features/portal/auth/PortalMagicLanding.tsx` (`/portal/$orgSlug/magic`): first, if `usePortalMe()` already shows access to this slug and `next` starts with `/portal/<slug>/`, strip the fragment and navigate to `next` without consuming the token; otherwise the S0-009 behavior (read and strip `#token`, no API call on load, Continue, pending, used/expired/invalid states with "Email me a new link" to the sign-in page with the redirect); on success set `me`, invalidate `["portal", "me"]`, navigate to the redirect.
- **Picker** `features/portal/picker/ProjectPicker.tsx` (`/portal/$orgSlug`): exactly one project → redirect to it; several → 44 px cards. `AllPortalsPage.tsx` (`/portal`): signed in → projects grouped by builder (AC10); signed out → "Open the link from your builder's email".
- **Account** `features/portal/account/AccountPage.tsx`: "Set a password" (hidden when `has_password`), password rules from the server messages, success toast; sign-out.
- **Builder** `features/portal-admin/ClientPortalAccessSlot.tsx`: with `projects.manage`, status badge ("Not invited", "Invited Mar 3", "Active", "Revoked") and a menu Invite / Resend / Revoke (confirm "Remove portal access for Jane? Their links and sessions stop working."); errors from the server shown in a toast. `features/portal-admin/settings/PortalSettingsPage.tsx`: logo upload (PNG/JPG, client-side 2 MB check, direct PUT via the S1-011 `putToStorage` helper, then complete), color `<input type="color">` + hex field, live `PortalHeaderPreview` using `lib/contrast.ts` (TS mirror of `choose_brand_colors`, same test vectors), contrast warning text ("This color is too light for readable text. Your portal will use a darker header."), slug field with the full portal address, optional client contact phone and email (see question 2).

### Security and tenancy
- Tokens: 256-bit, hashed, single use, in the URL fragment, purpose `portal_access` + scope `client`, bound to access, user and `link_epoch`; consume is CSRF-checked; revoke bumps the epoch.
- No account disclosure on link requests or the public branding endpoint (unknown slug = wrong address).
- Invite and revoke only by `projects.manage`; settings only by `org.manage` (Owner); Client/Sub are refused centrally (S5-001).
- Responses to clients: `portal/me` and branding only; no team emails, other contacts or contract value.

### Tests to write
| AC | Tests (`backend/tests/portal/`) |
|---|---|
| AC1 | `test_invite.py::test_invite_sends_email_from_builder_name` (Mailpit/outbox; link `/portal/<slug>/magic#token=`); FE `ClientPortalAccessSlot.test.tsx` shows "Invited <date>" |
| AC2 | `test_portal_link.py::test_consume_signs_in_and_redirects`, `::test_link_unconsumed_until_continue`, `::test_used_expired_tampered`; FE `PortalMagicLanding.test.tsx` (no API call on load, one consume on double click, error states) |
| AC3 | `test_sign_in_link.py::test_identical_for_known_unknown_and_builder_emails` (only a client access gets mail), `::test_rate_limited` |
| AC4 | `tests/auth/test_set_password.py` (set once, sign in with it, second set 409, audit); `::test_wrong_password_counts_toward_limit` |
| AC5, AC6, AC10 | `test_portal_me.py::test_picker_lists_linked_projects_per_org`, `::test_new_link_appears_without_reinvite`; `test_portal_deps.py` cases (S5-001) reused; FE picker single-project redirect |
| AC7 | `test_revoke.py::test_session_refused_after_revoke` (portal route 404), `::test_outstanding_link_invalid`, `::test_reinvite_works` |
| AC8 | `test_invite.py::test_permissions` (Office/Field 403, Client/Sub 403), `::test_no_email_422`, `::test_sub_contact_422` |
| AC9 | `test_portal_audit.py` (invite, resend, revoke, first sign-in, password set rows) |
| AC11 | `test_portal_me.py::test_client_safe` (`assert_client_safe`) |
| AC12, AC22 | FE `vitest-axe` checks on sign-in, landing, picker, account, header (DR-0010 tooling); `PortalMagicLanding.test.tsx::test_signed_in_skips_consume` and `::test_foreign_next_ignored`; S5-015 Playwright axe at 375 px; FE header `max-h-10` and `alt` |
| AC13 | `test_invite.py::test_resend_one_access_row`, `::test_team_member_email_refused`, `::test_email_case_insensitive` |
| AC14, AC21 | `test_logo.py` (PNG/JPG ok; SVG, GIF, 2 MB + 1, 4001 px, mismatched type rejected; replace keeps old row with `replaced_at` and serves only the new key) |
| AC15 | `test_colors.py` (`#fffde7` → dark text, `#0a0a23` → white, `#777777` → fallback, ratios to 2 decimals); FE `contrast.test.ts` same vectors |
| AC16 | `test_slug.py` (generation with suffix, reserved rejected, 2/41 chars rejected, change keeps old slug resolvable to the canonical one, another org cannot take a historical slug) |
| AC17, AC18 | `test_public_branding.py` (only the four keys; unknown slug 404 with the generic body; old slug returns the canonical slug) |
| AC19, AC20 | `test_settings.py` (PM/Office/Field/Client/Sub 403; audit old/new); registry `portal_branding.py` (settings `ScopedRoute`s with proof `test_settings_isolation.py`), `portal_access.py` (access routes as `ScopedRoute`s, proof `test_access_isolation.py`: org A inviting B's contact 404) |

### Risks / open questions
1. **Link lifetime (settled, S5-001 Notes):** portal links live 72 hours (`PORTAL_LINK_TTL_MINUTES=4320`); expired links offer "Email me a new link".
2. **Builder contact details (settled, S5-001 Notes):** optional client-facing phone and email in the portal settings (`portal_branding.contact_phone/contact_email`); S5-008's `get_builder_contact` reads them. Decided by the human, 2026-12-12.
3. Branded email (logo in emails) stays out of scope as written.

### Work split and order
1. backend-dev (opus): auth additions, access service + job + templates, sign-in/consume, branding service + migration, endpoints, registry sections, tests.
2. frontend-dev (opus): `make gen-api`; brand provider/slot, sign-in, landing, picker, account, builder access slot, settings page, `lib/contrast.ts`, tests.
**Parallel with:** S5-003, S5-005, S5-008, S5-009, S5-010 (disjoint files). Blocks S5-007.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
