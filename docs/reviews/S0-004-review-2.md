# Review: S0-004, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-004-backend-skeleton`, uncommitted working tree on top of `08eced1` (`frontend/**` excluded, since S0-005 is in progress in the same tree) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q` gave 80 passed. `ruff check .` passed, `ruff format --check .` reported 38 files formatted, and `mypy app` found no issues in 19 files. I also ran a scratch probe (not in the repo) in the `api` container that posts about 20 money inputs to a real route on `create_app()` and reads the 405 headers and the OpenAPI schema. |

## Round 1 follow-up
| Round 1 finding | Status | How it was verified |
|---|---|---|
| B1: money values too large for the decimal precision crashed with a 500 | **Fixed** | Through a real route, `"1e30"`, `"1E+999999"`, `"9"*29` and `"999999999999.995"` (which rounds up past the limit) all return **422 `validation_error`** with `field == "body.amount"`. `"999999999999.994"` returns 200 `"999999999999.99"`. The fix is at `money.py:47-57`: the range is checked before rounding, and `InvalidOperation` becomes a `ValueError`. Regression tests: `test_errors.py::test_money_out_of_range_is_422_not_500` and the new parametrized cases in `test_money.py`. |
| A1: `model_dump()` returned strings | Fixed | `when_used="json"` is set, and `model_dump()` now gives `Decimal('10.50')`. Tested. |
| A2: negative zero | Fixed | `"-0.001"` gives `"0.00"`. Tested for `-0`, `-0.00` and `Decimal("-0.004")`. |
| A3: input contract | Fixed, contract accepted | See below. |
| A4: HTTP error headers dropped | Fixed | A 405 now carries `Allow: GET`. Tested. |
| A7: Sentry request bodies | Fixed | `max_request_body_size="never"`. |
| A9: `.env.example` | Fixed | Both variables are added, commented out. |
| A10: test resource leaks | Fixed | The suite is green. The rollback-isolation test is carried forward to S0-006. |
| A5, A6, A8, A11 | Carried forward | These are recorded in Build notes with owners (S0-006, S0-007, S0-011). That's acceptable, because none of them is a defect in this ticket's scope. |

**A3 contract review.** The contract is: a `Decimal`, an `int`, or a string matching `-?\d{1,12}(\.\d+)?`, rounded half up to the cent; floats are rejected, and output is always exactly 2 decimals. It is sound and consistent with AC11, which requires `1.005` to become `1.01` and so needs more than 2 input decimals. I verified the following through the route:
- **Accepted:** `"10"`, `"10.5"`, `"1.005"` and the JSON integer `10`.
- **Rejected with 422:** `"1_000.5"`, `" 10 "`, `"+1"`, `"10."`, `".5"`, `"1,000"`, the float `1.5` and `null`.

The OpenAPI schema shows `{"type": "string", "format": "decimal", "pattern": "^-?\\d{1,12}(\\.\\d+)?$"}`. The module docstring documents the contract. Two small gaps remain (A1 and A2 below); neither one is blocking.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/core/money.py:18` | Python's `\d` matches any Unicode decimal digit, and `Decimal()` parses those too. Arabic-Indic `"١٠"` was accepted and stored as `10.00` (verified through the route). The value is parsed correctly, so no money is corrupted. But it goes beyond the documented "plain decimal" contract and the OpenAPI pattern, because ECMAScript `\d` is ASCII-only. Use `re.compile(r"-?[0-9]{1,12}(\.[0-9]+)?")` (or `flags=re.ASCII`), add `"١٠"` to the rejected cases, and consider `[0-9]` in the schema pattern too. |
| A2 | `backend/app/core/money.py:18,65` | The fractional part is unbounded: a 5,000-digit fraction was accepted and rounded. That is harmless today, but a cap such as `(\.[0-9]{1,10})?` (mirrored in the schema) bounds the parsing work and the length of error inputs. |
| A3 | (carry-forward) | Round 1 A5, A6, A8 and A11, plus the rollback-isolation test, are tracked in Build notes. Make sure S0-006, S0-007 and S0-011 pick them up. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_health.py` (ok, and db down gives 503 with `database: false`) |
| AC2 | yes | `test_app.py` (OpenAPI and docs served, all routes under `/api`, docs and dev routes gated by environment) |
| AC3 | yes | `test_errors.py` (validation, 404 ×2, 403, 401, 405 with `Allow`, 500 with no secret or traceback, money 422) |
| AC4 | yes | `test_request_id.py`; `test_tenancy.py::test_bind_tenant_to_log_adds_org_and_user` (the end-to-end log test follows in S0-007) |
| AC5 | yes | `test_settings.py` |
| AC6 | yes | `test_migrations.py` |
| AC7 | yes | The suite runs in `api` against `postgres-test` with a per-test rollback, and the guard is unit-tested (the isolation proof follows with the first table in S0-006) |
| AC8 | yes | `test_tenancy.py::test_tenant_route_requires_auth` |
| AC9 | yes | `test_sentry.py` |
| AC10 | yes | `test_vercel_entry.py` |
| AC11 | yes | `test_money.py` (half-up rounding, `1.005` gives `"1.01"`, negative zero, floats rejected, range and overflow rejected, input-contract cases, `Decimal` kept in Python mode); route test in `test_errors.py` |
| AC12 | yes | Re-run by the reviewer: ruff, format and mypy are clean |
