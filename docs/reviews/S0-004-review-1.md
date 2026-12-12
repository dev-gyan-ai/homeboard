# Review: S0-004, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S0-004-backend-skeleton`, uncommitted working tree on top of `08eced1` |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q` gave 56 passed; `ruff check .` passed; `ruff format --check .` reported 38 files already formatted; `mypy app` found no issues in 19 files. I also ran two probe scripts in the `api` container against `app.core.money.Money`, one directly through Pydantic and one through a FastAPI route on `create_app()`. They are scratch files and are not part of the repo. |

Overall the skeleton is solid and follows the Technical approach closely:
- The middleware is pure ASGI. The 500 safety net keeps `X-Request-ID` and puts no exception text in the body.
- Validation errors do not echo input. Settings errors name the variable and do not leak the URL.
- `TenantContext` fails closed with 401. Docs and dev routes are gated by environment.
- The engine uses NullPool with `statement_cache_size=0`. Nothing is kept in memory between requests except immutable config and the engine object.
- The test-DB guard works, and each test runs in a transaction that is rolled back.
- Every library is listed in `tech-stack.md`.

One money-validation bug blocks approval.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/core/money.py:37-41` (with `:15-17`, `:20-34`) | `_quantize_and_bound` calls `quantize_money()` **before** the range check. `Decimal.quantize` raises `decimal.InvalidOperation` when the result needs more than the context precision (28 digits). `InvalidOperation` is an `ArithmeticError`, not a `ValueError`, so Pydantic does not turn it into a validation error and it escapes as an unhandled exception. I confirmed this in the container: `"1e30"`, `"1E+999999"` and `"99999999999999999999999999999"` all raise `InvalidOperation` from `model_validate` / `model_validate_json`. Through a real route on `create_app()`, `POST {"amount": "1e30"}` returned **500 `internal_error`** and logged `unhandled_exception`, where it should have returned 422. | Any client can send an out-of-range string to any future money field (estimates, invoices, payments, change orders) and get a 500 instead of a field-level 422. Each such request also produces an `unhandled_exception` log and a Sentry event, so it can be used to flood error reporting. The frontend cannot show "amount out of range" on the field. Every later ticket builds on `Money`, so the bug would spread. | Check the range on the **unrounded** value first, then quantize. For example, in `_quantize_and_bound`, `if abs(value) >= _LIMIT: raise ValueError("Money amount is out of range")`, then quantize. You can also wrap the quantize in `try/except InvalidOperation: raise ValueError(...) from None`. Add these to `test_invalid_or_out_of_range_rejected`: `"1e30"`, `"1E+999999"`, a 29-digit integer string, and a `model_validate_json('{"amount": "1e30"}')` case. Optionally add a route-level test asserting 422 `validation_error` with `details[0].field == "body.amount"`. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/core/money.py:48` | `PlainSerializer` defaults to `when_used="always"`, so `model_dump()` in Python mode also returns `str` (verified: `{'amount': '10.00'}`). Suppose a later service does `Model(**dto.model_dump())` or `insert(...).values(**schema.model_dump())`. Strings then reach asyncpg `NUMERIC` binds or Python arithmetic, where `"1.00" + "2.00"` concatenates. Use `when_used="json"` so Python code keeps `Decimal` and only JSON gets strings, and add a test that `model_dump()["amount"]` is a `Decimal`. |
| A2 | `backend/app/core/money.py:38` | Negative zero survives: `"-0.001"` serializes as `"-0.00"` (verified). That would show up on invoices and line totals. Normalize zero after quantizing, for example `if result == 0: result = CENT * 0`, and add a test. |
| A3 | `backend/app/core/money.py:27,49` | The input is more permissive than the advertised schema. `"1_000.5"`, `"1e2"` and `" 10 "` are accepted (verified), while the OpenAPI pattern `^-?\d{1,12}\.\d{2}$` (shared by input and output because `separate_input_output_schemas=False`) says otherwise. Decide on one contract. Either validate string input with a regex like `^-?\d{1,12}(\.\d{1,2})?$` (after deciding whether more than 2 input decimals are allowed and rounded), or relax the schema pattern. Underscore and exponent forms are almost certainly unintended. |
| A4 | `backend/app/core/errors.py:129-133` | The `StarletteHTTPException` handler drops `exc.headers`. That removes `Allow` on 405 now, and later `WWW-Authenticate` and `Retry-After` on 429. Pass `headers=exc.headers` through `error_response` to `JSONResponse`. |
| A5 | `backend/app/main.py:22-25`, `backend/app/core/db.py:40`, `backend/app/modules/system/router.py:19`, `backend/app/dev/router.py:35,43` | `create_app(settings)` uses the `settings` argument only for app construction. Dependencies (`get_settings`, `get_engine`) still read the global environment. An app built with `model_copy(update=...)` (as in `test_dev_routes_only_in_local`) therefore serves dependencies with different settings than it was built with. Set `app.dependency_overrides[get_settings] = lambda: settings` inside `create_app`, or document that the argument only affects construction. |
| A6 | `backend/app/core/tenancy.py:23-32` | `bind_tenant_to_log` reaches the middleware's `request_completed` line only if it is called from an **async** dependency. Sync dependencies run in a threadpool with a copied context, so the binding is lost. Add a docstring note that `get_tenant_context` must stay `async def`. In S0-007, add a test that `request_completed` carries `organization_id` and `user_id` for an authenticated request (AC4's "once known" part, end to end). |
| A7 | `backend/app/core/sentry.py:13-19` | `send_default_pii=False` does not stop Sentry from attaching request bodies, which the default `max_request_body_size` allows. Bodies will contain client names, addresses and amounts. Consider `max_request_body_size="never"`, or a `before_send` scrubber, before real data exists. |
| A8 | `backend/migrations/versions/20261212_a1b2c3d4e5f6_extensions.py:3,12` | The revision ID `a1b2c3d4e5f6` and the create date are hand-written, while the design says to use Alembic's random IDs. This is harmless here, but generate future revisions with `make migration` so no hand-picked or colliding IDs get in. |
| A9 | `.env.example` | `SENTRY_TRACES_SAMPLE_RATE` and `GIT_COMMIT_SHA` are new optional settings but are not listed (CLAUDE.md rule 9). Add them, commented, with their defaults. |
| A10 | `backend/tests/test_request_id.py:12-16`, `backend/tests/test_health.py:20-23` | The `log_client` fixture returns an `AsyncClient` that is never closed; use `async with` and `yield`. The dead engine in `test_health_db_down` is never disposed. Also, nothing yet proves the rollback isolation of AC7 (no tables exist). Add a "write in test A, absent in test B" check with the first table in S0-006. |
| A11 | `backend/app/modules/system/router.py:15-29` | `/api/health` is unauthenticated and opens a fresh DB connection per call (NullPool). That is fine for now, but put it in the rate-limit plan (or a short edge cache) in S0-011 so it can't be used to exhaust Neon connections. |

**Build-notes deviations:** all eight are acceptable.
1. The `sentry-sdk<3` pin is harmless. I could not verify offline the stated reason (that `send_default_pii` was removed in 3.x), so revisit it when 3.x is evaluated.
2. Plain `uvicorn`: OK. `--reload` uses `watchfiles` from the dev group.
3. The `uvicorn.access` logger is left alone: OK, since `--no-access-log` is set.
4. The guard lives in `tests/_guard.py`: OK.
5. The dev cron receiver now returns the standard 401 envelope: an improvement.
6. `path_separator = os`: OK.
7. The extra tests are welcome.
8. Smoke: the orchestrator's re-run gave 11/11.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_health.py::test_health_ok`, `::test_health_db_down` (engine override gives 503, `database: false`) |
| AC2 | yes | `test_app.py::test_openapi_served_and_all_routes_under_api` plus the docs-off and dev-route gating tests |
| AC3 | yes | `test_errors.py` covers validation (no echo), unknown route 404, `NotFoundError`, 403, 401, 405 and 500 (no secret, no traceback, `request_id` matches the header) |
| AC4 | yes | `test_request_id.py` (generated, echoed, 4 invalid forms, JSON log line); `test_tenancy.py::test_bind_tenant_to_log_adds_org_and_user`. See A6 for the end-to-end follow-up |
| AC5 | yes | `test_settings.py` (missing or invalid variable named, no secret echoed, Neon normalization, unpooled fallback) |
| AC6 | yes | `test_migrations.py` (single head; upgrade, downgrade base, upgrade; `pg_trgm` present and then absent) |
| AC7 | yes | The suite runs in `api` against `postgres-test`. `db_session` rolls back per test. The guard is unit-tested. Isolation is not yet proven (A10) |
| AC8 | yes | `test_tenancy.py::test_tenant_route_requires_auth` (401 `unauthenticated` envelope) |
| AC9 | yes | `test_sentry.py` (no DSN: `False` and an `error_reporting_disabled` log; with a DSN, `init` is called with `send_default_pii=False`) |
| AC10 | yes | `test_vercel_entry.py` (`module.app is app.main.app`) |
| AC11 | partly | `test_money.py` covers the required cases. Out-of-range values that overflow the decimal precision crash instead of being rejected (B1) |
| AC12 | yes | Re-run by the reviewer: ruff check, ruff format --check and mypy are clean |
