# Review: S0-008, round 4 (targeted: rebase integration commit)

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/S0-008-social-login-google-apple` @ `2253789` "fix(auth): integrate S0-008 with main after rebase" (docs follow-up `b7c4ec2`) |
| Reviewed | 2026-12-12 |
| Scope | Only `2253789`: lock order (magic-link consume, reset), rehash before the lock, merged `/auth/config`, tenancy registry entries, the changed S0-009 config test, FE `rate_limited` link message. S0-008 itself was approved in round 3. |
| Checks run (Docker, worktree `C:\Code\hb-wt\S0-008`, project `hb-s0008`) | `api pytest tests/auth tests/tenancy -q` → **383 passed** (3 known Sentry deprecation warnings). `ruff check .` clean, `ruff format --check .` 126 files formatted, `mypy app` clean (49 files), `mypy --explicit-package-bases -p tests.tenancy` clean. `web npm run typecheck` clean; `vitest oidc.test.ts AccountSettings.test.tsx` 44 passed; `npm run check:api` "API client is up to date". |
| Reviewer probes (scratch copy of `git archive HEAD backend`, mounted read-only at `/probe`; nothing written to the worktree) | (1) Consume holds its link row and waits on the user lock, then a reset starts: the reset queues behind the consume, the consume commits its session, and the reset revokes it. No deadlock, no live session. (2) The reset holds the user lock (paused in `revoke_all_sessions`), then a consume of an outstanding link starts. On HEAD the consume waits on the reset's void and is refused (`TokenUsedError`), and no live session is left (4 of 4 runs green). With the old order mutated back in (void after the user lock), Postgres raises **`deadlock detected`**. This confirms both the bug the commit fixes and the fix itself. |

## Blocking findings
None.

## Verification notes (by question)

**1. Lock order.** Every path takes `auth_tokens` rows before the `users` row:
- `reset_password` (`service.py:719-730`): spend the reset token, then Argon2 (no locks), then `_void_sign_in_links` (SIGN_IN token rows), then `_lock_user_row`. The order is token → token → user.
- `sign_in_with_link` (`service.py:875-879`): spend the link token, then `_lock_user_row`. The order is token → user.
- `verify_email`: spend the token, then an implicit user-row UPDATE at flush. The order is token → user (unchanged).
- `sign_in_with_password`, `reclaim_unverified_account`, the OIDC `_resolve`/link paths, and `set_password`/`unlink_identity`/`remove_password` lock the user only (plus sessions after it). None of them touches `auth_tokens` (`grep AuthToken` in `identity_service.py` is empty).
- The job paths `send_sign_in_link` (insert only), `send_password_reset_email` and `send_verification_email` (supersede UPDATE on token rows) never lock the user. `refresh_session` takes no user or token lock.

So there's no cycle. The reset still revokes every session after it holds the user lock, in the same transaction as the void. A link consume is either serialized before the reset (its session is committed, and `revoke_all_sessions`, a new READ COMMITTED statement, revokes it) or after the reset (the link is already voided, so it's refused). Probes 1 and 2 above cover both orders. The reset path is still serialized against the password sign-in, unchanged from round 3.

**New tests exercise the locks.**
- `test_reset_waits_for_a_password_sign_in_holding_the_user_lock` (`test_prehijack.py:554`) pauses the sign-in inside `create_session` while it holds the lock. It verifies the user first, so the reset makes no implicit user-row write, and it requires the reset to be blocked by that exact backend pid. With `db.get` in place of the lock, the reset finishes without waiting, `_wait_until_blocked` raises, and the session would also survive. The builder's mutation evidence matches this reading.
- `test_magic_link_consume_waits_for_the_user_lock` (`:632`): with `db.get`, the email check runs before any wait, and the consume returns "signed in". It either never blocks or blocks only on the `email_verified_at` flush after the check. Either way the `== "refused"` assertion fails. Both tests are meaningful.

**2. Rehash.** `rehash` is computed before the lock (`service.py:537-538`) and assigned to `credential.password_hash` only on the success path (`:562-563`), after the locked re-check with `compare_digest`. On every failure branch it is discarded: nothing is flushed, and the commit only writes the audit row. The new hash is of the same, just-verified password and is written while the user lock is held. `test_sign_in_rehashes_outdated_password_hash` passes.

**3. `/auth/config`.** There's one route (`router.py:253`) returning `providers` (from `enabled_providers`) and `dev_login=settings.dev_login_enabled`. `dev_login_enabled` is `dev_login and app_env == "local"`, the settings validator refuses `DEV_LOGIN` outside local, and the dev router is mounted only when `APP_ENV=local`. `providers` becoming required only tightens the OpenAPI contract, the regenerated client is current, and FE typecheck is clean.

**4. Tenancy registry.** `auth_identities` is in `GLOBAL_TABLES` (`registry.py:139`). It is user-keyed and has no `organization_id`, so that is correct. The six routes are in `GLOBAL_ROUTES` (`:180-197`) with accurate reasons. The referenced `test_cannot_see_or_unlink_other_users_identity` exists. `harness.py` and the coverage tests are untouched by this commit (the diff only adds registry entries), so the coverage, stale-entry and unclassifiable-route checks are as strict as on main. `pytest tests/tenancy` passes.

**5. S0-009 config test.** `test_magic_link.py:500` now asserts the exact key set and `dev_login is False`. The exact provider values are still pinned by `tests/auth/oidc/test_oidc_config.py::test_config_lists_enabled_providers` (`{"providers": ["google"], "dev_login": False}`) and `::test_config_is_empty_without_oidc_settings` (`{"providers": [], ...}`), and `test_dev_login.py` covers `dev_login` true in local. Nothing is hidden.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A-1 | `backend/tests/auth/oidc/test_prehijack.py` (new test) / `backend/app/modules/auth/service.py:721-726` | The deadlock this commit fixes has no regression test. `test_magic_link_consume_waits_for_the_user_lock` stays green if the void moves back after `_lock_user_row`. Reviewer probe 2 shows that mutation produces `deadlock detected` (a 500 for one of the two requests). Add a test like it: pause `reset_password` in `revoke_all_sessions` while it holds the user lock, start `sign_in_with_link` on an outstanding link, require it to be blocked by the reset's pid, release, then assert that the reset succeeds, the consume is refused (`TokenUsedError`) and no live session remains. The probe source is at `C:\Users\Khatke\AppData\Local\Temp\claude\s\770147956184\scratchpad\probe\backend\tests\auth\oidc\test_probe_reset_vs_link.py`. |
| A-2 | `backend/app/modules/auth/service.py:177-183` | The `_lock_user_row` docstring states the lock-before-reread rule but not the new global order ("auth_tokens rows before the users row"). That order is recorded only in a comment inside `reset_password`. Putting it in the helper's docstring would keep future token-touching paths (invites, email change) from reintroducing a user → token order. |
| A-3 | `frontend/.tanstack/` | An untracked router-plugin cache directory is in the worktree (it was there before this review). Add it to `.gitignore` so it isn't committed by accident. |
| A-4 | carry-over | Round 3 A3 (reclaim notification email, squatter-created orgs) stays on the follow-up and invite tickets as agreed. |
