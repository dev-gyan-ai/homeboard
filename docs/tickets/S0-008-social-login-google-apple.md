# S0-008: Sign in with Google (mock provider locally; Apple deferred)

| Field | Value |
|---|---|
| Status | in-review |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | M1 (sign-up part) |
| Size | M |
| Dependencies | S0-006, S0-007 |
| Branch | `ticket/S0-008-social-login-google-apple` |

---

## User story
**Scope change 2026-12-11 (human decision):** Apple sign-in is deferred to a later ticket. Sprint 0 ships Google only. The design stays provider-generic, so adding Apple later needs no schema change.

As a **builder**, I want **to sign up or sign in with my Google account**, so that **I can start in seconds without creating another password**.

## Context
Roadmap Phase 0 "Auth core" and exit criterion 3; tech-stack §4 (accounts keyed by the provider's stable `sub`, matched to existing accounts only by a provider-verified email, Apple name sent only on first sign-in) and §6 (mock-oidc stands in for both providers through issuer settings). Real Google works locally; real Apple works only on the fixed staging domain and needs S0-001 credentials. Real-provider verification on staging is completed in S0-011.

## Acceptance criteria
- [ ] AC1: The sign-in and sign-up screens show a "Continue with Google" button. With the local stack, it goes through the `mock-oidc` container, where the tester chooses an identity, and then return signed in.
- [ ] AC2: Given a new identity, when completing sign-in, then a user is created with the provider's name and verified email, a linked identity record keyed by provider and `sub` is stored, and the user lands on the "Create your company" screen from S0-007 (or the dashboard if they already have an organization).
- [ ] AC3: Given a returning identity (same `sub`), when signing in, then the same user is signed in even if the email in the provider's token has changed.
- [ ] AC4: Given a provider identity whose email is **verified** by the provider and matches an existing password account, then the identity is linked to that account. Given an email that is **not verified** by the provider, then no automatic link is made, and the user is asked to sign in with their existing method first. Tests cover both.
- ~~AC5: Apple edge cases: given a first sign-in where the name is provided, then it is saved. Given a later sign-in without a name, then the saved name is kept. A "Hide My Email" relay address is accepted as an ordinary email.~~ *Deferred with Apple.*
- [ ] AC6: Security: the login flow validates `state`, `nonce`, issuer, audience, expiry and signature of the identity token. A test with a wrong state, a replayed state, an expired token and a wrong audience each returns an error and creates no session.
- [ ] AC7: A user can link a second provider or a password from a signed-in account settings call (API only; a minimal screen is optional). A user's last remaining sign-in method cannot be removed.
- [ ] AC8: Provider issuer, client ID and secret come only from environment variables (`GOOGLE_OIDC_*`). Pointing to real providers requires no code change.
- [ ] AC9: Cancelled or failed provider sign-in returns the user to the sign-in screen with a friendly message.
- [ ] AC10: Audit-log entries are written for social sign-in and identity linking. Tenancy: identities and users are never exposed across organizations (the standard isolation test from S0-010 includes these endpoints where tenant-scoped).
- [ ] AC11: The Google button works at 375 px and follows Google's branding guidelines.

## Out of scope
- Real Google/Apple verification on staging (S0-011, needs S0-001). Apple works there because S0-011 (AC8a) exempts only the Apple callback path from Deployment Protection; this ticket must keep that callback path stable and documented.
- Client and sub portal social sign-in (a Phase 1 portal ticket).
- Multi-factor authentication.

---

## Technical approach
*(cto-architect)*

> **Scope change 2026-12-11:** build only the Google path. Everything Apple-specific below (the Apple client-secret JWT, the `form_post` callback parsing, the `SameSite=None` state cookie, saving the name on first sign-in, `APPLE_OIDC_*` settings and `APPLE_OIDC_REDIRECT_URI`, and Apple tests) is **deferred**. Keep the provider registry, `auth_identities` table and callback route generic (`/api/v1/auth/oidc/{provider}/callback`) so Apple can be added later without a migration. The mock-oidc setup and host-rewrite transport stay as designed.

This ticket builds on S0-006: sessions, cookies, `safe_redirect`, `RateLimiter.set_nx` and audit. Libraries follow **DR-0003 (accepted)**: authlib's `AsyncOAuth2Client` for the authorization URL and code exchange, and PyJWT for ID-token and Apple client-secret JWTs.

**Data / migrations:** one add-only migration, `…_auth_identities`.

| Table | Columns | Indexes | S0-010 |
|---|---|---|---|
| `auth_identities` | `id`, `user_id FK users ON DELETE CASCADE`, `provider varchar(20) NOT NULL CHECK (provider IN ('google','apple'))`, `subject varchar(255) NOT NULL`, `email varchar(320) NULL` (as last seen), `email_verified bool NOT NULL default false`, `created_at`, `last_used_at NULL` | `uq_auth_identities_provider_subject`, `ix (user_id)` | `GLOBAL_TABLES`: "person-level sign-in identity, not owned by an organization" |

**Backend (module, services, endpoints, permissions, jobs):**

*Settings* (all optional):
- `GOOGLE_OIDC_ISSUER`, `GOOGLE_OIDC_CLIENT_ID`, `GOOGLE_OIDC_CLIENT_SECRET`.
- `APPLE_OIDC_ISSUER`, `APPLE_OIDC_CLIENT_ID`, `APPLE_OIDC_CLIENT_SECRET` (a static secret, allowed only in `local`/`test`, for the mock), `APPLE_OIDC_TEAM_ID`, `APPLE_OIDC_KEY_ID`, `APPLE_OIDC_PRIVATE_KEY` (PEM; a literal `\n` is accepted), `APPLE_OIDC_RESPONSE_MODE` (`form_post` by default, or `query`), `APPLE_OIDC_REDIRECT_URI` (optional full override, set only on staging; S0-011 AC8a). If set, its scheme, host and path must equal `{APP_BASE_URL}/api/v1/auth/oidc/apple/callback`, with only the query string differing; otherwise it's a `SettingsError`.
- `MOCK_OIDC_INTERNAL_URL`.

Validation rules:
- A provider is **enabled only when both its `*_OIDC_ISSUER` and `*_OIDC_CLIENT_ID` are set**. When either is unset (as on previews, per S0-011), the provider is off and its button is hidden. **No OIDC variable is required in any environment.**
- Apple enabled outside `local`/`test` requires `TEAM_ID`, `KEY_ID` and `PRIVATE_KEY`. Google enabled requires a client secret.
- `MOCK_OIDC_INTERNAL_URL` set outside `local`/`test` is a `SettingsError`, so the app refuses to start.

*Provider client* (`app/modules/auth/oidc.py`):
```python
@dataclass(frozen=True)
class ProviderConfig:
    name: Literal["google", "apple"]; issuer: str; client_id: str; client_secret: str | None
    scopes: str; use_pkce: bool; response_mode: Literal["query", "form_post"]
def enabled_providers(settings) -> dict[str, ProviderConfig]
class OidcClient:                                   # one per provider, built around an injected httpx.AsyncClient
    async def metadata(self) -> ProviderMetadata    # discovery: {issuer}/.well-known/openid-configuration
    async def authorization_url(self, *, state, nonce, code_verifier: str | None, redirect_uri) -> str
    async def exchange_code(self, *, code, code_verifier: str | None, redirect_uri) -> str     # returns id_token
    async def jwks(self, *, refresh: bool = False) -> jwt.PyJWKSet
def validate_id_token(id_token: str, *, jwks, issuer, client_id, nonce, now, leeway_s=60) -> IdTokenClaims
class AppleClientSecret:                            # see below
    def get(self, now: datetime) -> str
```
- **Provider settings:**
  - Google: `scopes="openid email profile"`, PKCE S256, `query` response, `prompt=select_account`, `client_secret_post`.
  - Apple: `scopes="openid email name"`, no PKCE (Apple doesn't document support; `state`, `nonce` and the confidential client secret protect the flow), `form_post` response.
- **Caching:** discovery and JWKS are cached per issuer for 10 minutes in a module-level dict. This is a cache only; correctness never depends on it, so it's serverless-safe. An unknown `kid` triggers one forced refetch.
- **`validate_id_token`** (PyJWT):
  - allowed algorithms `RS256` and `ES256` only (`none` and HS* rejected);
  - `iss` equals the configured issuer **exactly**;
  - `aud` contains `client_id`, and `azp` equals `client_id` when present;
  - `exp` and `iat` checked with 60 s leeway;
  - `nonce` equals the transaction nonce; `sub` is non-empty.

  `email_verified` and `is_private_email` are normalized from a bool or the strings `"true"`/`"false"` (Apple sends strings).

*Workaround for the mock-oidc issuer mismatch:*
- **The problem:** mock-oauth2-server builds its issuer and every endpoint URL from the request's `Host` header (plus `X-Forwarded-Proto` and `X-Forwarded-Port`); this is its `proxyAwareUrl()`. The browser reaches it at `localhost:8090` and the backend at `mock-oidc:8080`, so the two sides would see different `iss` values.
- **The fix:** a custom transport, `BackchannelRewriteTransport(inner: httpx.AsyncBaseTransport, public_origin: str, internal_url: str)`, sits on the httpx client used by `OidcClient`, and therefore by authlib. It's installed only when `MOCK_OIDC_INTERNAL_URL` is set.
  - For any request whose origin equals the issuer's origin (`http://localhost:8090`), it rewrites scheme, host and port to `http://mock-oidc:8080` and sends `Host: localhost:8090`.
  - Every other request passes through untouched.
- **Result:**
  - discovery, the token response and the ID token's `iss` all read `http://localhost:8090/google` (or `/apple`), exactly matching `GOOGLE_OIDC_ISSUER` and `APPLE_OIDC_ISSUER`;
  - the `authorization_endpoint` handed to the browser is already on `localhost:8090`;
  - validation stays strict, with no special cases in the validator.
- **Guards:** the startup check above means production can never rewrite back-channel traffic. Add a `mock-oidc-issuer` line to `devtools/smoke.py` that fetches discovery through the rewrite and checks that `issuer` equals the configured variable.
- **Local identities:** with `interactiveLogin`, the tester types a username (used as `sub`) and claims. The README gives a snippet: `{"email":"jane@example.com","email_verified":true,"name":"Jane Builder"}`. Use `example.com` addresses: email-validator rejects `.test` and `.local`.

*Apple client secret* (AC8):
- `AppleClientSecret(team_id, key_id, private_key_pem, client_id, ttl=timedelta(hours=1), margin=timedelta(minutes=5))`.
- `get(now)` returns the cached JWT unless `exp - now <= margin`. Otherwise it signs a new ES256 JWT: header `{alg: ES256, kid}`, claims `{iss: team_id, sub: client_id, aud: "https://appleid.apple.com", iat, exp: iat + ttl}`.
- There's one instance per process. It's a cache, rebuilt on any cold start, so it's serverless-safe.
- If no key is configured (mock), the static `APPLE_OIDC_CLIENT_SECRET` is used.

*Flow endpoints.* These are browser navigations, not API calls, so they're `include_in_schema=False`. Both are registered in S0-010 `GLOBAL_ROUTES`.

**1. `GET /api/v1/auth/oidc/{provider}/start?redirect=…&intent=sign_in|link`**
- Disabled provider: 404.
- `intent=link` requires a `Principal`; otherwise redirect to `/sign-in`.
- Generate `state`, `nonce` and (for Google) a PKCE verifier, each from `new_token()`.
- Set the transaction cookie `oidc_tx`. Its value is a JWT, HS256 with `derive_key("oidc-tx")`, holding `{provider, state, nonce, cv, redirect: safe_redirect(redirect), intent, link_user_id, exp: now + 600}`.
- Respond 302 to the provider. `redirect_uri` is `{APP_BASE_URL}/api/v1/auth/oidc/{provider}/callback`, or for Apple `APPLE_OIDC_REDIRECT_URI` when set. The **same** value is sent in the code exchange. Register exactly this URL with Google and Apple; it goes through the same origin, through the Vite proxy locally and the Vercel rewrite when deployed.

`oidc_tx` cookie attributes:

| Provider | HttpOnly | Path | Max-Age | SameSite |
|---|---|---|---|---|
| Google (top-level GET redirect back) | yes | `/api/v1/auth/oidc` | 600 | `Lax` (a Lax cookie is sent on a cross-site top-level GET) |
| Apple (`form_post` = **cross-site POST** from `appleid.apple.com`) | yes | `/api/v1/auth/oidc` | 600 | **`None; Secure`** when `cookie_secure`, otherwise `Lax` (locally `localhost:8090` to `localhost:5173` is same-site, so Lax works) |

**2. `GET|POST /api/v1/auth/oidc/{provider}/callback`**
- The `POST` (Apple `form_post`) is listed in `CSRF_EXEMPT`; `state` plus the transaction cookie are the CSRF protection.
- The form body is read raw (16 KB limit) and parsed with `urllib.parse.parse_qs`; no `python-multipart` (DR-0003).
- The callback always deletes `oidc_tx` and never returns JSON. It responds with 303 redirects.

Steps:
  1. **Check the transaction cookie and state.** The cookie must be present, valid and unexpired, with a matching `provider`, and `state` must match by `compare_digest`. Otherwise fail with `oidc_failed`.
  2. **Replay guard.** `RateLimiter.set_nx("oidc_state:" + sha256(state), 600)`. If the key already exists, fail with `oidc_failed`. If Redis is down, fail open, as everywhere; the provider's single-use code is the second barrier.
  3. **Provider error.** An `error` parameter (`access_denied`, Apple's `user_cancelled_authorize`) gives `oidc_cancelled` (AC9).
  4. **Exchange the code.** Run `exchange_code` (Apple's client secret from `AppleClientSecret`), then `validate_id_token`. Any failure gives `oidc_failed`.
  5. **Read Apple's `user` field.** It's a JSON form field (`{"name":{"firstName","lastName"}}`) that Apple sends on the first sign-in only. It's unsigned, so it's used only as a display-name hint, capped at 200 characters.
  6. **Resolve the user.** Call `auth.service.complete_oidc_sign_in(db, *, provider, claims, name_hint, intent, link_user_id, ip, user_agent) -> OidcOutcome(issued: IssuedSession | None, error: str | None, linked: bool)`. The rules below decide the outcome.
  7. **Respond.**
     - Success: set the session cookies (CSRF rotated) and 303 to `APP_BASE_URL + tx.redirect`. The S0-007 guard then sends a user with no organization to `/onboarding/company` (AC2).
     - Linking: 303 to `tx.redirect` with `?linked=<provider>`.
     - Failure: 303 to `/sign-in?error=<code>&provider=<p>`, audit `auth.sign_in.failed {method, reason}`, and **no session created**.

Resolution rules in `complete_oidc_sign_in`:
- **The identity `(provider, sub)` exists:**
  - sign in that user;
  - update `identity.email`, `email_verified` and `last_used_at`;
  - **never change `users.email`** (AC3);
  - set `users.name` only if it's empty and a hint exists (AC5: later sign-ins keep the saved name).
- **`intent=link`:**
  - The identity belongs to another user: `identity_in_use`.
  - Otherwise attach it to `link_user_id` and audit `auth.identity_linked`. No new session; the current one stays.
- **New identity, provider says the email is verified, and a user with that email exists:** link the identity to that user and audit `auth.identity_linked {via: "verified_email"}` (AC4).
  - **Pre-hijack defense:** if that existing user's own email is **unverified**, first delete their `password_credentials`, revoke their sessions (`password_removed`) and audit `auth.password_removed_on_link`. Then set `email_verified_at`. This stops someone who registered the address without proving it from keeping a password into the real owner's account.
- **New identity, email not verified (or missing), and a user with that email exists:** no link; error `oidc_account_exists` (AC4).
- **New identity and no matching user:** create the user. The name comes from the `name` claim or Apple's hint (may be empty). The email is lower-cased; `email_verified_at=now` if verified. Apple "Hide My Email" relay addresses are treated as ordinary emails (AC5). Then create the identity and audit `auth.sign_up {method}`. A token with no email gives `oidc_failed`.
- **After any successful sign-in:** `create_session(method=provider)` and audit `auth.sign_in.succeeded {method}`.

*Account endpoints* (in the schema, `tags=["auth"]`, CSRF-checked; all **user-scoped**: they act only on `principal.user_id`):

| Method and path | Request | Response |
|---|---|---|
| `GET /api/v1/auth/config` | — | `AuthConfigResponse{providers: list[Literal["google","apple"]], dev_login: bool}` (`dev_login` stays false until S0-009). Public |
| `GET /api/v1/auth/sign-in-methods` | — | `SignInMethodsResponse{has_password: bool, identities: list[IdentityOut{id, provider, email, created_at}]}` |
| `DELETE /api/v1/auth/identities/{identity_id}` | — | 204; 404 when it's not the caller's; 422 `last_sign_in_method` |
| `PUT /api/v1/auth/password` | `{current_password: str \| None, new_password}` | 204. If a password exists, `current_password` must match, otherwise 422 `current_password_incorrect`. A change revokes the user's other sessions (`password_changed`). Audit `auth.password_set` or `auth.password_changed` |
| `DELETE /api/v1/auth/password` | — | 204; 422 `last_sign_in_method` when no identity exists. Audit |

- Services: `list_sign_in_methods`, `unlink_identity`, `set_password` and `remove_password`.
- The last-method check runs under `SELECT … FROM users WHERE id=:uid FOR UPDATE`, so two parallel removals can't both succeed (AC7).
- Linking a provider means the browser navigates to `start?intent=link&redirect=/settings/account`.

*Deployment notes (staging, S0-011):*
- **Deployment Protection and Apple's callback.** Apple's `form_post` is a cross-site POST, so Vercel's protection cookie isn't sent. On staging, the registered Apple Return URL carries a dedicated Vercel bypass secret as a query parameter, through `APPLE_OIDC_REDIRECT_URI` (S0-011 AC8a). The callback ignores that query parameter: it reads `code`, `state` and `user` from the form body. Google's callback is a top-level GET, so a tester already signed in to Vercel gets through with no exemption. **Keep the callback path stable**: changing it means re-registering it with both providers.
- **Browser check:** verify Safari (ITP) keeps the `SameSite=None` `oidc_tx` cookie and accepts the session cookies set on the response to the cross-site POST. If Safari drops them, the fallback is for the POST callback to answer `303` to the same callback as a GET, carrying `code`, `state` and `user`. A top-level GET sends Lax cookies.
- **Outgoing mail to relay addresses:** mail to Apple relay addresses needs the sending domain registered with Apple's private relay service (S0-001/S0-011).

**Frontend (routes, screens, components, API calls):**
- `src/features/auth/oidc.ts`: `oidcStartHref(provider, { redirect, intent })` builds `/api/v1/auth/oidc/${provider}/start?…`.
  - These are top-level `<a href>` navigations, not fetch calls, so they don't use the generated client. CLAUDE.md rule 5 covers fetch calls; the routes are deliberately outside the schema.
  - Wrap the path in this one helper so it isn't hand-written elsewhere.
- `useAuthConfig()` calls `GET /api/v1/auth/config`. **`SocialButtons` renders only the providers listed**, so no buttons appear on previews.
  - **Google:** "Continue with Google" per Google's branding guidelines (white or neutral button, official multicolor "G" mark).
  - **Apple:** "Continue with Apple" per Apple's HIG (black, or white with a black outline; the official Apple logo SVG; same height as the other buttons, at least 44 px; corner radius consistent with ours; logo and text not restyled).
  - Both are full width at 375 px, with accessible names. They appear on sign-in and sign-up.
- The sign-in page maps `?error=` to messages:
  - `oidc_cancelled`: "Sign-in was cancelled."
  - `oidc_failed`: "We couldn't sign you in with {Provider}. Please try again."
  - `oidc_account_exists`: "An account with this email already exists. Sign in with your password, then link {Provider} in account settings."
  - `identity_in_use`: "That {Provider} account is already linked to another user."
- `_builder/settings/account.tsx` is a minimal "Sign-in methods" screen (AC7 says optional; it's cheap):
  - lists the methods;
  - **Link Google/Apple** buttons for enabled providers that aren't linked yet;
  - **Remove** buttons, disabled with a hint when only one method is left;
  - a set or change password form;
  - a toast on `?linked=`.

**Security and tenancy:**
- **Per-flow protections:** a signed, short-lived transaction cookie per flow; `state` checked by constant-time compare plus a Redis replay guard; `nonce` bound into the ID token; PKCE for Google.
- **ID-token validation:** strict `iss` and `aud`, signature checked, `none` and HS algorithms rejected.
- **Account matching:** accounts are keyed by `(provider, sub)`. Auto-linking happens only on a provider-verified email, with the pre-hijack defense.
- **Code paths:** the mock back-channel rewrite can't be enabled outside local or test. Callback redirects use only `safe_redirect` paths.
- **Tenancy:** identities and sign-in methods are user-scoped (not org data). Every query filters on `principal.user_id`, and a foreign identity ID gives 404. Register them in S0-010 as global with that reason (see the PM note below).

**Tests to write (mapped to ACs).** Backend tests run under `backend/tests/auth/oidc/`. The fake provider is an `httpx.MockTransport` serving discovery, token and JWKS endpoints, with a test RSA key (Google and mock) and an EC P-256 key (Apple client-secret checks). No network.

| AC | Tests |
|---|---|
| AC1 | `test_oidc_flow.py::test_start_redirects_with_state_nonce_pkce` (302 Location has `state`, `nonce`, `code_challenge` and the right `redirect_uri`; the `oidc_tx` cookie attributes are right); a manual run against the `mock-oidc` container for both buttons, recorded in Build notes (the S0-010 Playwright profile can add a spec later) |
| AC2 | `::test_new_identity_creates_user_identity_and_session` (303 to the redirect; user verified; identity row; session cookies) |
| AC3 | `::test_returning_identity_same_user_when_email_changed` (`users.email` unchanged; `identity.email` updated) |
| AC4 | `::test_verified_email_links_existing_account`; `::test_unverified_email_does_not_link` (303 with `error=oidc_account_exists`, no identity, no session); `::test_link_to_unverified_account_removes_password` |
| AC5 | `test_apple.py::test_form_post_callback_first_sign_in_saves_name`; `::test_later_sign_in_keeps_name`; `::test_private_relay_email_accepted`; `::test_email_verified_as_string` |
| AC6 | `test_oidc_security.py` (parametrized): wrong state, replayed state (same cookie and state twice), missing cookie, expired ID token, wrong `aud`, wrong `iss`, wrong nonce, bad signature, `alg=none`. Each gives a 303 error, no new `auth_sessions` row and no `access_token` Set-Cookie |
| AC7 | `test_sign_in_methods.py`: `intent=link` adds a second identity to the same user; set a password for a social-only user; unlinking the last method gives 422; removing the password with no identity gives 422; changing the password revokes other sessions |
| AC8 | `test_oidc_config.py::test_providers_from_env_only` (enabled only with issuer plus client ID; unset variables mean no provider and settings still load in `preview`); `test_apple_secret.py::test_regenerated_before_expiry` (injected clock: t0 gives A; t0+50 min still gives A; t0+56 min gives new B, which verifies as ES256 with the right claims); `test_backchannel.py::test_rewrites_issuer_origin_with_host_header` (MockTransport sees `mock-oidc:8080` and `Host: localhost:8090`; other origins untouched); `tests/core/test_settings.py::test_mock_oidc_internal_url_refused_outside_local`; `::test_apple_redirect_uri_override_must_match_callback_path` (another host or path gives `SettingsError`); `test_oidc_flow.py::test_apple_redirect_uri_override_used_in_authorize_and_exchange` (both the 302 `redirect_uri` and the token request body carry the override, query string included) |
| AC9 | `test_oidc_flow.py::test_cancelled_redirects_with_message_code` (`error=access_denied` gives `oidc_cancelled`); FE `SignInPage.test.tsx` shows the friendly message for each code |
| AC10 | `test_audit_oidc.py` (social sign-in, sign-up, link and failure rows); `test_sign_in_methods.py::test_cannot_see_or_unlink_other_users_identity` (404) |
| AC11 | FE `SocialButtons.test.tsx` (only configured providers render; hrefs; accessible names; none when config is empty); manual 375 px check against the Apple HIG, recorded |

**Risks / open questions:**
- **Staging and Deployment Protection:** handled by S0-011 AC8a (a bypass secret in the staging Apple Return URL). That depends on Apple accepting a Return URL with a query string, which S0-011 checks first.
- **Safari:** cookie handling on Apple's cross-site `form_post` is checked on staging. The GET re-dispatch fallback is designed.
- **The mock's `form_post`:** if the pinned mock-oauth2-server doesn't support `response_mode=form_post`, set `APPLE_OIDC_RESPONSE_MODE=query` locally. The callback handles both.
- **Not handled yet:** Apple server-to-server notifications (email changes, account deletion, consent revoked). Follow-up ticket.
- **The pre-hijack defense removes an unverified password silently.** Product may want a notice email. Suggested follow-up, no AC change.
- **PM note on AC10:** identities and users are person-level, not organization data, so "isolation" here means user-scoped (one user can't see or remove another's identity). That's what is tested; S0-010 registers these routes as global with that reason.

**Work split and order:**
1. backend-dev: migration; `oidc.py` (client, rewrite transport, validator, Apple secret); start and callback routes; account endpoints; `/auth/config`; settings validation; smoke check; README mock snippet; tests.
2. frontend-dev: `make gen-api`; `SocialButtons`, error messages and the account settings screen; tests.

---

## Build notes (backend-dev)
*(2026-12-12, Google only; Apple deferred per the 2026-12-11 scope change)*

**What was built**
- **Dependency:** `authlib>=1.3` (resolved 1.9.11, brings `joserfc`) added to `backend/pyproject.toml` and `uv.lock` (DR-0003). mypy ignores authlib's missing stubs (`[[tool.mypy.overrides]]`). Authlib 1.9 prefers the new `httpx2` package and emits an always-on deprecation warning when it falls back to `httpx`; `oidc.py` silences only that warning at import. Follow-up: watch for authlib removing the httpx fallback (the lock pins 1.9.11 until then).
- **Settings** (`app/core/config.py`, one self-contained "Social sign-in (S0-008)" block): `GOOGLE_OIDC_ISSUER`, `GOOGLE_OIDC_CLIENT_ID`, `GOOGLE_OIDC_CLIENT_SECRET` (`repr=False`), `MOCK_OIDC_INTERNAL_URL`. All optional; a provider is on only with issuer and client ID; Google on without a secret is a `SettingsError`; the issuer must be an http(s) URL; `MOCK_OIDC_INTERNAL_URL` outside `local`/`test` is a `SettingsError`.
- **Migration** `20261212_8a94a792477f_auth_identities.py` (autogenerated, add-only): `auth_identities` as designed (`ck_auth_identities_provider` CHECK `('google','apple')`, `uq_auth_identities_provider_subject`, `ix_auth_identities_user_id`, FK `ON DELETE CASCADE`). Upgrade, downgrade -1 and upgrade again checked. **Merge note:** its `down_revision` is `a517af8c8781` (S0-007); rebase it onto the single head before merge if S0-009 also adds a migration (`tests/test_migrations.py::test_single_head` catches it).
- **`app/modules/auth/oidc.py`:** `ProviderConfig`/`enabled_providers` (generic registry; only Google wired), `redirect_uri_for`, `BackchannelRewriteTransport` + `default_transport`, `OidcClient` (authlib `AsyncOAuth2Client` on an injected transport: discovery with an exact-issuer check, authorization URL with PKCE S256 + nonce + `prompt=select_account`, `client_secret_post` code exchange, JWKS with one forced refetch on an unknown `kid`; 10-minute per-process cache), `validate_id_token` (RS256/ES256 only, JWK algorithm must match, exact `iss`, `aud`, `azp`, `exp`/`iat` with 60 s leeway against an injected clock, constant-time `nonce`, `sub` 1-255 chars, email normalized and validated, `email_verified` bool or "true"/"false"), and the signed `oidc_tx` transaction cookie (HS256, `derive_key("oidc-tx")`, 600 s, `typ` claim). `OidcError.reason` is a fixed code; no token or code ever reaches a message, log line or audit row.
- **`app/modules/auth/identity_service.py`:** `complete_oidc_sign_in` with the designed resolution rules (sub-keyed; verified-email linking with the pre-hijack defense; `oidc_account_exists`; sign-up; `auth.sign_up`/`auth.identity_linked`/`auth.password_removed_on_link`/`auth.sign_in.succeeded` audit rows), wrapped in a savepoint and retried once on `IntegrityError` (concurrent first sign-ins). Account services `list_sign_in_methods`, `unlink_identity`, `set_password`, `remove_password`, each under `SELECT … FROM users … FOR UPDATE`.
- **`app/modules/auth/identity_router.py`** (mounted under `/api/v1` in `main.py`, so CSRF applies to its writes): `GET /auth/oidc/{provider}/start` and `GET /auth/oidc/{provider}/callback` (both `include_in_schema=False`), `GET /auth/sign-in-methods`, `DELETE /auth/identities/{identity_id}`, `PUT /auth/password`, `DELETE /auth/password`. `GET /auth/config` is in `router.py` (see merge note below).
- **Smoke:** `devtools/smoke.py` has a new `mock-oidc-issuer` line: discovery through the app's own rewrite transport must report exactly `GOOGLE_OIDC_ISSUER`.
- **README:** "Signing in with Google locally" (mock login snippet, real-Google variables, stable callback path).
- **Tests registry:** `auth_identities` added to `GLOBAL_TABLES` ("person-level sign-in identity, not owned by an organization"). `tests/test_settings.py::clean_env` now also clears the `GOOGLE_OIDC_*` and `MOCK_OIDC_INTERNAL_URL` variables, because the local `.env` sets them and the mock URL is refused in the preview/staging/production cases.

**Deviations (smallest reasonable choices)**
1. **Apple skipped entirely** per the scope change: no `AppleClientSecret`, no `APPLE_OIDC_*` settings, no `form_post`/`POST` callback, no `CSRF_EXEMPT` entry, no `SameSite=None` cookie, no Apple tests (AC5 and the Apple rows of AC8). The registry, the `provider` CHECK constraint, the `ProviderName` literal and the `/auth/oidc/{provider}/callback` path stay generic, so Apple needs no migration.
2. **Service and router in their own files** (`identity_service.py`, `identity_router.py`) instead of growing `service.py`/`router.py`, so the parallel S0-009 work in the same module merges cleanly. Same layering (thin router, logic in the service).
3. **Link flows are bound to the session that started them.** The transaction cookie also carries `link_session_id`; the callback refuses the link (`oidc_failed`, audit reason `link_session_ended`) if that session was revoked meanwhile, e.g. signed out on a shared computer before the provider step. Without it, the next person's Google account could be linked to the previous user's account.
4. **Link failures return to the settings page**, not `/sign-in`: when the transaction is valid and `intent=link`, errors go to `{redirect}?error=<code>&provider=<p>` (e.g. `/settings/account?error=identity_in_use&provider=google`). Sign-in failures, and failures before the transaction is known, go to `/sign-in?error=<code>&provider=<p>` as designed. A disabled or unknown provider on the callback omits `provider` (never reflected).
5. **Extra hardening on the account endpoints:** wrong `current_password` on `PUT /auth/password` is limited to 5 per user per 15 minutes (reserve-first, successes give the slot back; 429 after) and audited as `auth.password_change.failed`; `DELETE /auth/password` also signs out the user's other sessions (`password_removed`) and returns 404 when there is no password. Unlinking writes `auth.identity_unlinked`.
6. **`/auth/config` `dev_login` is a required field** (always `false` here) so the generated TS type is `dev_login: boolean`. **Merge note:** S0-009 also creates `GET /auth/config`; both live in `router.py`, so git shows a conflict instead of silently registering two routes. Resolve by keeping one endpoint returning both `providers` (from `enabled_providers`) and `dev_login` (S0-009's rule).
7. **Start with a provider outage** (discovery fails) answers 303 to `/sign-in?error=oidc_failed&provider=google` rather than a 5xx.
8. **Callback safety net:** an unexpected exception during exchange/validation is logged (type only), sent to Sentry (no frame locals) and still ends as a 303 `oidc_failed` with no session.

**Manual run against the `mock-oidc` container (AC1, backend half), 2026-12-12**, stack `hb-s0008` (API on 8200, mock on 8290): `GET /api/v1/auth/config` gave `{"providers":["google"],"dev_login":false}`; `start` gave 302 to `http://localhost:8290/google/authorize?…` with `state`, `nonce`, `code_challenge`(S256), `prompt=select_account` and `redirect_uri=http://localhost:5373/api/v1/auth/oidc/google/callback` (discovery went through the back-channel rewrite, so the issuer matched exactly); posting the mock login form (username `jane-sub-001`, claims `{"email":"jane@example.com","email_verified":true,"name":"Jane Builder"}`) redirected to the callback; replaying that callback against the API gave 303 to `/dashboard` with `access_token`/`refresh_token`/`csrf_token` set and `oidc_tx` cleared; `/auth/me` returned the new verified user with no password and no memberships. The API log showed no code, state or token values. The full browser click-through through the Vite proxy (web on 5373) is for frontend-dev once the button exists. The new `mock-oidc-issuer` smoke check passes.

**Local tooling note (not committed):** the compose file tags the backend image `builders-api:local` for every worktree, and a rebuild in another worktree replaced this worktree's image (without authlib) mid-build. This worktree therefore uses a gitignored override, `.env.compose-local.yml` (via `COMPOSE_FILE` in its `.env`), tagging the image `builders-api:hb-s0008`. After merge, `make build` on main picks up authlib.

**For frontend-dev**
- `GET /api/v1/auth/config` -> `AuthConfigResponse { providers: ("google"|"apple")[], dev_login: boolean }` (public).
- `GET /api/v1/auth/sign-in-methods` -> `SignInMethodsResponse { has_password: boolean, identities: IdentityOut[] }`, `IdentityOut { id: uuid, provider: "google"|"apple", email: string|null, created_at: date-time }`.
- `DELETE /api/v1/auth/identities/{identity_id}` -> 204; 404 `not_found` (not the caller's); 422 `last_sign_in_method`.
- `PUT /api/v1/auth/password` body `SetPasswordRequest { current_password?: string|null, new_password: string }` -> 204; 422 `current_password_incorrect` or `validation_error` (password rules as sign-up); 429 `rate_limited`. A change signs out other sessions.
- `DELETE /api/v1/auth/password` -> 204; 404 when no password; 422 `last_sign_in_method`.
- Operation IDs: `auth_get_config`, `auth_list_sign_in_methods`, `auth_unlink_identity`, `auth_set_password`, `auth_remove_password`. Run `make gen-api`.
- Browser navigations (not in the schema; build with `oidcStartHref`): `/api/v1/auth/oidc/google/start?redirect=<path>&intent=sign_in|link`. `redirect` must be a same-site path (anything else becomes `/`). Outcomes: success -> `{redirect}` signed in; link success -> `{redirect}?linked=google`; sign-in errors -> `/sign-in?error=oidc_cancelled|oidc_failed|oidc_account_exists&provider=google`; link errors -> `{redirect}?error=identity_in_use|oidc_failed|oidc_cancelled&provider=google`; `intent=link` while signed out -> `/sign-in` (changed in the review round 1 fixes below).

**Review round 1 fixes (2026-12-12)** ([`docs/reviews/S0-008-review-1.md`](../reviews/S0-008-review-1.md))
- **B1, pre-hijack defense completed** (`identity_service.py`): the verified-email link to an account whose own email was never verified now calls `reclaim_unverified_account` inside the same savepoint and under the user row lock (`SELECT … FOR UPDATE` on the email lookup). It deletes **every** existing identity of that account (one `auth.identity_removed_on_link {provider, via}` audit row each), removes the password (`auth.password_removed_on_link`), revokes **every** session unconditionally (new `RevokedReason.ACCOUNT_RECLAIMED = "account_reclaimed"`; `revoked_reason` is a plain `String(30)`, so no migration), writes a summary `auth.account_reclaimed {provider, identities_removed, password_removed, sessions_revoked}`, then marks the email verified and links. Audit metadata carries no emails or subjects.
- **B1, races closed:** a request already in flight when the takeover commits could otherwise undo it. (1) A returning-identity sign-in now takes the user row lock and re-checks that the identity still exists before creating a session (`oidc_failed`, audit reason `identity_removed`). (2) A link callback takes the user row lock **before** checking that its starting session is still live. (3) `_lock_user` (used by unlink, set and change password, and remove password) now takes the `Principal` and re-checks the caller's session under the lock (`401` if it was revoked meanwhile). Each race has a deterministic two-connection test that holds the lock, waits until Postgres shows the second request blocked, commits the takeover, and asserts the request fails. All three tests were checked to fail with the lock re-checks removed. The `link_session_ended` and `identity_removed` failure audit rows now carry `actor_user_id`.
- **A1** (`app/core/sentry.py`): `scrub_event` now also drops `request.query_string`, strips `?…`/`#…` from `request.url`, and drops `http.query`/`http.fragment` and URL queries from breadcrumb data, for every event. It is also wired as `before_send_transaction`, since performance events carry the request too.
- **A2** (`identity_router.py`): per-IP cap on the public callback, `OIDC_CALLBACK_MAX_PER_IP = 60` per `OIDC_CALLBACK_WINDOW_S = 900` (reserve-first `rl.hit("oidc_callback_ip", …)`, checked before anything else, fails open if Redis is down). Over the cap: logged only (no audit row), 303 to `/sign-in?error=rate_limited`, `oidc_tx` cleared.
- **A3** (`identity_router.py`): `start?intent=link` with no valid access cookie. If a refresh cookie is present (access cookie expired), it now redirects to `{redirect}?error=session_expired&provider=google`; the SPA refreshes on that page and the same click works (tested). With no session cookies at all it goes to `/sign-in?redirect={redirect}`. **Deviation from the suggestion of `/sign-in?error=session_expired`:** `/sign-in` immediately sends a signed-in visitor (valid refresh cookie) on to `redirect`, which would drop the message in exactly this case, so the error goes to the page the user came from, like other link errors.
- **A4** (`oidc.py`): `nbf` is checked with the same 60 s leeway when present (`token_not_yet_valid`). `exp`, `iat` and `nbf` must now be finite JSON numbers (not bool, string, null, NaN or infinity), otherwise `token_invalid`. NaN would have passed every comparison.
- **A5:** `authlib>=1.9.11,<1.10` in `pyproject.toml`; `uv.lock` re-locked in the `tools` container (`make lock-api`; only the specifier changed, still 1.9.11). DR-0003 Consequences now note the transitive `joserfc`.
- **Not done here:** A6 (frontend browser checks), A7 (change-notification emails, follow-up ticket), A8 (squatter-created organizations stay with the reclaimed account; flag on the invite ticket), A9 (frontend test flakiness).
- **For frontend-dev:** two new `?error=` codes. `session_expired` on the link return page (suggested text: "Your session timed out. Please try linking again.") and `rate_limited` on `/sign-in` (suggested text: "Too many sign-in attempts. Wait a few minutes and try again."). Both currently fall through to the neutral default message. `intent=link` with no session now lands on `/sign-in?redirect=<path>`. No OpenAPI change.

**Review round 2 fixes (2026-12-12)** ([`docs/reviews/S0-008-review-2.md`](../reviews/S0-008-review-2.md))
- **B1, password sign-in in flight during a takeover** (`service.py`): new helpers `_lock_user_row` (`SELECT … FROM users … FOR UPDATE` with `populate_existing`) and `_current_password_hash` (a column select, never the identity map). After Argon2 accepts the password, `sign_in_with_password` takes the user row lock, re-reads the hash, and compares it with the verified one using `hmac.compare_digest`. If the hash is gone or changed it refuses with the same generic `InvalidCredentialsError` (401 `invalid_credentials`) and audits `auth.sign_in.failed` with `reason="credential_changed"`. The failure slot stays counted. Only after that does it create the session. Either order is now safe: if the sign-in gets the lock first, its session is committed before the takeover's `revoke_all_sessions` runs, which then revokes it. If the takeover gets the lock first, the sign-in waits, sees the password is gone, and is refused.
- **B1, the same gap in `reset_password`:** the new hash is computed first (slow, no lock), then the user row is locked and re-read before the email check, the credential write and `revoke_all_sessions`. A sign-in with the old password is therefore serialized against the reset in the same way.
- **Other session-creating paths checked:** (1) OIDC returning-identity sign-in already locks and re-checks the identity (`_identity_still_linked`). (2) OIDC verified-email linking takes `FOR UPDATE` on the email lookup before reclaiming and linking. (3) OIDC sign-up of a new user has no earlier credential, and a concurrent duplicate hits the unique constraint (savepoint retry). (4) `sign_up` creates a session only for a user it has just inserted. (5) Refresh rotation only extends a session that is still live, and every access token is checked against a live session. No change was needed for these. (6) **Magic-link consume (`sign_in_with_link`) is not on this branch** (S0-009 is on `main`; this branch is not rebased). On `main` it reads the user without a lock. That isn't a pre-hijack path, because the token went to the address's own inbox. **Rebase note:** when rebasing, use `_lock_user_row` instead of `db.get(User, …)` there too, so the `user.email == record.email` check and the `email_verified_at` write happen under the same lock as the takeover and password changes. `dev_login` is local only and has no credential to re-check.
- **A1** (`identity_router.py`): on the callback rate-limit path, the `oidc_tx` cookie is now decoded with `_link_transaction_or_none`, which only checks the signature and expiry locally: no audit row, no Redis call, no network call. If it is a valid `intent=link` transaction for this provider, the browser goes to `{redirect}?error=rate_limited&provider=google` (`redirect` was already made safe at start and is signed). Otherwise it still goes to `/sign-in?error=rate_limited`. `oidc_tx` is still cleared.
- **A2** (`test_prehijack.py`): `_wait_until_blocked` now counts only backends whose `pg_blocking_pids(pid)` contains the lock holder's `pg_backend_pid()`. It also ends its own transaction after every poll. Postgres snapshots `pg_stat_activity` once per transaction, so the old poller never saw a request that reached the lock after its first poll. A password sign-in reaches the lock late because Argon2 runs first, which is why the reviewer's probe timed out waiting for it. On timeout the assertion now prints the database activity. The harness is generalized into `_race_with_lock_holder(engine, user_id, request, holder_action)`, and `_race_with_takeover` is built on it.
- **For frontend-dev:** `rate_limited` can now arrive on the **link return page** (`/settings/account?error=rate_limited&provider=google`). Add a `linkErrorMessage` case for it, for example the same text as on `/sign-in`. No OpenAPI change.

**Rebase onto main (2026-12-12)**: `git rebase main` (main at `4fe5525`: S0-010 tenancy harness and CI, S0-009 magic link and DEV_LOGIN, the CI mirror change, Sprint 2–6 docs). The branch had never been pushed, so no force-push was needed.
- **Conflicts resolved:** `GET /auth/config` is now one endpoint returning `providers` (S0-008, from `enabled_providers`) and `dev_login` (S0-009, `settings.dev_login_enabled`). `AuthConfigResponse` uses the union of both schemas (`providers: list[ProviderName]`, required; `dev_login`, default false). Settings validators, `main.py` router includes and the `test_settings.py` env list take both sides. `test_table_registry.py` takes main's version (table classification moved to `tests/tenancy/registry.py`). `sign-in.tsx` keeps S0-009's `DevLoginPanel` wrapper and S0-008's `signInErrorMessage(error, provider)`. `service.py` keeps S0-009's `find_user_by_email` and S0-008's `_lock_user_row` and `_current_password_hash`. `authConfig.ts` was byte-identical. `schema.d.ts` was taken from main, then regenerated. `routeTree.gen.ts` regenerated without changes. Alembic has a single head (`8a94a792477f`, down_revision `a517af8c8781`; main added no migration).
- **Tenancy registry:** `auth_identities` is in `GLOBAL_TABLES` (user-owned). The six new routes are in `GLOBAL_ROUTES` with reasons: `oidc/{provider}/start`, `oidc/{provider}/callback`, `sign-in-methods`, `DELETE identities/{identity_id}`, `PUT password`, `DELETE password`. The `/auth/config` reason now mentions providers.
- **Magic-link consume under the user lock** (rebase note above): `sign_in_with_link` reads the user with `_lock_user_row`, so the `user.email == record.email` check and the `email_verified_at` write run under the same lock as the takeover and password changes. **Lock order:** this path spends its `auth_tokens` row and then waits for the user row. `reset_password` used to lock the user and then void the user's sign-in links (S0-009's `_void_sign_in_links`), which is a user → token order and could deadlock with a concurrent link consume. It now voids the links after hashing and **before** taking the user lock. The write is still in the same transaction. So every path takes token rows first and the user row last. Test: `test_prehijack.py::test_magic_link_consume_waits_for_the_user_lock`. An address change committed while the consume waits makes the link invalid, and no session is created.
- **Review round 3 A1:** `test_reset_waits_for_a_password_sign_in_holding_the_user_lock`. The password sign-in passes its re-check and pauses while holding the user lock (`create_session` is wrapped). `reset_password` runs in its own task and must be shown blocked by the sign-in's backend pid. The sign-in's session is then revoked with `password_reset`. The user is verified first, because an unverified user's `email_verified_at` write blocks on the lock anyway and would hide a missing lock.
- **Review round 3 A2:** the Argon2 rehash-on-upgrade in `sign_in_with_password` is computed before the user lock and written only if the re-check passes.
- **S0-009 test adjusted:** `test_auth_config_reports_dev_login_off_in_test` asserted `providers == []`. With the Google mock configured (as in `.env.example`, so also in CI), providers is `["google"]`. The test now checks the keys and `dev_login is False`. Provider listing is covered by `tests/auth/oidc/test_oidc_config.py`.
- **Formatting:** a missing blank line in `config.py` from the conflict resolution was fixed (`ruff format --check`).
- **Frontend:** `linkErrorMessage` handles `rate_limited` with the same text as `/sign-in` ("Too many sign-in attempts. Wait a few minutes and try again."). Tested in `oidc.test.ts` and in the `AccountSettings.test.tsx` `?error=` table.

## Test evidence (backend)
*(all in Docker, worktree `C:\Code\hb-wt\S0-008`, compose project `hb-s0008`, 2026-12-12)*

| Command | Result |
|---|---|
| `docker compose run --rm api ruff check .` | All checks passed |
| `docker compose run --rm api ruff format --check .` | 110 files already formatted |
| `docker compose run --rm api mypy app` | Success: no issues found in 47 source files |
| `docker compose run --rm api pytest` | **460 passed**, 2 warnings (pre-existing Sentry `send_default_pii` deprecation in `test_hardening.py`) |
| `docker compose run --rm --no-deps api alembic upgrade head && alembic downgrade -1 && alembic upgrade head` | OK, single head `8a94a792477f` |
| `tests/auth/oidc/test_sign_in_methods.py -k parallel`, run 5 times | 2 passed each time |

New tests (109, `backend/tests/auth/oidc/`), mapped to ACs:

| AC | Tests |
|---|---|
| AC1 | `test_oidc_flow.py::test_start_redirects_with_state_nonce_pkce` (Location params, `oidc_tx` attributes, verifier never leaves), `::test_start_sanitizes_the_redirect` (4 open-redirect cases), `::test_start_unknown_or_disabled_provider_is_404`, `::test_start_when_provider_is_down_returns_to_sign_in`, `::test_link_intent_requires_a_signed_in_user`; manual mock-oidc run above |
| AC2 | `test_oidc_flow.py::test_new_identity_creates_user_identity_and_session` (303, cookies, CSRF rotated, `oidc_tx` cleared, verified user, identity row, `auth_method=google`, `/me` with no memberships), `::test_existing_member_lands_on_the_requested_page` |
| AC3 | `test_oidc_flow.py::test_returning_identity_same_user_when_email_changed` |
| AC4 | `test_oidc_flow.py::test_verified_email_links_existing_account`, `::test_unverified_email_does_not_link` (False, "false", missing), `::test_link_to_unverified_account_removes_password`, `::test_token_without_email_cannot_sign_up`, `::test_invalid_email_claim_is_treated_as_missing` |
| AC5 | deferred with Apple (`_as_bool` string handling is covered by `test_oidc_unit.py::test_email_verified_as_bool_or_string`) |
| AC6 | `test_oidc_security.py::test_tampered_flow_creates_no_session` x18 (wrong/missing state, missing/tampered/expired cookie, expired and future token, wrong `aud`, wrong `azp`, wrong `iss`, wrong/missing nonce, bad signature, `alg=none`, HS256, unknown `kid`, wrong code, PKCE mismatch; each asserts 303 `oidc_failed`, no session or identity row, no session cookie, and the exact audit reason), `::test_replayed_state_is_refused`, `::test_cookie_for_another_provider_is_refused`, `::test_unexpected_error_still_redirects_without_session`; `test_oidc_unit.py` (leeway, ES256, JWK algorithm mismatch, bad `sub`, malformed token, discovery issuer mismatch, transaction cookie expiry and key, access token not accepted as a transaction) |
| AC7 | `test_sign_in_methods.py::test_link_intent_adds_identity_to_the_signed_in_user`, `::test_link_refused_when_identity_belongs_to_another_user`, `::test_link_refused_after_sign_out`, `::test_social_user_sets_then_removes_a_password`, `::test_unlinking_the_last_method_is_refused`, `::test_removing_the_password_without_identity_is_refused`, `::test_removing_the_password_with_an_identity_signs_out_other_sessions`, `::test_changing_the_password_revokes_other_sessions`, `::test_change_needs_the_current_password`, `::test_wrong_current_password_is_rate_limited`, `::test_bad_password_bodies_are_422` (6 bodies through the real route), `::test_parallel_removals_keep_one_method` (concurrency), `::test_parallel_first_sign_ins_create_one_user` (concurrency) |
| AC8 | `test_oidc_config.py` (providers only from settings, `/auth/config` with and without providers, no OIDC variable required in any of the 5 environments, real Google needs no code change, secret required, issuer must be a URL, `MOCK_OIDC_INTERNAL_URL` refused in preview/staging/production and allowed in local/test); `test_oidc_unit.py::test_rewrites_issuer_origin_with_host_header`, `::test_default_transport_rewrites_only_with_mock_url`, `::test_unknown_kid_triggers_one_refetch` |
| AC9 | `test_oidc_flow.py::test_cancelled_redirects_with_message_code` (`access_denied` -> `oidc_cancelled`, other errors -> `oidc_failed`, no code exchange), `::test_callback_never_echoes_codes_or_tokens`, `::test_overlong_callback_params_fail_cleanly`, `::test_callback_for_disabled_provider_redirects_without_reflecting_it` |
| AC10 | `test_audit_oidc.py` (sign-up, sign-in, verified-email link, failure without secrets); `test_sign_in_methods.py::test_cannot_see_or_unlink_other_users_identity` (404), `::test_service_also_scopes_to_the_caller`, `::test_account_endpoints_need_a_session` (401 x4), `::test_account_writes_need_csrf` (403); `tests/test_table_registry.py` (global table registered) |
| AC11 | frontend |

**Review round 1 fixes (2026-12-12, Docker, compose project `hb-s0008`)**

| Command | Result |
|---|---|
| `docker compose run --rm api ruff check .` | All checks passed |
| `docker compose run --rm api ruff format --check .` | 112 files already formatted |
| `docker compose run --rm api mypy app` | Success: no issues found in 47 source files |
| `docker compose run --rm api pytest` | **496 passed**, 3 warnings (the pre-existing Sentry `send_default_pii` deprecation, also raised by the new Sentry test) |
| `pytest tests/auth/oidc/test_prehijack.py tests/auth/oidc/test_sign_in_methods.py`, run 3 times | 33 passed each time |
| New B1 tests against the unfixed service | 5 of 6 fail (the control test passes); the 3 race tests also fail with only the lock re-checks removed; the Sentry test fails with the query scrub removed |

| Finding | Tests |
|---|---|
| B1 (AC4) | `test_prehijack.py::test_squatter_linked_identity_and_session_do_not_survive_the_owner` (route a: password sign-up, links own Google, removes password; after the owner signs in, only `victim-sub` remains, no password, only the new Google session is live, every other session has reason `account_reclaimed`, the squatter's `/me` and `/refresh` give 401, the squatter's Google now gets a separate new account; audit rows), `::test_squatter_social_sign_up_with_unverified_email_is_evicted` (route b: no password, live session revoked anyway, re-entry gets `oidc_account_exists`), `::test_verified_account_is_not_reclaimed` (control), `::test_sign_in_waiting_on_the_takeover_gets_no_session`, `::test_link_waiting_on_the_takeover_is_refused`, `::test_password_change_waiting_on_the_takeover_is_refused` (concurrency); `test_oidc_flow.py::test_link_to_unverified_account_removes_password` (reason now `account_reclaimed`); `test_sign_in_methods.py::test_service_refuses_a_revoked_session` |
| A1 | `test_oidc_hardening.py::test_sentry_event_from_the_callback_has_no_code_or_state` (real FastAPI integration event, request attached, no `query_string`, no code or state anywhere), `::test_scrubber_drops_query_strings_from_request_and_breadcrumbs` |
| A2 | `test_oidc_hardening.py::test_callback_is_rate_limited_per_ip_and_stops_auditing` (cap patched to 3: 3 audited failures, then `rate_limited` with no new audit rows and `oidc_tx` cleared; a valid flow from the same IP is refused without a code exchange; another IP succeeds) |
| A3 | `test_oidc_flow.py::test_link_with_an_expired_access_cookie_returns_with_session_expired` (no provider call; after `/auth/refresh` the retry goes to the provider), `::test_link_intent_requires_a_signed_in_user` (now `/sign-in?redirect=/settings/account`) |
| A4 | `test_oidc_unit.py::test_nbf_is_checked_with_the_same_leeway`, `::test_time_claims_must_be_finite_numbers` (18 cases); `test_oidc_security.py::test_tampered_flow_creates_no_session[future_nbf]` (route-level) |

**Review round 2 fixes (2026-12-12, Docker, compose project `hb-s0008`)**

| Command | Result |
|---|---|
| `docker compose run --rm api ruff check . --fix` / `ruff format .` | All checks passed / 113 files left unchanged |
| `docker compose run --rm api mypy app` | Success: no issues found in 47 source files |
| `docker compose run --rm api mypy -p tests.tenancy` | Not applicable on this branch: `tests/tenancy` comes from S0-010 on `main` (not rebased). Instead, `mypy tests/auth/oidc/test_prehijack.py tests/auth/oidc/test_oidc_hardening.py` → no issues in 2 files |
| `docker compose run --rm api pytest` | **500 passed**, 3 warnings (the pre-existing Sentry `send_default_pii` deprecation) |
| `pytest tests/auth/oidc/test_prehijack.py tests/auth/oidc/test_oidc_hardening.py`, run 5 times | 13 passed each time (5.3 to 6.1 s) |
| New race tests against the unfixed `service.py` (HEAD version swapped in, new tests kept) | `test_password_sign_in_waiting_on_the_takeover_gets_no_session` and `test_old_password_sign_in_waiting_on_a_reset_gets_no_session` both **fail** with `'signed in' == 'refused'`. The other 7 pass. |

| Finding | Tests |
|---|---|
| B1 (AC4) | `test_prehijack.py::test_password_sign_in_waiting_on_the_takeover_gets_no_session` (two connections: the lock holder runs `reclaim_unverified_account` after the sign-in is shown blocked by its pid. Result: `refused`, no live session, audit reason `credential_changed`, no credential), `::test_old_password_sign_in_waiting_on_a_reset_gets_no_session` (the lock holder runs `reset_password` with a real token. Result: `refused`, no live session, every session revoked with `password_reset`), `::test_password_sign_in_that_wins_the_lock_is_revoked_by_the_takeover` (the other order: the session is revoked by the takeover). Existing `test_sign_in.py` and `test_password_reset.py` still pass. |
| A1 | `test_oidc_hardening.py::test_rate_limited_link_callback_returns_to_the_link_page` (signed-in link flow over the cap → `/settings/account?error=rate_limited&provider=google`, `oidc_tx` cleared, no token request. A sign-in flow, and a link transaction signed with another key, still go to `/sign-in?error=rate_limited`) |
| A2 | `_wait_until_blocked` filters on `pg_blocking_pids` for the holder's pid and polls with a fresh snapshot. All 6 race tests use it. |

**Rebase onto main (2026-12-12, Docker, compose project `hb-s0008`, image `builders-api:hb-s0008` rebuilt)**, mirroring `.github/workflows/ci.yml` / `Makefile`

| Command | Result |
|---|---|
| `docker compose run --rm api alembic heads` | one head: `8a94a792477f` |
| `ruff check .` / `ruff format --check .` | All checks passed / 126 files already formatted |
| `mypy app` | Success: no issues found in 49 source files |
| `mypy --explicit-package-bases -p tests.tenancy` | Success: no issues found in 8 source files |
| `pytest` (full, including `tests/tenancy`) | **646 passed**, 3 warnings (the known Sentry deprecation) |
| `pytest tests/tenancy` / `pytest --ignore=tests/tenancy` | 72 passed / 574 passed (the CI `tenant-isolation` and `test-api` jobs) |
| `pytest tests/auth/oidc/test_prehijack.py`, 5 runs | 11 passed each time (4.8 to 5.9 s) |
| Mutation: `reset_password`'s `_lock_user_row` → `db.get` (scratch copy mounted read-only) | `test_reset_waits_for_a_password_sign_in_holding_the_user_lock` **fails** (the reset never waits) |
| Mutation: `sign_in_with_link`'s `_lock_user_row` → `db.get` | `test_magic_link_consume_waits_for_the_user_lock` **fails** (`'signed in' == 'refused'`) |
| `web npm test` | **236 passed** (28 files) |
| `web npm run lint` / `typecheck` / `format:check` | clean / clean / clean |
| `web npm run gen:api`, then `npm run check:api` | API client is up to date |
| `playwright npm run typecheck` (`make lint-e2e`) | clean (`tsc --noEmit`) |

Not run: the Playwright end-to-end suite (`make e2e`), which needs the full stack. CI runs it.

## Build notes (frontend-dev)
*(2026-12-12, Google only; Apple deferred)*

**What was built**
- **API client:** `npm run gen:api` against the committed backend (adds `auth_get_config`, `auth_list_sign_in_methods`, `auth_unlink_identity`, `auth_set_password`, `auth_remove_password`); `routeTree.gen.ts` regenerated by the router plugin. Neither was hand-edited.
- **`features/auth/authConfig.ts`:** `authConfigQuery` (key `["auth","config"]`), **byte-identical to S0-009's file** so the merge of that path is clean.
- **`features/auth/oidc.ts`:** `oidcStartHref(provider, { redirect, intent })`, the only place the `/api/v1/auth/oidc/{provider}/start?redirect=…&intent=…` URL is built (a top-level `<a href>` navigation, deliberately outside the generated client; the redirect goes through `safeRedirect`, so an off-site value becomes `/`). Also `providerLabel` (only `google`/`apple` are named; anything else in the URL is never echoed), `signInErrorMessage` (the four designed messages plus a neutral fallback) and `linkErrorMessage` for the settings round trip.
- **`features/auth/SocialButtons.tsx`:** renders "Continue with Google" only when `/auth/config` lists `google`; nothing while loading, on error (the password form is never blocked) or with no providers (previews). Apple gets no button even if listed. `GoogleButton` follows Google's light-theme button (white fill, `#747775` outline, `#1F1F1F` text, unmodified multicolour "G" mark, `aria-hidden`), full width, 44 px tall, focus ring. An "or use your email" divider follows the button. Rendered at the top of `SignInForm` and `SignUpForm` (one line each, away from S0-009's hunk in `SignInForm`).
- **`routes/_auth/sign-in.tsx`:** reads `provider` from the search and maps `?error=` through `signInErrorMessage` (the only changed lines; S0-009's `DevLoginPanel` wrapper will need a trivial manual merge on the `notice=` line).
- **`features/auth/signInMethods.ts`:** `signInMethodsQuery` and `useUnlinkIdentity` / `useSetPassword` / `useRemovePassword` (generated client; `unwrap` judges success by `response.ok`; each refreshes the methods list and `/me`, which carries `has_password`).
- **`routes/_builder/settings/account.tsx` + `features/account/`:** "Account settings" (linked from the main and mobile navigation):
  - *Sign-in methods* card: loading, error-with-retry and empty states; a row for the password and each identity (provider, email, linked date); **Remove** with an inline confirm step (focus moves to Cancel; Cancel returns focus to Remove; after a removal focus goes to the card heading); Remove disabled with a described hint when only one method is left; `last_sign_in_method` / 404 / 429 / empty-body errors shown as plain wording, never server text; **Link Google account** (`intent=link`, `redirect=/settings/account`) when Google is configured and not yet linked.
  - *Set a password* (no current-password field) or *Change password* (current + new), React Hook Form + Zod with the backend's messages; `current_password_incorrect` goes on the current-password field; server `details[]` map onto fields; 429 shows the wait time; success toasts and resets the form.
  - `?linked=google` toasts once (fixed toast id) and `?error=identity_in_use|oidc_cancelled|oidc_failed&provider=google` shows a friendly alert; the query string is then removed with a `replace` navigation so a reload doesn't repeat it.

**Deviations**
1. **Sign-up page error mapping:** the backend sends every sign-in failure to `/sign-in`, so only the sign-in page maps `?error=`; the sign-up page shows the Google button but has no error handling to add.
2. **The settings screen lives under `_builder`** as designed, so it needs an organization. A brand-new Google user goes to "Create your company" first (AC2); after that the screen is reachable. The link round trip and its query handling work either way.
3. **Roboto isn't loaded.** Google's guideline names Roboto Medium for the label; the button uses the app font at medium weight. Colours, logo, sizing and wording follow the guideline.
4. **Extra copy for linking:** "Link Google account" uses the same Google-branded button.

**Manual run through the web container (AC1, frontend half), 2026-12-12**, stack `hb-s0008` (web 5373, mock 8290). No browser tools were available in this session, so the click-through was replayed with curl through the Vite proxy (the same requests a browser makes): `GET http://localhost:5373/api/v1/auth/config` gave `{"providers":["google"],"dev_login":false}`; `GET :5373/api/v1/auth/oidc/google/start?redirect=/settings/account&intent=sign_in` gave 302 to `http://localhost:8290/google/authorize?…` with `redirect_uri=http://localhost:5373/api/v1/auth/oidc/google/callback`; posting the mock login form (new `sub`, verified `@example.com` email) redirected to the callback on 5373; the callback answered 303 to `http://localhost:5373/settings/account` with session cookies; `/auth/me` returned the new verified user with no password and no memberships (the SPA guard then sends it to onboarding); `/auth/sign-in-methods` listed the Google identity. A second run with the same email but `email_verified:false` answered 303 to `/sign-in?error=oidc_account_exists&provider=google`. **Not done:** a real visual click-through and the 375 px check in a browser (unchecked; layout uses `w-full`, `h-11`, `min-w-0`/`truncate` and stacked rows, with no fixed widths).

- **Follow-up (2026-12-12):** `oidc.ts` maps the backend's new codes: `session_expired` (link-return page) and `rate_limited` (sign-in page); tests added (198 passed, lint and typecheck clean). Link start with no session lands on `/sign-in?redirect=<path>` via the existing `requireSignedIn` guard (verified in `guards.ts`, no change).

## Test evidence (frontend)
*(all in Docker, worktree `C:\Code\hb-wt\S0-008`, compose project `hb-s0008`, 2026-12-12)*

| Command | Result |
|---|---|
| `docker compose run --rm web npm run gen:api` | wrote `src/api/schema.d.ts` |
| `docker compose run --rm web npm run lint` | clean (0 warnings) |
| `docker compose run --rm web npm run typecheck` | clean |
| `docker compose run --rm web npm run check:api` | API client is up to date |
| `docker compose run --rm web npm run format:check` | clean |
| `docker compose run --rm web npm test` | **196 passed** (24 files; 52 new), run 3 times in a row green |

New tests mapped to ACs:

| AC | Tests |
|---|---|
| AC1 | `SocialButtons.test.tsx`: button on `/sign-in` and `/sign-up` with the start URL (`intent=sign_in`, `redirect`), redirect carried through; manual mock run above |
| AC7 | `AccountSettings.test.tsx` (21): nav link; loading → list (password, Google, email, linked date); error + retry; Link Google href (`intent=link`, `redirect=/settings/account`) only when configured and unlinked; Remove disabled with described hint for the last method; unlink with confirm (focus on Cancel, no request before confirming, toast, list refreshed); Cancel restores focus; 422 `last_sign_in_method` and empty-body 500 show errors and no success; remove password switches the form to "Set a password"; set password (no current field, body without `current_password`); change password (body, form reset); inline validation with backend messages and no request; `current_password_incorrect` on the field (server text never shown); server `details[]` on the new-password field; 429 wait time; `?linked=google` toast + URL cleaned; `?error=identity_in_use|oidc_cancelled|oidc_failed` messages kept after the URL is cleaned |
| AC9 | `SocialButtons.test.tsx` "SignInPage provider errors": `oidc_cancelled`, `oidc_failed`, `oidc_account_exists` messages; unknown code shows a neutral message and nothing from the URL is reflected; no notice without an error. `oidc.test.ts`: every sign-in and link message, missing/unknown provider |
| AC11 | `SocialButtons.test.tsx`: accessible name, `h-11 w-full bg-white`, the 4-path "G" mark `aria-hidden`; no button with no providers (previews) or on a config error (password form still enabled); no Apple button. `oidc.test.ts`: href shape and off-site redirects (`https://…`, `//…`, `/\…`, `javascript:`) become `/` |

## Review
*(code-reviewer)*

**Round 1 (2026-12-12, full review): CHANGES REQUESTED.** 1 blocking, 9 advisory. Details: [`docs/reviews/S0-008-review-1.md`](../reviews/S0-008-review-1.md).
- **B1 (blocking):** the pre-hijack defense removes only the password. A squatter who registered the address unverified and linked their own Google account (or signed up through OIDC with an unverified email) keeps that identity, and keeps any live session when no password exists, after the real owner's verified-email link. A reviewer probe reproduced the attacker signing back into the victim's now-verified account. Fix: on linking to an unverified account, delete all of its existing identities, revoke all sessions unconditionally, and add tests for both variants.
- The advisories cover: Sentry `query_string` on the unexpected-error path; no rate limit on the audited, unauthenticated callback; `intent=link` with an expired access cookie silently drops the link; `nbf` isn't checked; pin authlib to the tested version and record the transitive `joserfc`; the AC1/AC11 browser and 375 px checks are pending; change-notification emails (follow-up); squatter-created orgs (invite ticket); the frontend suite is flaky under host load.
- Checks re-run in Docker: backend 465 passed, ruff and mypy clean, FE typecheck and lint clean, FE tests 196/196 serially.

**Round 2 (2026-12-12, full review): CHANGES REQUESTED.** 1 blocking, 3 advisory. Details: [`docs/reviews/S0-008-review-2.md`](../reviews/S0-008-review-2.md).
- Round 1 B1 is mostly closed. The reclaim now deletes every identity and the password, revokes every session unconditionally (all audited) under the user's row lock, and the OIDC sign-in, link and account-endpoint races re-check under that lock (`test_prehijack.py` passed in 5 of 5 runs). A1 to A5 and the FE `session_expired`/`rate_limited` messages are verified. A6 is closed by the orchestrator's browser click-through and 375x812 check.
- **B1 (blocking):** `sign_in_with_password` (`service.py:480-519`) neither takes the user lock nor re-checks the credential after Argon2. A password sign-in in flight when the owner reclaims the account still creates a live session after `revoke_all_sessions`. A reviewer probe reproduced this 3 out of 3 times. Fix: lock the user row and re-check the credential hash before `create_session`, and add a race test. The same fix covers `reset_password`.
- Checks re-run in Docker: backend 496 passed, ruff and mypy clean, FE lint and typecheck clean, FE tests 198/198 serially.

**Review round 3 (targeted, 2026-12-12): APPROVE.** 0 blocking, 3 advisory. Details: [`docs/reviews/S0-008-review-3.md`](../reviews/S0-008-review-3.md).
- Round 2 B1 is closed (`5de621d`). `sign_in_with_password` takes the user row lock after Argon2, re-reads the hash with a column select and `compare_digest`, and refuses (`credential_changed`) before `create_session`. `reset_password` takes the same lock before it writes the credential and revokes sessions. The lock order has no cycle with the reclaim. There are race tests for takeover first, reset first and sign-in first, and a mutation probe confirms they fail without the re-check. No other session-creating path skips the lock.
- A1 and A2 from round 2 are verified. The rate-limited link redirect uses only the signed, unexpired transaction's server-validated redirect, so there's no open redirect.
- Advisories: the reset test doesn't exercise `reset_password`'s own lock (a mutation probe stays green), so add a race with the sign-in holding the lock; the rehash runs under the lock; round 2 A3 is carried over.
- Checks re-run in Docker: backend 500 passed, `tests/auth` 248 passed, `test_prehijack.py` 5 of 5 runs green, ruff and mypy clean.

**Review round 4 (targeted, rebase commit `2253789`, 2026-12-12): APPROVE.** 0 blocking, 4 advisory. Details: [`docs/reviews/S0-008-review-4-rebase.md`](../reviews/S0-008-review-4-rebase.md).
- Lock order checked on every path: `auth_tokens` rows always come before the `users` row, so there's no cycle. Reviewer probes: with a reset and a link consume racing in either order, there's no deadlock and no live session. With the old order (void after the user lock), Postgres reports `deadlock detected`, which confirms the fix. The new race tests fail if their lock becomes `db.get`. The rehash is written only after the locked re-check. `/auth/config` is a single endpoint, and `dev_login` is local-only. The registry entries are correct, and the harness itself is unchanged. The S0-009 config test still pins its values through `test_oidc_config.py`.
- Advisories: add a regression test for the reset vs link-consume deadlock; document the token-before-user order in `_lock_user_row`; gitignore `frontend/.tanstack/`; round 3 A3 is carried over.
- Checks re-run in Docker: `tests/auth tests/tenancy` 383 passed; ruff, format and mypy (app and tests.tenancy) clean; FE typecheck clean; the two FE test files 44 passed; API client up to date.
