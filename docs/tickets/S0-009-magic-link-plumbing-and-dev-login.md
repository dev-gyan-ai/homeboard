# S0-009: Magic-link plumbing and DEV_LOGIN shortcut

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | M13/M14 groundwork, developer tooling |
| Size | S |
| Dependencies | S0-006, S0-007 (seed creates organizations) |
| Branch | `ticket/S0-009-magic-link-plumbing-and-dev-login` |

---

## User story
As a **future client or subcontractor**, I want **to sign in from a single emailed link with no password**, and as a **developer**, I want **a one-click "log in as a seeded user" locally**, so that **portals can be built and manual testing is fast**.

## Context
Roadmap Phase 0 "Auth core: magic-link plumbing, the `DEV_LOGIN` shortcut"; tech-stack §4 (single-use, signed, expiring, stored as hashes) and §6 (`DEV_LOGIN=true` refused outside `local`). Only the plumbing is built here: there are no client or sub invitations yet (portals come in Phase 1 Sprints 5 and 6). To exercise it, a generic "email me a sign-in link" request for existing users is provided.

## Acceptance criteria
- [ ] AC1: Given an existing user, when requesting a sign-in link for their email, then an email with a link appears in Mailpit. The response is the same whether or not the email exists.
- [ ] AC2: Given the link, when opening it, then a landing page with a "Continue" button is shown, no session is created and the token is not consumed (so email scanners that open links do not use them up). When "Continue" is pressed, then the token is consumed, the user is signed in with the same session cookies as S0-006 and lands on the page they were headed for. The link is single use: after Continue, a second use shows "link already used" with a way to request a new one. Opening the landing page repeatedly without pressing Continue leaves the link usable.
- [ ] AC3: Links expire after 30 minutes (configurable). An expired or tampered link shows a clear error and creates no session. The token is stored only as a hash (checked by a test of the stored value).
- [ ] AC4: Rate limit: more than 5 link requests for one email in 15 minutes returns 429 and sends no further email.
- [ ] AC5: The link-issuing and consuming service takes a purpose and an optional scope (for example "portal" or "sub"), so later tickets can attach a project or contact without changing the mechanism. A unit test shows a token issued for one purpose is rejected for another.
- [ ] AC6: A request-link screen and a link-landing screen (with the Continue button) exist, usable at 375 px, with loading, expired and used states. An expired or already-used link is reported on the landing page without the Continue button, or when Continue is pressed.
- [ ] AC7: With `DEV_LOGIN=true` and environment `local`, the sign-in screen shows a "Log in as…" list of seeded users and signing in as one works with one click. A minimal seed (`make seed`) creates at least an owner with an organization and a user in a second organization, for the isolation test.
- [ ] AC8: With `DEV_LOGIN=true` and any environment other than `local`, the app refuses to start (test). With `DEV_LOGIN` unset or false, the DEV_LOGIN endpoint returns 404 and the sign-in screen shows no shortcut.
- [ ] AC9: Using DEV_LOGIN writes an audit-log entry flagged as a dev login.

## Out of scope
- Client and sub invitations, project scoping and the portals themselves (Phase 1).
- Optional password for clients.
- Full demo data (projects, estimates, etc.); the seed here is the minimum users and organizations.

---

## Technical approach
*(cto-architect)*

This ticket builds on S0-006: `auth_tokens`, `issue_token`/`consume_token`, `create_session`, cookies, `enqueue()`, `RateLimiter`, `safe_redirect` and audit. It also uses S0-007's `create_organization` and `system_add_member`.

**Data / migrations:** none. The `sign_in` value is added to `TokenPurpose`; purposes aren't constrained in the DB.

**Backend (module, services, endpoints, permissions, jobs):**

*Settings:*
- `magic_link_ttl_minutes`, env `MAGIC_LINK_TTL_MINUTES`, default `30`.
- `dev_login`, env `DEV_LOGIN`, `bool`, default `False`.
- A `model_validator(mode="after")` rejects `dev_login and app_env != "local"` with "DEV_LOGIN=true is only allowed when APP_ENV=local". `load_settings()` turns this into a `SettingsError` naming `DEV_LOGIN`, so Uvicorn and Vercel refuse to start (AC8). This includes `test`, preview, staging and production.

*Generic link-token service* (`auth.service`; the signatures exist since S0-006, and AC5 fixes their semantics):
```python
async def issue_token(db, *, purpose: TokenPurpose, email: str, user_id: UUID | None, ttl: timedelta,
                      scope: str | None = None, scope_data: Mapping[str, Any] | None = None) -> str
async def consume_token(db, *, token: str, purpose: TokenPurpose, scope: str | None = None) -> AuthTokenRecord
```
- A token is consumed only if **purpose and scope both match** (`scope IS NOT DISTINCT FROM :scope`). A mismatch raises `TokenInvalidError` and the token is **not** consumed.
- `scope_data` carries non-secret context.
- **How portals extend this later:** a portal ticket adds a purpose (for example `portal_access` with scope `"portal"` or `"sub"` and `scope_data {contact_id, project_id, organization_id}`) and its own consume endpoint. No schema change is needed.
- `user_id` can be null, for contacts who aren't users yet.

*Magic sign-in services:*
```python
async def request_sign_in_link(db, rl, *, email: str, redirect: str | None, ip: str | None) -> None
async def send_sign_in_link(db, sender, *, email: str, redirect: str) -> None                 # job handler
async def sign_in_with_link(db, *, token: str, ip, user_agent) -> tuple[IssuedSession, str]   # (session, redirect)
```
- **Requesting a link:**
  - Normalize the email.
  - `hit("magic_email", email, 900)`; a result above 5 raises `RateLimitedError` (429) with **no enqueue, so no email** (AC4).
  - `hit("magic_ip", ip, 900)`; a result above 20 raises 429.
  - Otherwise **always** `enqueue("auth.send_sign_in_link", {email, redirect: safe_redirect(redirect)})` and return 202. The response and code path are identical whether or not the email exists (AC1).
- **The job:**
  - Look up the user. If there's none, do nothing.
  - Otherwise call `issue_token(purpose=sign_in, user_id, email, ttl=MAGIC_LINK_TTL_MINUTES, scope=None, scope_data={"redirect": redirect})` and send the `sign_in_link` email with the link `{APP_BASE_URL}/auth/magic#token=<token>`.
  - The token travels in the fragment and is never in the QStash payload. The redirect is stored server-side, so it can't be tampered with.
- **Consuming a link** (AC2): only `POST /magic-link/consume`, which the landing page calls **only when the user presses Continue**. The emailed URL points at the static SPA route, and the token sits in the fragment, so opening the link (by a person or a mail scanner) never reaches the API and never consumes anything. No GET endpoint touches link tokens.
  - `consume_token(purpose=sign_in)`.
  - The user must still exist with the same email; otherwise `token_invalid`.
  - Set `email_verified_at` if null (inbox control is proven).
  - `create_session(method=magic_link)`, audit `auth.sign_in.succeeded {method: "magic_link"}`.
  - Return `scope_data["redirect"]`, passed through `safe_redirect`.

*Dev login* (`app/modules/auth/dev_router.py`, `tags=["auth"]`):
- **Mounting:** it's mounted **only when `app_env == "local"`**, like S0-004's dev router, but **included in the OpenAPI schema**.
  - `make gen-api` and `check-api` both run against the local stack, so the generated client is stable whether `DEV_LOGIN` is on or off.
  - The test app (`APP_ENV=test`) never contains these routes, matching S0-010's registry assumption.
  - Deployed environments never contain them.
- **Handler guard:** each handler re-checks `settings.dev_login and settings.app_env == "local"` and otherwise raises `NotFoundError`. So with `DEV_LOGIN` unset, the endpoints return 404 (AC8). This is defense in depth on top of the startup refusal.

| Method and path | Request | Response |
|---|---|---|
| `GET /api/v1/auth/dev-login/users` | — | `list[DevLoginUser{user_id, email, name, organizations: list[str]}]` (up to 50, ordered by email); 404 when disabled |
| `POST /api/v1/auth/dev-login` | `{user_id}` | 200 `MeResponse` + cookies; 404 when disabled or the user is unknown. `create_session(method=dev_login)`; audit `auth.dev_login` with `metadata {"dev_login": true}` (AC9) |

*Other endpoints* (`tags=["auth"]`, CSRF-checked, public; registered in S0-010 `GLOBAL_ROUTES`):

| Method and path | Request | Response |
|---|---|---|
| `POST /api/v1/auth/magic-link` | `MagicLinkRequest{email: EmailStr, redirect: str \| None}` | 202 `AcceptedResponse`; 429 |
| `POST /api/v1/auth/magic-link/consume` | `{token}` | 200 `MagicLinkSignInResponse{me: MeResponse, redirect: str}` + cookies; 400 `token_used`, `token_expired` or `token_invalid` |
| `GET /api/v1/auth/config` | — | `dev_login` = `settings.dev_login and app_env == "local"`. If S0-009 lands before S0-008, this ticket creates the endpoint with `providers: []` |

*Seed* (`backend/app/seed.py`; `python -m app.seed`; `make seed` replaces the stub):
- `main()` refuses unless `APP_ENV=local`.
- `async run_seed(db) -> SeedResult` is idempotent: it skips emails that already exist. It uses services only (`auth.service.create_user`, `orgs.service.create_organization`, `orgs.service.system_add_member`).
- Shared password: `local-password-1`, documented in the README.
- Addresses use `example.com`, because email-validator rejects the special-use `.test` and `.local` domains.

| Email | Organization | Role |
|---|---|---|
| `owner.acme@example.com` | Acme Builders | owner |
| `pm.acme@example.com` | Acme Builders | project_manager |
| `field.acme@example.com` | Acme Builders | field |
| `owner.beta@example.com` | Beta Remodeling | owner |

All four are email-verified. Two organizations give S0-010 and manual testing a cross-tenant pair.

*Email template:* `sign_in_link` (text and HTML; "This link expires in N minutes and works once").

**Frontend (routes, screens, components, API calls):**
- **`_auth/sign-in-link.tsx`** (`/sign-in-link`, search `{ redirect?, email? }`): an email form calling `POST /magic-link` with the redirect.
  - Success: "Check your email for a sign-in link."
  - 429: "Too many requests. Try again in N minutes."
  - The sign-in page links here ("Email me a sign-in link") and passes its `redirect` along.
- **`routes/auth.magic.tsx`** (`/auth/magic`): uses `AuthLayout`, but deliberately **not** under `_auth`'s signed-in redirect, because a signed-in user may open a link for another account.
  - On load: read `#token` into component state and strip the fragment with `history.replaceState`. **Make no API call on load.**
  - States:
    - `ready`: heading "Sign in to Builders", a full-width 44 px **Continue** button. No token in the fragment: show "Open the link from your email again." plus **Email me a new link** instead.
    - `pending` (after Continue): button disabled with a spinner (`role="status"`). Disabling the button is the double-submit guard.
    - success: set `me`, then `navigate(safeRedirect(redirect))`.
    - errors, shown in place of the Continue button (AC6): `token_used` ("This link was already used."), `token_expired` ("This link has expired."), `token_invalid` ("This link isn't valid."). Each has an **Email me a new link** button to `/sign-in-link`.
  - There's no non-consuming "check" endpoint. Expired or used links are reported when Continue is pressed, which AC6 allows. This avoids a second token-probing endpoint.
  - Reloading the page after the fragment is stripped shows the "open the link again" state. Opening the email link again restores the token, and the link still works until Continue succeeds (AC2).
  - This route is reusable as-is by the client and sub portals, which pass `/portal/...` or `/sub/...` redirects.
- **`DevLoginPanel`** on the sign-in page:
  - Renders only when `authConfig.dev_login` is true.
  - Lists users from `GET /dev-login/users` (name, email, organizations), one 44 px button each. A click calls `POST /dev-login`, sets `me` and navigates to the redirect.
  - Clearly labelled "Local development only".
- **Mobile (375 px):** single column, full-width buttons.

**Security and tenancy:**
- **Link tokens:** 256-bit random, stored only as an HMAC hash, consumed atomically and only by the Continue POST (CSRF-checked), expiring after 30 minutes, carried in the fragment, never in QStash payloads. Purpose and scope are enforced.
- **Requests:** identical responses and code paths for known and unknown emails; rate limits per email and per IP; redirects limited to `safe_redirect` paths.
- **Dev login** has three guards: startup refusal outside local, routes mounted only in local, and a handler check of the flag. It's audited. The seed refuses to run outside local.
- **Tenancy:** these are person-level tokens, not organization data.

**Tests to write (mapped to ACs):** backend files go under `backend/tests/auth/` unless another path is given.

| AC | Tests |
|---|---|
| AC1 | `test_magic_link.py::test_request_identical_for_known_and_unknown` (same status and body; the outbox holds exactly one email, for the known user, containing `/auth/magic#token=`) |
| AC2 | `::test_consume_signs_in_and_returns_redirect` (cookies set; redirect equals the requested path; an unsafe redirect becomes `/`); `::test_second_use_returns_token_used`; `::test_issued_link_stays_unconsumed_until_consume` (after the job sends the email, the `auth_tokens` row has `consumed_at IS NULL` and no `auth_sessions` row exists; consume then succeeds); FE `MagicLanding.test.tsx`: (a) rendering with `#token=…` makes **no** API request (fetch mock not called) and shows Continue; (b) unmounting and rendering again with the same token, then pressing Continue, calls `consume` exactly once and navigates to the redirect; (c) a double click sends one request; (d) the `token_used` response shows "already used" and the request-new-link button |
| AC3 | `::test_expired_link` (TTL setting overridden, or issued with a past expiry; `token_expired`, no session); `::test_tampered_link` (one character changed gives `token_invalid`, no `auth_sessions` row); `::test_token_stored_only_as_hash` (the row's `token_hash` equals the HMAC of the emailed token; the plaintext appears in no column); `tests/core/test_settings.py::test_magic_link_ttl_configurable` |
| AC4 | `::test_sixth_request_429_and_no_email` (5 requests give 202; the 6th gives 429; the outbox holds 5) |
| AC5 | `test_tokens.py::test_purpose_mismatch_rejected_and_not_consumed` (an `email_verify` token consumed as `sign_in` gives `token_invalid`, then still works with the right purpose); `::test_scope_mismatch_rejected` |
| AC6 | FE `SignInLinkPage.test.tsx` (loading, success, 429); `MagicLanding.test.tsx` states: ready (Continue shown), pending, `token_expired` and `token_used` (Continue hidden, request-new-link shown), missing token; manual 375 px check of both screens recorded |
| AC7 | `test_dev_login.py::test_list_and_login_when_enabled` (`create_app(Settings(app_env="local", dev_login=True, …))`; the list includes seeded users; the POST sets cookies); `tests/test_seed.py::test_seed_creates_two_orgs_idempotently` (call `run_seed` twice; four users, two organizations, roles as in the table); FE `DevLoginPanel.test.tsx` |
| AC8 | `tests/core/test_settings.py::test_dev_login_refused_outside_local` (parametrized over `test`, `preview`, `staging` and `production`; `SettingsError` mentions `DEV_LOGIN`); `test_dev_login.py::test_disabled_returns_404` (local app, flag false, both endpoints 404); `::test_routes_absent_outside_local` (the test app has no `/dev-login` routes); FE: panel hidden when `dev_login` is false |
| AC9 | `test_dev_login.py::test_dev_login_audited` (`action == "auth.dev_login"`, `metadata.dev_login is True`) |

**Risks / open questions:**
- **Email link scanners:** resolved by the Continue button (AC2). A scanner that renders JavaScript and also clicks buttons could still consume a link. That's rare and accepted; the user just requests a new one.
- **Magic links work on any device** (they aren't bound to the requesting browser). That's intended for portals, but anyone who can read the inbox can sign in. This is the standard trade-off for magic links.
- **Portal open question:** whether portal contacts become `users` or stay contact-scoped. The token table supports both (`user_id` nullable, `scope_data`).

**Work split and order:**
1. backend-dev: settings and validator; `sign_in` purpose and services; job; template; endpoints; dev router (local-only mount); `/auth/config` field; `app/seed.py` and the `make seed` target; README seed credentials; tests.
2. frontend-dev: `make gen-api`; request-link and landing routes; `DevLoginPanel`; tests.

---

## Build notes
*(backend-dev, step 1: backend only; the frontend half is still open)*

**What changed**
- `backend/app/core/config.py`: `magic_link_ttl_minutes` (`MAGIC_LINK_TTL_MINUTES`, default 30, bounded 1 to 1440) and `dev_login` (`DEV_LOGIN`, default `False`; an empty value means false). A `model_validator(mode="after")` rejects `dev_login` unless `app_env == "local"` with "DEV_LOGIN=true is only allowed when APP_ENV=local"; `load_settings()` turns it into `SettingsError`, so Uvicorn and Vercel refuse to start. New property `dev_login_enabled` (flag **and** local), used by every guard.
- `backend/app/modules/auth/models.py`: `TokenPurpose.SIGN_IN = "sign_in"`. No migration (`alembic check`: no new operations).
- `backend/app/modules/auth/service.py`:
  - `issue_token`/`consume_token` were already purpose- and scope-aware since S0-006 (`scope IS NOT DISTINCT FROM :scope`, mismatch gives `token_invalid` and nothing is consumed); AC5 is now tested.
  - `request_sign_in_link(db, rl, jobs, *, email, redirect, ip)`: normalizes the email, `hit("magic_email")` > 5 gives 429, then `hit("magic_ip")` > 20 gives 429, otherwise always enqueues `auth.send_sign_in_link {email, redirect: safe_redirect(redirect)}`. No DB lookup on the request path.
  - `send_sign_in_link(db, sender, settings, *, email, redirect)` (job body): unknown email does nothing; otherwise `issue_token(purpose=sign_in, scope=None, scope_data={"redirect": ...}, ttl=MAGIC_LINK_TTL_MINUTES)` and the `sign_in_link` email with `{APP_BASE_URL}/auth/magic#token=<token>`.
  - `sign_in_with_link(db, settings, *, token, ip, user_agent) -> (IssuedSession, redirect)`: atomic consume, user must exist with the same email (else `token_invalid`), sets `email_verified_at` if null, `create_session(method=magic_link)`, audit `auth.sign_in.succeeded {method: "magic_link"}`, returns the stored redirect through `safe_redirect`.
  - `list_dev_login_users` (50, ordered by email, with organization names) and `dev_login` (404 unless `dev_login_enabled`, 404 for unknown user, `create_session(method=dev_login)`, audit `auth.dev_login` with `metadata {"dev_login": true, "method": "dev_login"}`).
  - `find_user_by_email(db, *, email) -> UserOut | None` (public, for the seed; never exposed to anonymous callers).
- `backend/app/jobs/auth.py` + `registry.py`: `SignInLinkPayload {email, redirect}` (no token) and the `auth.send_sign_in_link` job.
- `backend/app/templates/email/sign_in_link.{subject,txt,html}.j2`: "Your sign-in link"; "This link expires in N minutes and works once."
- `backend/app/modules/auth/router.py`: `POST /api/v1/auth/magic-link` (202 `AcceptedResponse`, 429), `POST /api/v1/auth/magic-link/consume` (200 `MagicLinkSignInResponse{me, redirect}` + session cookies; 400 `token_used`/`token_expired`/`token_invalid`), `GET /api/v1/auth/config` (`AuthConfigResponse{providers: [], dev_login}`). All under the CSRF-checked `/api/v1`. No GET route touches link tokens.
- `backend/app/modules/auth/dev_router.py` (new, `tags=["auth"]`, in the OpenAPI schema): `GET /api/v1/auth/dev-login/users`, `POST /api/v1/auth/dev-login`. `app/main.py` includes it in the CSRF-checked v1 router **only when `app_env == "local"`**.
- `backend/app/modules/auth/schemas.py`: `MagicLinkRequest`, `MagicLinkConsumeRequest` (token `repr=False`, max 200), `MagicLinkSignInResponse`, `DevLoginUser`, `DevLoginRequest`, `AuthConfigResponse`.
- `backend/app/seed.py` (new): `run_seed(db, settings) -> SeedResult`, idempotent (existing users, organizations and memberships are skipped), services only (`auth.create_user`, `auth.find_user_by_email`, `orgs.create_organization`, `orgs.list_memberships`, `orgs.system_add_member`). `main()` refuses unless `APP_ENV=local` (exit 2). The four users and two organizations from the design; shared password `local-password-1`; all email-verified.
- `Makefile`: `make seed` runs `docker compose run --rm api python -m app.seed`. `README.md`: "Seed data (local only)" section with the credentials table, password and DEV_LOGIN notes. `.env.example`: `DEV_LOGIN=true` (local default, with the refusal explained) and a commented `MAGIC_LINK_TTL_MINUTES`.
- `backend/tests/conftest.py`: forces `DEV_LOGIN=false` and `MAGIC_LINK_TTL_MINUTES=30` for the test process, because `.env` now enables DEV_LOGIN and the tests run with `APP_ENV=test` (which would otherwise refuse to start). `tests/test_settings.py`'s `clean_env` also clears both variables.

**Deviations**
- `request_sign_in_link` and `send_sign_in_link` also take `jobs` and `settings` respectively (the design's signatures omitted them), matching the S0-006 password-reset functions.
- Settings tests live in the existing `backend/tests/test_settings.py` (there is no `tests/core/test_settings.py`; adding one would duplicate the `clean_env` fixture).
- Sign-in links are **not superseded** by newer ones (unlike password reset): superseding marks older rows consumed, so opening an older email would wrongly say "already used". Each link still works once and expires; covered by `test_older_links_stay_valid_after_requesting_another`.
- `/auth/config` is created here with `providers: []` because S0-008 is being built in parallel. Merge note: S0-008 defines the same `AuthConfigResponse{providers, dev_login}` shape; keep S0-008's `providers` value and this ticket's `dev_login=settings.dev_login_enabled`. Both tickets add settings and `.env.example` lines in separate blocks.
- A `SettingsError` from the model validator is labelled `SETTINGS (Value error, DEV_LOGIN=true is only allowed when APP_ENV=local)`; it names `DEV_LOGIN` in the message (the loader labels model-level errors generically). If other variables are also invalid, pydantic reports those first, and startup is still refused.

**For frontend-dev** (operation IDs from the local OpenAPI; `make gen-api` against the local stack picks up the dev-login routes whether `DEV_LOGIN` is on or off):
- `auth_request_magic_link`: `POST /api/v1/auth/magic-link` `{email, redirect?}` → 202 `{status: "accepted"}`; 429 `rate_limited` with `Retry-After` seconds; 422 for an invalid email or a redirect over 2000 characters.
- `auth_consume_magic_link`: `POST /api/v1/auth/magic-link/consume` `{token}` → 200 `{me: MeResponse, redirect: string}` + cookies (the CSRF cookie rotates); 400 with `error.code` `token_used` | `token_expired` | `token_invalid`.
- `auth_get_config`: `GET /api/v1/auth/config` → `{providers: ("google"|"apple")[], dev_login: boolean}`.
- `auth_list_dev_login_users`: `GET /api/v1/auth/dev-login/users` → `DevLoginUser[] {user_id, email, name, organizations: string[]}`; 404 when disabled.
- `auth_dev_login`: `POST /api/v1/auth/dev-login` `{user_id}` → 200 `MeResponse` + cookies; 404 when disabled or unknown user.
- Email link format: `{APP_BASE_URL}/auth/magic#token=<token>`.

**Pre-review checklist**
- Races: consume is one atomic `UPDATE … WHERE consumed_at IS NULL AND expires_at > now() RETURNING` (`test_concurrent_consumes_sign_in_once`: 5 parallel consumes on committed rows, exactly one session). Rate limits use atomic `INCR` before enqueueing (`test_parallel_requests_send_at_most_five`: 30 parallel requests, 5 enqueued).
- Secrets: tokens are 256-bit `secrets` values stored only as HMAC hashes (`test_token_stored_only_as_hash`); the token is in the URL fragment, never in the job payload (`test_job_payload_carries_no_token_and_a_safe_redirect`), audit metadata or logs; request schemas use `repr=False`; Sentry already scrubs `token` and drops request bodies.
- Input edge cases: empty, overlong, wrong-type, non-ASCII-digit and NUL tokens, invalid or overlong emails, `1e309`, overlong or non-string redirects, and malformed `user_id` values all give 4xx through the real routes.
- Tenancy: n/a. These are person-level tokens on the existing global `auth_tokens` table; no new tables.
- Money: n/a.
- Errors: every failure is a non-2xx in the standard envelope (400 token codes, 404, 422, 429, 403 CSRF).
- AuthZ: magic-link endpoints are public by design and CSRF-checked (403 tests); dev-login has three guards (startup refusal, local-only mount, handler check) with 404 and route-absence tests.
- Secret comparisons: token lookup is by keyed hash equality in the database (no plaintext comparison); nothing new compares secrets in Python.
- No enumeration: identical 202 body, no cookies and the same code path for known and unknown emails; unknown emails are rate-limited the same way.

*(frontend-dev, step 2: frontend)*

**What changed** (all under `frontend/`)
- `src/api/schema.d.ts`: regenerated with `npm run gen:api` against the local stack (adds the magic-link, config and dev-login operations); `src/routeTree.gen.ts` regenerated by the router plugin.
- `src/features/auth/authConfig.ts` (new): `authConfigQuery` for `GET /auth/config` (key `["auth","config"]`, 5 min stale, no retry).
- `src/features/auth/magicLink.ts` (new): `useRequestMagicLink`, `useConsumeMagicLink`, `useDevLoginUsers`, `useDevLogin` and `adoptSession(queryClient, me)`. `adoptSession` sets `me`; if a **different** user was signed in in this tab (the magic page is open to signed-in visitors), it first clears the picked company and every cached query, so nothing of the previous account survives. Redirects are passed through `safeRedirect` before they are sent.
- `src/features/auth/SignInLinkForm.tsx` + `src/routes/_auth/sign-in-link.tsx` (new, `/sign-in-link`, search `{redirect?, email?}`): RHF + Zod email form (`signInLinkSchema` added to `schemas.ts`, same messages as the other auth forms). Success: "Check your email for a sign-in link." plus neutral "If an account exists…" text (role `status`), "Send another link" and "Back to sign in". 429: "Too many requests. Try again in N minutes." (from `Retry-After`). 422 email errors map to "Enter a valid email address."; anything else is the generic message. No signed-in redirect on this route (like verify/reset).
- `src/features/auth/MagicLinkLanding.tsx` + `src/routes/auth.magic.tsx` (new, `/auth/magic`, in `AuthLayout`, outside `_auth`): the token comes from the existing `useFragmentToken` (read, then stripped with `history.replaceState`); **no API call on load**. States: ready (heading, full-width 44 px Continue), pending (disabled, spinner, `role="status"` "Signing you in…", kept until the navigation replaces the page), `token_used`/`token_expired`/`token_invalid` (existing `tokenErrorMessage` text, Continue removed, "Email me a new link" button to `/sign-in-link`), missing token ("Open the link from your email again." + new-link button), and other failures (generic message, Continue kept so the still-unused link can be retried). Double submit is guarded by a ref as well as the disabled button. Success: `adoptSession`, then `router.navigate({ href: safeRedirect(redirect), replace: true })`, so the S0-007 guards on the target decide onboarding / company picker.
- `src/features/auth/DevLoginPanel.tsx` (new): renders nothing unless `authConfig.dev_login === true` (a failed config request also hides it). A `region` "Log in as…" card, "Local development only.", one full-width `min-h-11` button per user (name, email, organizations); loading, empty ("Run `make seed`") and error-with-retry states. One click calls `POST /dev-login`, adopts the session and runs the sign-in page's existing `goAfterAuth(redirect)`. 404 shows "That user is no longer available, or dev login is turned off."
- `src/routes/_auth/sign-in.tsx`: renders `<DevLoginPanel>` under `<SignInForm>` (wrapped in a `flex-col gap-4` div). `src/features/auth/SignInForm.tsx`: one added link, "Email me a sign-in link" (to `/sign-in-link`, redirect passed along). These are the only sign-in-page edits, to keep the S0-008 merge small.
- `src/api/client.ts`: `/auth/magic-link`, `/auth/magic-link/consume` and `/auth/dev-login` added to the no-refresh list (a 401 from the auth flow itself never triggers refresh-and-retry, so the single-use consume POST is never replayed).

**Deviations**
- Heading "Sign in to HomeBoard" instead of "Sign in to Builders", matching the product name in `AuthLayout`.
- The sign-in-link success text keeps the design's sentence and adds the neutral "If an account exists…" line, and the TTL is not hard-coded in the UI ("It works once and expires soon"), because `MAGIC_LINK_TTL_MINUTES` is configurable.
- 375 px: layout is single column with full-width 44 px buttons (asserted by class in tests), but **not checked in a real browser** in this session (no browser tool available).

**Merge notes for S0-008** (parallel): S0-008 will also read `GET /auth/config` for `providers`; reuse `authConfigQuery` from `features/auth/authConfig.ts` (or keep one of the two if S0-008 adds its own with the same key). `schema.d.ts` must be regenerated after both merge, never hand-merged. `client.ts` no-refresh list and `_auth/sign-in.tsx` are the likely textual conflicts; both are additive.

**Review 1 advisories (backend, 2026-12-12):** A1: magic-link and password-reset requests now check the per-IP limit before charging the per-email counter (`service.py`). A2: `reset_password` marks the user's unconsumed `sign_in` tokens consumed (`_void_sign_in_links`). A6: `POST /auth/magic-link/consume` has a per-IP limit of 30 per 15 min (`limit_sign_in_link_consume`, checked before the token is touched; 429 in the standard envelope with `Retry-After`; 429 added to the OpenAPI responses). Tests: `test_magic_link.py::test_limited_ip_does_not_charge_email_quota`, `::test_consume_per_ip_limit_is_429_and_spends_nothing`, `test_password_reset.py::test_limited_ip_does_not_charge_email_quota`, `::test_reset_voids_outstanding_sign_in_links`. Docker: ruff check and format --check clean, mypy clean (46 files), pytest 431 passed.

## Test evidence
*(backend-dev)*

Commands, all run in Docker from the worktree (`COMPOSE_PROJECT_NAME=hb-s0009`):
- `docker compose run --rm api ruff check .`: All checks passed.
- `docker compose run --rm api ruff format --check .`: 104 files already formatted.
- `docker compose run --rm api mypy app`: Success, no issues found in 46 source files.
- `docker compose run --rm api pytest`: **422 passed**, 0 failed (2 existing Sentry deprecation warnings). 71 tests are new: `tests/auth/test_magic_link.py` 39, `tests/auth/test_dev_login.py` 16, `tests/auth/test_tokens.py` 2, `tests/test_seed.py` 3, `tests/test_settings.py` +11.
- `docker compose run --rm api alembic upgrade head`, then `alembic check`: "No new upgrade operations detected" (no migration in this ticket).
- Manual, local stack: `python -m app.seed` twice (4 users, 2 organizations, 2 extra memberships; then 0/0/0). With `APP_ENV=production DEV_LOGIN=true` (valid secret and IP header), `import app.main` fails with the DEV_LOGIN `SettingsError`. `APP_ENV=staging python -m app.seed` exits 2. Through QStash and Mailpit: `POST /magic-link` for `owner.acme@example.com` gave 202; the "Your sign-in link" email arrived with `/auth/magic#token=` and "expires in 30 minutes"; consume gave 200 with `me`; a second consume gave 400 `token_used`. `GET /auth/config` gave `{"providers":[],"dev_login":false}`, and `GET /auth/dev-login/users` gave 404 with `DEV_LOGIN` unset; the local OpenAPI lists both dev-login paths.

| AC | Backend tests |
|---|---|
| AC1 | `test_magic_link.py::test_request_identical_for_known_and_unknown`, `::test_request_normalizes_email`, `::test_job_payload_carries_no_token_and_a_safe_redirect` |
| AC2 | `::test_consume_signs_in_and_returns_redirect`, `::test_unsafe_redirect_becomes_root` (4 cases), `::test_missing_redirect_becomes_root`, `::test_second_use_returns_token_used`, `::test_issued_link_stays_unconsumed_until_consume`, `::test_no_get_route_touches_link_tokens`, `::test_older_links_stay_valid_after_requesting_another`, `::test_consume_verifies_the_email`, `::test_link_for_changed_address_is_invalid`, `::test_consume_requires_csrf`, `::test_concurrent_consumes_sign_in_once` |
| AC3 | `::test_expired_link`, `::test_link_expires_after_configured_ttl`, `::test_tampered_link`, `::test_password_reset_token_rejected_at_magic_consume`, `::test_token_stored_only_as_hash`, `::test_consume_bad_input_is_4xx`, `tests/test_settings.py::test_magic_link_ttl_configurable` |
| AC4 | `::test_sixth_request_429_and_no_email`, `::test_unknown_email_is_limited_the_same_way`, `::test_per_ip_limit`, `::test_parallel_requests_send_at_most_five`, `::test_request_bad_input_is_422` |
| AC5 | `test_tokens.py::test_purpose_mismatch_rejected_and_not_consumed`, `::test_scope_mismatch_rejected` |
| AC6 | frontend (open) |
| AC7 | `test_dev_login.py::test_list_and_login_when_enabled`, `::test_list_is_capped_at_fifty`, `::test_unknown_user_404`, `::test_bad_user_id_is_422`, `::test_dev_login_requires_csrf`, `::test_local_openapi_includes_dev_login_whether_on_or_off`, `tests/test_seed.py::test_seed_creates_two_orgs_idempotently`, `::test_seeded_users_sign_in_with_the_documented_password`, `::test_main_refuses_outside_local`; `test_magic_link.py::test_auth_config_reports_dev_login_off_in_test` |
| AC8 | `tests/test_settings.py::test_dev_login_refused_outside_local` (test, preview, staging, production), `::test_dev_login_allowed_locally`, `::test_dev_login_defaults_off`, `::test_dev_login_enabled_needs_local_even_if_validation_is_bypassed`; `test_dev_login.py::test_disabled_returns_404`, `::test_routes_absent_outside_local` (4 environments, flag forced on), `::test_routes_absent_from_test_app` |
| AC9 | `test_dev_login.py::test_dev_login_audited` |

*(frontend-dev)*

Commands, all run in Docker from the worktree (`COMPOSE_PROJECT_NAME=hb-s0009`):
- `docker compose run --rm web npm run gen:api` against the running local `api`: wrote `src/api/schema.d.ts` (additions only).
- `docker compose run --rm web npm run check:api`: "API client is up to date".
- `docker compose run --rm web npm run lint`: clean (`--max-warnings=0`). `npm run format:check`: all files formatted.
- `docker compose run --rm web npm run typecheck`: clean.
- `docker compose run --rm web npm test`: **24 files, 175 tests passed**. 29 tests are new (`MagicLanding.test.tsx` 13, `SignInLinkPage.test.tsx` 9, `DevLoginPanel.test.tsx` 7) and 2 cases were added to `client.refresh.test.ts` (no refresh after a 401 from consume or dev-login). The pre-existing `SystemStatusCard.test.tsx > shows Connected and the API version on 200` timed out in about 3 of 7 full-suite runs (default 1 s `findByText` while the lazy route chunk loads under parallel load); that one `findByText` now has a 5000 ms timeout, with the assertion unchanged. After the fix, 3 consecutive full runs passed 175/175.
- Not checked in a real browser at 375 px (no browser tool in this session); layout classes are asserted in the tests.

| AC | Frontend tests |
|---|---|
| AC1 | `SignInLinkPage.test.tsx`: `sends the email and the redirect, then shows the neutral confirmation`, `omits the redirect when there is none and never sends an off-site one` |
| AC2 | `MagicLanding.test.tsx`: `(a) makes no API request on load, strips the token and shows Continue`, `(b) reopening the link after leaving the page still works, and consumes once`, `(c) a double click sends one request`, `(d) token_used …` (also `token_expired`, `token_invalid`), `falls back to / when the server's redirect is not a same-site path`, `lets the S0-007 guard route a user without a company to onboarding`, `works for a visitor signed in as someone else, dropping that user's cached data`; `client.refresh.test.ts`: `never refreshes after a 401 from POST /api/v1/auth/magic-link/consume` |
| AC4 (UI) | `SignInLinkPage.test.tsx`: `shows the wait time on 429 (AC4)` |
| AC6 | `SignInLinkPage.test.tsx`: loading (`shows the loading state while the request is pending`), success, 429, validation, friendly 422, empty-body 5xx is an error, `is linked from the sign-in page with the redirect passed along`, prefilled email; `MagicLanding.test.tsx`: ready, pending (in `(c)`), `token_expired`/`token_used`/`token_invalid` (Continue hidden, new-link shown), `missing token …`, `a server error keeps Continue …`, `an empty 200 body is an error, not a sign-in`, `uses a full-width 44px Continue button (375px layout)` |
| AC7 | `DevLoginPanel.test.tsx`: `lists the seeded users when enabled, labelled local-only, with 44px buttons`, `signs in with one click and lands on the redirect`, `shows the loading, empty and error states of the user list`, `shows an error with a retry when the list fails`, `shows plain wording when the login is refused (404) and stays signed out` |
| AC8 (UI) | `DevLoginPanel.test.tsx`: `is hidden and never lists users when dev_login is false`, `is hidden when the config request fails, and sign-in still works` |

- Flaky run (A3 fix): load-sensitive under parallel stacks (1 failure in 4 local runs); to be judged on CI. The first full `npm test` run had 9 failed tests across 9 files (171 passed of 180); the later 3 runs were all green (180 of 180). The exact names (file > test) were NOT recovered: only the tail of that output was captured. Known: `src/features/orgs/builderGuard.test.tsx` (`findByRole("heading", { name: "Create your company" })`, empty body rendered). The other 8 are unknown.

*(frontend-dev, load-flake fix)*

- **Failures seen:** in one of three full `npx vitest run` passes, 13 tests failed with an empty `<body><div /></body>` or a `findBy` timeout:
  1. `src/authGuard.test.tsx > route guard (AC12) > redirects an anonymous visit to /sign-in with the original URL, then returns after sign-in`
  2. `src/routes.test.tsx > route trees (AC2) > renders the builder shell at /`
  3. `src/features/orgs/CreateCompanyForm.test.tsx > asks for the company name only: no trade, logo, markup or tax fields`
  4. `src/features/orgs/OrgSwitcher.test.tsx > switching calls activate, clears ['org'] queries, stores the ID and shows the new company`
  5. `src/features/orgs/builderGuard.test.tsx > sends a signed-in user with no memberships to Create your company`
  6. `src/features/auth/DevLoginPanel.test.tsx > is hidden and never lists users when dev_login is false`
  7. `src/features/auth/EmailVerificationBanner.test.tsx > is hidden for a verified user`
  8. `src/features/auth/MagicLanding.test.tsx > (a) makes no API request on load, strips the token and shows Continue`
  9. `src/features/auth/SignInLinkPage.test.tsx > sends the email and the redirect, then shows the neutral confirmation`
  10. `src/features/auth/forms.test.tsx > SignInForm (AC12) > shows client validation errors linked with aria-describedby`
  11. and 12. `src/features/auth/sessionExpired.test.tsx`: both real session-expired handler tests
  13. `src/components/layout/BuilderShell.test.tsx > opens the nav sheet from an accessibly named menu button`
- **Reproduced:** 3 concurrent full runs on the old config gave 20, 23 and 23 failures out of 180. Each was the first test (or first few tests) of a file that renders a route, with an empty body.
- **Cause:** `tanstackRouter({ autoCodeSplitting: true })` turns every route component into a lazy `?tsr-split=component` import. Vitest isolates each test file, so the first render in every file waited for Vite to transform and evaluate the route chunk and its dependency tree (forms, Radix, zod) *inside* the test, within testing-library's 1 s `findBy` budget. With no load, these first tests already took 0.9 to 1.8 s while later tests took about 0.3 s. Under CPU load they passed the 1 s budget. Later tests in the same file then failed too, because the chunk was still loading.
- **Fix:**
  - `frontend/vite.config.ts`: `autoCodeSplitting: mode !== "test"`. Route components are imported eagerly under Vitest, so they load while the file is collected, before any test timer starts. Dev and production builds still code-split.
  - `testTimeout: 15_000` (Vitest's per-test limit, previously 5 s). Under load, multi-step user-event tests reached 4.8 s. testing-library's `asyncUtilTimeout` stays at the default 1 s.
  - `SystemStatusCard.test.tsx`: removed the earlier `{ timeout: 5000 }` workaround. The test now waits for the "System status" heading (the route has rendered) before waiting for "Connected" (the data has loaded). Every other "is hidden" or absence assertion in the suite already waits for a positive render signal first. No retries were added and no assertions were changed.
- **Evidence:** 5 rounds, each with 3 full `docker compose run --rm web npx vitest run` running at once (other worktrees' stacks were also running): **15 of 15 runs passed 180 of 180** (21 to 29 s per run; slowest single test 4.8 s). `npm run lint` and `npm run typecheck` are clean, and prettier passes on the changed files.
- **API client:** after backend-dev's change to `POST /auth/magic-link/consume`, `npm run gen:api` (with the local `api` running) updated `src/api/schema.d.ts`. The only change is the operation description ("More than 30 attempts per IP in 15 minutes give 429"); the 429 response was already in the generated responses. `npm run check:api`: "API client is up to date".

## Review
*(code-reviewer)*

**Round 1 (full review), 2026-12-12: APPROVE.** 0 blocking, 6 advisory. Full report: [`docs/reviews/S0-009-review-1.md`](../reviews/S0-009-review-1.md).
- Checked myself: backend pytest 427 passed, ruff and mypy clean; frontend 175 tests passed, lint and typecheck clean; live local probes of `/auth/config`, the dev-login 404 and CSRF 403s.
- Verified: atomic single-use consume under races, no enumeration on the request path, rate limits applied before enqueue, tokens kept out of payloads, logs and Sentry, the three DEV_LOGIN guards, the server-stored redirect re-checked by `safe_redirect` on both ends, CSRF on all new unsafe endpoints, and the seed's refusal outside local.
- Advisories worth tracking:
  - A1: check the IP limit before charging the per-email counter, which matters once portals rely on magic links.
  - A2: void outstanding `sign_in` links on password reset.
  - A3: tell other open tabs when the signed-in account changes.
  - A4: do the manual 375 px check before merge or in S0-010.

- Review advisory A3 (frontend): `bm.userId` in localStorage (features/auth/signedInUser.ts) is set on sign-in, magic-link, dev login and /me, cleared on sign-out and session expiry; `adoptSession` compares it as well as the cache and clears the active org and all queries on a different user; a `storage` listener reloads other tabs when it changes.

Orchestrator follow-up (2026-12-12): round 1 APPROVE (0 blocking). Applied: A1 (per-IP check before the per-email counter, magic link and password reset), A2 (password reset voids outstanding sign-in links), A3 (signed-in user id kept in `localStorage` and broadcast to other tabs), A6 (per-IP limit on consume). A5 checked: CI builds `.env` from `.env.example` with `APP_ENV=local`, and the tests force `DEV_LOGIN=false`, so nothing refuses to start. The load-sensitive frontend tests were fixed at the root (route chunks eager under Vitest, per-test timeout 15 s; 15/15 runs under parallel load), and the same fix is on main via S0-010. After rebasing onto S0-010, the five new routes were registered in `GLOBAL_ROUTES` (`backend/tests/tenancy/registry.py`). pytest 500 passed; web 25 files passed; `check:api` up to date.
