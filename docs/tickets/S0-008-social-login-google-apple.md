# S0-008: Sign in with Google (mock provider locally; Apple deferred)

| Field | Value |
|---|---|
| Status | approved |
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
