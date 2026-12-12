# 0003: Libraries and primitives for in-house auth

| Field | Value |
|---|---|
| Status | accepted |
| Date | 2026-12-11 (proposed and accepted) |
| Author | cto-architect |
| Related tickets | S0-006, S0-007, S0-008, S0-009 |

## Context
`tech-stack.md` §4 fixes the auth design: Argon2id via `argon2-cffi`, social login "handled by `authlib`", an access JWT plus a rotating refresh token in cookies, and signed, single-use, hashed magic-link tokens. It doesn't name:
- a library for JWTs (our access tokens, verifying Google and Apple ID tokens, Apple's ES256 client secret, QStash callback signatures),
- a library for validating email addresses,
- a source of UUIDv7 keys (§5), which Python 3.12 doesn't have built in.

Authlib's own JOSE module (`authlib.jose`) is deprecated in favor of its sister project `joserfc`. So "authlib for everything" isn't a stable long-term option.

## Options considered
1. **authlib for the OAuth client + PyJWT[crypto] for all JWT work + `pydantic[email]` + an in-house `uuid7()`**
   - Pros: PyJWT is the most widely used, best-typed Python JWT library. It's small and already depends on `cryptography`, which authlib also needs, so the bundle barely grows. `email-validator` is pydantic's official extra. A `uuid7()` function is about 15 lines (RFC 9562) with a unit test.
   - Cons: two packages touch JOSE (authlib internally, PyJWT in our code).
2. **authlib + joserfc**: same maintainer as authlib. Cons: a smaller community and less familiar to reviewers. No real advantage over PyJWT.
3. **Drop authlib and write the OAuth code flow by hand with httpx + PyJWT**
   - Pros: one fewer dependency. The flow is about 60 lines.
   - Cons: contradicts §4 as written, and we'd own the PKCE and token-exchange details ourselves.
4. **`uuid6` / `uuid-utils` packages for UUIDv7**: a dependency for about 15 lines of code. Python 3.14 adds `uuid.uuid7()`, so we can switch when we upgrade.

## Decision
Option 1:
- **authlib** (`AsyncOAuth2Client`): builds authorization URLs (PKCE S256) and exchanges codes for tokens.
- **PyJWT[crypto]**: every JWT encode and verify. We don't use authlib's Starlette session integration. OIDC transaction state lives in a short-lived signed cookie, which is stateless and serverless-safe.
- **`pydantic[email]`**: `EmailStr`.
- **In-house `app/core/ids.uuid7()`**: replaced by `uuid.uuid7()` when we move to Python 3.14.

Things we deliberately avoid, to keep the bundle lean:
- **`python-multipart`**: the one form-encoded endpoint, Apple's `form_post` callback, parses its raw body with `urllib.parse`.
- **`respx`**: tests fake providers with `httpx.MockTransport`, which is built into httpx.
- **The `upstash-redis` SDK**: rate limiting calls the Upstash REST API with httpx, as the S0-003 smoke test already does.

## Consequences
- Runtime dependencies added: `argon2-cffi` (already named in §4), `authlib` (already named), `PyJWT[crypto]`, `email-validator` (via `pydantic[email]`), `jinja2` (already named in §3). No dev dependencies added.
- Note (S0-008, 2026-12-12): authlib 1.9 pulls in `joserfc` as a transitive dependency. That's fine: we never import it, and all JWT work stays on PyJWT (option 2 rejected `joserfc` only as a direct dependency). authlib is pinned to `>=1.9.11,<1.10` because `oidc.py` filters a 1.9-specific httpx deprecation warning.
- Bundle size should be checked once in S0-011. `cryptography` is the largest of these and is needed either way.
- Changes to `tech-stack.md`, applied only after acceptance:
  - §4 "Social login rules" row: append "authlib handles the OAuth client; PyJWT handles all JWT signing and verification".
  - §3 add a row: "IDs | in-house `uuid7()` until Python 3.14's `uuid.uuid7()`".
