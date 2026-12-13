# S1-006: Public lead form (hosted page and submission)

| Field | Value |
|---|---|
| Status | done |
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

**Backend and frontend (2026-12-12).** Built end to end on `ticket/S1-006-public-lead-form` (from `main` `c67ba32`), not committed.

- **Migration** `backend/migrations/versions/20261212_9399e3bd9b27_lead_forms.py` (revises `bf61fe995742`, add-only): `lead_forms` (`uq_lead_forms_organization_id`, `uq_lead_forms_public_key`, `enabled` default true, `company_name` varchar(120), `key_rotated_at`) and `lead_form_submissions` (`uq_lead_form_submissions_org_submission (organization_id, submission_id)`, `lead_id` FK nullable, index on `lead_form_id`). No IP or form content is stored.
- **`lead_forms/models.py`** fills the S1-003 stub. **`core.py`**: `ensure_lead_form` (needs `leads.manage`; `INSERT … ON CONFLICT (organization_id) DO NOTHING`, then select; refreshes the `company_name` snapshot from `orgs.get_current_organization`; commits), `get_lead_form`, `system_resolve_public_form` (key regex first, then enabled form **and active organization**, else None), `new_public_key` (`secrets.token_urlsafe(16)`), `PUBLIC_KEY_RE`.
- **`public_schemas.py`**: `LeadFormSubmission` (`extra="ignore"`, no org field; `submission_id`, `name` 1..120, `email` ≤320 lower-cased, `phone` ≤40 contacts pattern, `address` ≤300 single line, `project_type`, `message` ≤2000 multi-line, honeypot `website` ≤500). Control characters and lone surrogates are 422s. `PublicLeadFormOut{company_name}`, `LeadFormSubmitResult{message}`, `PayloadTooLargeError` (413 `payload_too_large`).
- **`public_service.py`** in the designed order: per-IP submit limit (5 / 10 min, counted before the lookup) → resolve (one neutral 404 "This form isn't available." for unknown, malformed, disabled, deleted org) → honeypot (success, no write) → per-form cap (100 / hour) → one transaction: ledger `INSERT … ON CONFLICT DO NOTHING RETURNING` (duplicate = success, nothing written), `contacts.system_get_or_create_by_email(commit=False)` (its 422 details re-mapped to `body.name|email|phone`), `leads.system_create_inbound_lead(commit=False)`, set `ledger.lead_id`, commit. A `NotFoundError` mid-transaction (org deleted, contact gone) becomes the same neutral 404. View limit 120 / 10 min. Logs carry only `organization_id` / `lead_form_id`, never the body.
- **`public_router.py`**: `GET /api/v1/public/lead-forms/{public_key}` and `POST …/{public_key}/submissions` (operation ids `public_get_public_lead_form`, `public_submit_public_lead_form`); `public_key: str` unconstrained (malformed keys get the neutral 404, not 422). **Deviation (stronger than designed):** the 16 KB cap is a `CappedBodyRoute` route class that rejects a missing/invalid/oversized `Content-Length` with 413 and stops reading a longer stream **before** FastAPI parses the body (the design's dependency would only run after parsing). No CSRF, no cookies, no CORS headers (the page is same-origin with the API even when framed).
- **Carried S1-003 review A6:** new `contacts.service.system_contact_in_organization(db, *, organization_id, contact_id) -> bool` (active contacts only). `leads.service.system_create_inbound_lead` uses it; `_system_read_context`, `_NO_USER` and the `Role` import are deleted, so leads builds no `TenantContext` anywhere (`tests/leads/public_form/test_system_contact_check.py`). Note: an **archived** contact is now rejected too (before, `get_contact_summaries` included archived ones); `system_get_or_create_by_email` only ever returns active contacts, so the public path is unaffected.
- **`vercel.json`**: S0-011 has not added any `headers` yet (the file only had `crons`), so this ticket adds the `headers` array with just its own `{"source": "/f/(.*)"}` entry: the S0-011 CSP with `frame-ancestors *`, no `X-Frame-Options`. When S0-011 adds the global and app-policy entries, `test_form_csp_otherwise_equals_the_app_csp` starts comparing the two CSPs (it skips that comparison while no app CSP exists).
- **Deviation (e2e helper):** Playwright needs the form key and S1-007's settings screen doesn't exist yet, so `app/dev/router.py` (mounted only when `APP_ENV=local`, hidden from OpenAPI) gets `GET /api/dev/lead-form` → `{public_key}` for the caller's active organization (`require_permission(leads.manage)`, calls `ensure_lead_form`). Registered as a `ScopedRoute` with proof `tests/leads/public_form/test_dev_lead_form_key.py::test_dev_key_is_scoped_to_callers_org`; also tested 403 for Field and 404 outside local. S1-007 may delete it once its builder endpoint exists.
- **Tenancy registry** `backend/tests/tenancy/sections/leads_public_form.py`: `lead_form` (service `get` via `core.get_lead_form`), `lead_form_submission` (`no_access_path_reason`: write-only ledger), both public routes in `GLOBAL_ROUTES` with the designed reason, and the dev route in `SCOPED_ROUTES`.
- **Frontend:** `routes/f/$publicKey.tsx` (top level, outside `_builder`, no guard, `max-w-lg px-4`). `features/public-lead-form/`: `publicClient.ts` (generated `paths`, `credentials: "omit"`, no middleware), `queries.ts` (`usePublicLeadForm` with `retry: false`, `useSubmitLeadForm`), `submissionId.ts` (`randomUUID` or a `getRandomValues` v4 fallback; created once per page load), `schemas.ts` (Zod mirroring the limits), `PublicLeadForm.tsx` (fields with "(required)"/"(optional)" in the label, `type`/`inputMode`/`autoComplete` per field, `h-11 text-base md:text-base` everywhere, native project-type select with S1-003 labels, 2000 counter linked by `aria-describedby`, off-screen `aria-hidden` honeypot with `tabIndex=-1`, inline errors with `aria-invalid`/`aria-describedby`, an error summary `role="alert"` that takes focus, 429 "Please try again later.", 413 and generic alerts, 404 → unavailable page, button disabled while sending), `ThankYou.tsx` (`role="status"`, focused), `FormUnavailable.tsx`. No links on the page. `schema.d.ts` regenerated with `gen:api`; `routeTree.gen.ts` regenerated by the router plugin.
- **e2e** `e2e/tests/public-lead-form.spec.ts` (desktop and 375 px mobile): fresh cookie-less visitor fills the form (inline error first), sees the thank-you, has no cookies; owner sees the lead in `/leads` with status New plus the "New" marker; iframe on a Playwright-served "other site" sends the form (that one browser is launched with `--disable-features=LocalNetworkAccessChecks`, because Chromium blocks a public page from framing the private compose address; a real embed is public-to-public); unknown key shows the neutral page.
- **Not done:** the manual screen-reader smoke (AC10) was not run.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

| AC | Tests |
|---|---|
| AC1 | `backend/tests/leads/public_form/test_public_form_api.py::test_get_form_shows_company_name`; FE `PublicLeadForm.test.tsx` "AC1/AC10: shows the company name and the fields…"; e2e "a visitor sends the public form…" |
| AC2 | `::test_submit_creates_one_lead_and_contact`, `::test_optional_fields_can_be_left_out`, `::test_same_submission_id_twice_one_lead`; `test_public_form_races.py::test_concurrent_same_submission_id`, `::test_concurrent_different_submissions_same_email_one_contact`; FE "AC2: sends the details…", "AC2: a retry after a failure reuses the same submission id…"; e2e |
| AC3 | `::test_existing_email_reuses_contact` (case/space-insensitive, contact unchanged, typed details kept in notes) |
| AC4 | `::test_validation_creates_nothing` (17 cases: missing/blank name, missing/bad/overlong email, 121-char name, 2001-char message, 301-char address, 41-char/letters/tab phone, bad project type, NUL, control char, newline in address, wrong type, bad/missing submission id), `::test_lone_surrogate_is_422_not_500`, `::test_bidi_and_unicode_text_is_stored_not_500`; FE "AC4: client-side errors…", "AC4: a message over 2000…", "AC4: server field errors…"; e2e inline error step |
| AC5 | `::test_honeypot_success_no_write`, `::test_ip_rate_limit` (6th is 429 with Retry-After; other IP fine; key guessing throttled), `::test_per_form_cap`, `::test_view_rate_limit`, `::test_body_too_large_413` (also oversized + invalid → 413), `::test_missing_content_length_413`; FE "AC5: the honeypot is hidden…", "AC5: a 429 says please try again later…" |
| AC6 | `::test_unknown_disabled_malformed_identical` (unknown, disabled, deleted org, short, bad chars, too long, NUL; GET and POST identical status/code/message); FE "AC6: …unavailable page" (load and submit); e2e "an unknown form…" |
| AC7 | `::test_two_orgs_isolated` (body `organization_id`/`lead_form_id` of B ignored; same submission id per org), `::test_same_email_in_two_orgs_makes_a_contact_in_each`, `::test_client_organization_id_is_ignored_extra_field`; tenancy registry (`tests/tenancy/test_registry_coverage.py`, `test_isolation.py` for `lead_form`) |
| AC8 | `::test_responses_reveal_no_ids` (GET, success, duplicate, honeypot, 404: no UUID except the envelope's request id, no org id, owner name or email) |
| AC9 | `::test_lead_visible_in_list_unseen` (`GET /api/v1/leads?status=new` as owner: `is_unseen` true; history `public_form`, no author); e2e "New" marker in the list (desktop table and mobile card) |
| AC10 | FE input types, `autocomplete`, `inputmode`, `text-base` without `md:text-sm`, `aria-invalid`/`aria-describedby`, focused error summary and status; e2e on the 375 px project with no horizontal scroll |
| AC11 | `test_vercel_frame_entry.py` (3 tests); e2e "the form works inside an iframe with no cookies" |
| A6 carry | `test_system_contact_check.py` (3 tests); `tests/leads/test_leads_interface.py` still passes |
| Supporting | `::test_ensure_lead_form_requires_leads_manage`, `::test_ensure_lead_form_is_idempotent_and_refreshes_name`, `test_public_form_races.py::test_concurrent_ensure_lead_form_creates_one`, `test_dev_lead_form_key.py` (3 tests); FE `newSubmissionId` (2 tests) |

Runs (Docker, worktree `hb-s1006`, 2026-12-12): backend `ruff check`, `ruff format --check`, `mypy app`, `mypy -p tests.tenancy` clean; full `pytest` 1389 passed + 2 failed, both S1-001 tests that assumed an empty public router (`tests/test_module_wiring.py::test_public_routes_are_mounted_without_csrf_or_tenant`, `tests/auth/test_csrf.py::test_every_unsafe_v1_route_is_csrf_protected`); updated minimally (the probe uses its own path and checks membership instead of equality; the CSRF sweep skips `/api/v1/public/`, which the wiring test still proves is CSRF-free), both now pass (27 passed in those files). New backend tests: 51 in `tests/leads/public_form/`. Frontend: format:check, lint, typecheck clean; `gen:api` then `check:api` up to date; vitest 536 passed (13 new). e2e typecheck clean; Playwright full suite 16 passed (6 new) with `--workers=1` after clearing `rl:local:*`.

---

## Review
*(code-reviewer)*

- **Carried from S1-003 review 2 (A6):** `leads.service.system_create_inbound_lead` checks the contact org with a private read-only `TenantContext` (`_system_read_context`). Replace it with a contacts `system_*` read function (e.g. `system_contact_in_organization`) in this ticket; the S1-006 review must check it.
- **Round 1 (2026-12-12): APPROVE.** 0 blocking, 6 advisory: [S1-006-review-1.md](../reviews/S1-006-review-1.md). Re-ran in Docker: pytest 1391 passed, vitest 536 passed, Playwright 16 passed (`--workers=1`). The S1-003 A6 carry is done: `_system_read_context` is gone, and `contacts.system_contact_in_organization` is org-scoped and active-only. Advisories: a rare archive race shows the neutral 404 (A1); honeypot autofill risk (A2); the frame-CSP comparison test returns early until S0-011 (A3); the AC10 screen-reader smoke still needs to be run (A4); the local dev GET writes, so S1-007 should delete it (A5); rebase on `main` before the PR (A6).
