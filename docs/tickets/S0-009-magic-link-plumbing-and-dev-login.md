# S0-009: Magic-link plumbing and DEV_LOGIN shortcut

| Field | Value |
|---|---|
| Status | approved |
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
