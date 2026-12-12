# Review: S0-007, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-007-organizations-memberships-and-roles` @ `a6f408a` |
| Reviewed | 2026-12-12 |
| Scope | Full review (tenancy, permissions, auth/CSRF), including carry-forwards S0-004 A6 and S0-006 A5. Docs-only edits to S0-001, S0-011 and roadmap.md ignored (human-approved). |
| Checks run | `docker compose run --rm api pytest` → 351 passed; `ruff check .` → clean; `mypy app` → clean (44 files); `docker compose run --rm web npm test` → 21 files, 141 passed; `npm run lint`, `npm run typecheck`, `npm run check:api` → clean / client in sync |

## Blocking findings
None.

## What was verified
- **Tenant resolution** (`backend/app/core/tenancy.py:88-120`): organization comes only from the `X-Organization-Id` selector plus the verified principal plus a membership row joined to a live (non-soft-deleted) organization. Missing header → 400 `organization_required`; malformed / non-ASCII / unknown / foreign / deleted → 404. Non-members never see 403. Dependency is `async def` and binds org and user to logs; `test_request_completed_log_carries_org_and_user` proves the binding reaches the middleware line (S0-004 A6 closed).
- **Permissions**: read from per-org `role_permissions` rows in the same single query as the membership (`orgs/service.py:98-126`), not the constant; `require_permission` is built on `get_tenant_context`, so membership (404) is resolved before permission (403). Services call `ctx.require(Perm.MEMBERS_MANAGE)` before touching the DB (`service.py:239`, `:267`). The map in `core/permissions.py` matches the design table and spec §4 cell by cell (Field has no financial/invoice/payment/estimate/change-order/billing; Client/Sub only `portal.*`).
- **IDOR**: `change_member_role` / `remove_member` load the target `WHERE id = :id AND organization_id = ctx.organization_id`; the delete is also org-scoped. `activate_organization` updates only the caller's own membership in a live org; 0 rows → 404.
- **Last owner**: owner rows locked `FOR UPDATE` in id order before the target; under READ COMMITTED the re-evaluated `role = 'owner'` predicate drops a concurrently demoted row, so the concurrent-demotion test is meaningful (and the dev showed it fails without the lock).
- **Atomicity / audit**: `create_organization` is one transaction with a single commit; the forced-failure test patches `audit.service.record` (the attribute the service actually calls) and checks zero rows in all three tables via service and route. `org.created`, `membership.role_changed` and `membership.removed` audited.
- **Migration**: add-only, reversible; the new `audit_log.organization_id` FK is safe because no existing audit row has a non-null org ID (no organizations existed before).
- **CSRF (S0-006 A5)**: server reads only the environment's cookie name; `__Host-csrf_token` is Secure, Path=/, no Domain; sign-in/refresh/clear all use `csrf_cookie_name(settings)`. All new unsafe endpoints sit under the CSRF-checked `/api/v1` router (`test_every_unsafe_v1_route_is_csrf_protected` still passes and covers them).
- **Frontend**: the header comes from per-tab memory, not `localStorage`; explicit per-query headers win; tenant keys start with `["org", orgId]` and are dropped on switch; sign-out clears the selection; redirects go through `safeRedirect`; only the generated client is used; one new dependency (`@radix-ui/react-dropdown-menu`, the shadcn primitive already in the stack's UI kit family).

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/api/client.ts:66-75`, `:169` | **The CSRF self-heal can't recover from a stray unprefixed `csrf_token` on a Secure origin.** `readCsrfToken()` falls back to `csrf_token`, so `ensureCsrfCookie()` never calls `/csrf`, and the `csrf_failed` retry calls the same short-circuiting `ensureCsrfCookie()`. Scenario: on staging/production the browser holds a `csrf_token` cookie (tossed from a sibling subdomain with `Domain=.example.com` — the exact threat A5 targets — or left by an older build on the same host) and no `__Host-csrf_token` (first visit, or right after sign-out, which deletes `__Host-`). Every POST, including sign-in, sign-out and refresh, gets 403 `csrf_failed`, the retry resends the same stale value, and the user is locked out until that cookie expires. Not a CSRF bypass (the server ignores the unprefixed cookie), and no deployment exists yet (S0-011 deferred), so advisory; but it is a 3-line fix worth doing now: on a `csrf_failed` retry force `GET /auth/csrf` even if a cookie is readable, and/or read only `__Host-csrf_token` when `location.protocol === "https:"`. Add a test: https + only `csrf_token` present → `/csrf` is fetched and the `__Host-` value is echoed. |
| A2 | `backend/app/core/tenancy.py:129` (`CurrentTenant`); `frontend/src/features/orgs/guard.ts:31-57` | `CurrentTenant` admits Client and Sub members; only `require_permission(...)` keeps them out of builder data. A future builder endpoint that uses bare `CurrentTenant` would leak builder data (possibly budgets) to clients, against spec §4 and rule 7. Suggest a `BuilderTenant = require_permission(Perm.APP_ACCESS)` alias for builder routes (and a registry/lint check in S0-010 that builder routers don't use bare `CurrentTenant`), and have the frontend guard refuse the builder shell without `app.access` once portals exist (the dev already flagged this). |
| A3 | `backend/app/modules/orgs/router.py:31-46` | `POST /api/v1/organizations` has no rate limit; any signed-in (even unverified) user can create unlimited organizations, each writing ~65 rows. Add the existing rate limiter (for example 10 per user per hour) before public launch. |
| A4 | `backend/app/modules/orgs/models.py:44-46` | `memberships.user_id ON DELETE CASCADE` means a future user hard-delete silently removes the last owner and writes no `membership.removed` audit row, bypassing AC9 and rule 8. Fine today (no user-delete path); the account-deletion ticket must route through `remove_member` or block deletion of a sole owner. |
| A5 | `backend/app/modules/orgs/models.py:57` | `role_permissions.role` has no CHECK constraint (memberships has `ck_memberships_role`). A typo in a future data migration would insert dead rows silently. Add the same CHECK in a later add-only migration. |
| A6 | Ticket, AC10 / Build notes "Mobile, 375 px" | The 375 px check was not done in a real browser; the design asked for a recorded manual check. The orchestrator (or a Playwright viewport test) should confirm and record it before the ticket moves to `done`. |
| A7 | `frontend/src/features/orgs/guard.ts:46` | The guard loads `current` with `staleTime: "static"`, so a role change made by an owner is not reflected in `usePermission` until reload or switch. UI-only (server enforces); consider the query's own 60 s staleTime when team management arrives. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_create_org.py::test_create_org_makes_owner`, `::test_create_org_accepts_name_only`; FE `builderGuard.test.tsx`, `CreateCompanyForm.test.tsx` |
| AC2 | yes | `::test_name_validation` (incl. NUL/tab), `::test_duplicate_names_allowed`; FE inline-error tests |
| AC3 | yes | `tests/core/test_permissions.py` (cell-by-cell), `::test_role_permissions_seeded`, `test_current_org_reads_per_org_rows_not_the_constant` |
| AC4 | yes | `tests/core/test_tenancy.py` 200/403/404/400/404-malformed/401 with test routes |
| AC5 | yes | `test_me.py::test_me_lists_memberships_and_default`, `test_activate.py`; FE guard tests |
| AC6 | yes | `test_tenancy.py::test_foreign_org_header_404` (body has neither B's name nor ID) |
| AC7 | yes | `test_service_permissions.py` (PM/Field/Office/Client, change and remove, no HTTP) |
| AC8 | yes | `::test_audit_written`, `::test_atomic_on_failure` (service and route) |
| AC9 | yes | `test_last_owner.py` incl. two-connection concurrency test |
| AC10 | partly | `BuilderShell.test.tsx`, `OrgSwitcher.test.tsx`, loading/error states tested; 375 px browser check outstanding (A6) |
| Isolation (new tables) | yes | `tests/orgs/test_tenant_isolation.py`, `tests/test_table_registry.py` |
| S0-004 A6 | yes | `test_request_completed_log_carries_org_and_user`, `test_get_tenant_context_is_async` |
| S0-006 A5 | yes | `tests/auth/test_csrf.py` (names, attributes, Secure flow, env-only check); FE `client.csrf.test.ts` (see A1 for the uncovered stale-cookie case) |
