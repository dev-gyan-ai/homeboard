# Review: S0-006 (backend half), round 2

| Field | Value |
|---|---|
| Verdict | APPROVE (backend). The frontend half is not reviewed yet. |
| Branch / commit | `ticket/S0-006-auth-email-password`, uncommitted working tree on top of `bc2fd3a` (`backend/**` only) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest`: **273 passed** (37.7 s), with 2 Sentry `DeprecationWarning`s. `ruff check`, `ruff format --check` and `mypy app` are clean. I also ran three probes myself against the running stack (below). |

## Round-1 blocking findings

| # | Status | Evidence |
|---|---|---|
| B1 (the sign-in limiter could be bypassed by parallel requests) | **Fixed** | `service.py` `sign_in_with_password` now reserves slots with an atomic `hit()` on `login_email` and `login_ip` **before** the Argon2 check. A blocked attempt and a successful sign-in each give their slot back through `_release_login_slots` (and only when `hit` returned more than 0, so a fail-open 0 releases nothing). **Live probe** (40 parallel wrong-password sign-ins, one unknown email, one IP, same as round 1): **5 x 401 and 35 x 429**, and the next sequential attempt also gets 429. The round-1 result was 40 x 401. Tests: `tests/auth/test_hardening.py::test_parallel_wrong_password_attempts_are_capped` (real Redis, a 150 ms simulated verify, at most 5 checked, at least 35 limited, the counter settles at 5) and `::test_parallel_attempts_from_one_ip_are_capped_at_thirty`. |
| B1 follow-up: can `decr()` be abused? | **Not abusable** | Each request's net effect on a counter is +1 for a failure and 0 for a success or a 429, and that holds in any interleaving, because `INCR` and `DECR` are atomic and a request only undoes its own reservation. **Redis probe:** I recorded 5 failures, then ran 60 concurrent hit-then-`decr` "successes" against the same key. The count stayed at **5** with the TTL intact at 897 s, because `DECR` keeps the TTL and `EXPIRE ... NX` never extends the window. `decr()` on a missing key leaves no key behind (count 0, no TTL-less negative key). A burst of successful sign-ins, for example an attacker signing into their own account from the same IP, therefore can't erase earlier failures. Only someone who already knows the password can produce a success. Test: `::test_successful_sign_in_releases_its_reservation`, `::test_decr_never_goes_negative_and_fails_open`. |
| B2 (Sentry frame locals leaked secrets) | **Fixed** | `app/core/sentry.py` now sets `include_local_variables=False`, adds an `EventScrubber` (`recursive=True`, a denylist extended with `password`, `token`, `secret`, `cookie`, `csrf`, `new_password`, `refresh_token`, ...) and a `before_send` that masks any key containing a credential fragment, at any depth. The secret fields are `Field(repr=False)`: `SignUpRequest(...)` now prints without `password`. **Probe through the real `init_sentry` with a capturing transport:** a crashing frame holding a `SignUpRequest`, a `ResetPasswordRequest`, `new_password`, `refresh_token`, `access_token` and an Argon2 hash, plus extras with nested `Refresh_Token` and `newPassword` keys. **All 8 secret values were absent** from both events. Tests: `::test_sentry_event_from_a_crashing_sign_up_has_no_password`, `::..._reset_has_no_token_or_password`, `::test_scrubber_masks_credential_keys_recursively`, `::test_secret_fields_are_not_in_model_reprs`. |

## Round-1 advisory findings (spot-checked)

| # | Status | Note |
|---|---|---|
| A1 | Fixed | `verify_qstash_signature` now requires `sub` and compares it with `callback_url(settings, name)`, the same function `enqueue` publishes to (`jobs.py:91-138`). Signature tests are updated. backend-dev reports smoke 11/11 with the real QStash callback. |
| A2 | Fixed | `PUBLIC_DEV_SECRET_KEY` and any key with fewer than 16 distinct characters are rejected outside local and test (`config.py:74`), with a test. |
| A3 | Fixed | `CLIENT_IP_HEADER` is required on preview, staging and production (`config.py:79-86`), with a test. |
| A4 | Carried forward | The CSRF cookie still rotates on every refresh (cross-tab 403 race). Track it with the frontend round. |
| A5 | Carried forward | `__Host-` prefix for the CSRF cookie. |
| A6 | Fixed | `email_hash` is now an HMAC with `derive_key("audit-email")` (`service.py:101-104`), with a test. |
| A7 | Fixed | The verification and reset templates no longer render `name`. |
| A8 | Fixed | `_enqueue_quietly` logs only the job name and exception type and doesn't fail the sign-up. Both the new and the duplicate path use it, so the responses stay identical. Tests cover both paths. |
| A9 | Fixed | At most 3 sign-up notices per address per hour, enforced silently (`service.py:424`), with a test. |
| A10 | Fixed | `reset_password` rejects a link whose email no longer matches the user (`service.py:648`), with a test. |

## Blocking findings
None.

## Advisory findings (new)
| # | File:line | Suggestion |
|---|---|---|
| A11 | `backend/app/core/db.py` (`create_async_engine`) | SQLAlchemy `DBAPIError` messages include the bound parameters (`[parameters: (...)]`), so an `IntegrityError` or `OperationalError` on an insert into `password_credentials` or `users` puts an Argon2 hash or an email into the exception value that Sentry receives. The key-based scrubber can't mask a value inside a message string. Pass `hide_parameters=True` to the engine. |
| A12 | `backend/app/core/ratelimit.py:78-86` | `decr()` runs `DECR` and then, separately, `DEL` when the result is negative. That only happens when the key expired mid-request, and a concurrent `INCR` landing between the two calls would lose one reservation. The impact is negligible; an atomic Lua `EVAL` (or `SET key 0 KEEPTTL`) would close it if you want it exact. |
| A13 | `backend/app/core/sentry.py:56` | sentry-sdk 2.78 deprecates `send_default_pii` in favour of `data_collection` (2 warnings in the test run). Migrate when convenient, keeping PII collection off. |

## Acceptance-criteria coverage (backend)
This is unchanged from round 1, except that **AC6 is now fully covered**: the sequential limits and the concurrency caps for both the per-email and the per-IP limit all have tests. AC1, AC2, AC3, AC4, AC5, AC7, AC8, AC10, AC11 and AC13 are covered. The backend parts of AC1 and AC9 are covered. AC12 and the frontend parts of AC1 and AC9 are left for the frontend review.
