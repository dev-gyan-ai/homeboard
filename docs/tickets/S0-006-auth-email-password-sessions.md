# S0-006: Email/password sign-up, sign-in and sessions with refresh tokens

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | M1 (sign-up part) |
| Size | L |
| Dependencies | S0-004, S0-005 |
| Branch | `ticket/S0-006-auth-email-password-sessions` |

---

## User story
As a **builder**, I want **to create an account with my email and a password, sign in and stay signed in safely**, so that **I can start using the product without a sales call**.

## Context
Roadmap Phase 0 "Auth core"; tech-stack §4 (Argon2id, short-lived access token plus rotating refresh token in cookies, CSRF, audit of login events). Social login (S0-008) and magic links (S0-009) add to the same session mechanism built here. Email verification and password reset use the local Mailpit inbox.

## Acceptance criteria
- [ ] AC1: Given a visitor with a new email, when submitting the sign-up form with name, email and a valid password, then a user is created, the visitor is signed in immediately (session cookies set, `GET /api/v1/auth/me` returns the user), and a verification email appears in Mailpit. The response is 200 with the same JSON shape as in AC2's duplicate case.
- [ ] AC2: Passwords are validated (minimum 10 characters, not only whitespace) with inline field errors in the standard error envelope. Given an email that already has an account, when signing up with it, then the response has the same status code and the same response shape as a new sign-up, contains no "already registered" wording, creates no second user and sets no session cookies; the real owner of that address receives a notice email ("someone tried to sign up; sign in or reset your password"). Sign-ups are limited to 10 per IP per hour; the 11th attempt from the same IP within the hour returns 429 and creates no user. A test covers each point.
- [ ] AC3: Given valid credentials, when signing in, then the access token and refresh token are set as `HttpOnly`, `SameSite=Lax` cookies (`Secure` outside local). No token is readable by JavaScript or returned in the response body.
- [ ] AC4: Given an expired access token and a valid refresh token, when calling the refresh endpoint, then new tokens are issued and the old refresh token is invalidated. Given a refresh token that is reused after rotation, then the whole token family is revoked and the next call returns 401.
- [ ] AC5: Sign-out revokes the refresh token on the server. After sign-out, the old refresh token fails with 401.
- [ ] AC6: Wrong email or wrong password returns the same 401 message. Failed sign-ins are limited to 30 per IP and 5 per email, each counted per 15 minutes (using Redis). Given 5 failed attempts for one email within 15 minutes, the next attempt for that email returns 429 even from a different IP. Given 30 failed attempts from one IP within 15 minutes (across different emails), the next attempt from that IP returns 429. Fewer than 5 failures per email and fewer than 30 per IP never trigger a 429 (so 5 failures from one IP across 5 different emails do not lock the IP). Tests cover both limits.
- [ ] AC7: State-changing requests that rely on cookies are rejected with 403 when the CSRF token is missing or wrong, and succeed when it is correct.
- [ ] AC8: Password reset: requesting a reset sends a single-use, expiring link to Mailpit (the response is identical whether or not the email exists). Using the link sets a new password, invalidates the link and revokes existing sessions. A reused or expired link returns a clear error.
- [ ] AC9: Email verification link marks the email verified, and is single-use and expiring. A signed-in unverified user sees a banner with a "resend" action.
- [ ] AC10: `GET /api/v1/auth/me` returns the current user, and 401 when anonymous. Passwords and tokens are stored only as an Argon2id hash and a token hash respectively (verified by a test that inspects the database).
- [ ] AC11: Audit: successful sign-in, failed sign-in, password reset and sign-out each write an audit-log entry with user (if known), IP and time.
- [ ] AC12: Frontend: sign-up, sign-in, forgot-password and reset-password screens exist at 375 px width and desktop, with loading, error and success states. An unauthenticated visit to a builder route redirects to sign-in and returns the user to the original page after sign-in. The session is silently refreshed on a 401.
- [ ] AC13: Argon2id parameters are set and documented (the time cost is acceptable on a Vercel function, with a note in the build notes).

## Out of scope
- Google and Apple sign-in (S0-008).
- Magic links and DEV_LOGIN (S0-009).
- Organizations (S0-007). A user may exist without an organization at this stage.
- Multi-factor authentication (Phase 5).

---

## Technical approach
*(cto-architect)*

This ticket fixes the shared auth plumbing that S0-007, S0-008 and S0-009 build on: IDs, cookies, CSRF, rate limiting, `enqueue()`, `EmailSender`, the audit log and single-use tokens. The libraries are set by **DR-0003 (accepted)**: `argon2-cffi`, `PyJWT[crypto]`, `pydantic[email]` and `jinja2` become runtime dependencies.

**Data / migrations:** one add-only migration, `…_auth_core`.
- **IDs:** `app/core/ids.py` provides `uuid7() -> UUID`, an in-house RFC 9562 implementation (48-bit ms timestamp, version and variant bits, random tail).
- **Mixins** in `app/core/db.py`:
  - `UUIDPk`: `id UUID PK, default=uuid7`.
  - `Timestamps`: `created_at` and `updated_at`, both `timestamptz NOT NULL server_default now()`, with `updated_at` also `onupdate=func.now()`.
- **Tenancy registration:** there's no model-level marker. Every table goes into S0-010's `backend/tests/tenancy/registry.py`. A table with an `organization_id` column can't be registered as global, which is why `auth_tokens` has no such column.

Every table below goes into `GLOBAL_TABLES` with the reason "person-level auth data, not owned by an organization":

| Table | Columns | Indexes / constraints |
|---|---|---|
| `users` | `id`, `email varchar(320) NOT NULL` (stored trimmed and lower-cased), `name varchar(200) NOT NULL default ''`, `email_verified_at timestamptz NULL`, timestamps | `uq_users_email` |
| `password_credentials` | `user_id UUID PK FK users ON DELETE CASCADE`, `password_hash text NOT NULL`, timestamps | — |
| `auth_sessions` (one per sign-in; this is the refresh-token family) | `id`, `user_id FK users CASCADE`, `auth_method varchar(20) NOT NULL` (`password`/`google`/`apple`/`magic_link`/`dev_login`), `ip varchar(45) NULL`, `user_agent varchar(300) NULL`, `created_at`, `last_refreshed_at NULL`, `revoked_at NULL`, `revoked_reason varchar(30) NULL` (`sign_out`/`reuse_detected`/`password_reset`/`password_changed`/`password_removed`) | `ix (user_id)` |
| `refresh_tokens` | `id`, `session_id FK auth_sessions CASCADE`, `token_hash bytea NOT NULL`, `created_at`, `expires_at NOT NULL`, `used_at NULL` | `uq_refresh_tokens_token_hash`, `ix (session_id)` |
| `auth_tokens` (single-use emailed tokens: verify, reset, magic link in S0-009) | `id`, `purpose varchar(30) NOT NULL`, `token_hash bytea NOT NULL`, `user_id FK users CASCADE NULL`, `email varchar(320) NOT NULL`, `scope varchar(50) NULL`, `scope_data jsonb NOT NULL default '{}'` (future portal links put project and contact IDs here), `created_at`, `expires_at NOT NULL`, `consumed_at NULL` | `uq_auth_tokens_token_hash`, `ix (user_id, purpose)` |

`audit_log` is registered in S0-010 as a **tenant resource** with a `nullable_reason`: "login, sign-up and other auth events happen before or outside any organization; only rows with an `organization_id` are tenant data". Its columns:
- `id`;
- `organization_id UUID NULL`. S0-007's migration adds the FK to `organizations.id` (`ON DELETE RESTRICT`; organizations are only soft-deleted) once that table exists;
- `actor_user_id UUID NULL` (no FK, so the audit outlives users);
- `action varchar(100) NOT NULL`;
- `entity_type varchar(50) NULL` and `entity_id UUID NULL`;
- `ip varchar(45) NULL` and `user_agent varchar(300) NULL`;
- `metadata jsonb NOT NULL default '{}'`;
- `created_at NOT NULL default now()`.

Indexes are `ix (organization_id, created_at)` and `ix (actor_user_id, created_at)`. The table is append-only: no update or delete code exists.

Other data rules:
- `purpose` is validated in Python (`TokenPurpose(StrEnum)`: `email_verify`, `password_reset`; S0-009 adds `sign_in`). There's no DB CHECK, so a new purpose needs no migration.
- MVP_SPEC §6 `User.auth_provider` is superseded by `auth_identities` (S0-008).

**Backend (module, services, endpoints, permissions, jobs):**

*Settings additions* (`core/config.py`):

| Field | Env var | Default / rule |
|---|---|---|
| `secret_key` | `SECRET_KEY` | **required**, at least 32 characters |
| `app_base_url` | `APP_BASE_URL` | **required** (local: `http://localhost:5173`); used for email links and redirects. Only exception: when `APP_ENV=preview` and it's unset, it becomes `https://{VERCEL_BRANCH_URL}` (Vercel system variable; S0-011) |
| `access_token_ttl_seconds` | `ACCESS_TOKEN_TTL_SECONDS` | `900` |
| `refresh_token_ttl_days` | `REFRESH_TOKEN_TTL_DAYS` | `30` (sliding: each rotation gets a fresh 30 days) |
| `argon2_time_cost` / `argon2_memory_kib` / `argon2_parallelism` | `ARGON2_TIME_COST` / `ARGON2_MEMORY_KIB` / `ARGON2_PARALLELISM` | `3` / `65536` / `1` |
| `client_ip_header` | `CLIENT_IP_HEADER` | `None` → `request.client.host`. Set to `x-real-ip` on Vercel (S0-011) |
| `resend_api_key` | `RESEND_API_KEY` | `None`. When set, email goes through Resend; otherwise through SMTP (Mailpit locally). There's no separate backend switch |
| `jobs_backend` | `JOBS_BACKEND` | `qstash` or `inline`; default `qstash`. `inline` only in `local`/`test` |
| `jobs_callback_base_url` | `JOBS_CALLBACK_BASE_URL` | defaults to `app_base_url` (deployed environments); local sets `http://api:8000` |
| `jobs_protection_bypass_secret` | `JOBS_PROTECTION_BYPASS_SECRET` | `None`. Set only on Vercel preview and staging (S0-011), whose URLs sit behind Deployment Protection |
| `rate_limit_prefix` | `RATE_LIMIT_PREFIX` | `rl` |

- The existing `SMTP_*`, `EMAIL_FROM`, `QSTASH_*` and `UPSTASH_REDIS_REST_*` fields are reused. The Upstash URL and token become **required**.
- Derived: `cookie_secure = app_env not in ("local", "test")`.

*Core primitives*

- **`app/core/security.py`:**
  - `derive_key(label) -> bytes` is HMAC-SHA256(`SECRET_KEY`, label). The labels are `access-jwt`, `token-hash` and `oidc-tx` (the last is S0-008's).
  - **Passwords:** `hash_password` / `verify_password` / `needs_rehash` wrap `argon2.PasswordHasher(time_cost, memory_cost, parallelism, hash_len=32, salt_len=16)` and run through `asyncio.to_thread`, because hashing is CPU-bound. `dummy_verify(password)` checks against a lazily computed dummy hash, so an unknown email takes as long as a wrong password.
  - **Tokens:** `new_token()` returns `secrets.token_urlsafe(32)` (256 bits). `token_hash(token) -> bytes` is HMAC-SHA256(`derive_key("token-hash")`, token). We use a keyed hash rather than a slow hash because the tokens are high-entropy. This is how tech-stack §4's "signed, stored as hashes" is met.
  - **Access JWT:** `encode_access_token(user_id, session_id, now)` and `decode_access_token(token, now) -> AccessClaims`. HS256 with `derive_key("access-jwt")`; claims `iss="builders"`, `typ="access"`, `sub`, `sid`, `iat`, `exp`; 30 s leeway. Any failure raises `UnauthenticatedError`.
  - **`client_ip(request, settings) -> str | None`.**
  - **`safe_redirect(value: str | None) -> str`:** accepts only a relative path that starts with `/`, isn't `//` or `/\`, has no scheme and is at most 2000 characters; anything else becomes `"/"`. S0-008 and S0-009 reuse it.
- **`app/core/ratelimit.py`:** `RateLimiter(url, token, prefix, http)`.
  - Methods: `count(key) -> int`, `hit(key, window_s) -> int` (a REST `/pipeline` of `INCR` and `EXPIRE key window NX`), `ttl(key) -> int`, and `set_nx(key, ttl_s) -> bool` (S0-008 uses it).
  - Keys are `{prefix}:{app_env}:{name}:{sha256(identifier)[:32]}`, so raw emails never sit in Redis.
  - If Redis is down: log `rate_limit_unavailable` at error level (plus Sentry) and **fail open**.
  - `get_rate_limiter()` is a dependency, so tests can override it.
- **`core/errors.py` additions:**
  - `AppError` gains an optional `headers`.
  - `RateLimitedError`: 429, `rate_limited`, with `Retry-After`.
  - `InvalidCredentialsError(UnauthenticatedError)`: `invalid_credentials`.
  - `TokenInvalidError`, `TokenExpiredError` and `TokenUsedError`: 400, codes `token_invalid`, `token_expired` and `token_used`.
  - `CsrfError(PermissionDeniedError)`: `csrf_failed`.
  - `ServiceUnavailableError`: 503.
- **`app/core/email.py`:**
  - `EmailMessage(to, subject, text, html)` and `EmailSender` (a Protocol with `async send(msg)`).
  - Implementations: `SmtpEmailSender` (stdlib `smtplib` in a thread, pointed at Mailpit locally); `ResendEmailSender` (httpx `POST https://api.resend.com/emails`); `MemoryEmailSender` (lives in `tests/`; `.outbox`).
  - `get_email_sender()` returns `ResendEmailSender` when `RESEND_API_KEY` is set, otherwise `SmtpEmailSender`. Tests override this dependency (and the job handler's sender) with `MemoryEmailSender`. `render_email(name, **ctx) -> (subject, text, html)` from `app/templates/email/<name>.{subject,txt,html}.j2`, with Jinja2 autoescape on for HTML.
- **`app/core/jobs.py`** (the `enqueue()` interface S0-004 deferred):
  - `async enqueue(name: str, payload: BaseModel) -> None`.
    - `qstash` backend: `POST {QSTASH_URL}/v2/publish/{JOBS_CALLBACK_BASE_URL}/api/jobs/{name}`, bearer token, `Upstash-Retries: 3`. When `jobs_protection_bypass_secret` is set, also send `Upstash-Forward-x-vercel-protection-bypass: <secret>`; QStash forwards it as `x-vercel-protection-bypass` so the callback passes Vercel Deployment Protection. The QStash signature check still applies. On failure it raises `ServiceUnavailableError`.
    - `inline` backend: awaits the handler directly (used in tests).
  - `verify_qstash_signature(body: bytes, signature: str, now)`:
    - check the JWT with PyJWT HS256 against the current key, then the next key;
    - require `iss == "Upstash"` and valid `nbf`/`exp`;
    - require the `body` claim to equal base64url(sha256(body)), comparing with `=` padding stripped.
  - `app/jobs/registry.py`: `JOBS: dict[str, JobSpec(payload_model, handler)]`.
  - `app/jobs/router.py`: `POST /api/jobs/{name}` (`include_in_schema=False`; a bad signature gives 401, an unknown name 404). Handlers live in `app/jobs/auth.py` and call `auth.service`.
  - **Rule: job payloads never carry tokens.** The job looks the user up and issues the token itself. Plaintext tokens never pass through QStash, and the request path is identical whether or not the email exists.
- **`app/core/csrf.py`:** `verify_csrf` is added as a router dependency on `/api/v1` (`APIRouter(prefix="/v1", dependencies=[Depends(verify_csrf)])`).
  - For POST, PUT, PATCH and DELETE it requires header `X-CSRF-Token` to equal cookie `csrf_token`: both non-empty, compared with `hmac.compare_digest`. Otherwise it raises `CsrfError` (403).
  - This applies to every unsafe v1 request, signed in or not, which also covers login CSRF.
  - `CSRF_EXEMPT: frozenset[tuple[str, str]]` (method, path) holds only the OIDC callback added in S0-008.
  - `/api/jobs` and `/api/cron` sit outside `/v1`.

*Cookies* (`app/modules/auth/cookies.py`): `set_session_cookies(response, issued, settings)`, `clear_session_cookies(response)`, `ensure_csrf_cookie(request, response)`.

| Cookie | Value | HttpOnly | SameSite | Path | Max-Age |
|---|---|---|---|---|---|
| `access_token` | JWT | yes | Lax | `/api` | access TTL |
| `refresh_token` | opaque token | yes | Lax | `/api/v1/auth` | refresh TTL |
| `csrf_token` | `new_token()` | **no** (JS echoes it) | Lax | `/` | refresh TTL |

- `Secure` is set when `cookie_secure`. No `Domain` attribute.
- The CSRF value is rotated at every sign-in.
- No token appears in any response body (AC3).
- The access token is read **only** from the cookie; there's no `Authorization` header support for now.

*Module `app/modules/auth/`* (`models.py`, `schemas.py`, `service.py`, `router.py`, `cookies.py`).
- Auth services are global, not tenant-scoped. They're the documented exception to "first parameter is `TenantContext`" and take the DB session first.
- `IssuedSession(session_id, user_id, access_token, refresh_token, csrf_token, access_expires_at, refresh_expires_at)`.

```python
async def create_user(db, *, email, name, password: str | None, verified: bool) -> UserOut   # used by sign_up, seed, tests
async def sign_up(db, rl, *, name, email, password, ip, user_agent) -> SignUpResult           # created: bool, issued: IssuedSession | None
async def sign_in_with_password(db, rl, *, email, password, ip, user_agent) -> IssuedSession
async def create_session(db, *, user_id, method: AuthMethod, ip, user_agent) -> IssuedSession # reused by S0-008/S0-009/tests
async def refresh_session(db, *, refresh_token: str, ip) -> IssuedSession
async def sign_out(db, *, refresh_token: str | None, access_token: str | None, ip) -> None
async def revoke_all_sessions(db, *, user_id, reason, except_session_id: UUID | None = None) -> int
async def authenticate_access_token(db, token: str) -> Principal
async def get_me(db, principal: Principal) -> MeResponse
async def request_password_reset(db, rl, *, email, ip) -> None            # rate limit + enqueue only
async def reset_password(db, *, token, new_password, ip, user_agent) -> None
async def verify_email(db, *, token) -> None
async def request_verification_email(db, rl, principal) -> None
async def issue_token(db, *, purpose, email, user_id, ttl, scope=None, scope_data=None) -> str
async def consume_token(db, *, token, purpose, scope=None) -> AuthTokenRecord
# job handlers (app/jobs/auth.py) call:
async def send_verification_email(db, sender, *, user_id) -> None
async def send_password_reset_email(db, sender, *, email) -> None
async def send_sign_up_notice(db, sender, *, email) -> None
```

Behavior rules:
- **Emails** are normalized with `strip().lower()` everywhere.
- **Password rules** (schema): length at least 10, at most 128 (a DoS bound added for technical reasons), not only whitespace, never stripped. Raise `PydanticCustomError("password_too_short", "Password must be at least 10 characters.")` (and similar for the other rules), so the envelope `details` carry clean messages.
- **`sign_up`** (rate limit, AC2: `hit("signup_ip", ip, 3600)` first, for every request that passes schema validation; a result above 10 raises `RateLimitedError` before any lookup or write, so the 11th attempt in the hour gets 429 and creates no user):
  - New email: create the user and credential, commit, create a session, enqueue `auth.send_verification_email {user_id}`, audit `auth.sign_up`.
  - Existing email: create nothing, set no cookies, enqueue `auth.send_sign_up_notice {email}` (an email to the address owner: "someone tried to sign up; sign in or reset your password"), and return `created=False`. The router returns the same 200 status and `SignUpResponse` schema in both cases.
- **`sign_in_with_password`:**
  1. If `count(login_email)` ≥ 5 or `count(login_ip)` ≥ 30, raise `RateLimitedError` with `Retry-After` from the `ttl` of the key that tripped (AC6). Only failures are counted, so the 6th attempt for an email and the 31st from an IP within 15 minutes get 429; a 429 isn't itself counted.
  2. Unknown email: run `dummy_verify`.
  3. On failure: `hit` both counters (window 900 s), audit `auth.sign_in.failed` (actor set if the user exists; `metadata.reason`), **commit the audit, then** raise `InvalidCredentialsError("Email or password is incorrect.")`.
  4. On success: rehash if `needs_rehash`, create a session, audit `auth.sign_in.succeeded {method:"password"}`.
- **`create_session`:** inserts an `auth_sessions` row plus its first `refresh_tokens` row and encodes the access JWT.
- **`refresh_session`** (rotation with reuse detection):
  1. `UPDATE refresh_tokens SET used_at=now() WHERE token_hash=:h AND used_at IS NULL AND expires_at>now() RETURNING session_id`.
  2. Check that the session isn't revoked, insert a new refresh token in the **same** session, set `last_refreshed_at`, and issue a new access token.
  3. If no row was updated but a row with this hash exists and has `used_at` set, that's **reuse**: revoke the session (`reuse_detected`), audit `auth.refresh.reuse_detected`, commit, and return 401.
  4. Anything else returns 401.
- **`authenticate_access_token`:** decode the JWT, then run one PK query joining `auth_sessions` and `users` on `sid`/`sub` with `revoked_at IS NULL`. Because every request checks the session row, sign-out, reuse detection and password reset kill access tokens **immediately**, not after 15 minutes.
- **Password reset** (rate limits: 5 per email and 20 per IP per 15 minutes, then 429):
  - Purpose `password_reset`, TTL 30 minutes. Issuing a new one marks earlier unconsumed reset tokens for that user as consumed.
  - Reset: consume the token, store the new hash, set `email_verified_at` if it was null, `revoke_all_sessions(reason=password_reset)`, audit `auth.password_reset`. The user is not signed in automatically.
- **`consume_token`:**
  - Runs an atomic `UPDATE auth_tokens SET consumed_at=now() WHERE token_hash=:h AND purpose=:p AND scope IS NOT DISTINCT FROM :s AND consumed_at IS NULL AND expires_at>now() RETURNING *`.
  - If no row comes back, it classifies the failure with a SELECT: a consumed token gives `TokenUsedError`, an expired one `TokenExpiredError`, and anything else (missing, wrong purpose or wrong scope) `TokenInvalidError`.
- **Email verification:**
  - Purpose `email_verify`, TTL 24 hours, bound to `user_id` and `email`. If the user's email has changed since, the token gives `token_invalid`. Success sets `email_verified_at` and audits `auth.email_verified`.
  - Resend: 3 per user per 15 minutes. If the email is already verified, return 202 and do nothing.
- **Email links:** `{APP_BASE_URL}/reset-password#token=…` and `{APP_BASE_URL}/verify-email#token=…`. The token sits in the URL **fragment**, so it never reaches server or CDN logs or the Referer header. The SPA POSTs it.
- **Argon2id parameters (AC13):** m = 64 MiB, t = 3, p = 1, which is RFC 9106's second recommended profile with p = 1 to suit a 1-vCPU function. Expect roughly 100–250 ms per hash on Vercel; backend-dev measures it and records the result in Build notes. Tests use t = 1, m = 8192.

*Endpoints* (`tags=["auth"]`, prefix `/api/v1/auth`; every unsafe method is CSRF-checked):

| Method and path | Request | Response | Auth |
|---|---|---|---|
| `GET /csrf` | — | 204; sets `csrf_token` if absent | public |
| `POST /sign-up` | `SignUpRequest{name: str (1..200, trimmed), email: EmailStr, password: str}` | 200 `SignUpResponse{status: "signed_in" \| "check_email"}`, with cookies only when `signed_in`; 422; 429 | public |
| `POST /sign-in` | `SignInRequest{email, password}` | 200 `MeResponse` + cookies; 401 `invalid_credentials`; 429 | public |
| `POST /refresh` | refresh cookie | 204 + new cookies; 401 clears cookies | refresh cookie |
| `POST /sign-out` | — | 204, cookies cleared (idempotent); audit `auth.sign_out` when a session was found | optional |
| `GET /me` | — | `MeResponse{user: UserOut{id, email, name, email_verified: bool, has_password: bool}}`; S0-007 adds memberships | access |
| `POST /password/forgot` | `{email}` | 202 `AcceptedResponse{status: "accepted"}` (identical for every email); 429 | public |
| `POST /password/reset` | `{token, new_password}` | 204; 400 `token_*`; 422 | public |
| `POST /email/verify` | `{token}` | 204; 400 `token_*` | public |
| `POST /email/verify/resend` | — | 202; 429 | access |

*`core/tenancy.py`* (first half of the S0-004 placeholder):

```python
@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID; session_id: UUID; email: str; email_verified: bool
async def get_principal(request: Request, db: DbSession) -> Principal   # cookie only; lazy-imports auth.service (avoids a cycle); binds user_id to logs
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
```

`get_tenant_context` now depends on `get_principal` (anonymous callers still get 401). S0-007 completes it.

*Audit module* `app/modules/audit/` (`models.py`, `service.py`):
- `async record(db, *, action, actor_user_id=None, organization_id=None, entity_type=None, entity_id=None, ip=None, user_agent=None, metadata=None) -> None`. It adds the row to the caller's transaction and never commits.
- Never pass passwords, tokens or token hashes.
- Actions in this ticket: `auth.sign_up`, `auth.sign_in.succeeded`, `auth.sign_in.failed`, `auth.sign_out`, `auth.refresh.reuse_detected`, `auth.password_reset`, `auth.email_verified`.

*Email templates:* `verify_email`, `password_reset`, `sign_up_notice` (plain, with text and HTML versions).

*Compose / env:*
- `.env.example` adds: `SECRET_KEY=local-dev-secret-not-for-prod-0123456789abcdef` (add the exact value to the gitleaks allowlist), `APP_BASE_URL=http://localhost:5173`, `RESEND_API_KEY=` (empty, so SMTP/Mailpit is used), `JOBS_BACKEND=qstash`, `JOBS_CALLBACK_BASE_URL=http://api:8000`, plus the Argon2 variables commented out with their defaults.
- `api` gains `depends_on: qstash, mailpit (service_healthy)`.

*Test conventions and shared helpers* (S0-007 to S0-010 build on these):
- The conftest overrides `get_email_sender` with `MemoryEmailSender` and sets `JOBS_BACKEND=inline`, cheap Argon2 and `SECRET_KEY`. A per-test fixture sets `RATE_LIMIT_PREFIX=test-<uuid4>` against the real `redis-http`.
- `tests/factories.py`: `async make_user(db, *, email=None, name="Test User", password: str | None = "correct-horse-1", verified=True) -> UserOut` (through `auth.service.create_user`).
- `tests/helpers/auth.py`: `async signed_in_client(app, db, user_id, *, org_id: UUID | None = None) -> httpx.AsyncClient`. It calls `auth.service.create_session`, sets the three cookies, and sets default headers `X-CSRF-Token` and (from S0-007) `X-Organization-Id`.
- `access_token_for(user_id, session_id, now=...)` mints expired tokens for tests.

**Frontend (routes, screens, components, API calls):**
- Add `react-hook-form`, `zod` and `@hookform/resolvers`, plus shadcn `label` and `alert`.
- Routes:
```
routes/_auth.tsx                 # pathless public layout <AuthLayout> (centered Card, max-w-sm, px-4); beforeLoad: if me != null -> redirect(safeRedirect(search.redirect))
routes/_auth/sign-in.tsx         # search: { redirect?: string; error?: string }
routes/_auth/sign-up.tsx
routes/_auth/forgot-password.tsx
routes/_auth/reset-password.tsx  # token from location.hash
routes/_auth/verify-email.tsx    # token from location.hash, auto-submits once
routes/_builder.tsx              # beforeLoad guard: me = await queryClient.ensureQueryData(meQuery); null -> redirect({to:"/sign-in", search:{redirect: location.href}})
```
- `src/features/auth/`:
  - `meQuery.ts`: `queryOptions({ queryKey: ["auth","me"], queryFn })`. A 401 becomes `null`; other errors throw.
  - Mutation hooks: `useSignIn`, `useSignUp`, `useSignOut`, `useForgotPassword`, `useResetPassword`, `useVerifyEmail`, `useResendVerification`. Sign-in and sign-up set or invalidate `me`; sign-out runs `queryClient.clear()`.
  - `schemas.ts`: the Zod schemas mirror the API (email; password 10..128 and not blank; name 1..200).
  - `redirect.ts`: `safeRedirect()`, the same rule as the backend.
  - `serverErrors.ts`: `applyServerErrors(form, err)` maps `details[].field` (for example `body.password` to `password`).
  - Components: `SignInForm`, `SignUpForm`, `ForgotPasswordForm`, `ResetPasswordForm`, `PasswordInput` (show/hide button, 44 px), `EmailVerificationBanner`.
- `src/api/client.ts` middleware (`api.use`):
  1. **onRequest:** for unsafe methods, make sure a `csrf_token` cookie exists (if not, `await api.GET("/api/v1/auth/csrf")` first) and set `X-CSRF-Token` from `document.cookie`. Keep `request.clone()` for a possible retry.
  2. **onResponse 401:** for every path except `/api/v1/auth/{sign-in,sign-up,refresh,sign-out,csrf,password/*,email/verify}`, call `refreshOnce()`.
     - It's single-flight across tabs through `navigator.locks.request("auth-refresh", …)`, with a module-level promise as a fallback. Inside the lock, skip the refresh call if `localStorage["bm.refreshedAt"]` is less than 5 s old.
     - On success, retry the cloned request once and return its response.
     - On failure, call the `onSessionExpired` callback registered in `main.tsx`. It sets `me` to `null` and navigates to `/sign-in?redirect=<current>`.
  3. `ApiError` gains `retryAfter?: number`, parsed from the `Retry-After` header.
- **Screen behavior:**
  - **Sign-up:** `signed_in` navigates to the redirect (or `/`); `check_email` shows "Check your inbox to continue." with no "already registered" wording.
  - **Sign-in:** a 401 shows a form-level "Email or password is incorrect."; a 429 shows "Too many attempts. Try again in N minutes."
  - **Forgot password:** always "If an account exists for that email, we've sent a reset link."
  - **Reset and verify:** read the fragment, then `history.replaceState` to remove it.
    - The states are form/pending, success and the error codes: `token_used` shows "This link was already used", `token_expired` shows "This link has expired", and `token_invalid` shows "This link isn't valid".
    - Each error state links to request a new link.
  - **Banner:** in `BuilderShell`, when `!me.user.email_verified`: "Please verify your email" plus a **Resend** button, with a toast on 202 or 429. Sign-out goes in the shell's user menu.
- **Mobile:** single column; `h-11` inputs and full-width buttons; `autoComplete` set to `name`, `email`, `current-password` or `new-password`; `inputMode="email"`; field errors linked with `aria-describedby`.

**Security and tenancy:**
- **Tokens and secrets:** passwords are stored only as Argon2id hashes; refresh and emailed tokens only as HMAC hashes. No token appears in a body, a log or a QStash payload. Emailed tokens travel in the URL fragment.
- **Cookies and CSRF:** cookies are HttpOnly (except CSRF), SameSite=Lax, and Secure outside local and test. CSRF double-submit applies to every unsafe `/api/v1` request.
- **Sessions:** rotating refresh tokens with family revocation on reuse. Sessions are checked on every request, so revocation takes effect immediately.
- **Enumeration:** sign-in failures look identical, and unknown emails go through a dummy Argon2 verify for equal timing. Forgot-password responses are identical. The email lookup happens in the job, not the request.
- **Rate limiting:** Redis-backed limits: failed sign-ins 5 per email and 30 per IP per 15 minutes; sign-up 10 per IP per hour; forgot-password; resend.
- **Tenancy:** the auth tables hold no organization data; they go in S0-010 `GLOBAL_TABLES`. `audit_log` is a tenant resource with a documented nullable `organization_id`. The auth routes go in `GLOBAL_ROUTES`. `get_tenant_context` now requires a principal.

**Tests to write (mapped to ACs):** backend files go under `backend/tests/auth/` unless another path is given.

| AC | Tests |
|---|---|
| AC1 | `test_sign_up.py::test_sign_up_creates_user_signs_in_and_sends_verification` (200 `signed_in`, cookies set, `/me` 200, memory outbox has the verify email with `/verify-email#token=`); `tests/core/test_email_smtp.py::test_smtp_sender_delivers_to_mailpit` (real Mailpit, found through its search API); `tests/core/test_jobs.py` (valid signature runs the handler; wrong key, tampered body or expired signature gives 401; unknown job gives 404; inline mode runs the handler; the publish request carries `Upstash-Forward-x-vercel-protection-bypass` only when the bypass secret is set, checked with `httpx.MockTransport`); `tests/core/test_settings.py::test_app_base_url_from_vercel_branch_url_on_preview_only`; FE `SignUpForm.test.tsx` |
| AC2 | `test_sign_up.py::test_password_rules` (parametrized: 9 characters, 10 spaces, 129 characters; each gives 422 with `details[0].field == "body.password"` and a clean message); `::test_duplicate_email_same_status_and_shape` (sign up a new email and an existing one: both 200, both bodies validate against `SignUpResponse` with the same key set; the duplicate has no Set-Cookie, no "already"/"registered" text in the body, no second `users` row, and the outbox holds one `sign_up_notice` to the existing address); `::test_sign_up_rate_limit_per_ip` (10 sign-ups from one IP give 200; the 11th gives 429 with `Retry-After` and its email has no `users` row; another IP still gets 200); FE Zod and field-error tests |
| AC3 | `test_sign_in.py::test_sign_in_sets_httponly_cookies` (parse Set-Cookie: HttpOnly, SameSite=Lax, paths as in the table, no Secure in test; the body contains neither token); `test_cookies.py::test_secure_outside_local` (unit test, `app_env="staging"`) |
| AC4 | `test_refresh.py::test_expired_access_then_refresh_rotates` (an expired access token on `/me` gives 401; refresh gives 204 with a new cookie pair and the old row `used_at` set; `/me` with the new token gives 200); `::test_reuse_revokes_family` (replaying the old refresh token gives 401; then the new refresh token gives 401 and that session's access token gives 401 on `/me`); `::test_revoked_session_refresh_401` |
| AC5 | `test_sign_out.py::test_sign_out_revokes` (old refresh gives 401, old access gives 401, cookies cleared); `::test_sign_out_idempotent` |
| AC6 | `test_sign_in.py::test_wrong_email_and_wrong_password_identical`; `test_rate_limit.py::test_five_failures_same_email_then_429_from_any_ip` (5 failures for one email from IP 1; the 6th from IP 2 gives 429 with `Retry-After`, even with the right password); `::test_thirty_failures_same_ip_then_429` (30 failures across 30 emails from one IP; the 31st, with a new email, gives 429); `::test_below_limits_never_429` (4 failures for one email then a 5th attempt gives 401, not 429; 5 failures across 5 emails from one IP, then a correct sign-in from that IP gives 200); `::test_redis_unavailable_fails_open`. The client IP is set per request through `CLIENT_IP_HEADER` in the test settings |
| AC7 | `test_csrf.py`: sign-in and an authenticated sign-out each give 403 `csrf_failed` with no header, 403 with a wrong header, and success with a matching header; `GET` never requires the header |
| AC8 | `test_password_reset.py`: identical status and body for known and unknown emails, and the outbox has mail only for the known one; reset works and old sessions get 401; reuse gives `token_used`; expired (issued with a negative TTL) gives `token_expired`; a tampered token gives `token_invalid`; the 6th request gives 429 |
| AC9 | `test_email_verify.py`: success sets the flag; reuse gives `token_used`; expired; email changed gives `token_invalid`; resend works, its 4th call gives 429, and it's a no-op when already verified; FE `EmailVerificationBanner.test.tsx` (shown when unverified; Resend calls the API) |
| AC10 | `test_me.py` (200 shape; anonymous gives 401); `test_storage.py::test_secrets_stored_hashed` (`password_hash` starts with `$argon2id$` and doesn't contain the password; `refresh_tokens.token_hash` and `auth_tokens.token_hash` equal the HMAC of the issued value and differ from its bytes) |
| AC11 | `test_audit_auth.py`: sign-in success, sign-in failure (the row persists despite the 401), password reset and sign-out each write a row with actor (when known), IP and `created_at` |
| AC12 | FE: `authGuard.test.tsx` (anonymous `/x` redirects to `/sign-in?redirect=/x`, and after sign-in lands on `/x`); `client.refresh.test.ts` (401, refresh, retry gives 200; two concurrent 401s make one refresh call; refresh failure calls `onSessionExpired`); `client.csrf.test.ts`; `safeRedirect.test.ts`; form state tests (loading, error, success); a manual check at 375 px and desktop recorded in Build notes |
| AC13 | `tests/core/test_passwords.py::test_argon2id_default_params` (a hash made with the production defaults starts with `$argon2id$v=19$m=65536,t=3,p=1$`); `::test_rehash_when_params_change`; timing recorded in Build notes |
| infra | `tests/core/test_ids.py` (version 7, variant bits, values sortable across milliseconds); `tests/core/test_security.py` (`safe_redirect` cases, JWT expiry, tampering and wrong `typ` rejected) |

**Risks / open questions:**
- **Accepted residual leak (PM, AC1/AC2):** the `status` value (`signed_in` vs `check_email`) still shows whether an email is registered. This is bounded by the same status and schema, the owner notice email and 10 sign-ups per IP per hour.
- **Rate limiting fails open** when Redis is down. That's an availability-over-strictness choice; the Vercel Firewall is the backstop.
- **Cross-tab refreshes** could look like token reuse and sign the user out. Mitigated with Web Locks (Safari 15.4+); there's no server-side grace window, so AC4 stays strict.
- **One indexed session lookup per authenticated request.** Accepted, because S0-007 needs a membership query anyway.
- **Rotating `SECRET_KEY`** signs everyone out and voids outstanding links. A key list can be a follow-up.
- **QStash callbacks to preview and staging** would be blocked by Deployment Protection. They're handled by the forwarded bypass header (`JOBS_PROTECTION_BYPASS_SECRET`, a dedicated Vercel bypass secret; S0-011).
- **Expired token and session rows** pile up. A cleanup cron is a later follow-up.

**Work split and order:**
1. backend-dev: DR-0003 dependencies; core primitives (`ids`, `security`, `ratelimit`, `email`, `jobs`, `csrf`, error classes); the migration; the `auth` and `audit` modules; job router and handlers; templates; `.env.example`, compose and gitleaks changes; tests and helpers. Then confirm that `/openapi.json` lists the auth endpoints.
2. frontend-dev: `make gen-api`, then the client middleware, routes, forms, guard, banner and tests.

---

## Build notes
*(backend-dev, step 1: backend only; the frontend half is still open)*

**What changed**
- Dependencies (DR-0003): `argon2-cffi`, `PyJWT[crypto]`, `pydantic[email]`, `jinja2`; `backend/uv.lock` refreshed through the tools container. `authlib` is not added yet: nothing in this ticket uses it, S0-008 adds it.
- Core primitives: `app/core/ids.py` (uuid7), `security.py`, `ratelimit.py`, `email.py`, `jobs.py`, `csrf.py`; `db.py` gains `UUIDPk` and `Timestamps`; `errors.py` gains `AppError.headers` plus `RateLimitedError`, `InvalidCredentialsError`, `Token{Invalid,Expired,Used}Error`, `CsrfError`, `ServiceUnavailableError` (and a 429 entry in `COMMON_ERROR_RESPONSES`); `config.py` gains the settings table from the design (`cookie_secure` is derived).
- `core/tenancy.py`: `Principal`, `get_principal` (cookie only), `CurrentPrincipal`; `get_tenant_context` depends on it and returns 401 anonymous, 403 for a signed-in user with no organization (S0-007 completes it).
- Modules `app/modules/auth/{models,schemas,service,router,cookies}.py` and `app/modules/audit/{models,service}.py`; jobs in `app/jobs/{registry,router,auth}.py`; email templates in `app/templates/email/` (`verify_email`, `password_reset`, `sign_up_notice`).
- Migration `backend/migrations/versions/20261212_c72414eff0b7_auth_core.py` (autogenerated, add-only; downgrade drops the six tables). Tables: `users`, `password_credentials`, `auth_sessions`, `refresh_tokens`, `auth_tokens`, `audit_log`.
- Infra: `.env.example` (and local `.env`) gain the auth variables; `.gitleaks.toml` allowlists the exact local `SECRET_KEY`; `docker-compose.yml` `api` now depends on `qstash` and `mailpit`.
- Tests: helpers in `tests/helpers/{client,auth,memory_email}.py`, `tests/factories.py`; conftest sets cheap Argon2, inline jobs, `CLIENT_IP_HEADER=x-test-client-ip`, a per-test `RATE_LIMIT_PREFIX` against the real `redis-http`, and overrides `get_settings`, `get_email_sender` and the DB session (rollback on error like production).
- Carry-forward items: rollback isolation is proven in `tests/test_db_isolation.py`; the revision ID came from `alembic revision --autogenerate`; every dependency gets settings through `Depends(get_settings)` and the services take `settings` explicitly (the only `get_settings()` calls left are in `get_engine` and `create_app`, which the tests replace via the DB-session override and the `settings` argument).

**Deviations (smallest reasonable choices)**
1. **`enqueue()` is a request-scoped `JobQueue` object**, not a bare function: `JobQueue(JobContext(db, sender, settings)).enqueue(name, payload)`, injected with `Depends(get_job_queue)`. Inline mode must run the handler in the caller's DB session (tests run in one uncommitted transaction), which a module-level function can't do without hidden global state. Handlers have the signature `handler(payload, ctx: JobContext)`.
2. **Services take `settings: Settings` explicitly** (and `jobs` where they enqueue), so tests can override configuration (carry-forward A5). `derive_key`, `hash_password` and friends take `settings` as their first argument. `RateLimiter` methods take `(name, identifier)` and build the hashed key internally; it also takes `app_env`.
3. `get_me(db, *, user_id)` instead of `get_me(db, principal)`: sign-in has a user ID, not a `Principal`.
4. `sign_up` commits the user, credential, session and audit row in **one** transaction (the design said "commit, then create a session"), then enqueues. If the enqueue fails the user exists and is signed in, and "resend" works.
5. In `sign_up`, an existing email also runs one Argon2 hash and discards it, so the duplicate path costs about the same as a real sign-up (timing). Not in the design; it closes a timing side channel.
6. `safe_redirect` also rejects any backslash and control character (a tab or newline inside `/\t/evil.com` is stripped by browsers into `//evil.com`).
7. `client_ip`: when `CLIENT_IP_HEADER` is set but missing or not an IP, it falls back to the socket peer instead of returning `None` (a shared "unknown" bucket would let one client lock everyone out). Multi-valued headers use the last entry.
8. `QSTASH_*` and `SMTP_*`/`EMAIL_FROM` are now typed settings (they were only environment values before); they stay optional and are checked at use time. `app_base_url` falls back to `https://$VERCEL_BRANCH_URL` only on `preview`; `jobs_backend=inline` is rejected outside `local`/`test`. A malformed `Settings` error with no field location now prints as `SETTINGS`.
9. The QStash `sub` (URL) claim is not checked; the signature, `iss`, `nbf`/`exp` (5 s leeway) and body hash are.
10. All three cookies are cleared on sign-out and on a failed refresh (including `csrf_token`); the SPA re-fetches `/csrf` before its next unsafe call.
11. A bad job payload returns 400 (not 404), so QStash is told the message itself is wrong.

**AC13: Argon2id parameters.** Defaults m = 65536 KiB (64 MiB), t = 3, p = 1, hash 32 bytes, salt 16 bytes (RFC 9106 second recommended profile with p = 1 for a 1-vCPU function). Measured in the dev container: median **142 ms** per verify (min 136, max 164, 10 runs), hash prefix `$argon2id$v=19$m=65536,t=3,p=1$`. A Vercel function should land in the design's 100 to 250 ms range; re-measure after S0-011 deploys. Hashing runs in `asyncio.to_thread`. Tests use t = 1, m = 8192. Memory use of 64 MiB per concurrent sign-in is well inside the default function memory.

**Risks and notes for later tickets**
- Email templates sit in `backend/app/templates/email/*.j2` (non-Python files). S0-011 must confirm they're bundled into the Vercel function (for example `functions.includeFiles` in `vercel.json`); nothing in this ticket checks the bundle.
- IPv6 clients are limited per full address, not per /64. Worth revisiting with the Vercel Firewall rules.
- The sign-in limiter allows an attacker to lock one victim's email for 15 minutes with 5 bad attempts (by design; the limit is per email). The user can still reset the password.
- While I was running the live check I cleared the local Mailpit inbox (a `DELETE /api/v1/messages` with an empty body deletes everything).

**API surface for frontend-dev** (all under `/api/v1/auth`, tag `auth`; `GET /openapi.json` lists all 10 paths, so `make gen-api` works)
| Endpoint | Request | Success | Errors |
|---|---|---|---|
| `GET /csrf` | none | 204, sets `csrf_token` if absent | none |
| `POST /sign-up` | `{name, email, password}` | 200 `{status: "signed_in" or "check_email"}`; cookies only for `signed_in` | 422 (`details[].field` is `body.password` etc., `code` is `password_too_short`/`password_too_long`/`password_blank`), 429 + `Retry-After` |
| `POST /sign-in` | `{email, password}` | 200 `{user: {id, email, name, email_verified, has_password}}` + cookies | 401 `invalid_credentials`, 429 + `Retry-After`, 422 |
| `POST /refresh` | refresh cookie only | 204 + new cookies | 401 and all cookies cleared |
| `POST /sign-out` | none | 204, cookies cleared, idempotent | none |
| `GET /me` | none | 200 `MeResponse` | 401 |
| `POST /password/forgot` | `{email}` | 202 `{status: "accepted"}` | 429, 422 |
| `POST /password/reset` | `{token, new_password}` | 204 (not signed in) | 400 `token_invalid`/`token_expired`/`token_used`, 422 |
| `POST /email/verify` | `{token}` | 204 | 400 `token_*` |
| `POST /email/verify/resend` | none | 202 `{status: "accepted"}` | 401, 429 |

Cookie and CSRF behaviour: `access_token` (HttpOnly, SameSite=Lax, `Path=/api`, 15 min), `refresh_token` (HttpOnly, `Path=/api/v1/auth`, 30 days, sliding), `csrf_token` (**not** HttpOnly, `Path=/`, 30 days, rotated at every sign-in and sign-up and after a refresh). `Secure` outside local and test. Every POST, PUT, PATCH and DELETE under `/api/v1` (signed in or not) must send `X-CSRF-Token` equal to the `csrf_token` cookie, otherwise 403 `csrf_failed`; call `GET /csrf` first when the cookie is missing (also after sign-out or a failed refresh, which clear it). Tokens never appear in bodies. The email links are `{APP_BASE_URL}/verify-email#token=...` and `{APP_BASE_URL}/reset-password#token=...`, and there is also `{APP_BASE_URL}/sign-in` and `/forgot-password` in the sign-up notice. The client must treat the `sign-up` response `check_email` as "Check your inbox to continue." with no "already registered" wording. Error envelope for 429 carries the `Retry-After` header (seconds).

## Test evidence

Commands (all in Docker, on branch `ticket/S0-006-auth-email-password`):
- `docker compose run --rm api ruff check . --fix` and `ruff format .`: All checks passed.
- `docker compose run --rm api mypy app`: Success, no issues in 38 source files.
- `docker compose run --rm api pytest`: **255 passed** (97 before this ticket), about 27 s.
- `docker compose run --rm api alembic upgrade head && alembic downgrade -1 && alembic upgrade head`: clean; head is `c72414eff0b7`. (`tests/test_migrations.py` also runs the cycle on the test database.)
- `docker compose run --rm --no-deps api python -m devtools.smoke`: **11/11 checks passed**, including the QStash callback.
- Live check against the running stack: sign-up through curl gave 200 `signed_in`, the cookies above, `GET /me` 200, and the verification email arrived in Mailpit through the real QStash dev server (signature verified by the new job endpoint). `GET /openapi.json` lists `/api/v1/auth/{csrf,sign-up,sign-in,refresh,sign-out,me,password/forgot,password/reset,email/verify,email/verify/resend}`.

One line per AC (backend half; the frontend parts of AC1, AC9 and AC12 are still open for step 2):
- AC1: `tests/auth/test_sign_up.py::test_sign_up_creates_user_signs_in_and_sends_verification`; `tests/core/test_email_smtp.py::test_smtp_sender_delivers_to_mailpit` (real Mailpit); `tests/core/test_jobs.py` (signature, 401/404, inline, publish request with and without the bypass header); `tests/test_settings.py::test_app_base_url_from_vercel_branch_url_on_preview_only`.
- AC2: `test_sign_up.py::test_password_rules` (3 cases), `::test_duplicate_email_same_status_and_shape`, `::test_duplicate_email_is_case_insensitive`, `::test_sign_up_rate_limit_per_ip`, `::test_invalid_requests_do_not_count_against_sign_up_limit`, `::test_password_is_never_stripped`.
- AC3: `tests/auth/test_sign_in.py::test_sign_in_sets_httponly_cookies`; `tests/auth/test_cookies.py::test_secure_outside_local` (staging, production, preview, local).
- AC4: `tests/auth/test_refresh.py::test_expired_access_then_refresh_rotates`, `::test_reuse_revokes_family`, `::test_revoked_session_refresh_401`, plus `::test_reuse_only_revokes_that_session`, `::test_expired_refresh_token_is_401_and_not_reuse`, `::test_refresh_is_sliding`.
- AC5: `tests/auth/test_sign_out.py::test_sign_out_revokes`, `::test_sign_out_idempotent`, `::test_sign_out_with_only_the_refresh_cookie_revokes`.
- AC6: `test_sign_in.py::test_wrong_email_and_wrong_password_identical`, `::test_unknown_email_and_passwordless_user_still_run_a_password_check`; `tests/auth/test_rate_limit.py::test_five_failures_same_email_then_429_from_any_ip`, `::test_thirty_failures_same_ip_then_429`, `::test_below_limits_never_429`, `::test_redis_unavailable_fails_open`, `::test_email_limit_applies_to_unknown_emails_too`; `tests/core/test_ratelimit.py` (real Redis, fixed window, fail-open).
- AC7: `tests/auth/test_csrf.py` (sign-in and authenticated sign-out: missing, wrong, empty and matching header; GET exempt; every unsafe `/api/v1` operation in the OpenAPI document returns 403 `csrf_failed`).
- AC8: `tests/auth/test_password_reset.py` (identical responses, reset and session revocation, reuse `token_used`, expired, tampered or wrong purpose `token_invalid`, newer link voids older, 6th request 429, per-IP 20).
- AC9: `tests/auth/test_email_verify.py` (success, single use, expired, email changed, resend, 4th resend 429, no-op when verified); UI: `src/features/auth/EmailVerificationBanner.test.tsx` (hidden when verified; Resend calls the API and toasts; 429 toast with wait time) and `forms.test.tsx::VerifyEmailStatus` (fragment token submitted once and stripped; expired state; works when already signed in).
- AC10: `tests/auth/test_me.py` (200 shape, 401 anonymous, cookie only, junk cookie); `tests/auth/test_storage.py::test_secrets_stored_hashed` (Argon2id prefix, HMAC token hashes, no secret in any auth table dump).
- AC11: `tests/auth/test_audit_auth.py` (sign-in success, failure persisting despite the 401, sign-up, sign-out once, password reset, email verification; actor, IP, `created_at`, no raw email or tokens).
- AC12: see the frontend-dev section below (tests listed per criterion).
- AC13: `tests/core/test_passwords.py::test_argon2id_default_params`, `::test_production_defaults_produce_expected_hash_prefix`, `::test_rehash_when_params_change`, `::test_dummy_verify_does_real_work`; timing in the build notes above.
- infra: `tests/core/test_ids.py`, `tests/core/test_security.py` (`safe_redirect`, JWT expiry, tampering, wrong `typ`/issuer/key/`alg=none`, `client_ip`), `tests/core/test_email.py`.
- Tenancy and carry-forward: `tests/test_table_registry.py` (every table classified; the five auth tables are global with a written reason and no `organization_id`; `audit_log` has a nullable, indexed `organization_id`; no update or delete of `AuditLog` anywhere in `app/`); `tests/test_db_isolation.py` (per-test rollback isolation, a second connection sees nothing, a failed request rolls back to the savepoint); `tests/test_tenancy.py::test_signed_in_user_without_organization_has_no_tenant`. No tenant-scoped read path for `audit_log` exists yet, so its read-isolation test belongs to S0-010 / S0-007.

---

## Review
*(code-reviewer)*

**code-reviewer, backend round 1 (2026-12-12): CHANGES REQUESTED.** 2 blocking findings, 10 advisory. See [S0-006-review-1.md](../reviews/S0-006-review-1.md). The frontend half was not reviewed this round.
- B1: The failed-sign-in limiter checks first and counts only after the password verify (`service.py:430-449`), so concurrent bursts bypass AC6. A live check sent 40 parallel wrong-password attempts for one email: 40 got 401 and none got 429. Fix: reserve with `hit` before the verify, undo it on success, and add a concurrency test.
- B2: Sentry's default `include_local_variables=True` sends plaintext passwords and refresh and access tokens (as `SignUpRequest`/`ResetPasswordRequest` locals, `new_password` and `refresh_token`) to Sentry on any unhandled exception. This was verified with the SDK's own serializer. Fix: set `include_local_variables=False`, plus a scrubber denylist or `repr=False` on the password fields, and a test.
- Everything else checked out: Argon2id parameters and rehash, HMAC-only token storage (uuid7 is never used for secrets), constant-time CSRF, rotation with family revocation, the CSRF sweep, cookie flags and paths, enumeration parity, single-use expiring tokens, `safe_redirect`, QStash signature checks, autoescaping, audit coverage, the add-only migration, the tenancy classification and all 11 deviations. Deviation 9 is accepted for now (see A1).


## Build notes (frontend-dev, step 2)

**What changed (all under `frontend/`)**
- Dependencies: `react-hook-form`, `zod`, `@hookform/resolvers`, `@radix-ui/react-label`. API client regenerated (`src/api/schema.d.ts`, `check:api` clean). `routeTree.gen.ts` regenerated by the router plugin.
- `src/api/client.ts`: middleware on the generated client. `onRequest` ensures a `csrf_token` cookie for POST/PUT/PATCH/DELETE (one shared `GET /csrf` in flight) and sets `X-CSRF-Token`; it keeps a clone for retries. `onResponse` on 401 (except sign-in, sign-up, refresh, sign-out, csrf, `password/*`, `email/verify`) runs `refreshOnce()`: single-flight module promise, `navigator.locks("auth-refresh")` when available, skips the call if `localStorage["bm.refreshedAt"]` is under 5 s old. On success the cloned request is retried once with the rotated CSRF value; on failure (or a second 401) `onSessionExpired` runs (registered in `main.tsx`: sets `me` to null, navigates to `/sign-in?redirect=<current>`, no-op on auth pages).
- `src/api/errors.ts`: `ApiError.retryAfter` (from `Retry-After`), `errorDetails()`, `unwrapJson()`.
- `src/features/auth/`: `meQuery` (401 becomes `null`), `hooks` (sign-in, sign-up, sign-out, forgot, reset, verify, resend), `schemas` (Zod, same messages as the backend), `redirect` (`safeRedirect`, same rule as the backend), `serverErrors` (`applyServerErrors`, `formErrorMessage`), `guards`, `useFragmentToken`, `useGoAfterAuth`, `PasswordInput`, `TextField`, `AuthCard`, the four forms, `VerifyEmailStatus`, `EmailVerificationBanner`.
- Routes: `_auth` (public layout) with `sign-in` (search `redirect`, `error`), `sign-up`, `forgot-password`, `reset-password`, `verify-email`; `_builder` guard (`requireSignedIn`, redirect to `/sign-in?redirect=<href>`). `BuilderShell` shows the verify banner and a Sign out button.
- `src/lib/sentry.ts`: already dropped query/fragment from request URLs and breadcrumb url/from/to; extended to scrub `#token=`/`?token=` in `transaction`, `message`, exception values and breadcrumb messages, scrub breadcrumbs inside events, and drop the `Referer` header.
- Tests helpers: `src/test/api.ts` (`stubApi`), `renderRoute` now seeds a signed-in user by default (`{ me: null }` for anonymous, `{ me: "fetch" }` to hit `/me`); test query client uses `staleTime: Infinity`; setup clears the CSRF cookie, localStorage and URL after each test.

**Deviations**
1. `verify-email` and `reset-password` sit under the public `_auth` layout, but the "already signed in, go away" redirect is on `sign-in` and `sign-up` only (not on the layout as designed): otherwise a signed-in user clicking an emailed link would be bounced before the token is consumed.
2. A refresh failure triggered by the guard's own `GET /me` probe does not call `onSessionExpired` (the guard already redirects; calling both would navigate twice). Other requests do.
3. React Query's `ensureQueryData`/`fetchQuery` are deprecated in the installed version (lint error), so the guard uses `queryClient.query({ ...meQuery, staleTime: "static" })` and sign-up uses `staleTime: 0`.
4. Sign-out is a plain header button (no menu), since the shell has nothing else for a user menu to hold yet.
5. Anonymous visits cost up to three requests (`/me` 401, `/csrf`, `/refresh` 401) before the redirect. Accepted; an "is there a refresh cookie" hint is not readable from JS.

**Manual 375 px / desktop check:** not run in a real browser from this environment. Layout is a single column (`max-w-sm`, `px-4`), `h-11` inputs and buttons, 44 px show/hide toggle and links (`min-h-11`); asserted in tests for the toggle and inputs. Please eyeball once in the browser.

## Test evidence (frontend)
In Docker, `docker compose run --rm web npm run ...`: `lint` clean, `typecheck` clean, `format:check` clean, `build` ok, `check:api` "API client is up to date", `test`: **81 passed in 15 files** (was 40 before this step).
- AC12 guard: `src/authGuard.test.tsx` (anonymous `/?tab=1` redirects to `/sign-in?redirect=/?tab=1` and returns to it after sign-in; unsafe redirect falls back to `/`; signed-in visit to sign-in is redirected; sign-out clears and lands on sign-in).
- AC12 silent refresh and CSRF: `src/api/client.refresh.test.ts` (401, refresh, retry with the same body and rotated CSRF; two concurrent 401s make one refresh; failure calls `onSessionExpired`; no refresh after 401 from sign-in or password/forgot; `/me` probe does not navigate), `src/api/client.csrf.test.ts` (fetches `/csrf` when the cookie is missing, sends the header, one shared `/csrf` call, none for GET).
- AC12 screens and states: `src/features/auth/forms.test.tsx` (sign-in validation, loading, 401, 429; password toggle and autocomplete attributes; sign-up client and server field errors, `signed_in`, `check_email` with no "already registered" wording; forgot-password neutral message and 429; reset-password fragment read and stripped, `token_used`/`token_expired`/`token_invalid` states, no-token state; verify-email auto-submit once). `src/features/auth/redirect.test.ts` (safeRedirect cases).
- AC9 UI: `src/features/auth/EmailVerificationBanner.test.tsx`.
- Sentry token scrubbing: `src/lib/sentry.test.ts`.

## Build notes: review round 1 fixes
*(backend-dev; review in `docs/reviews/S0-006-review-1.md`)*

- **B1 (sign-in limit race):** `sign_in_with_password` now reserves a slot on both counters with an atomic `hit()` BEFORE the Argon2 check and raises 429 when `per_email > 5` or `per_ip > 30`. A blocked attempt and a successful sign-in give their slots back through the new `RateLimiter.decr()` (a pipeline `DECR`, followed by `DEL` if it would go negative; fails open). A failed attempt keeps its slot, so only failures stay counted, and fewer than 5 failures still never give a 429. Redis down: `hit()` returns 0, nothing is reserved or released, and the limiter fails open as before.
- **B2 (Sentry):** `include_local_variables=False`, an `EventScrubber` with the default denylist plus `password`, `token`, `secret`, `authorization`, `cookie`, `csrf`, `api_key`, `new_password`, `refresh_token`, and a recursive `before_send` (`scrub_event`) that masks any key containing one of those fragments. `Field(repr=False)` on `password`, `new_password` and `token` in the request schemas. `init_sentry` takes an optional `transport` (used by the test).
- **A1:** `verify_qstash_signature(settings, body, signature, url, now)` now requires the `sub` claim to equal `{JOBS_CALLBACK_BASE_URL}/api/jobs/{name}` (and `sub` is a required claim). **S0-011 note:** staging and production must use separate QStash signing keys, or a message published for one environment still verifies on the other when the callback hosts match.
- **A2:** `Settings` rejects the public `.env.example` `SECRET_KEY` (`PUBLIC_DEV_SECRET_KEY`) and any key with fewer than 16 distinct characters when `APP_ENV` is not `local` or `test`.
- **A3:** `CLIENT_IP_HEADER` is required when `APP_ENV` is `preview`, `staging` or `production`. S0-011 must set it (`x-real-ip`) in every deployed environment.
- **A6:** the audit `email_hash` is now `HMAC-SHA256(derive_key("audit-email"), email)`, truncated to 16 hex characters.
- **A7:** the user's name is no longer rendered in the verification and password-reset emails (the greeting is just "Hi,"). Autoescaping stays on; its test now uses the sign-up notice.
- **A8:** a queue failure after sign-up is logged (`job_enqueue_failed`) and swallowed in both the new-account and duplicate paths, so the response is still 200 and the user can use "resend".
- **A9:** sign-up notices are capped at 3 per recipient per hour (`hit("signup_notice", email, 3600)`), silently; the response is identical when capped.
- **A10:** `reset_password` raises `token_invalid` when the token's email no longer matches the user's current email.
- **Carry-forwards, deliberately unchanged** (they change the cookie contract frontend-dev is building against): **A4** (the CSRF cookie rotates on refresh; a concurrent unsafe request from another tab can get 403 `csrf_failed` and the client should retry once on that code, or the server should rotate only at sign-in) and **A5** (`__Host-` prefix for the CSRF cookie in Secure environments). Decide both before the frontend contract is final.

### Test evidence (round 1)
- `ruff check .` and `ruff format --check .`: clean. `mypy app`: no issues in 38 files.
- `pytest`: **273 passed** (255 before this round; +18).
- `alembic upgrade head`, `downgrade -1`, `upgrade head`: clean (no schema change this round; head `c72414eff0b7`). Smoke: 11/11.
- New tests: `tests/auth/test_hardening.py` (40 parallel sign-ins for one email: at most 5 reach the credential check and the counter ends at 5; 45 parallel from one IP across emails: exactly 30 checked; `decr` never negative and fails open; a successful sign-in releases its slot; Sentry events from a crashing sign-up and a crashing reset contain no password, token or frame locals; the scrubber masks keys recursively; secret fields are absent from model reprs; keyed audit hash; sign-up survives a queue outage, for new and duplicate emails; 6 duplicate sign-ups from 6 IPs send 3 notices with identical responses; a reset link for a changed email is `token_invalid`). `tests/core/test_jobs.py` covers `sub` mismatch (wrong job, wrong environment). `tests/test_settings.py` covers A2 and A3. `tests/core/test_email.py` covers autoescape and the missing name. `tests/test_sentry.py` asserts `include_local_variables=False`.

Orchestrator browser check (2026-12-12, 375x812 mobile emulation, local stack): anonymous / redirects to /sign-in?redirect=/; sign-up inline validation (password under 10 chars); sign-up with a valid account signs in and lands on Home with the verify banner; the verify link from Mailpit shows "Email verified" and the token is stripped from the URL; the banner is gone after Continue; Sign out lands on /sign-in; a wrong password shows "Email or password is incorrect."; the correct password signs in to Home. No horizontal overflow; no runtime errors after a clean load. Advisory for frontend-dev: a server 422 on email shows the raw email-validator message (for example for .test domains); map it to friendly text. Frontend checks: 15 files, 81 tests, lint, typecheck, format and build green.

**Frontend follow-ups (frontend-dev)**
- Server 422 on `body.email` now shows "Enter a valid email address." instead of the email-validator text (`serverErrors.ts`); password codes are unchanged. Test: `forms.test.tsx` "shows friendly text for a server 422 on the email field".
- Backend advisory A4: on a 403 `csrf_failed` for an unsafe request, the client middleware re-reads the `csrf_token` cookie (calling `GET /csrf` if missing) and retries once, straight through `fetch`, so a second `csrf_failed` is never retried. Tests in `api/client.csrf.test.ts`: retry succeeds with the fresh token, retry after the cookie vanished fetches `/csrf`, a second `csrf_failed` is returned (2 calls total), other 403s are not retried.
- Re-run in Docker: lint, typecheck, format:check, build clean; tests **86 passed**.

**code-reviewer, backend round 2 (2026-12-12): APPROVE (backend).** 0 blocking findings, 3 new advisory ones (A11-A13); A4 and A5 are carried forward. See [S0-006-review-2.md](../reviews/S0-006-review-2.md). The frontend half is still to be reviewed.
- B1 is fixed and verified live. 40 parallel wrong-password sign-ins now give 5 x 401 and 35 x 429 (round 1: 40 x 401). A Redis probe showed `decr()` can't be abused: 60 concurrent successful reservations left a count of 5 failures unchanged, with its TTL intact.
- B2 is fixed and verified through the real `init_sentry`: none of the 8 secret values (passwords, reset, refresh and access tokens, an Argon2 hash, nested extras) appears in the captured events.
- A1, A2, A3, A6, A7, A8, A9 and A10 are fixed with tests. pytest: 273 passed; ruff, format and mypy are clean (re-run by the reviewer).

Orchestrator follow-up (2026-12-12): backend round 2 APPROVE. A11 applied: the engine uses `hide_parameters=True`, so DB errors never echo bound values into messages or Sentry (test in tests/test_db_isolation.py). pytest 274 passed. Carry-forwards: A4 (frontend retry-once on csrf_failed now in place), A5 (__Host- cookie prefix), A12 (decr negative-key cleanup race, negligible), A13 (sentry-sdk send_default_pii deprecation warning).

**code-reviewer, frontend round 1 (2026-12-12): CHANGES REQUESTED** (recorded by the orchestrator; see [S0-006-frontend-review-1.md](../reviews/S0-006-frontend-review-1.md)). B1: the onSessionExpired handler throws TypeError (it concatenates the router's parsed search object), so a failed refresh never reaches sign-in; the handler was untested. 9 advisories (A1 to A9); A1, A3, A4, A5 and A9 are being fixed with B1, and A2, A6, A7 and A8 are noted. Everything else checked out: single-flight refresh, CSRF and its one-time retry, fragment-token stripping and Sentry scrubbing, safe redirects, no guard loops, no enumeration wording, accessibility, Rule 5.

**Frontend review round 1 fixes (frontend-dev)**
- B1: the handler moved to `features/auth/sessionExpired.ts` and uses `router.state.location.href` (no cast). Any exception thrown by the handler is swallowed in `notifySessionExpired`, so `onResponse` always returns the original 401. Tested with the REAL handler in `sessionExpired.test.tsx`: from `/?tab=1` (the only builder route today, so used instead of `/x`), a 401 then a refresh 401 lands on `/sign-in?redirect=/?tab=1`, sign-in returns to `/?tab=1`, the call resolves with 401; no navigation on auth pages; a throwing handler never escapes (`client.refresh.test.ts`).
- A1: only a refresh 401 counts as an expired session; 5xx, network errors and blocked localStorage return the original 401 without signing out (tested).
- A3: tests for the 5 s `bm.refreshedAt` skip, an older stamp, and the `navigator.locks` call.
- A4: only `password/forgot` and `password/reset` are excluded from refresh.
- A5: a successful reset sets `me` to null (tested).
- A9: the fragment token is read and stripped in the state initializer (a module stash covers StrictMode's second initializer call, cleared on unmount).
- Left as notes: A2 (the csrf_failed retry goes straight to fetch and skips the 401 refresh path; harmless in the cross-tab case), A6 (a failed `POST /sign-out` still clears client state and navigates; a reload may sign the user back in), A7 (the show/hide toggle changes both `aria-label` and `aria-pressed`, and `pr-12` replaces a caller's className).
- Re-run in Docker: lint, typecheck, format:check, build clean; tests **95 passed in 16 files**.

Orchestrator (2026-12-12): A8 closed. Desktop check at 1280x800: signed-in shell shows the sidebar (Home, Client portal, Sub portal), the Home status card and Sign out, with no overlap. The three justified eslint-disable lines (two TanStack redirect throws, one control-character regex) are accepted.

**code-reviewer, frontend round 2 (2026-12-12): APPROVE** (recorded by the orchestrator; see [S0-006-frontend-review-2.md](../reviews/S0-006-frontend-review-2.md)). B1 verified against the real router (four URL shapes round-trip exactly, never throws); A1, A3, A4, A5 and A9 verified. New advisories A10 (clear the fragment stash after the first read) and A11 (a fragment-only change on an open page reuses the old token) are low priority and carried forward.
