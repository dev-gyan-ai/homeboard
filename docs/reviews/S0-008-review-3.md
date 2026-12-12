# Review: S0-008, round 3 (targeted re-check)

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/S0-008-social-login-google-apple` @ `5de621d` (fix for round 2 B1, A1, A2) |
| Reviewed | 2026-12-12 (targeted: round 2 B1 closure, plus a check that the A1/A2 changes add no new blocking issue) |
| Checks run | Compose project `hb-s0008`, from the worktree. `docker compose run --rm api pytest tests/auth -q` gave **248 passed**. `tests/auth/oidc/test_prehijack.py` was run **5 times** and gave 9 passed each time (3.2 to 3.6 s). Full `pytest` gave **500 passed** (3 warnings, the known Sentry `send_default_pii` deprecation). `ruff check .` is clean and `mypy app` reports no issues (47 files). **Mutation probes** (a scratch copy of `service.py` mounted read-only over the container file; the worktree was not touched): (1) with the `credential_changed` re-check removed, `test_password_sign_in_waiting_on_the_takeover_gets_no_session` and `test_old_password_sign_in_waiting_on_a_reset_gets_no_session` **fail**, so the tests guard the fix. (2) With `reset_password`'s `_lock_user_row` replaced by a plain `db.get`, all 248 auth tests **still pass** (see A1). |

## Round 2 follow-up
| Round 2 item | Status | Evidence |
|---|---|---|
| B1: password sign-in and `reset_password` race the reclaim | **Fixed** | `sign_in_with_password` (`service.py:475-555`). The Argon2 verify runs before any lock is taken. Only on success does it take `_lock_user_row` (`SELECT … FOR UPDATE`, `populate_existing`), then re-read the hash with a column select (`_current_password_hash`, so the identity map is bypassed). It refuses with `InvalidCredentialsError`, audited as `reason="credential_changed"` (`:524`), when the credential is gone, the user is gone, or `hmac.compare_digest` doesn't match the verified hash. `create_session` runs only after that check, while the lock is still held. Postgres runs READ COMMITTED, so the statements after the lock see the reclaim's committed delete. `reset_password` (`:675-708`) consumes the token, hashes the new password (slow, before the lock), then takes `_lock_user_row` (`:689`), re-checks `user.email` against the token under the lock, reloads the credential with `populate_existing`, writes the new hash and calls `revoke_all_sessions`. **Lock order:** the sign-in takes no row lock before the user row; the reclaim takes the user row first (by email `FOR UPDATE`, `identity_service.py:301`), then identities, the credential and sessions; the reset takes the `auth_tokens` row first, then the user. No path takes the user row and then an `auth_tokens` row (`issue_token(supersede=True)` runs only in the job handlers, which hold no user lock). So there is no cycle and no deadlock. Race tests: takeover first (`test_prehijack.py:451`), reset first (`:471`), and sign-in first, then revoked by the takeover (`:516`). All stable. |
| A1: rate-limited link callback lands on `/sign-in` | Fixed, nothing new found | `_link_transaction_or_none` (`identity_router.py:119-137`) reads the cookie (with a length cap) and uses `oidc.decode_transaction`, which checks the HS256 signature with the derived `oidc-tx` key, `typ`, `exp` and `intent`. The provider must match the path and `intent` must be `link`. No audit, Redis or network call is made. The redirect target is `tx.redirect`, signed by the server and made safe at `start`, and it goes through the same `_failure_location` → `_app_url` path that the existing link-failure redirects already use. So there is **no open redirect**: a cookie signed with the wrong key falls back to `/sign-in` (covered in `test_rate_limited_link_callback_returns_to_the_link_page`). The transaction cookie is still cleared, and the provider is never contacted. |
| A2: `_wait_until_blocked` counts any lock waiter | Fixed | It now filters on `pg_blocking_pids(pid)` containing the holder's `pg_backend_pid()`, and it rolls back on each poll so it gets a fresh `pg_stat_activity` snapshot. |

**Other session-creating paths on this branch:** `create_session` is called from `sign_up` (`service.py:457`, a brand-new user row created in the same transaction, so there is nothing to reclaim yet), `sign_in_with_password` (now locked), and the OIDC `_sign_in` (`identity_service.py:108`). The OIDC path is reached from the returning-identity path (locked and re-checked, `:283-293`), the existing-email path (locked by email, `:301-329`) and the new-user path (`:354`). The link flow does not create sessions. `refresh_session` only rotates within an existing session and requires `revoked_at IS NULL`, and access tokens are checked against a live session. No path skips the lock.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/tests/auth/oidc/test_prehijack.py:471-513` (guards `service.py:689`) | `test_old_password_sign_in_waiting_on_a_reset_gets_no_session` runs `reset_password` inside the harness's lock-holding transaction. So the test proves the **sign-in** side waits and re-checks, but it never exercises `reset_password`'s own `_lock_user_row`. Mutation probe 2 showed that replacing that lock with `db.get` leaves every test green. Without the lock, the opposite order is open: the sign-in passes its re-check under the lock, the reset updates the credential (that doesn't conflict with the sign-in's user lock), revokes sessions (it can't see the uncommitted session), and commits, and then the sign-in commits a live session made with the old password. The code is correct today, so this is a regression guard, not a bug. Add a race where the **sign-in** connection holds the user lock (for example, a holder that takes the lock and re-check and then pauses) while `reset_password` runs in its own task, and assert that the reset blocks until the sign-in commits and that the sign-in's session ends up revoked with `PASSWORD_RESET`. |
| A2 | `backend/app/modules/auth/service.py:541-542` | When `needs_rehash` is true, the Argon2 rehash now runs while the user row lock is held. This only happens after a parameter change, it serializes at most that user's own sign-in methods, and it's correct. Optionally, compute the new hash before `_lock_user_row` (you already have the plaintext and the verified result) to keep the lock short. |
| A3 | carry-over | Round 2 A3 (notification email on reclaim, and squatter-created organizations) stays on the follow-up and invite tickets as agreed. |

## Acceptance-criteria coverage
Unchanged from round 2, except:

| AC | Covered by test? | Notes |
|---|---|---|
| AC4 | yes | Route (a), route (b), the verified control, and the OIDC sign-in, link, set-password **and password sign-in** races (takeover first, sign-in first, and reset) are all tested and pass. The mutation probe confirms the new tests fail without the re-check. |
| AC9 | yes | Plus `test_rate_limited_link_callback_returns_to_the_link_page` |
