# Review: S1-001, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-001-sprint1-module-wiring-and-team-directory` @ `54e751d` (backend `f30664b`, frontend `54e751d`), reviewed as `git diff e29036c..HEAD` |
| Reviewed | 2026-12-12 |
| Checks run | Worktree `C:\Code\hb-wt\S1-001`, compose project `hb-s1001`. `docker compose run --rm api pytest -q` → **699 passed, 1 skipped** (132 s; the skip is the empty `test_tenant_action_isolation` parametrization). `ruff check .` clean, `ruff format --check .` 163 files formatted, `mypy app` clean (85 files), `alembic heads` → single head `60fe6178a92d`. `web npm test` → **276 passed / 32 files**; `npm run lint` and `npm run typecheck` clean. `test_concurrent_changes_serialize_and_audit_the_true_previous_zone` repeated 15 times → **3 failed** (see B2). A read-only probe (scratch dir mounted at `/probe:ro`, run with `-p tests.conftest`) exercised the harness against a nested route with a mixed-parent IDOR (see B1). E2E not re-run. |

Scope: full review (tenancy, permissions, money helpers, data migration, audit). Main has moved to `4fe5525` since the base, but none of its changes touch backend code, migrations or this ticket file, so there's no Alembic head conflict.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/tests/tenancy/harness.py:702-713` (`_api_by_id_isolation._send`), with `_fill_record` at `:123` | For a nested by-id route (`/parents/{parent_id}/items/{id}`, the S1-011/012/013 file and folder shape this ticket adds `RecordRef` for), the negative case fills **every** path parameter from B's `RecordRef`. The harness never sends A's own parent together with B's child id, which is the classic nested IDOR: the service checks that the parent belongs to the caller, then loads the child by `id` alone. The harness is frozen after S1-001, so later tickets can't add the check themselves. | Probe confirmed (`/probe/test_mixed_parent_probe.py`, read-only mount): a route that checks `parent_id` against `ctx.organization_id` but then runs `select(probe).where(probe.c.id == id)`. `assert_api_isolation(RES, "get", ...)` **passes**, yet `GET /parents/<A's parent>/items/<B's id>` as A returns **200 with B's row and B's `organization_id`**. A future `GET /api/v1/projects/{project_id}/files/{id}` with the same bug would get through the isolation suite. | In `_api_by_id_isolation` (used for get/update/delete/actions), when the template has more than one path parameter, add a second negative call that takes the record `id` from B's ref and every `path_params` value from A's ref. Expect 404 `not_found`, no B ids echoed, and B's row unchanged. Optionally add the reverse case too (B's parent, A's id), which must also be 404 or at least not touch B. Add a self-test in `test_registry_sections.py` with a "mixed-leaky" probe route (like the probe above) that must raise `IsolationViolation`. |
| B2 | `backend/tests/orgs/test_org_time.py:386-397` | The race test orders the two `org.timezone_changed` audit rows by `created_at`, which is `server_default=func.now()`, the **transaction start** time (`app/modules/audit/models.py:38`). The second transaction starts before it waits on the `FOR UPDATE` lock, so its `created_at` can be earlier than the first writer's. The service is correct (the chain is valid), but the test's ordering assumption isn't. | Repeated 15 times in the `api` container: **3 failures**, `assert first["from"] == "America/New_York"` → `'Asia/Tokyo'`. The rows were a valid chain sorted the wrong way. At roughly a 20 % failure rate, CI will flake and DoD item "tests pass in Docker" is unreliable. | Rebuild the chain from the metadata instead of timestamps: pick the row whose `from` is `America/New_York` as first, the other as second, then assert `second.from == first.to` and `second.to == stored`. Also assert that exactly one row starts from New York, which still fails on a lost update. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/orgs/service.py:363` (`get_display_names`) | It returns the name of **any** user id in the system. Org scoping depends on the documented caller contract ("pass only ids read from this org's rows"). If an S1 ticket passes an id taken from a request (e.g. a picked `salesperson_id` before validation), that's a cross-tenant name leak. Consider limiting it to users who have or had a tie to `ctx.organization_id` (a current membership, or an `audit_log` row for the org), or at least add a test-backed note to the S1 conventions that request ids go through `get_team_member` first. |
| A2 | `backend/app/modules/audit/models.py:38` | Because `audit_log.created_at` is the transaction start time, concurrent audited changes can be stored out of order (B2 shows it). A future audit viewer sorted by `created_at` will show misleading sequences for money and permission changes. Consider `clock_timestamp()` as the audit default, or a monotonic sequence column, in a later ticket (it would need a migration, so not here). |
| A3 | `backend/app/core/pagination.py:67` | Cursors are unsigned base64 JSON. That's tenant-safe only as long as every keyset query also filters by `organization_id` and uses cursor values purely as sort bounds, never as lookup ids. Add that rule to the module docstring or CONTRIBUTING so S1 list endpoints don't, for example, `db.get(Model, cursor_id)`. |
| A4 | Deviation 2, `vercel.json` | Skipping the header split is acceptable, because `vercel.json` has no header rules on main. Please record a follow-up in the S0-011 ticket (create the three-entry layout: global, app policy excluding `/f/`, no `/f/` entry) so S1-006 and S1-013 don't collide later. |
| A5 | `frontend/package.json:45-57` | The new shadcn components import the unified `radix-ui` package, while `button`, `sheet`, `label` and `dropdown-menu` still use the individual `@radix-ui/*` packages. The lockfile dedupes today (one `@radix-ui/react-dialog@1.3.4`), but the two import styles can drift into duplicate copies. Consider moving the older components to `radix-ui` in a later chore. Radix primitives are within the tech stack, and no stray `cn` package is left in `package.json` or the lockfile. |
| A6 | `backend/tests/tenancy/harness.py` `resolve_proof` | `ScopedRoute.proof` only has to resolve to an existing `test*` function. Reviewers of S1 tickets must check that the proof test really does an A-on-B 404 and checks that B's rows are unchanged. Consider adding this to the reviewer checklist in CONTRIBUTING. |

## What I verified as sound
- **Coverage harness is still fail-closed for everything it checked before.**
  - All S0 entries moved unchanged to `sections/core.py`.
  - `SECTION_PROBLEMS` (a missing export, or duplicate resource, table or route keys across sections, including a global route versus a scoped route) is asserted empty.
  - A route can't sit in more than one of ApiOps, SCOPED_ROUTES and GLOBAL_ROUTES, and two resources can't own one route.
  - A `ScopedRoute` must resolve the tenant context and have an importable proof.
  - The API list positive control is **stricter** (A's id must be an item `id`, not just appear in the raw text), and `_b_identifiers` now includes B's parent ids.
  - Shared tables must agree on `org_column`/`id_column`.
  - The only changed self-test assertions are two message strings. `test_every_resource_with_ops_has_cases` now also counts action cases.
- **Team directory.** The query filters `Membership.organization_id == ctx.organization_id` and team roles only. Names come from `users.name` only, with no email. `require_permission(APP_ACCESS)` is on the route and `ctx.require` is in the service. 401/403/404 are tested, the isolation cases `membership-list-*` are registered, and removed and single-member cases are covered.
- **Time zone.**
  - `PUT /organizations/current/timezone` requires `ORG_MANAGE` (Owner-only by default) on the route and in the service, and is CSRF-protected (tested).
  - The row is locked `FOR UPDATE`, other settings keys are kept, and a no-op writes no audit row. The audit records `{from, to}` with IP and user agent.
  - Validation is a pure set lookup on `zoneinfo.available_timezones()` (no file-system path from user input). Creation is lenient and falls back to `America/New_York`.
  - The other org's zone is a 404 (registry `organization-update-*`).
- **Migration** `60fe6178a92d` is data-only and add-only. `settings` is `NOT NULL` jsonb, so `settings || jsonb_build_object(...)` can't produce NULL, and it only touches rows where `settings->>'timezone' IS NULL`. Downgrade is a no-op. That's acceptable: older code ignores the key and it can't tell an Owner's choice from the default. There's a single head and no conflict with main.
- **MoneyInput** accepts only a `str`, uses an ASCII-only full match with at most 12 integer digits and 2 decimals, and does `Decimal(value).quantize(CENT)`. Since the input has at most 2 places, nothing is rounded. JSON numbers, Python `Decimal`, negatives, exponents and a third decimal are all rejected with the specified messages. **`formatMoney`** works on strings only (regex plus grouping, never `Number`/`parseFloat`); `-0.00` prints `$0.00`, and invalid input passes through unchanged. `moneyInputSchema` mirrors the backend rules.
- **Cursor pagination.** A bad, oversized, non-ASCII or wrong-arity cursor, or one with bool, float or object values, raises `InvalidCursorError` (`BusinessRuleError`, 422, `invalid_cursor`), tested through a real route. `LimitParam` is 1..100.
- **`require_any_permission` / `has_any` / `require_any`.** Built on `get_tenant_context`, so non-members get 404, and passing no permissions raises. The frontend nav and `RequirePermission` are cosmetic only. No S1 module endpoint exists yet, and the only new tenant endpoints enforce on the server.
- **JobSpec move.** `app.core.jobs.JobSpec` is re-exported from `app.jobs.registry`. The import chain `jobs.registry → modules.registry → modules.*.jobs → core.jobs` has no cycle. Duplicate job names raise at import (tested).
- **Public mount.** `/api/v1/public` is mounted without CSRF or a tenant dependency (tested by serving it without a CSRF token). The public router is empty today.
- **shadcn `cn` fix.** No `from "cn"` imports are left in `src/`, there's no `cn` in `package.json` or `package-lock.json`, and `radix-ui` is a legitimate Radix dependency (see A5).
- **Deviations.**
  - (1) Storing the time zone in `organizations.settings["timezone"]` plus the data backfill is acceptable. It's the key the design named, it needs no schema change, and it's backward-compatible.
  - (2) Renaming Home to Dashboard is acceptable. AC1 names "Dashboard", and the test changes are renames, not weakened checks.
  - (3) Skipping the `vercel.json` split is acceptable (see A4).
  - (4) The Company link in a separate Settings group is acceptable; the main-area list still matches AC1.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `NavLinks.test.tsx` (Owner/PM, Office, Field, `view_assigned` only) |
| AC2 | yes | `placeholders.test.tsx` (console error fails the setup; Field/Office see `NotAllowedPage`) |
| AC3 | yes | `projectFrame.test.tsx` |
| AC4 | yes | `tests/test_module_wiring.py` (tags, no-prefix routers, public mount without CSRF, job merge) |
| AC5 | yes, but see B1 | `test_registry_sections.py` (27), `test_registry_coverage.py`. The nested by-id check misses mixed-parent IDOR. |
| AC6 | yes | `test_team_directory.py` (sorted, no `@` in body, client/sub excluded) |
| AC7 | yes | 403/404/401 tests plus the `membership-list-api` isolation case |
| AC8 | yes | `NavLinks.test.tsx` mobile sheet `min-h-11`; e2e `sprint1-shell.spec.ts` at 375 px (not re-run by me) |
| AC9 | yes | `test_single_member_org`, `test_removed_member_not_listed` |
| AC10 | yes | `test_org_time.py` create/fallback/backfill tests; FE `CreateCompanyForm.test.tsx` |
| AC11 | yes, but see B2 | Owner change plus audit, 403 for other roles, 404 cross-org, CSRF, 422 field error. The concurrency test is flaky. |
| AC12 | yes | `test_same_instant_gives_different_local_dates`, `test_org_today_across_utc_midnight` |
