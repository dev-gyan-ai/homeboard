# S1-006: Public lead form (hosted page and submission)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM |
| Size | M |
| Dependencies | S1-002, S1-003 |
| Branch | `ticket/S1-006-public-lead-form` |

---

## User story
As a **homeowner visiting a builder's website**, I want **to describe my project and send my contact details in a short form**, so that **the builder gets back to me**. As a **builder**, I want **those requests to land in my pipeline automatically**, so that **I never miss a web inquiry**.

## Context
MVP spec M2: "Public lead form: an embeddable HTML snippet or hosted URL that creates a lead." Sprint 1 demo: "a lead from the website form lands in the pipeline." This ticket delivers the public, no-login hosted form and the submission that creates a contact and a lead (source Website form, status New) in the right organization. The builder-side screen to enable the form, copy the link and the embed snippet is S1-007. This is the first unauthenticated, tenant-resolving endpoint, so abuse protection matters. The mission says no sales calls and fast start, so the form has a sensible default with no configuration.

## Acceptance criteria
- [ ] AC1: Given an organization with its lead form enabled, when an anonymous visitor opens the hosted form address, then a branded page shows the company name and fields: name (required), email (required), phone (optional), project address (optional), project type (list from S1-003), and a "Tell us about your project" box (optional, up to 2000 characters). No login is needed.
- [ ] AC2: Given valid input, when the visitor submits, then exactly one lead is created in that organization with status New, source Website form and the entered details in its notes, linked to a contact of type client created from the name, email and phone. A confirmation message ("Thanks, <company> will be in touch") is shown, and submitting twice quickly does not create two leads.
- [ ] AC3: Given a visitor who submits an email already known to that organization as a contact, then the existing contact is reused (no duplicate contact) and a new lead is still created.
- [ ] AC4: Validation: missing name or email, a malformed email, text longer than the limits or an invalid project type returns a field-level error and creates nothing. The form shows the errors inline and keeps what the visitor typed.
- [ ] AC5: Abuse protection: a hidden honeypot field filled in by a bot returns the normal success screen but creates no lead; more than a set number of submissions from one address in a short window (for example 5 per 10 minutes) is rejected with a "Please try again later" message and a 429; submissions over a maximum body size are rejected.
- [ ] AC6: Disabled or unknown form: given an organization whose form is disabled, or an address that matches no organization, then the page and the submission both show the same neutral "This form isn't available" result (404), without revealing whether the organization exists.
- [ ] AC7: Tenancy: the target organization comes only from the public form identifier in the address, never from any client-supplied organization ID in the body; a submission to organization A's form can never create data in organization B. Tests cover two organizations. The new table(s) (the form's public settings) are registered in the tenant-isolation registry, and the public routes are registered as explicitly global with a reason.
- [ ] AC8: The public response and page reveal no internal data: no lead or contact IDs, no other organization data, and no team member details.
- [ ] AC9: The new lead is visible in the pipeline board and list (S1-003, S1-004) with the "New" marker for the demo, and the lead's status history records it was created by the public form (no user as author).
- [ ] AC10: Mobile: the hosted form is usable at 375 px with a single column, 16 px minimum input text (no forced zoom), 44 px targets and the right keyboard types for email and phone. It meets WCAG 2.1 AA for labels, focus and error announcements.
- [ ] AC11: The form works when embedded in a frame on another site; the page needs no builder-app login or cookie.

## Out of scope
- The builder settings screen, copy-link and embed snippet UI, regenerating the form address (S1-007). For this ticket the form is enabled by default for new organizations and by a data change in tests.
- Custom fields, file uploads on the form, CAPTCHA services, multi-step forms, custom branding beyond company name.
- Notification email to the builder when a lead arrives (M15, Sprint 3). The builder sees the lead in the pipeline.
- Auto-reply email to the visitor.

## Dependencies
- **Depends on:** S1-002 (contacts service), S1-003 (leads service).
- **Blocks:** S1-007.
- **Can be built in parallel with:** S1-004, S1-005, and the projects and files tracks. It owns a separate public module and public route tree, so it does not edit lead or board screens.

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint1-leads-contacts-layout.md`. This ticket fills the S1-003 stub `leads/lead_forms/models.py` and the S1-001 stub `leads/lead_forms/public_router.py` (already mounted by S1-001 at `/api/v1/public`, outside CSRF), adds `lead_forms/core.py`, `public_schemas.py`, `public_service.py`, the registry section file `backend/tests/tenancy/sections/leads_public_form.py`, the public frontend route and feature, and **one** shared-file addition: its own `/f/(.*)` entry in `vercel.json` (prepared for by S1-001). It never edits `app/main.py`.

**How the organization is identified (no org IDs leak).** Each organization has one `lead_forms` row with a random **`public_key`** (`secrets.token_urlsafe(16)`, 22 URL-safe characters, 128 bits). The hosted URL is `{APP_BASE_URL}/f/{public_key}`. The key is the only identifier in the URL and request; it is unguessable, not derived from the org name or ID, and can be replaced (S1-007). The server resolves `public_key → (lead_form, organization_id)`; nothing from the request body can select an organization.

**Default form without touching `orgs` (AC "enabled by default").** The row is created lazily and idempotently by `ensure_lead_form(db, ctx)` (`INSERT … ON CONFLICT (organization_id) DO NOTHING`, then select) with `enabled = true`. S1-007's settings read calls it, so the first time anyone can learn the link, it already works (S1-007 AC8). Tests call it directly. No change to organization creation is needed.

**Data / migrations:** one add-only migration, `…_lead_forms`.

`lead_forms`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK; `uq_lead_forms_organization_id` (one form per org; satisfies the org-led index rule) |
| `public_key` | `varchar(64) NOT NULL`, `uq_lead_forms_public_key` |
| `enabled` | `bool NOT NULL default true` |
| `company_name` | `varchar(120) NOT NULL`: snapshot of the org name shown on the public page, set by `ensure_lead_form` from `orgs.service.get_current_organization(db, ctx).name` and refreshed every time the builder opens the S1-007 settings. Avoids a public, ctx-less read of `organizations` (and an `orgs` edit). See risk 3 |
| `key_rotated_at` | `timestamptz NULL` |
| `created_at`, `updated_at` | timestamps |

`lead_form_submissions` (idempotency ledger, write-only)
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `lead_form_id` | UUID NOT NULL FK `lead_forms.id` |
| `submission_id` | UUID NOT NULL (generated by the browser per form load) |
| `lead_id` | UUID NULL FK `leads.id` |
| `created_at` | timestamptz |

`uq_lead_form_submissions_org_submission (organization_id, submission_id)`. No IP or form content is stored here (data minimization).

**Backend (module, services, endpoints, permissions, jobs):**

*`lead_forms/core.py`* (shared with S1-007):
```python
async def ensure_lead_form(db, ctx) -> LeadForm                         # requires leads.manage; creates enabled form or refreshes company_name; commits
async def get_lead_form(db, ctx, lead_form_id: UUID) -> LeadForm         # requires leads.manage; WHERE id AND organization_id; else NotFoundError
async def system_resolve_public_form(db, public_key: str) -> LeadForm | None   # global lookup by key; None unless enabled; documented system function
def new_public_key() -> str                                             # secrets.token_urlsafe(16)
PUBLIC_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
```

*`lead_forms/public_schemas.py`*
- `PublicLeadFormOut{company_name: str}` (nothing else: no IDs, no team data, AC8).
- `LeadFormSubmission` (`model_config = ConfigDict(extra="ignore")`, so a client-supplied `organization_id` is silently dropped):
  - `submission_id: UUID`
  - `name: str` (strip, 1..120), `email: EmailStr` (≤320, normalized lower), `phone: str | None` (≤40, same pattern as contacts), `address: str | None` (≤300), `project_type: ProjectType | None` (S1-003 enum), `message: str | None` (≤2000)
  - `website: str | None` (≤500): **the honeypot**.
- `LeadFormSubmitResult{message: str}` = `"Thanks, {company_name} will be in touch."`.
- Module-local `PayloadTooLargeError(AppError)`: 413, code `payload_too_large`.

*`lead_forms/public_service.py`*
```python
async def get_public_form(db, rl, *, public_key: str, ip: str | None) -> PublicLeadFormOut
async def submit_public_form(db, rl, *, public_key: str, data: LeadFormSubmission, ip: str | None) -> LeadFormSubmitResult
```
`submit_public_form`, in this order:
1. **Per-IP limit (AC5):** `rl.hit("lead_form_submit_ip", ip, 600)`; above **5** raises `RateLimitedError` (429, `Retry-After`, message "Please try again later."). Counted before the form lookup, so key-guessing is throttled too. Uses the S0-006 `RateLimiter` (Upstash Redis, hashed keys, fails open).
2. **Resolve:** if `public_key` doesn't match `PUBLIC_KEY_RE`, or `system_resolve_public_form` returns None (unknown **or** disabled), raise `NotFoundError("This form isn't available.")`. Same status, code and message for every case (AC6).
3. **Honeypot (AC5):** if `website` is non-empty after strip, log `lead_form_honeypot` (form id only) and return the normal `LeadFormSubmitResult` with **no write**.
4. **Per-form cap:** `rl.hit("lead_form_submit_form", form.id, 3600)`; above **100** gives 429. Protects one org's pipeline from a distributed flood. (A safety limit, not a product rule.)
5. **One transaction, one commit:**
   - `INSERT INTO lead_form_submissions … ON CONFLICT (organization_id, submission_id) DO NOTHING RETURNING id`. No row means a duplicate submit (double click, retry, or a concurrent request that blocked on the unique index): roll back and return the success result (AC2).
   - `contact, created = contacts.service.system_get_or_create_by_email(db, organization_id=form.organization_id, email, name, phone, commit=False)` (S1-002; reuses the oldest active contact with that email and never modifies it, AC3).
   - `lead_id = leads.service.system_create_inbound_lead(db, organization_id=form.organization_id, contact_id=contact.id, title=name, address=address, project_type=project_type, notes=composed, commit=False)` (S1-003; status New, source Website form, origin `public_form`, no author, `is_unseen`; history row with origin `public_form`, AC9).
   - set `submission.lead_id`, commit.
   - `composed` notes: `"Submitted through the website form."`, then `Name: …`, `Email: …`, `Phone: …` (when given; this preserves what the visitor typed even when an existing contact is reused), `Project address: …`, a blank line, then `message`. Max length fits the 5000-char `notes`.
6. Return `LeadFormSubmitResult`. No lead, contact or org IDs in the response (AC8).

`get_public_form`: `rl.hit("lead_form_view_ip", ip, 600)` above **120** gives 429; then the same neutral 404 rule; returns `PublicLeadFormOut`.

Logging: never log the body (PII). Log `lead_form_submitted` with `organization_id` and `lead_form_id` only.

*`lead_forms/public_router.py`* (`router = APIRouter(prefix="/lead-forms", tags=["public"])`):

| Method and path | Request | Response | Function name |
|---|---|---|---|
| `GET /api/v1/public/lead-forms/{public_key}` | — | 200 `PublicLeadFormOut`; 404; 429 | `get_public_lead_form` |
| `POST /api/v1/public/lead-forms/{public_key}/submissions` | `LeadFormSubmission` | 200 `LeadFormSubmitResult` (identical for real, duplicate and honeypot submissions); 404; 413; 422; 429 | `submit_public_lead_form` |

- `public_key: str` path param with **no** FastAPI constraints (a malformed key must give the neutral 404, not a 422).
- **Body size (AC5):** a route dependency `max_body(16_384)` rejects requests whose `Content-Length` is missing or above 16 KB with 413. (FastAPI parses the body before dependencies run; Vercel already caps bodies at 4.5 MB, so the parse cost is bounded. A request that is both oversized and invalid may get 422 instead of 413; both create nothing.)
- No cookies are read or set; no `TenantContext`; no CSRF (see mount).

*Mount (from S1-001).* `public_router.py` keeps S1-001's `router = APIRouter(tags=["public"])`; this ticket adds routes with paths `/lead-forms/{public_key}` and `/lead-forms/{public_key}/submissions`, served at `/api/v1/public/...` by S1-001's `PUBLIC_V1_ROUTERS` mount, which has no CSRF dependency. That is required because the form runs in third-party iframes where `SameSite=Lax` cookies (including `csrf_token`) are never sent; CSRF protects cookie-authenticated requests, and these endpoints use no cookies or session, so there is nothing to forge.

*Frame entry (`vercel.json`, AC11).* After S1-001 the app policy entry (`X-Frame-Options: DENY`, CSP with `frame-ancestors 'none'`) has source `"/((?!f/).*)"` and the global entry `"/(.*)"` carries only HSTS, nosniff, Referrer-Policy, COOP and Permissions-Policy. This ticket **adds one new entry** `{"source": "/f/(.*)", "headers": [{"key": "Content-Security-Policy", "value": <the S0-011 CSP with frame-ancestors * instead of 'none'>}]}` and edits no other entry. No `X-Frame-Options` on `/f/*`. Only `/f/*` documents become frameable; the builder app stays `DENY`. Inside the frame, cookies aren't sent (SameSite=Lax), and the public page contains **no links into the builder app**, so the frame can't be used to clickjack a signed-in screen.

*Registry (section file `tests/tenancy/sections/leads_public_form.py`):*
- `TenantResource("lead_form", table="lead_forms", create=…ensure_lead_form…, service=ServiceOps(get=core.get_lead_form))`. S1-007 registers its builder routes as a separate resource on the same table in its own section file.
- `TenantResource("lead_form_submission", table="lead_form_submissions", create=…, no_access_path_reason="write-only idempotency ledger; no endpoint or service reads it")`.
- `GLOBAL_ROUTES`: both public routes, reason "public lead form: organization resolved server-side from an unguessable form key; no cookies, no tenant context, returns no internal IDs".

**Frontend (routes, screens, components, API calls):**
- Route `src/routes/f/$publicKey.tsx`: a top-level route **outside** `_builder` (no shell, no auth guard), with its own minimal centered layout (`max-w-lg`, `px-4`).
- `src/features/public-lead-form/`:
  - `publicClient.ts`: `export const publicApi = createClient<paths>({ baseUrl: globalThis.location.origin, credentials: "omit", fetch: (r) => globalThis.fetch(r) })` with **no middleware** (no CSRF fetch, no refresh-on-401, no `X-Organization-Id`). It uses the same generated `paths`, so CLAUDE.md rule 5 holds.
  - `queries.ts`: `usePublicLeadForm(key)` (`GET /api/v1/public/lead-forms/{public_key}`, key `["public-lead-form", key]`, `retry: false`), `useSubmitLeadForm(key)` (`POST …/submissions`).
  - `submissionId.ts`: `crypto.randomUUID()` when available, otherwise a v4 UUID built from `crypto.getRandomValues` (the page may run outside a secure context, for example `http://web:5173` in Playwright). Created once per page load in `useState`.
  - `PublicLeadForm.tsx` (RHF + Zod mirroring the limits): fields Name, Email (`type="email"`, `autoComplete="email"`), Phone (`type="tel"`, `inputMode="tel"`), Project address (`autoComplete="street-address"`), Project type (native `select` with labels from `features/leads/options.ts`), "Tell us about your project" (`textarea` with a 2000 counter). All inputs `text-base` (16 px) and `h-11`+ (AC10).
  - **Honeypot:** a `website` text input inside a wrapper positioned off-screen (`absolute -left-[9999px]`, not `display:none`), `tabIndex={-1}`, `autoComplete="off"`, `aria-hidden="true"`, label "Leave this field empty".
  - Errors (AC4, AC10): server `details` mapped onto fields (S0-006 `applyServerErrors`); fields keep their values; each invalid input gets `aria-invalid` and `aria-describedby`; on submit failure an error summary with `role="alert"` receives focus. 429 shows "Please try again later."; 404 shows the unavailable screen.
  - Submit button disabled while pending (plus the server idempotency).
  - `ThankYou.tsx`: `role="status"`, focused on mount, text from the response.
  - `FormUnavailable.tsx`: "This form isn't available." (same for unknown and disabled).
  - The page header shows `company_name` (AC1). No links to `/` or any builder route.

**Security and tenancy:**
- Tenant comes only from `public_key → lead_forms.organization_id`; the body schema has no org field and ignores extras; the contact and lead are created with that `organization_id` through system functions that accept nothing else (AC7).
- Unknown, malformed and disabled keys return the identical 404 (AC6).
- Abuse controls: per-IP limit (5 per 10 min), per-form cap (100 per hour), view limit (120 per 10 min), honeypot, 16 KB body cap, field length limits, idempotent submissions. The Vercel Firewall remains the backstop.
- Responses expose only `company_name` and a thank-you message (AC8). No PII in logs; Sentry already runs with `send_default_pii=False`.
- An attacker who knows a contact's email can attach a new lead to that contact; the existing contact is never modified and the submitted details appear only in the lead notes, so the impact is a spam lead, the same as any spam submission.

**Tests to write (mapped to ACs):** backend under `backend/tests/leads/public_form/`.

| AC | Tests |
|---|---|
| AC1 | `test_public_form_api.py::test_get_form_shows_company_name` (anonymous client, no cookies; body has exactly `company_name`); FE `PublicLeadForm.test.tsx` (fields, labels, required markers) |
| AC2 | `::test_submit_creates_one_lead_and_contact` (status new, source website_form, notes contain the details, contact type client); `::test_same_submission_id_twice_one_lead`; `::test_concurrent_same_submission_id` (two sessions/tasks: one lead) |
| AC3 | `::test_existing_email_reuses_contact` (case-insensitive; contact unchanged; new lead linked to it) |
| AC4 | `::test_validation_creates_nothing` (missing name, missing email, bad email, 121-char name, 2001-char message, bad project type: 422 with field names; zero leads, contacts, submissions); FE: inline errors keep typed values, error summary focused |
| AC5 | `::test_honeypot_success_no_write`; `::test_ip_rate_limit` (5 ok, 6th 429 with `Retry-After`; another IP ok); `::test_per_form_cap`; `::test_body_too_large_413` (`Content-Length` > 16 KB with valid fields plus padding); `::test_missing_content_length_413` |
| AC6 | `::test_unknown_disabled_malformed_identical` (status, code and message equal across the three; same for GET and POST) |
| AC7 | `::test_two_orgs_isolated` (A's key creates only in A; body with B's `organization_id` still lands in A; B unchanged); registry coverage passes with the two tables and two global routes |
| AC8 | `::test_responses_reveal_no_ids` (response text contains no UUID pattern, no member names or emails) |
| AC9 | `::test_lead_visible_in_list_unseen` (`GET /api/v1/leads` as the owner shows it with `is_unseen` true; `list_status_history` first row has `origin='public_form'` and no author); e2e `e2e/tests/public-lead-form.spec.ts`: submit on `/f/<key>`, then the owner sees it in the New column with the "New" marker (after S1-004; otherwise in the list) |
| AC10 | FE: input types and `autoComplete`, `text-base`, `aria-*` wiring; Playwright `mobile-chromium` run of the e2e spec (no horizontal scroll); manual screen-reader smoke noted |
| AC11 | extend S1-001's `vercel.json` header test with a case: the `/f/(.*)` entry exists, its CSP has `frame-ancestors *` and otherwise equals the app CSP, no entry whose source matches `/f/x` sets `X-Frame-Options`, and `/` still gets `DENY`/`'none'` (if that test file is S1-001-frozen, add `backend/tests/leads/public_form/test_vercel_frame_entry.py` instead); e2e: a static page served by the test that iframes `/f/<key>` and submits successfully with no cookies |

**Risks / open questions:**
1. **`vercel.json`:** this ticket adds only the `/f/(.*)` entry; S1-013 may edit only the app-policy entry (S1-001 rule), so they don't collide. If S1-013 changes the app CSP, the `/f/` CSP should get the same change in a follow-up (the test above compares them).
2. **Rate limits fail open** when Redis is down (the S0-006 rule). During an outage only the honeypot, body cap and idempotency protect the form, with the Vercel Firewall as backstop. **Confirmed by the human 2026-12-12.**
3. **`company_name` is a snapshot.** No org-rename UI exists yet; when M1 adds one, it should call a leads service hook (or the public read should switch to an `orgs` system function). Opening the S1-007 settings also refreshes it.
4. Limits (5/10 min per IP, 100/hour per form, 16 KB) are constants in `public_service.py`; easy to tune. Visitors behind one shared IP (an office) share the 5-per-10-minute budget.
5. The public page loads the SPA bundle; route-level code splitting keeps the form chunk small, but the first load includes the shared vendor chunk.

**Parallel build:** can be built in parallel with S1-004, S1-005 and the projects and files tracks (S1-008..S1-013). Needs S1-002 and S1-003 merged. Blocks S1-007's backend (its frontend may start once this ticket's endpoints are in the regenerated client).

**Work split and order:**
1. backend-dev: migration, `lead_forms` models, `core.py`, public schemas/service, fill `public_router.py`, the `vercel.json` `/f/` entry, registry section file, tests.
2. frontend-dev: `make gen-api`; `/f/$publicKey` route, `features/public-lead-form/*`, tests, e2e spec (iframe host page under `e2e/`).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*

- **Carried from S1-003 review 2 (A6):** `leads.service.system_create_inbound_lead` checks the contact org with a private read-only `TenantContext` (`_system_read_context`). Replace it with a contacts `system_*` read function (e.g. `system_contact_in_organization`) in this ticket; the S1-006 review must check it.
