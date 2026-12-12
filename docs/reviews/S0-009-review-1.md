# Review: S0-009, round 1

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/S0-009-magic-link-plumbing-and-dev-login` @ `1fc5d70` |
| Reviewed | 2026-12-12 |
| Review type | Full (auth: magic links, DEV_LOGIN, seed) |
| Checks run | `docker compose run --rm api pytest` → 427 passed; `ruff check .` clean; `mypy app` clean (46 files); `docker compose run --rm web npm test` → 24 files, 175 passed; `npm run lint` and `npm run typecheck` clean. Live local stack (`APP_ENV=local`, `DEV_LOGIN` unset): `GET /auth/config` → `{"providers":[],"dev_login":false}`; `GET /auth/dev-login/users` → 404; `POST /auth/dev-login` and `POST /auth/magic-link/consume` without the CSRF header → 403. |

## What was verified

- **Single use and expiry under races:** `consume_token` (service.py:580) is one `UPDATE … WHERE token_hash AND purpose AND scope IS NOT DISTINCT FROM AND consumed_at IS NULL AND expires_at > now() RETURNING`. Under READ COMMITTED a concurrent second UPDATE re-checks `consumed_at` after the first commits and matches 0 rows. `test_concurrent_consumes_sign_in_once` races 5 consumes on committed rows and gets exactly one session. If anything after the consume fails (user gone, email changed), the transaction rolls back, so no session is created. Expiry is evaluated by the DB clock.
- **No enumeration:** `request_sign_in_link` does no DB lookup. It rate-limits and always enqueues, and the user lookup happens in the job. The response body and cookies are the same for known and unknown emails (tested), and unknown emails are rate-limited the same way. With `jobs_backend=inline` the job runs in the request, but `inline` is refused outside local and test (config.py:112).
- **Rate limits:** atomic `INCR` before the enqueue. A rate-limited request enqueues nothing. The 6th request gets 429 and the outbox holds 5. 30 parallel requests send at most 5.
- **Token exposure:** 256-bit `new_token`, and only the HMAC is stored (tested). The QStash payload is `{email, redirect}` only (tested). The link carries the token in the fragment. The consume body has `repr=False`, the 422 handler never echoes input, and request logging has no bodies. Frontend Sentry scrubs fragments, query strings and `token=` from URLs, breadcrumbs and messages. `useFragmentToken` strips the fragment with `replaceState` before any effect runs.
- **DEV_LOGIN impossible outside local:** (1) the `model_validator` refuses `dev_login and app_env != "local"`. `app_env` has no default, so a deployment that forgets it fails to start instead of silently becoming local. (2) The router is mounted only when `app_env == "local"` (main.py:48), tested for test, preview, staging and production with the flag forced on. (3) Each handler calls `_require_dev_login` → 404, so a local app with the flag off returns 404. All three guards are tested. The dev login is audited as `auth.dev_login` with `metadata.dev_login = true`.
- **Open redirect:** the redirect is passed through `safe_redirect` at request time, again in the job, and again at consume time. It is stored server-side in `scope_data`, so it can't be tampered with through the link. The frontend applies `safeRedirect` again before `router.navigate({href})` (test with `//evil.example`).
- **CSRF:** all new unsafe endpoints sit under the CSRF-checked `/v1` router. Tested for consume and dev-login, and confirmed live (403).
- **Seed safety:** `main()` exits 2 unless `APP_ENV=local` (tested). A `DEV_LOGIN`/`APP_ENV` mismatch exits 2 through `SettingsError`. The seed uses services only, is idempotent (tested) and prints no password.
- **Frontend:** the landing page makes no API call on load (tested with a fetch mock). The Continue button is guarded by a ref plus the disabled state, so a double click sends one request. Dead links replace Continue with "Email me a new link". The consume, magic-link and dev-login paths are on the no-refresh list, so a single-use POST is never replayed. `DevLoginPanel` renders nothing unless `/auth/config` says `dev_login`.
- **Tenancy and money:** n/a. There is no new table, and `auth_tokens` is person-level.

## Blocking findings

None.

## Advisory findings

| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/auth/service.py:750-753` | **The per-email counter is charged even when the per-IP limit rejects the request.** `magic_email` is hit before `magic_ip`, so a single IP that is already over its 20-per-15-min limit keeps incrementing the counters of any emails it sends. Scenario: one script cycles through a customer list and keeps every listed account at 429 for magic-link sign-in. This matters most once client and sub portals depend on magic links (Phase 1). The design specified this order, and password reset (S0-006) does the same. Fix: check `magic_ip` first and only hit `magic_email` when the IP is under its limit, in both flows. Track it for the portal tickets at the latest. |
| A2 | `backend/app/modules/auth/service.py:678` (`reset_password`) together with the non-superseding sign-in links | **A password reset revokes all sessions but leaves outstanding `sign_in` links valid for up to 30 minutes.** Scenario: someone with brief inbox access requests links, then the owner resets the password to lock them out. The harvested link still signs in until it expires. Fix: in `reset_password` (and in a future "sign out everywhere"), mark the user's unconsumed `sign_in` tokens as consumed. |
| A3 | `frontend/src/features/auth/magicLink.ts:17-18` | **The "different user" branch of `adoptSession` rarely runs in practice.** `/auth/magic` is opened from an email, so it's a fresh page load and nothing on that route loads `me`. `previous` is therefore almost always `undefined`. A fresh tab has no stale cache, so nothing leaks in that tab, and `pickActiveOrg` ignores a stored org the new user isn't a member of. However, **other open tabs** still signed in as the previous user aren't told. They keep showing the old user's UI while their requests now carry the new user's cookies. The server's per-request membership checks keep this from crossing tenants, but on a shared device where both users belong to the same company, actions in the old tab would be attributed to the new user. Fix: compare against the server-side identity (for example, a `bm.userId` in localStorage written on every adopt or sign-in, with the existing storage listener reloading other tabs when it changes), or clear `ACTIVE_ORG_KEY` on every adopt so `installActiveOrgSync` reloads other tabs. |
| A4 | Ticket test evidence (frontend), AC6 | The design called for a **manual 375 px check of both screens**, and it wasn't done (no browser tool was available). The layout classes are asserted in the tests. Do the check before merge, or cover it with a 375 px Playwright viewport in S0-010. |
| A5 | `.env.example:59` | `DEV_LOGIN=true` is now the template default. Any compose service that reads `.env` but runs with a non-local `APP_ENV` will now refuse to start. `tests/conftest.py` already forces it off; the S0-010 Playwright profile or a CI job could run into this. Note it in the S0-010 brief, or have that service set `DEV_LOGIN=false` explicitly. |
| A6 | `backend/app/modules/auth/router.py` (`consume_magic_link`) | The consume endpoint has no rate limit. Guessing a 256-bit token is infeasible, so this is only about load. The platform firewall is the stated backstop. Consider a light per-IP limit when the portals go public. |

## Acceptance-criteria coverage

| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_request_identical_for_known_and_unknown`, `test_request_normalizes_email`, `test_job_payload_carries_no_token_and_a_safe_redirect`; FE `SignInLinkPage.test.tsx` |
| AC2 | yes | `test_consume_signs_in_and_returns_redirect`, `test_second_use_returns_token_used`, `test_issued_link_stays_unconsumed_until_consume`, `test_no_get_route_touches_link_tokens`, `test_concurrent_consumes_sign_in_once`; FE `MagicLanding.test.tsx` (a) to (d) |
| AC3 | yes | `test_expired_link`, `test_link_expires_after_configured_ttl`, `test_tampered_link` (also checks the real link still works), `test_token_stored_only_as_hash`, `test_magic_link_ttl_configurable` |
| AC4 | yes | `test_sixth_request_429_and_no_email`, `test_parallel_requests_send_at_most_five`, `test_per_ip_limit`; FE 429 message |
| AC5 | yes | `test_tokens.py::test_purpose_mismatch_rejected_and_not_consumed`, `::test_scope_mismatch_rejected`, `test_password_reset_token_rejected_at_magic_consume` |
| AC6 | yes (see A4) | FE states: ready, pending, used, expired, invalid, missing token, server error; 375 px covered only by class assertions |
| AC7 | yes | `test_list_and_login_when_enabled`, `test_seed_creates_two_orgs_idempotently`, `test_seeded_users_sign_in_with_the_documented_password`; FE `DevLoginPanel.test.tsx` |
| AC8 | yes | `test_dev_login_refused_outside_local` (4 environments), `test_disabled_returns_404`, `test_routes_absent_outside_local`, `test_routes_absent_from_test_app`; FE panel hidden |
| AC9 | yes | `test_dev_login_audited` |
