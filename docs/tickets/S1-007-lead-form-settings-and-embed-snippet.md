# S1-007: Lead form settings and embed snippet

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM |
| Size | S |
| Dependencies | S1-006 |
| Branch | `ticket/S1-007-lead-form-settings-and-embed-snippet` |

---

## User story
As a **builder owner**, I want **to turn my web lead form on or off, copy its link, and paste an embed snippet into my website**, so that **website inquiries start flowing into my pipeline in minutes**.

## Context
MVP spec M2: "an embeddable HTML snippet or hosted URL". S1-006 delivers the public form; this ticket gives the builder the controls. It is a small builder-side screen plus the few builder endpoints to read and change the form's settings. Mission promise 1 (start in minutes): copy, paste, done, with no configuration required.

## Acceptance criteria
- [ ] AC1: Given a user with `leads.manage`, when they open the "Website lead form" settings screen, then it shows whether the form is on, the hosted form link, and a ready-to-copy embed snippet that shows the form on any web page.
- [ ] AC2: Given the screen, when the user clicks "Copy link" or "Copy snippet", then the exact text is placed on the clipboard and a short confirmation is shown; if clipboard access is blocked, the text is selectable and a message explains how to copy manually.
- [ ] AC3: Given the form is on, when the user turns it off, then the public form and submissions immediately return the neutral "not available" result from S1-006 (AC6); turning it on again restores it. Both changes are saved and recorded in the audit log.
- [ ] AC4: Given the screen, when the user chooses "Create a new link" and confirms the warning that the old link and any pasted snippet will stop working, then the old public address returns "not available" and the new address works; the change is recorded in the audit log.
- [ ] AC5: A "Preview" link opens the hosted form in a new tab. If the form is off, the screen says so and shows the preview as unavailable.
- [ ] AC6: Permissions: Owner and Project Manager (`leads.manage`) can view and change these settings; Office, Field, Client and Sub get 403 and no navigation entry.
- [ ] AC7: Tenancy: the settings read and write only the signed-in organization's form; another organization's form cannot be read, toggled or regenerated (404). The routes are registered in the tenant-isolation registry.
- [ ] AC8: Edge case: a never-before-opened organization already has a working link (created by default in S1-006), so the screen never shows an empty or broken state.
- [ ] AC9: Mobile: the screen is usable at 375 px; the snippet box scrolls inside itself without making the page scroll sideways; buttons are 44 px.

## Out of scope
- Form fields editor, custom thank-you page, custom colors, spam rules editor.
- Domain allow-lists and analytics for the form.
- Notification emails on new leads (M15).
- Where in the app this screen is linked from: a link inside the Leads area only (a full organization settings area is Phase 1 M1 later).

## Dependencies
- **Depends on:** S1-006 (public form and its settings data).
- **Blocks:** nothing.
- **Can be built in parallel with:** S1-004, S1-005 and the projects and files tracks. Not with S1-006 itself (needs its settings data); frontend work can start against the agreed contract once S1-006's design is approved.

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint1-leads-contacts-layout.md`. This ticket fills the S1-003 stub `leads/lead_forms/router.py` and adds `lead_forms/schemas.py`, `lead_forms/service.py`, the registry section file `backend/tests/tenancy/sections/leads_form_settings.py` and `features/leads/form-settings/*` (replacing the S1-003 placeholder component `LeadFormSettingsPage.tsx`). It reads S1-006's `lead_forms` table through S1-006's `core.py` and doesn't edit S1-006 files.

**Data / migrations:** none (uses `lead_forms` from S1-006).

**Backend (module, services, endpoints, permissions, jobs):** sub-package `app/modules/leads/lead_forms/` (builder side).

*Schemas*
- `LeadFormOut{id, enabled: bool, public_url: str, embed_snippet: str, key_rotated_at: datetime | None, updated_at}`. Both strings are built **on the server** so there is one source of truth:
  - `public_url = f"{settings.app_base_url}/f/{public_key}"`.
  - `embed_snippet` (exact text, company name passed through `html.escape(quote=True)`):
    ```html
    <iframe src="{public_url}" title="Contact {company_name}" style="width:100%;max-width:640px;height:820px;border:0" loading="lazy"></iframe>
    <p><a href="{public_url}" target="_blank" rel="noopener">Can't see the form? Open it here.</a></p>
    ```
    A fixed-height iframe needs no script on the builder's site (no cross-site JavaScript to host or allow in CSP); the link is the fallback.
- `LeadFormUpdate{enabled: bool}`.

*Service (`lead_forms/service.py`)*: every function `ctx.require(Perm.LEADS_MANAGE)`.
```python
async def list_lead_forms(db, ctx) -> list[LeadFormOut]                  # calls core.ensure_lead_form; always exactly one item (AC8)
async def get_lead_form(db, ctx, lead_form_id: UUID) -> LeadFormOut
async def update_lead_form(db, ctx, lead_form_id: UUID, data: LeadFormUpdate, *, ip, user_agent) -> LeadFormOut
async def rotate_lead_form_key(db, ctx, lead_form_id: UUID, *, ip, user_agent) -> LeadFormOut
```
- Loads use `WHERE id=:id AND organization_id=:org` (foreign gives 404, AC7).
- `update_lead_form`: when `enabled` changes, update it and write an audit row through `audit.service.record` (`action="lead_form.enabled"` or `"lead_form.disabled"`, `entity_type="lead_form"`, `entity_id`, org, actor, IP, user agent) in the same transaction (AC3). Unchanged value: no write, no audit.
- `rotate_lead_form_key`: `SELECT … FOR UPDATE`, set `public_key = core.new_public_key()`, `key_rotated_at = now()`, audit `lead_form.key_rotated` (metadata empty; keys are not logged), commit (AC4). On the practically impossible unique collision, retry once.
- **Immediacy (AC3, AC4):** S1-006 resolves the form from the database on every request (no cache), so a disable or rotation takes effect on the next public request.
- The list endpoint (rather than a singleton GET) is chosen so the S0-010 harness can exercise list/get/update with record IDs, like every other resource.

*Endpoints* (`router = APIRouter(prefix="/lead-forms", tags=["leads"])`, all `require_permission(Perm.LEADS_MANAGE)`; unsafe methods CSRF-checked):

| Method and path | Request | Response | Function name |
|---|---|---|---|
| `GET /api/v1/lead-forms` | — | 200 `list[LeadFormOut]` (one item; created on first call) | `list_lead_forms` |
| `GET /api/v1/lead-forms/{lead_form_id}` | — | 200 `LeadFormOut`; 404 | `get_lead_form` |
| `PATCH /api/v1/lead-forms/{lead_form_id}` | `LeadFormUpdate` | 200 `LeadFormOut`; 404 | `update_lead_form` |
| `POST /api/v1/lead-forms/{lead_form_id}/rotate-key` | — | 200 `LeadFormOut`; 404 | `rotate_lead_form_key` |

*Registry:* new section file `backend/tests/tenancy/sections/leads_form_settings.py` (S1-006's section is not edited). S1-001's harness allows several resources per table, so it registers `TenantResource("lead_form_settings", table="lead_forms", create=<factory calling core.ensure_lead_form>, service=ServiceOps(list=service.list_lead_forms, get=service.get_lead_form, update=<toggle>, actions=(<rotate>,)), api=ApiOps(list="GET /api/v1/lead-forms", get="GET /api/v1/lead-forms/{id}", update=("PATCH /api/v1/lead-forms/{id}", lambda: {"enabled": False}), actions=(ApiAction("POST /api/v1/lead-forms/{id}/rotate-key"),)))`. The harness then checks that A rotating or toggling B's form gives 404 with B's row (including `public_key`) unchanged.

**Frontend (routes, screens, components, API calls):**
- Route: the route file `routes/_builder/leads/website-form.tsx` (S1-003, `RequirePermission(leads.manage)`) stays untouched; this ticket replaces the S1-003 placeholder component `features/leads/form-settings/LeadFormSettingsPage.tsx`. Reached from the "Website form" tab in `LeadsSubNav` (the "link inside the Leads area").
- shadcn `switch`, `alert-dialog`, `label` come from S1-001.
- `src/features/leads/form-settings/`:
  - `queries.ts`: `leadFormsQuery()` key `["org", orgId, "leads", "lead-forms"]` (uses `data[0]`); `useUpdateLeadForm`, `useRotateLeadFormKey` (set the query data from the response).
  - `LeadFormSettings.tsx`:
    - On/off: shadcn `switch` with label "Accept website inquiries" and status text; toggling calls PATCH and shows a toast.
    - Link: read-only `input` with the `public_url` plus "Copy link".
    - Snippet: `<pre>` inside a container with `overflow-x-auto max-w-full` (scrolls inside itself, AC9) plus "Copy snippet".
    - "Preview" link (`target="_blank" rel="noopener noreferrer"`); when the form is off, it is replaced by "Preview unavailable while the form is off" (AC5).
    - "Create a new link": `alert-dialog` warning "Your current link and any snippet you've pasted will stop working." then calls rotate (AC4).
  - `useCopy.ts`: `navigator.clipboard.writeText(text)` in try/catch. Success: toast "Copied". Failure (or no clipboard API): select the text in its field and show "Copy blocked by your browser. The text is selected: press Ctrl+C (or long-press and Copy)." (AC2)
- Mobile: single column, 44 px buttons, no page-level horizontal scroll (AC9).

**Security and tenancy:**
- Only the caller's org form is read or changed (`organization_id` from `TenantContext`; foreign IDs give 404).
- `leads.manage` in the route and service; Office, Field, Client, Sub get 403.
- Toggle and key rotation are audited. Keys are never written to audit metadata or logs.
- The snippet escapes the company name; the URL contains only the public key.

**Tests to write (mapped to ACs):** backend under `backend/tests/leads/form_settings/`.

| AC | Tests |
|---|---|
| AC1 | `test_form_settings_api.py::test_list_returns_one_with_url_and_snippet` (snippet contains the URL; company name escaped, e.g. `A&B <Co>`); FE `LeadFormSettings.test.tsx` (status, link and snippet rendered) |
| AC2 | FE `useCopy.test.ts` (clipboard success shows confirmation; rejected `writeText` selects the text and shows the manual message) |
| AC3 | `::test_disable_then_public_404_then_enable` (calls S1-006's public endpoints); `::test_toggle_audited` (one audit row per change; none for a no-op) |
| AC4 | `::test_rotate_old_key_404_new_key_works`; `::test_rotate_audited_without_key_in_metadata` |
| AC5 | FE: Preview link has `target=_blank`; disabled state text when off |
| AC6 | `test_form_settings_permissions.py`: Office, Field, Client, Sub 403 on all four routes; FE route guard |
| AC7 | the `lead_form_settings` registry resource (list/get/update plus the `rotate-key` `ApiAction`, run by the harness); `::test_foreign_form_404` for get, patch and rotate (B unchanged, B's key still works publicly) |
| AC8 | `::test_first_open_creates_enabled_form` (new org with no row: list returns one enabled form whose public URL works); `::test_list_is_idempotent` (two calls, one row) |
| AC9 | FE snippet container has its own overflow; manual 375 px check recorded |

**Risks / open questions:**
- **Fixed-height iframe:** long error states could need scrolling inside the frame. Auto-resize would require a script on the builder's site (postMessage), which is out of scope; the "Open it here" link is the fallback.
- `APP_BASE_URL` on preview deployments is the branch URL (S0-006), so links copied on a preview point at that preview, which sits behind Vercel Deployment Protection. Only production links should be pasted on real sites.

**Parallel build:** can be built in parallel with S1-004, S1-005 and the projects and files tracks. Not with S1-006's backend (needs `lead_forms` and `core.py`); its frontend can start once S1-006's endpoints are merged and the client regenerated.

**Work split and order:**
1. backend-dev: schemas, service, router, registry section file, tests.
2. frontend-dev: `make gen-api`; settings route and feature, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*

- **Carried from S1-006 review (A2), decided 2026-12-12:** no real lead may be silently lost to the honeypot. (1) Harden the honeypot field against autofill: non-semantic name, `autocomplete="off"`, `tabindex="-1"`, `aria-hidden`, positioned off-screen (not `display:none`). (2) When it trips, save the submission as a lead flagged "possible spam" (rate limits still apply) that only Owners and PMs can see, excluded from pipeline counts and totals. (3) One Playwright check that browser autofill of name, email and phone does not trip it.
