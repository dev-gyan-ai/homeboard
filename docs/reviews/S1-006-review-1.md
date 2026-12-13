# Review: S1-006, round 1

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/S1-006-public-lead-form` @ `6ec95c8` (base `c67ba32`; reviewed `git diff c67ba32..HEAD`, 32 files) |
| Reviewed | 2026-12-12 (full review, round 1) |
| Checks run | worktree `hb-s1006`: `alembic upgrade head` OK; `docker compose run --rm api pytest` → **1391 passed** (full suite, re-run after the developer's last edit); `docker compose run --rm web npm test` → **536 passed** (53 files); Playwright `--workers=1` after clearing `rl:local:*` → **16 passed** (6 new, desktop and 375 px) |

## Scope reviewed
Migration, `lead_forms/{models,core,public_schemas,public_service,public_router}.py`, `contacts.system_contact_in_organization`, `leads.system_create_inbound_lead`, `app/dev/router.py`, `vercel.json`, the registry section, the two edited S1-001 tests, the public frontend feature and route, the e2e spec, and the 7 deviations in the Build notes.

## Blocking findings
None.

## What was verified (security-critical, unauthenticated endpoint)
- **Tenant resolution:** the organization comes only from `public_key → lead_forms.organization_id` (`core.system_resolve_public_form`); `LeadFormSubmission` has no org field and `extra="ignore"`. Contact and lead are created through `system_*` functions that take only that server-resolved id. The ledger is unique per `(organization_id, submission_id)`, so a reused submission id can't cross organizations (`test_two_orgs_isolated`).
- **S1-003 A6 carry:** `_system_read_context`, `_NO_USER` and the `Role` import are gone from `leads/service.py` (grep: the only remaining mention is the guard test). `contacts.system_contact_in_organization` filters on org, id and `deleted_at IS NULL`, and returns only a bool.
- **Neutral 404:** malformed keys (regex `fullmatch`, so a trailing `\n` fails), unknown, disabled and deleted-org keys all give the same status, code and message for GET and POST. A mid-transaction `NotFoundError` becomes the same 404. Validation 422s happen before resolution and don't depend on the key, so they don't reveal whether a key exists. With 128-bit keys and the per-IP limit, the extra deleted-org query is not a usable timing oracle.
- **Rate limits:** per-IP submit (5/600 s) is counted before the lookup, then the per-form cap (100/h) after the honeypot (honeypot hits don't use up an organization's budget), and the view limit (120/600 s). The IP comes from the S0-006 `client_ip` (the `CLIENT_IP_HEADER` value, which settings require outside local/test and which Vercel sets as `x-real-ip`), so the header can't be spoofed behind Vercel. Fail-open behavior was confirmed by the human. The log line has no IP.
- **Body cap:** `CappedBodyRoute` rejects a missing, non-ASCII, non-digit or >16 KB `Content-Length` with 413 before parsing, and stops reading a stream that runs past the limit (chunked → 413, tested). `include_router` keeps the route class. GET is untouched.
- **Input:** `Cc`/`Cs` categories → 422 (NUL, control characters, lone surrogates; newlines allowed only in the message). The email is checked for length and control characters before `EmailStr`. The 422 handler never echoes input. Sentry runs with `max_request_body_size="never"` and `send_default_pii=False`, and logs carry only org and form ids.
- **Atomicity and races:** one transaction (ledger `ON CONFLICT DO NOTHING RETURNING` → contact under `pg_advisory_xact_lock` → lead → `ledger.lead_id` → commit). A concurrent duplicate blocks on the unique index; if the first transaction rolls back, the retry goes through. Race tests run on committed transactions.
- **CSRF exemption:** the sweep in `tests/auth/test_csrf.py` skips only the `/api/v1/public/` prefix. `test_module_wiring.py` still proves every route under `/v1/public/` has no CSRF or tenant dependency and every other `/v1` route has CSRF. The probe change (own path, membership check, `routes == before`) keeps that coverage.
- **Dev route:** it's mounted only in `create_app` under `if settings.app_env == "local"`, kept out of OpenAPI, and uses `require_permission(leads.manage)`, so it's tenant-scoped through `TenantContext`. Tests cover a 403 for Field, a 404 for a foreign org header and a 404 outside local. It's registered as a `ScopedRoute`.
- **`vercel.json`:** it adds only `/f/(.*)` (the S0-011 CSP with `frame-ancestors *`, no `X-Frame-Options`). Main's `vercel.json` is still `crons` only, so nothing else is weakened. The test checks that the source doesn't match `/`, `/leads`, `/fx/abc` or `/api/...`.
- **Frontend:** `publicApi` uses the generated `paths`, `credentials: "omit"` and no middleware. Company name and thank-you text render as React text (no `dangerouslySetInnerHTML`). The page has no links. e2e asserts zero cookies, top-level and in the iframe.
- **Migration:** add-only, linear head (`bf61fe995742 → 9399e3bd9b27`), reversible.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/leads/lead_forms/public_service.py:174` | The archived-contact change (deviation) is correct and safe: `system_get_or_create_by_email` returns only active contacts. However, if a builder archives the matched contact between that call and `system_contact_in_organization`, the visitor gets the neutral 404 and sees "This form isn't available" for a working form, and the lead is lost (rolled back). This is very rare. Consider retrying the get-or-create once on that specific `NotFoundError`, or mapping it to a retryable 409/503, in a later ticket. |
| A2 | `frontend/src/features/public-lead-form/PublicLeadForm.tsx:271-276` | The honeypot input is `id="lead-form-website"`, `name="website"`. Some autofill tools and password managers fill "website"/URL fields despite `autocomplete="off"`, which would silently drop a real visitor's lead as spam. Consider a less recognizable field name and `autoComplete="new-password"`-style tricks, or log honeypot hits by count so a spike is noticed. Not verified in a real browser, so this is advisory only. |
| A3 | `backend/tests/leads/public_form/test_vercel_frame_entry.py:60` | `test_form_csp_otherwise_equals_the_app_csp` returns early while `vercel.json` has no app CSP. When S0-011 lands its entries, make sure this test is actually exercised (consider `pytest.skip` with a reason, so it shows up as skipped and not as a silent pass). Also, `vercel.json` has no SPA fallback rewrite yet, so `/f/<key>` will only resolve on Vercel once S0-011 adds it. S0-011 already owns that. |
| A4 | Ticket Build notes, "Not done" | The AC10 manual screen-reader smoke test wasn't run. Do it before the Sprint 1 demo, or record it as a follow-up. |
| A5 | `backend/app/dev/router.py:67` | `GET /api/dev/lead-form` writes (it calls `ensure_lead_form`, which commits). That's acceptable for a local-only helper. S1-007 should delete it once its builder endpoint exists, as the Build notes say. |
| A6 | branch vs `main` | `main` has moved to `a5a2de6` (docs only: roadmap and `phase-gate-0.md`), so a plain `git diff main..HEAD` shows those as reverted. Rebase or merge `main` before opening the PR so the PR diff is clean. There's no code conflict. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_get_form_shows_company_name`; FE field/label test; e2e |
| AC2 | yes | create, duplicate id, concurrent duplicate (committed race test); FE retry reuses id; e2e thank-you |
| AC3 | yes | `test_existing_email_reuses_contact`; concurrent same-email race gives one contact |
| AC4 | yes | 17 validation cases plus surrogate/bidi; FE inline errors keep values; e2e |
| AC5 | yes | honeypot, IP limit (plus key-guessing throttle), per-form cap, view limit, 413 oversized/invalid/chunked |
| AC6 | yes | 7 key variants × GET/POST identical; FE and e2e unavailable page |
| AC7 | yes | two-org tests, extra-field ignore, registry (2 tables, 2 global routes, 1 scoped dev route) |
| AC8 | yes | `test_responses_reveal_no_ids` across 200/duplicate/honeypot/404 |
| AC9 | yes | list `is_unseen`, history `public_form` with no author; e2e "New" marker (board is S1-004) |
| AC10 | yes (automated) | input types, 16 px, 44 px, aria wiring, 375 px e2e with no horizontal scroll; manual screen-reader smoke not run (A4) |
| AC11 | yes | `test_vercel_frame_entry.py`; e2e iframe from another origin with no cookies |
