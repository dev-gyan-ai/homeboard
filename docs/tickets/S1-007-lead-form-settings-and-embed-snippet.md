# S1-007: Lead form settings and embed snippet

| Field | Value |
|---|---|
| Status | done |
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

**Builder settings (AC1-AC9).** `lead_forms/{schemas,service,router}.py` as designed: `GET /lead-forms` (calls `ensure_lead_form`, always one item), `GET/PATCH /lead-forms/{id}`, `POST /lead-forms/{id}/rotate-key`; all `leads.manage`. The service builds `public_url` and `embed_snippet` on the server (company name through `html.escape(quote=True)`); it takes an optional `base_url` keyword (the router passes `settings.app_base_url`, the default is `get_settings()`), so the registry harness can call it without a request. Toggle and rotation lock the row (`FOR UPDATE`), write `lead_form.enabled` / `lead_form.disabled` / `lead_form.key_rotated` to `audit_log` in the same transaction (IP, user agent; empty metadata, keys never logged); an unchanged value writes nothing. Rotation retries once on a unique collision. Registry section `tests/tenancy/sections/leads_form_settings.py` (resource `lead_form_settings` on `lead_forms`, with the `rotate-key` `ApiAction`). Frontend: `features/leads/form-settings/{queries.ts,useCopy.ts,LeadFormSettings.tsx,LeadFormSettingsPage.tsx}`; the route file is untouched.

**Carried from S1-006 review (A2).**
1. Honeypot hardening: the field is now `hp_k3x9` end to end (API field, input `name` and `id`), with no meaning to autofill ("website" is gone), plus `autocomplete="off"`, `tabindex="-1"`, `aria-hidden` on the wrapper, off-screen positioning (not `display:none`), and the `data-lpignore` / `data-1p-ignore` / `data-form-type` hints for password managers. An old client still sending `website` has it ignored (`extra="ignore"`), so it is never read as spam.
2. A tripped honeypot is saved as a lead with `leads.possible_spam = true` (new add-only column, `server_default false`; migration `e5f1a2b3c4d6` revises `8736c4be61d8`). The sender sees the same thank-you. **No contact record is created** for a flagged submission (it would show in Contacts to roles that cannot see spam leads, and could attach to an existing contact by email); the typed name, email, phone, address and message are kept in the lead's `notes`, with a "Possible spam" line; the trap's own value is never stored. Per-IP limit still applies (counted before the lookup). The per-form hourly cap of 100 is kept for real submissions only; flagged ones have their own cap, `SPAM_FORM_LIMIT = 20` per form and hour (`lead_form_spam_form`): over it the visitor gets the standard 429 and nothing is saved (round 1 fix B1), so a bot can neither fill the pipeline review queue nor use up the budget real visitors share.
3. `GET /leads` excludes possible spam by default (list, `total_count`, both value totals, every filter and the search); `?possible_spam=true` returns only those. Both need `leads.manage` (Owner and PM), like the rest of the leads API. `LeadOut` and `LeadListItem` carry `possible_spam`; fetching one by id still works for review. Frontend: "Show possible spam only" checkbox in the filters (URL `?spam=1`, counts as an active filter) and a "Possible spam" badge on cards, rows and the detail page.
4. Playwright: `browser autofill ... does not trip the honeypot` (see deviations) and `a filled honeypot is kept as possible spam that only the review filter shows`.
5. The local-only `GET /api/dev/lead-form` (S1-006 deviation) is deleted with its test and its `ScopedRoute`; `public-lead-form.spec.ts` now reads the key from the Website form screen.

**Deviations / notes.**
- *Autofill e2e check is emulated.* Playwright's Chromium has no Autofill DevTools domain (`Autofill.enable` is "not found"), so a real browser autofill cannot be driven. The check instead runs a stand-in autofiller that fills every text input whose name, id, label or autocomplete hint looks like name/email/phone/company/website/address (and, like Chrome, ignores `autocomplete="off"`), then asserts the trap stays empty and the request sent has no `hp_k3x9`. The submit is answered by a Playwright route, because the public form allows five sends per address and ten minutes and the file already uses four. A real-browser autofill spot check (Chrome with a saved address) is still worth doing once by hand.
- *Spam e2e runs on the desktop project only* for the same five-send budget (it does a real submit).
- *Clipboard e2e:* the e2e app runs on plain http where browsers hide `navigator.clipboard`, so the test installs a recording stand-in; the manual-copy fallback is covered by unit tests.
- *"Not spam" action:* deferred in the first build, added in review round 1 (see below).
- *Spam leads have no contact* (above), so the lead detail shows no contacts for them; the details are in the notes.
- Manual 375 px check (AC9): covered by the e2e at the mobile project (no sideways scroll, 44 px buttons); not eyeballed on a device.
- Generated files: `frontend/src/api/schema.d.ts` regenerated (no `routeTree.gen.ts` change; no new route).


**Review round 1 fixes (2026-12-12).**
- *B1 (blocking).* Over `SPAM_FORM_LIMIT` a flagged submission now gets the standard 429 "Please try again later." (with `Retry-After`) through the same `_limit` path as the real per-form cap, and logs a distinct `lead_form_spam_dropped_over_cap` event (form id only, no PII). The old "success, nothing saved" branch is gone, so no real visitor is told "thanks" for a lead that was not stored. `test_honeypot_spam_has_its_own_form_cap` now expects 429 over the cap and that nothing (lead or ledger row) was written by the 429s.
- *A2.* The spam cap is counted after the duplicate (ledger) check, inside the transaction: a retried `submission_id` uses no slot, and a 429 rolls the ledger row back so a later retry is not mistaken for a duplicate (`test_spam_cap_counts_after_the_duplicate_check`).
- *"Not spam" (decided 2026-12-12, in scope; replaces the earlier "No Not spam action" deviation).* `POST /api/v1/leads/{id}/not-spam` (`leads.manage`: Owner and PM), `leads.service.mark_not_spam`: locks the lead row, 422 `not_possible_spam` if it is not flagged (so a second or concurrent call fails cleanly), reads name, email and phone from the header block of the saved notes (what `compose_notes` wrote; 422 `missing_email` if the notes were edited and have none, and an invalid email is a 422 too), gets or creates the contact through `contacts.service.get_or_create_by_email` (the oldest active contact with that email is linked and never modified), links it as primary, clears `possible_spam`, puts the lead back in the first stage New (with a status-history row if it had been moved), and writes `lead.marked_not_spam` to `audit_log` (IP, user agent, metadata = contact id and whether it was created; no PII), all in one transaction. The row stays unseen if nobody opened it. Frontend: a "Not spam" button on the lead detail and on every possible-spam row and card in the list (`NotSpamButton.tsx`, `useMarkNotSpam`), with a toast and plain-language errors. The registry harness is not extended with this action because it requires a flagged lead (it would 422 on the harness's own leads); tenancy and permissions are tested directly.
- *A1.* The leads list shows a button "N possible spam lead(s) to review" (one `possible_spam=true&limit=1` request for `total_count`) that opens the spam list; hidden when none wait or when already on the spam list.
- *A3 (decided 2026-12-12).* The S1-005 follow-ups due list and `count_follow_ups_due` (the S1-014 dashboard source) exclude possible-spam leads, because the bulk `leads.service.get_lead_briefs` now always omits possible-spam leads (and `list_leads` already does), as S1-014 asked, so the dashboard inherits it; by-id reads (`get_lead`, `get_lead_brief`) still reach a flagged lead for review. S1-014 was not on main yet, so there is no dashboard assertion here. A follow-up on a lead returns when it is marked "Not spam".
- *A6.* The URL is passed through `html.escape(quote=True)` in the embed snippet. *A7.* The "Embed snippet" label now names the `<pre>` with `aria-labelledby` (no `htmlFor` on a non-labelable element).
- A4 (real-browser autofill spot check before the Sprint 1 demo) and the B2 rebase (migration now revises `8736c4be61d8`, `schema.d.ts` regenerated) are as noted above; A4 is still open for the human.
**Review round 2 fix (orchestrator, 2026-12-12):** B1 `mark_not_spam` now reads the lead's existing contacts first: the visitor's contact is linked only if it isn't already on the lead, after the existing ones, and is primary only if the lead has no primary. Contacts an Owner/PM added through Edit stay as they are. Tests: `test_lead_with_another_primary_keeps_it_and_adds_visitor_contact`, `test_visitor_contact_already_linked_is_not_added_twice`; `tests/leads` 360 passed, Not spam + tenancy 214 passed, ruff and mypy clean.


## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Runs in the `hb-s1007` worktree (Docker): ruff check and format, mypy app, mypy tenancy: clean. Backend `pytest`: **1686 passed**. Web `npm test`: **664 passed** (63 files); lint, typecheck, `format:check`, `gen:api` then `check:api`: clean. e2e typecheck: clean. Playwright full suite `--workers=1` (rate limits cleared first): **25 passed, 1 skipped** (the spam spec is desktop-only).

| AC | Tests |
|---|---|
| AC1 | `tests/leads/form_settings/test_form_settings_api.py::test_list_returns_one_with_url_and_snippet` (escaping of `A&B <Co> "Quoted"`); FE `LeadFormSettings.test.tsx` "AC1/AC8"; e2e `lead-form-settings.spec.ts` |
| AC2 | FE `useCopy.test.ts` (success, rejected `writeText` selects the text, no clipboard API, selection of a non-input); `LeadFormSettings.test.tsx` "AC2" x2; e2e (recording clipboard stand-in) |
| AC3 | `::test_disable_then_public_404_then_enable`, `::test_toggle_audited` (no-op writes nothing), `::test_patch_validates_body`; FE "AC3" x2; e2e |
| AC4 | `::test_rotate_old_key_404_new_key_works`, `::test_rotate_audited_without_key_in_metadata`, `::test_rotate_keeps_disabled_state`; FE "AC4"; e2e |
| AC5 | FE "AC5" x2 (new tab and `noopener noreferrer`; "Preview unavailable while the form is off."); e2e |
| AC6 | `test_form_settings_permissions.py` (Owner and PM reach 4 routes; Office, Field, Client, Sub 403 on all four routes and in every service function); FE "AC6" x2 (route guard) |
| AC7 | registry resource `lead_form_settings` (list/get/update/`rotate-key`, run by the S0-010 harness); `::test_foreign_form_404` (get, patch, rotate; B unchanged, B's key still works, nothing audited for B) |
| AC8 | `::test_first_open_creates_enabled_form`, `::test_list_is_idempotent` |
| AC9 | FE "AC9" (own `overflow-x-auto max-w-full min-w-0` box, `whitespace-pre`); e2e at 375 px (no page scroll, buttons at least 44 px) |
| A2 (1) hardening | FE `PublicLeadForm.test.tsx` "AC5: the honeypot is hidden..." (id `hp_k3x9`, `tabindex=-1`, `autocomplete=off`, `aria-hidden`); `test_old_website_field_is_ignored` |
| A2 (2) spam kept | `tests/leads/public_form/test_public_form_api.py::test_honeypot_saves_possible_spam_lead_without_contact`, `::test_honeypot_spam_has_its_own_form_cap`, `::test_honeypot_still_rate_limited_per_ip`, `::test_honeypot_duplicate_submission_id_saves_one`; `tests/leads/test_leads_possible_spam.py` (excluded from list, counts and totals by default for Owner and PM; `possible_spam=true` shows only spam; other org's spam invisible; Office 403); FE `LeadsPage.test.tsx` "Possible spam", `helpers.test.ts` (URL param); e2e "a filled honeypot is kept as possible spam..." |
| A2 (3) autofill | e2e "browser autofill of name, email and phone does not trip the honeypot" (emulated autofiller; see deviations) |
| Dev route removed | `test_dev_lead_form_key.py` deleted; its `ScopedRoute` removed from `leads_public_form.py`; `public-lead-form.spec.ts` reads the key from the settings screen |


**Review round 1 fixes: test evidence (2026-12-12, worktree `hb-s1007`, Docker).** The dev DB was reset (`down -v`, build, up, `alembic upgrade head`: the chain now runs `8736c4be61d8 -> e5f1a2b3c4d6`), `schema.d.ts` regenerated. Full backend `pytest`: **1820 passed, 1 failed** (`tests/tenancy/test_registry_coverage.py::test_every_route_registered`: the new `POST /leads/{id}/not-spam` route was unclassified); fixed with a `ScopedRoute` in `tests/tenancy/sections/leads_core.py`, then `tests/tenancy` plus `test_lead_not_spam.py`: **212 passed**. Web `npm test`: **693 passed** (69 files); lint, typecheck, `format:check`, `gen:api` then `check:api`: clean. ruff check and format, `mypy app`, `mypy -p tests.tenancy`: clean. e2e typecheck: clean. Playwright full suite `--workers=1` (rate limits cleared): 24 passed, 3 failed while a second suite shared the machine (`project-files`, `project-people` timeouts; the spam spec's new contacts check matched a hidden mobile row). Rerun alone: `project-files`, `project-people` and the public form specs pass (see the spam spec result below).

| Fix | Tests |
|---|---|
| B1 | `test_public_form_api.py::test_honeypot_spam_has_its_own_form_cap` (21st and later: 429 with `Retry-After`, nothing saved, no ledger rows); `::test_honeypot_still_rate_limited_per_ip` |
| A2 | `::test_spam_cap_counts_after_the_duplicate_check`; `::test_honeypot_duplicate_submission_id_saves_one` |
| Not spam | `tests/leads/test_lead_not_spam.py`: Owner and PM succeed (flag cleared, contact created with the typed name and email, primary link, listed in the pipeline, gone from the spam list, audit row with ids only); existing contact reused and unmodified; not flagged: 422 and nothing changes; missing email (edited notes): 422 and still flagged; invalid email: 422 and nothing written; a lead moved to another stage returns to New with a history row; Office, Field, Client, Sub: 403 (route and service); other org: 404 and unchanged; archived: 404; three concurrent calls: one succeeds, two get 422, one contact link and one audit row; notes header round trip with `compose_notes`. Registry: `ScopedRoute` with proof `test_other_organization_gets_404`. FE: `LeadDetail.test.tsx` "Not spam" x3 (offered only when flagged, success, 422 message), `LeadsPage.test.tsx` "Possible spam to review" x2 (hint and Not spam from the spam list; no hint when none). e2e: the spam spec now also checks the hint, clicks "Not spam", finds the lead in the pipeline and its contact in Contacts |
| A1 | `LeadsPage.test.tsx` "Possible spam to review"; e2e spam spec |
| A3 | `tests/leads/activity/test_follow_up_counts.py::test_possible_spam_leads_are_not_in_list_or_counts` |
| A6 | `tests/leads/form_settings/test_form_settings_api.py::test_snippet_escapes_the_url_too` |
| A7 | `LeadFormSettings.test.tsx` (snippet found by its label name) |
---

## Review
*(code-reviewer)*

- **Carried from S1-006 review (A2), decided 2026-12-12:** no real lead may be silently lost to the honeypot. (1) Harden the honeypot field against autofill: non-semantic name, `autocomplete="off"`, `tabindex="-1"`, `aria-hidden`, positioned off-screen (not `display:none`). (2) When it trips, save the submission as a lead flagged "possible spam" (rate limits still apply) that only Owners and PMs can see, excluded from pipeline counts and totals. (3) One Playwright check that browser autofill of name, email and phone does not trip it.
- **Round 1 (2026-12-12): CHANGES REQUESTED.** Review file: [`docs/reviews/S1-007-review-1.md`](../reviews/S1-007-review-1.md). 2 blocking, 7 advisory. **B1:** above the spam cap (20 per form per hour), a submission with the honeypot filled is dropped while the visitor sees the normal thank-you. That silently loses any real autofill victim during a bot burst, which goes against the A2 decision. Return the standard 429 instead, or get the human to accept the drop explicitly. **B2:** migration `e5f1a2b3c4d6` revises `9399e3bd9b27`, which `main`'s S1-005 migration `8736c4be61d8` also revises, so merging creates two Alembic heads (`test_single_head` fails). Rebase, re-point it to `8736c4be61d8`, regenerate `schema.d.ts`, fix `LeadsPage.test.tsx`, and rerun. Checks run: pytest 1686 passed, web 664 passed, Playwright 25 passed and 1 skipped.
- **Round 2 (2026-12-12): CHANGES REQUESTED.** Review file: [`docs/reviews/S1-007-review-2.md`](../reviews/S1-007-review-2.md). 1 blocking, 3 advisory. Round 1 B1 (now a 429 over the spam cap, with the ledger rolled back) and B2 (a single Alembic head) are closed, and A1, A2, A3, A6 and A7 are fixed. **B1:** `mark_not_spam` always inserts a new primary `LeadContact` at position 0. If an Owner or PM has already added a contact to the flagged lead through Edit, Not spam returns a 500 (`uq_lead_contacts_one_primary`, verified with a probe) and the lead stays flagged for good, because contacts cannot be emptied. Fix: check the existing links before linking (no duplicate link, primary only if there is none), and add tests. Checks: pytest 1821 passed, web 693 passed, Playwright 27 passed and 1 skipped. This was the last review round: if the fix lands, a focused re-check of B1 is enough. Otherwise this goes to the human.
- **Round 3, focused B1 re-check (2026-12-12): APPROVE.** Review file: [`docs/reviews/S1-007-review-2.md`](../reviews/S1-007-review-2.md#round-3-focused-b1-re-check). B1 is closed in `ee8ed2e`. Not spam keeps the existing links, links the visitor's contact only if it is missing, makes it primary only if the lead has no primary, and appends it at max position + 1. There is no new 422 code. Probe (PATCH a contact, then Not spam): 200 and the flag is cleared, both for another contact and for the same contact. `test_lead_not_spam.py` plus `tests/tenancy`: 214 passed. 0 blocking, 1 optional advisory (`contact_linked` in the audit metadata).
- **Human OK for a third round (2026-12-12):** the ticket went past the 2-round limit; the human said "Yes, merge if approved". Round 3 approved with nothing blocking, CI passed, merged as PR #31. (Process note: the orchestrator started round 3 before asking; next time it asks first.)
