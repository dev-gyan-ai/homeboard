# S0-010: Tenant-isolation test harness and GitHub Actions CI

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork (trust: tenant isolation) |
| Size | M |
| Dependencies | S0-007, S0-005 |
| Branch | `ticket/S0-010-tenant-isolation-harness-and-ci` |

---

## User story
As a **builder**, I want **the platform to be provably unable to show my data to another company**, and as a **developer**, I want **a failing build whenever that guarantee breaks**, so that **trust is protected on every future pull request**.

## Context
Roadmap Phase 0 "Tenancy: tenant-isolation test harness", "CI/CD: GitHub Actions running compose-based checks", and exit criterion 4 (a tenant-isolation test fails the build). Mission principle 6 (trust is a feature) and the Phase 1 rule "tenant-isolation tests for every new table". CI runs the exact same compose commands as a developer box. Vercel is handled in S0-011.

## Acceptance criteria
- [ ] AC1: A reusable test harness creates two organizations (A and B) with users and sample data, and provides helpers to call any endpoint as A's user against B's records.
- [ ] AC2: An automated check discovers every route in the app and every tenant-owned table, and fails if a route or a table has not been registered as either "tenant-scoped (with isolation test)" or "explicitly global (with a reason)". Adding a new tenant table without registering it fails the test suite.
- [ ] AC3: Isolation tests exist and pass for all tenant-scoped endpoints that exist so far (organizations, memberships, permission rows, audit log reads, if exposed). For each: reading, listing, updating and deleting B's records as A's user returns 404 (or an empty list), never B's data.
- [ ] AC4: Proof that the harness works: given a deliberately unscoped query added in a throwaway test fixture or a documented "break it" run, then the isolation suite fails. The proof is recorded in the build notes (or kept as a permanent test of the harness itself).
- [ ] AC5: A GitHub Actions workflow runs on every pull request and push to `main`, using the same `make` / `docker compose` commands as local: lint and type-check (backend and frontend), backend tests including the isolation suite, frontend unit tests, and the API-client freshness check (S0-005).
- [ ] AC6: A first Playwright end-to-end test runs in CI (profile `e2e`): sign up with email and password, create an organization, and see the dashboard with the organization name. It also runs locally with `make e2e`.
- [ ] AC7: A pull request that makes any check fail shows a failing status, and `main` branch protection requires the checks (the settings are documented, since enabling them is a human action under S0-001).
- [ ] AC8: CI caches Docker layers so a typical run finishes in under 15 minutes. Failed runs upload test logs and Playwright traces as artifacts.
- [ ] AC9: CI never needs real third-party secrets (all services are containers). Secrets scanning (gitleaks) runs in CI as well.
- [ ] AC10: Edge case: the isolation suite runs even when other test files fail (it is a separate, named job or step), so the failure reason is visible.

## Out of scope
- Deployment steps and migrations on Neon (S0-011).
- Postgres row-level security (P1).
- Dependabot, `pip-audit`, `npm audit` (can be a follow-up).
- Nightly `pg_dump` backup action (a later ops ticket).
- The Gantt library spike (not in Phase 0).

---

## Technical approach
*(cto-architect)*

**Data / migrations:** none. The harness's self-test creates a throwaway table inside the per-test rolled-back transaction (Postgres DDL is transactional), so nothing persists and no migration is added.

**Backend (module, services, endpoints, permissions, jobs):** no application code and no endpoints. Everything lives under `backend/tests/tenancy/`. The harness is generic: only one adapter file knows S0-006/S0-007 names.

*Layout*
```
backend/tests/tenancy/
  __init__.py
  harness.py        # pure checks + isolation assertions (no S0-007 imports)
  adapters.py       # the ONLY file importing auth/orgs services (S0-006/S0-007)
  registry.py       # the one list every later ticket appends to
  conftest.py       # fixtures: tenant_world, isolation_app
  test_registry_coverage.py   # AC2: tables + routes all registered
  test_isolation.py           # AC3: parametrized over registry x op x layer
  test_harness_selftest.py    # AC4: permanent proof that a leak is caught
```

*`registry.py`: the data types and the registry*
```python
Op = Literal["list", "get", "update", "delete"]

@dataclass(frozen=True)
class ServiceOps:                       # each takes (ctx, session, ...) and calls the real service function
    list: Callable[[TenantContext, AsyncSession], Awaitable[Sequence[Any]]] | None = None
    get: Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]] | None = None
    update: Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]] | None = None
    delete: Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]] | None = None

@dataclass(frozen=True)
class ApiOps:                           # "METHOD /path/{id}" templates exactly as in app.routes
    list: str | None = None             # e.g. "GET /api/v1/memberships"
    get: str | None = None              # e.g. "GET /api/v1/memberships/{id}"
    update: tuple[str, Callable[[], dict[str, Any]]] | None = None   # (template, valid body factory)
    delete: str | None = None

@dataclass(frozen=True)
class TenantResource:
    name: str                           # test id, e.g. "membership"
    table: str                          # SQL table name
    create: Callable[["TenantWorld", "OrgHandle", AsyncSession], Awaitable[UUID]]  # makes one row owned by the org, returns its id
    org_column: str = "organization_id" # "id" only for the tenant root table (organizations)
    service: ServiceOps | None = None
    api: ApiOps | None = None
    no_access_path_reason: str | None = None   # required when service and api are both None

TENANT_DEPENDENCIES: set[Callable[..., Any]] = {get_tenant_context}   # S0-007 may add its permission dependency if it isn't built on get_tenant_context
TENANT_RESOURCES: list[TenantResource] = [...]
GLOBAL_TABLES: dict[str, str] = {"alembic_version": "Alembic bookkeeping", ...}   # table -> reason
GLOBAL_ROUTES: dict[str, str] = {"GET /api/health": "ops endpoint, no tenant data", ...}   # "METHOD path" -> reason
```
- S0-010 fills the registry for what exists after S0-006..S0-009. Indicative entries; the real names come from those tickets:
  - **Global tables:** `users`, `auth_identities`, `refresh_tokens`, password/verification/magic-link token tables (person-level, not org-owned).
  - **Tenant resources:** `organizations` (`org_column="id"`), memberships, role-permission rows, `audit_log`. If `audit_log` rows can have no org (for example a failed login), the table still needs the column. The registry entry then documents that only rows with an org are tenant data, and the check accepts a nullable `organization_id` **only** with a `nullable_reason`.
  - **Global routes:** auth sign-up/sign-in/refresh/sign-out/reset/verify, OIDC start/callback, magic-link request/consume, `POST /api/v1/organizations` ("creates a new tenant; no foreign record") and `GET /api/v1/auth/me` ("returns only the caller's own memberships"). Dev-login only mounts in `local`, so it never appears in the test app.
- Rule for every later ticket (put it in `.github/CONTRIBUTING.md`): a new table or route **must** be added here in the same PR, or `test_registry_coverage.py` fails.

*`harness.py`: pure checks (unit-testable with fake inputs)*
```python
class IsolationViolation(AssertionError): ...

def check_table_registry(metadata: MetaData, db_tables: set[str], resources: Sequence[TenantResource],
                         global_tables: Mapping[str, str]) -> list[str]
def check_route_registry(app: FastAPI, resources: Sequence[TenantResource], global_routes: Mapping[str, str],
                         tenant_deps: set[Callable[..., Any]]) -> list[str]
def route_uses_tenant_context(route: APIRoute, tenant_deps: set[Callable[..., Any]]) -> bool   # walks route.dependant.dependencies recursively
```
`check_table_registry` returns one human-readable message per violation:
- a table in `metadata` **or** in the live DB (`information_schema.tables`, schema `public`) that is in neither `TENANT_RESOURCES` nor `GLOBAL_TABLES` (this catches migration-only tables);
- a table that has an `organization_id` column but is registered as global;
- a tenant table without its `org_column`;
- a tenant `organization_id` that is nullable (unless `nullable_reason` is set), has no FK to `organizations.id`, or has **no index, PK or unique constraint whose first column is `organization_id`** (tech stack §5);
- a registry entry naming a table that doesn't exist (stale);
- a global entry with an empty reason.

`check_route_registry` iterates every `APIRoute` × method in the app:
- a route that is in neither a resource's `ApiOps` nor `GLOBAL_ROUTES` fails;
- a route that is in both fails;
- a route that uses a tenant dependency and is listed as global needs a non-empty reason (allowed, as for `POST /organizations`);
- every `ApiOps`/`GLOBAL_ROUTES` key must match an existing route (stale entries fail);
- `no_access_path_reason` is required when a resource has neither service nor api ops.

*Isolation assertions (`harness.py`)*
```python
async def assert_service_isolation(resource: TenantResource, op: Op, world: TenantWorld, session: AsyncSession) -> None
async def assert_api_isolation(resource: TenantResource, op: Op, world: TenantWorld, session: AsyncSession) -> None
```
For each op, run with A's context or client against B's record (`b_id = world.b.records[resource.name]`):

| Op | Service layer (A's ctx) | API layer (A's client) |
|---|---|---|
| get | raises `NotFoundError` | 404, `error.code == "not_found"`, body doesn't contain `str(b_id)` |
| list | no returned item has id `b_id` (item `.id` or `["id"]`) | 200, and the raw response text contains no B UUID (B's record id, B's org id, B's user id) |
| update | raises `NotFoundError`; B's row is unchanged | 404; B's row is unchanged |
| delete | raises `NotFoundError`; B's row still exists | 404; B's row still exists |

- "Unchanged" means a snapshot of B's row (`SELECT * FROM <table> WHERE <pk> = :id` via raw SQL, independent of the module's code) taken before the call equals the one taken after.
- **Positive control (prevents vacuous passes):** the same op with A's context/client on A's own record must succeed (get returns the item or 200; list contains it). If it fails, raise `IsolationViolation("positive control failed: op not exercised")`.
- 403 is **not** accepted for a foreign record: S0-007 AC4 requires 404 for non-members.
- Every failure raises `IsolationViolation` with the resource, op, layer and what leaked.

*`adapters.py`: the only S0-006/S0-007 coupling (finalize when those tickets are designed)*
```python
async def make_user(session: AsyncSession, *, email: str, password: str) -> UUID
async def make_org(session: AsyncSession, *, owner_user_id: UUID, name: str) -> UUID          # S0-007 create service (seeds the permission rows)
async def tenant_context(session: AsyncSession, *, user_id: UUID, organization_id: UUID) -> TenantContext
async def signed_in_client(app: FastAPI, *, email: str, password: str, organization_id: UUID) -> httpx.AsyncClient
    # real sign-in through the API (cookies), CSRF header attached on unsafe methods, active org selected the S0-007 way
```

*Fixtures (`tenancy/conftest.py`; builds on the S0-004 conftest)*
```python
@dataclass
class OrgHandle:
    organization_id: UUID; owner_user_id: UUID; ctx: TenantContext; client: httpx.AsyncClient
    records: dict[str, UUID]           # resource.name -> id of the sample row created for this org

@dataclass
class TenantWorld:
    a: OrgHandle; b: OrgHandle
```
- `isolation_app`: `create_app(test_settings)` with the `get_db_session` override and **no** test-only routes, so the route scan sees exactly the shipped routes.
- `tenant_world`: creates two users and two orgs ("Org A", "Org B") with unique emails per test, signs both in, then calls every `resource.create` for both orgs.
- AC1 helper: `await world.call(world.a, "GET /api/v1/x/{id}", id=world.b.records["x"])` returns the response.
- Sessions: the clients share the test's `db_session` through the override, so service commits stay inside the rolled-back outer transaction (the S0-004 pattern).

*Tests*
- `test_registry_coverage.py`:
  - `test_every_table_registered`: `check_table_registry(Base.metadata after import app.models_registry, live DB tables, …) == []`; the assertion message lists the violations.
  - `test_every_route_registered`: `check_route_registry(isolation_app, …) == []`.
- `test_isolation.py`: `@pytest.mark.parametrize` over `(resource, op, layer)` generated from the registry; skipped combinations are those whose op is `None`. Ids look like `membership-get-api`.
- `test_harness_selftest.py` (AC4, permanent):
  - inside the test transaction, `CREATE TABLE _isolation_probe (id uuid primary key, organization_id uuid not null, name text not null)` plus an index on `organization_id`, with a model on a **separate `MetaData`** (never `Base`);
  - two service variants: `scoped_get`/`scoped_list` (filter by `ctx.organization_id`) and `leaky_get`/`leaky_list` (no filter); a probe test app mounts `GET /probe/{id}` routes for each variant using `CurrentTenant`;
  - asserts: scoped variants pass `assert_service_isolation`/`assert_api_isolation`; leaky variants raise `IsolationViolation` at both layers;
  - pure-function cases: `check_table_registry` flags an unregistered table that has `organization_id`, a tenant entry lacking the column, and a missing `organization_id`-led index; `check_route_registry` flags an unregistered route and a stale registry entry.
- Isolation tests live under `tests/tenancy/`, so CI runs them as their own job (AC10).

*Makefile (replaces the S0-002 stubs and adds targets).* Each target takes an optional `ARGS` variable, with no quotes in recipes:

| Target | Command |
|---|---|
| `test` | `docker compose run --rm api pytest $(ARGS)` (everything, unchanged) |
| `test-core` | `docker compose run --rm api pytest --ignore=tests/tenancy $(ARGS)` |
| `test-isolation` | `docker compose run --rm api pytest tests/tenancy $(ARGS)` |
| `e2e` | `docker compose --profile e2e run --rm playwright $(ARGS)` |
| `ci` | runs `lint`, `test`, `test-web`, `check-api` in order (local parity) |

Add or update the README command rows for these targets (S0-002 AC10); `ci` lists the underlying commands in order.

*Playwright (AC6).* backend-dev owns the compose and Dockerfile parts; frontend-dev owns the specs.
```
e2e/
  Dockerfile          # FROM mcr.microsoft.com/playwright:v1.<pinned>-noble ; WORKDIR /e2e ; COPY package.json package-lock.json ./ ; RUN npm ci
  package.json  package-lock.json   # "@playwright/test" pinned to the SAME version as the image tag; "typescript"
  playwright.config.ts              # baseURL = process.env.E2E_BASE_URL ?? "http://web:5173"; projects: "desktop-chromium", "mobile-chromium" (375x812);
                                    # retries: CI ? 1 : 0; trace: "retain-on-failure"; reporter: [["list"],["html",{open:"never"}]]; outputDir "test-results"
  tsconfig.json
  tests/signup-create-org.spec.ts
```
- Compose service `playwright`: `build: ./e2e`, `image: builders-playwright:local`, `profiles: ["e2e"]`, `ipc: host`, `init: true`, `user: "${HOST_UID:-1000}:${HOST_GID:-1000}"`, volumes `./e2e:/e2e` and `e2e-node-modules:/e2e/node_modules`, env `E2E_BASE_URL=http://web:5173` and `CI=${CI:-}`, `depends_on` `web`/`api`/`mailpit` healthy, `command: ["npx","playwright","test"]`.
- Vite (frontend-dev): add `server.allowedHosts: ["localhost", "web"]` to `vite.config.ts`. Vite rejects unknown `Host` headers, and the browser in the playwright container reaches `web:5173`.
- Spec: unique email `e2e+<Date.now()>@example.com` (not `.test`: email-validator rejects special-use domains, see S0-009); fill the sign-up form (name, email, 12+ character password) and submit; on "Create your company" enter `E2E Builders <ts>` and submit; expect the dashboard heading or shell to show the org name. Use role and label selectors only (`getByRole`, `getByLabel`); coordinate labels with the S0-006/S0-007 screens.
- `e2e/` has no owner in CLAUDE.md's write table. This design assigns it to **frontend-dev**; the orchestrator should add it to the table.
- Locally: `make up`, `make migrate`, `make e2e`. Reports go to `e2e/playwright-report/` and `e2e/test-results/` (both gitignored).

*GitHub Actions (`.github/workflows/ci.yml`, AC5/AC7–AC10)*
- **Triggers:** `pull_request` (to `main`), `push` (to `main`), `workflow_dispatch`.
- **Settings:** `permissions: contents: read`; `concurrency: { group: ci-${{ github.ref }}, cancel-in-progress: ${{ github.event_name == 'pull_request' }} }`; `runs-on: ubuntu-24.04`; `timeout-minutes: 20` per job.
- Pin third-party actions to a full commit SHA with a version comment.
- **No path filters**, so required checks never sit in "skipped".
- **Composite action `.github/actions/setup-stack/action.yml`** (input `targets`, for example `api,web`):
  1. `cp .env.example .env`;
  2. `sudo chmod -R a+rwX "$GITHUB_WORKSPACE"`: containers run as uid 1000 and the runner is uid 1001. `X` only adds execute on directories and files that are already executable, so git sees no mode changes;
  3. `mkdir -p backend/.ci-artifacts frontend/.ci-artifacts` (gitignored);
  4. `docker/setup-buildx-action`;
  5. `docker/bake-action` with `files: docker-compose.yml`, `targets: ${{ inputs.targets }}`, `load: true`, and per target `<t>.cache-from=type=gha,scope=<t>` / `<t>.cache-to=type=gha,scope=<t>,mode=max`.
- This needs explicit image tags in compose: `builders-api:local` (also used by `cron` and `minio-init`, which share the `api` build), `builders-web:local`, `builders-playwright:local`, `builders-tools:local`. Compose then reuses the loaded images and does not rebuild. backend-dev adds the tags to `docker-compose.yml`.

| Job (= check name) | Bake targets | Steps |
|---|---|---|
| `lint` | api, web | `make lint` (ruff, ruff format check, mypy, eslint, tsc, prettier); S0-011 adds `make check-reqs` |
| `test-api` | api | `make test-core ARGS=--junitxml=.ci-artifacts/junit-core.xml` |
| `tenant-isolation` | api | `make test-isolation ARGS=--junitxml=.ci-artifacts/junit-isolation.xml` |
| `test-web` | web | `make test-web` |
| `check-api` | api, web | `make check-api` (compose starts `api` through `depends_on`) |
| `e2e` | api, web, playwright | `docker compose up -d --wait web api mailpit`, `make migrate`, `make e2e` |
| `secrets-scan` | tools | `actions/checkout` with `fetch-depth: 0`, then `make secrets-scan` (full history) |

- Every job ends with `if: failure()`: `docker compose logs --no-color > compose.log`, then `actions/upload-artifact` for `compose.log`, `backend/.ci-artifacts`, `frontend/.ci-artifacts`, `e2e/playwright-report` and `e2e/test-results`, with `retention-days: 7`.
- Mypy and ruff caches: in CI set `MYPY_CACHE_DIR=/tmp/mypy` and `RUFF_CACHE_DIR=/tmp/ruff` (passed through `env_file`/`-e`), so nothing is written into the bind mount. backend-dev can instead keep the caches in the workspace after the chmod.
- **No secrets** are used anywhere in `ci.yml` (AC9): all services are containers with the `.env.example` dummies.
- Parallel jobs; target wall time under 10 minutes with a warm cache, and under 15 minutes cold (AC8). Record both in the build notes.
- **Branch protection (AC7, human action under S0-001 AC11)**, documented in `.github/CONTRIBUTING.md`:
  - require a PR, 1 approval, and an up-to-date branch;
  - required checks: `lint`, `test-api`, `tenant-isolation`, `test-web`, `check-api`, `e2e`, `secrets-scan`; S0-011 adds the Vercel preview check;
  - no force-push, no deletions.
  - Job names must stay unique across all workflows (GitHub matches checks by name).

**Frontend (routes, screens, components, API calls):** no new screens. frontend-dev adds `allowedHosts` and writes the Playwright spec and config. The spec uses the S0-006 sign-up and S0-007 create-organization screens.

**Security and tenancy:**
- The coverage test makes "forgot to scope a new table or route" a red build, not a review finding.
- 404 (never 403) for foreign records is enforced by the harness.
- The list check searches the raw response text for B's UUIDs, so it also catches leaks in nested fields.
- CI has read-only `contents` permission, no secrets, and pinned actions; `pull_request` (not `pull_request_target`) means fork PRs never get secrets.

**Tests to write (mapped to ACs):**

| AC | Test / evidence |
|---|---|
| AC1 | `tenant_world` fixture plus `world.call(...)`, used by `test_isolation.py` |
| AC2 | `test_registry_coverage.py::test_every_table_registered`, `::test_every_route_registered`; self-test cases for an unregistered table, missing column, missing index, unregistered route and stale entry |
| AC3 | `test_isolation.py[<resource>-<op>-<layer>]` for organizations, memberships, permission rows and audit-log reads (if exposed), each with a positive control |
| AC4 | `test_harness_selftest.py` (leaky probe caught at the service and API layers; scoped probe passes) |
| AC5 | `ci.yml` run on the PR: all jobs green (link in build notes) |
| AC6 | `e2e/tests/signup-create-org.spec.ts` green in CI and with `make e2e` locally (both recorded) |
| AC7 | a throwaway PR with a deliberately failing assertion shows a red check (recorded, then closed); branch-protection settings in CONTRIBUTING |
| AC8 | cold and warm run times recorded; a failed run's artifacts list recorded |
| AC9 | `ci.yml` contains no `secrets.` references (reviewer check); `secrets-scan` job |
| AC10 | `tenant-isolation` is its own job; in the AC7 throwaway PR, break a test in `tests/test_health.py` and show `tenant-isolation` still runs and passes |

**Risks / open questions:**
- **S0-006/S0-007 names aren't fixed yet.** Only `adapters.py` and the registry entries depend on them. If S0-007's permission dependency doesn't depend on `get_tenant_context`, add it to `TENANT_DEPENDENCIES`.
- `audit_log` tenancy: if S0-006 writes org-less rows (for example failed logins), the column must be nullable with a documented `nullable_reason`. Audit reads must then filter `organization_id = ctx.organization_id` (which excludes NULL rows). Flag for the S0-006/S0-007 architect.
- AC6 depends on the S0-006/S0-007 UIs. Build the CI skeleton and harness core first; the e2e job can start with a placeholder spec that only checks the app shell loads, and switches to the real spec once those screens land.
- The chmod workaround is CI-specific. If it causes trouble, the fallback is to build the dev images with `--build-arg UID=1001` in CI only.
- `docker/bake-action` with compose files ignores `profiles`, so list targets explicitly (done above).

**Work split and order:**
1. backend-dev: `harness.py`, `test_harness_selftest.py` and the `ci.yml` skeleton with `setup-stack`, plus compose image tags and Makefile targets. This can start before S0-007 lands.
2. backend-dev (after S0-006/S0-007 merge): `adapters.py`, the registry entries, `test_isolation.py` and `test_registry_coverage.py` green.
3. backend-dev: the `playwright` compose service and `e2e/Dockerfile`.
4. frontend-dev: `e2e/` package, config and spec, and the Vite `allowedHosts` change.
5. backend-dev: the AC7/AC10 throwaway-PR evidence, timings and CONTRIBUTING (branch-protection settings and the "register every table/route" rule).

---

## Build notes
*(backend-dev / frontend-dev)*

**backend-dev, work-split steps 1, 2 and 3 (2026-12-12).** Built in worktree `C:\Code\hb-wt\S0-010`. S0-007 was merged in from `main` (fast-forward to 220008d) before step 2. Nothing is committed yet. Steps 4 (frontend-dev: `e2e/` package, config, spec, Vite `allowedHosts`) and 5 (AC7/AC10 throwaway PR, timings, `.github/CONTRIBUTING.md`) are still open.

*Harness (`backend/tests/tenancy/`)*
- `harness.py`: pure checks `check_table_registry`, `check_route_registry`, `route_uses_tenant_context` and `app_routes`. Isolation assertions `assert_service_isolation` and `assert_api_isolation`, each with a positive control, a raw-SQL row snapshot (`snapshot_row`) and `IsolationViolation`. Also `OrgHandle`, `TenantWorld` (with `call()`, the AC1 helper) and `populate()`. It imports no domain module, and a self-test enforces that.
- `registry.py`: the data types (`ServiceOps`, `ApiOps`, `TenantResource`, `Op`/`OPS`), `TENANT_DEPENDENCIES = {get_tenant_context}` and the filled registry:
  - tenant resources: `organization` (`org_column="id"`; service get/list; API get `GET /api/v1/organizations/current` selected by `X-Organization-Id`); `membership` (service update `change_member_role`, delete `remove_member`); `role_permission` (`no_access_path_reason`); `audit_log` (`nullable_reason` and `no_access_path_reason`);
  - `GLOBAL_TABLES`: `alembic_version` plus the five person-level auth tables;
  - `GLOBAL_ROUTES`: every route in the app that is not a tenant op, each with a reason.
- `adapters.py`: the only S0-006/S0-007 coupling. It holds `make_user`, `make_org` (through `orgs.service.create_organization`), `tenant_context` (`resolve_membership`; raises `NotFoundError` for a non-member, like the dependency), `signed_in_client` (real `POST /api/v1/auth/sign-in`, CSRF echo, `X-Organization-Id` default header), the sample-row factories and the service adapters.
- `conftest.py`: `isolation_app` (the root `app` fixture: shipped routes only), `tenant_world` ("Org A"/"Org B", owners signed in through the API, one sample row per resource), `live_tables` and `live_tables_with_org_column`.
- `test_harness_selftest.py` (AC4, permanent): a throwaway `_isolation_probe` table is created inside the rolled-back test transaction, with a model on a separate `MetaData`. Probe services and routes come in five modes:
  - `scoped` passes at both layers;
  - `leaky` is caught at both layers, and a test shows the leaked update really changed B's row;
  - `blind` (always not found) fails the positive control;
  - `forbidden` (403 instead of 404) is caught;
  - `sneaky` (writes, then says not found) is caught by the row snapshot.
  Header-selected roots (`id_header`) are checked the same way, with a scoped and a leaky selector. Fake-schema and fake-app cases cover: an unregistered table, a migration-only table, a missing column, a missing or non-leading `organization_id` index, a nullable column without a reason, a missing FK, a global table with an org column, stale, duplicate and reasonless entries, unregistered, stale and double-registered routes, a missing `no_access_path_reason`, and nested dependency detection.
- `test_registry_coverage.py` (AC2): `test_every_table_registered` (model metadata and live DB tables), `test_every_route_registered`, `test_scan_is_not_vacuous`, and `test_builder_and_permission_dependencies_count_as_tenant_routes` (`BuilderTenant` and `require_permission(...)` are detected through the recursive walk; a principal-only route is not).
- `test_isolation.py` (AC3): parametrized over registry × op × layer, with ids such as `organization-get-api` and `membership-delete-service`. It also checks that every resource with ops yields cases, and exercises `world.call` (AC1) against `POST /organizations/{id}/activate`.
- **AC4 "break it" run on real code:** I removed `Membership.organization_id == ctx.organization_id` from `orgs.service._load_member_for_update`, ran `pytest tests/tenancy/test_isolation.py`, and got `2 failed, 5 passed`: `IsolationViolation: membership-update-service: A's context reached B's record …` and the same for `membership-delete-service`. I then restored the file (`git checkout`; `git diff` was clean).

*Infrastructure*
- `docker-compose.yml`: new `playwright` service (profile `e2e`, `image: builders-playwright:local`, `ipc: host`, `init`, `user` HOST_UID/GID, `./e2e` bind mount plus the `e2e-node-modules` volume, `E2E_BASE_URL=http://web:5173`, `MAILPIT_API_URL`, `CI`, and `depends_on` web/api/mailpit healthy) and the `e2e-node-modules` volume. The other build services already had explicit tags (`builders-api:local` shared by `api`/`cron`/`minio-init`, plus `builders-web:local` and `builders-tools:local`).
- `e2e/Dockerfile` (`mcr.microsoft.com/playwright:v1.66.0-noble`, runs as uid 1000, `npm ci` with a lock stamp), `e2e/docker-entrypoint.sh` (re-installs when `package-lock.json` changes; with no arguments, or only options, it runs `npx --no-install playwright test "$@"`) and `e2e/.dockerignore`.
- `Makefile`: `test`, `test-core`, `test-isolation` and `e2e` take `ARGS`; `e2e` is live; new `ci: lint test test-web check-api`. Help text and README command rows are updated. `.gitignore`: `.ci-artifacts/`, `/compose.log` and `e2e/blob-report/`.
- `.github/actions/setup-stack/action.yml`: copies `.env.example`, creates the artifact dirs, then runs `chmod -R a+rwX`. It then runs `docker/setup-buildx-action` and `docker/bake-action` (`source: .`, `files: docker-compose.yml`, `load: true`, a per-target `type=gha` cache with `mode=max`).
- `.github/workflows/ci.yml`: jobs `lint`, `test-api`, `tenant-isolation`, `test-web`, `check-api`, `e2e` and `secrets-scan` (`fetch-depth: 0`, gitleaks through `make secrets-scan`). Every job runs on ubuntu-24.04 with `timeout-minutes: 20`. The workflow triggers on PR/push to `main` and `workflow_dispatch`, with `permissions: contents: read`, `concurrency` cancelling stale PR runs, no path filters and no `secrets.` references. On failure every job uploads `compose.log` plus its junit, `.ci-artifacts` or Playwright dirs (`include-hidden-files: true`, 7 days). Actions are pinned to commit SHAs: checkout v7.0.1, upload-artifact v7.0.2, setup-buildx v4.4.1, bake-action v7.5.0.

*Deviations*
1. **Route scan through `fastapi.routing.iter_route_contexts`, not `app.routes`.** FastAPI 0.168 keeps included routers as nested `_IncludedRouter` entries, so the designed `isinstance(route, APIRoute)` scan of `app.routes` finds only routes registered directly on the app. On our app that is none, so the check would pass vacuously. `app_routes()` uses the public `iter_route_contexts` (what the OpenAPI generator uses), which gives full prefixed paths and the effective dependencies, including router-level ones. `test_route_scan_sees_routes_inside_included_routers` and `test_scan_is_not_vacuous` guard this.
2. **Type placement:** `OrgHandle` and `TenantWorld` live in `harness.py`, not `conftest.py`, so the harness, registry and adapters can import them. `TenantWorld` gained `extras` (fixture objects such as `settings`).
3. **`ApiOps.id_header`** (new, optional): the tenant root is selected by the `X-Organization-Id` header, not a path parameter. With `id_header` set, the record id goes in that header, so A's client asks for `GET /organizations/current` with B's org id and must get 404.
4. **Extra checks beyond the design:** the 404 body must not contain any of B's ids (not only the record id); `check_table_registry` also takes `db_tables_with_org_column`, so a migration-only table with an org column can't be registered as global; and `TenantResource` gained `id_column` (default `id`) and `nullable_reason`.
5. **Registry details that differ from the S0-007 list.** `organization` service ops are `select_organization` (get: resolve the membership for the requested org, then `get_current_organization`) and `current_organization_as_list` (list). `role_permissions` has a composite PK and no read path, so it has a `no_access_path_reason`. Its `create` returns the org id, because `create_organization` already seeds those rows. `activate` stays in `GLOBAL_ROUTES` as S0-007 specified (its 404 is covered by `tests/orgs/test_activate.py` and by `test_world_call_is_a_against_b`).
6. **`tests/test_table_registry.py` (S0-006/S0-007) is left in place.** It overlaps with the new coverage test but also holds the audit append-only check. Removing it is a reviewer/orchestrator call.
7. **No separate mypy/ruff cache dirs in CI:** the caches stay in the workspace after the chmod (the design's stated alternative).

*Notes for step 4 (frontend-dev, `e2e/`)*
- Pin `"@playwright/test": "1.66.0"` exactly, to match the image tag (`e2e/Dockerfile`). If the version changes, change both together.
- Commit `e2e/package.json` and `e2e/package-lock.json`. The image build (`docker compose --profile e2e build playwright`) and the CI `e2e` job fail until they exist.
- The container runs `npx --no-install playwright test` by default. `make e2e ARGS=--project=desktop-chromium` appends arguments. `E2E_BASE_URL=http://web:5173`, `MAILPIT_API_URL=http://mailpit:8025` (for reading the verification email, if needed) and `CI` are set.
- Write reports to `playwright-report/` and `test-results/` inside `e2e/`: CI uploads those two paths on failure.
- Vite needs `server.allowedHosts: ["localhost", "web"]`.

**backend-dev, step 5 docs part (2026-12-12).** Wrote `.github/CONTRIBUTING.md` (local checks, registry rule, endpoint rules, migration rule, branch-protection settings with the GitHub Pro/Team or public-repo note). AC7/AC10 throwaway-PR evidence and timings are still open.

**frontend-dev, work-split step 4 (2026-12-12).** AC6 built in worktree `C:\Code\hb-wt\S0-010`; nothing committed.
- `e2e/package.json` (`@playwright/test` pinned to 1.66.0, matching the image tag; `typescript`, `@types/node`), `e2e/package-lock.json` (generated in a `node:22-bookworm-slim` container), `e2e/tsconfig.json`, `e2e/playwright.config.ts` (projects `desktop-chromium` and `mobile-chromium` at 375x812; `retries` 1 in CI; trace on failure; reports to `playwright-report` and `test-results`), `e2e/tests/signup-create-org.spec.ts`.
- Spec: unique `e2e+<ts>-<project>-<worker>@example.com`, signs up (Name, Email, Password with `exact: true` because the show-password button also matches "Password"), creates company "E2E Builders <stamp>" and expects the company name and "Owner" in the shell. Role and label selectors only. Password is 30 characters (the form hint says at least 10).
- Deviation: Chromium refuses plain-HTTP pages on the hostname `web` (`net::ERR_SSL_PROTOCOL_ERROR`; `HttpsUpgrades` flags did not help; other hostnames work). The config therefore has the browser use the alias `web-e2e` and maps it to `web` with `--host-resolver-rules`. `frontend/vite.config.ts` has `server.allowedHosts: ["localhost", "web", "web-e2e"]`. A compose network alias would be an alternative if backend-dev prefers it.
- The database must be migrated first (`alembic upgrade head`); otherwise sign-up returns 500.

**backend-dev, review round 1 fixes (2026-12-12).** Findings from [S0-010-review-1](../reviews/S0-010-review-1.md); nothing committed.
- **B1 (route discovery fails closed):** `harness.py` now walks every route (`_walk_routes`) and `check_route_registry` reports, through the new `unsupported_routes(app)`, every route that isn't a FastAPI `APIRoute`: a `Mount` (and every route inside it, recursively, with its full path), a raw Starlette `Route` (also inside included routers, at its served path), WebSocket routes, `Host` routes, unknown route types, and FastAPI's low-priority `frontend(...)` routes (which live outside `app.routes`). The only exemption is `FRAMEWORK_ROUTES` (`/openapi.json`, `/docs`, `/docs/oauth2-redirect`, `/redoc`), and only when the route is a plain Starlette `Route` whose endpoint comes from `fastapi.applications`, so an app route that reuses a docs path is still reported. New self-tests: a mounted FastAPI sub-app (with a tenant API route and a raw route inside), a mount that can't be inspected (plain ASGI callable), raw routes (app-level and inside an included router), WebSockets (app-level and router-level), frontend routes, the docs-route exemption plus an impostor `/docs`, and the shipped test-env app's docs routes not being reported.
- **A1:** removed the duplicated classification tests from `tests/test_table_registry.py` (`test_every_table_is_classified`, `test_global_tables_have_no_organization_column`, `test_tenant_tables_have_a_non_null_organization_column`) and its `GLOBAL_TABLES`/`TENANT_TABLES` copies. Kept: audit_log nullable + `(organization_id, created_at)` index, append-only (no update/delete of `AuditLog`), audit FK `RESTRICT`, and the memberships `(organization_id, user_id)` unique constraint. No coverage lost: `check_table_registry` covers classification (models and live DB), no org column on global tables, a non-null org column unless a `nullable_reason` is given, and the FK to `organizations.id`. Classification now runs only in the `tenant-isolation` job (as CONTRIBUTING says).
- **A3 (backend half):** `docker-compose.yml`: `web` has the network alias `web-e2e`; the `playwright` service has `E2E_BASE_URL=http://web-e2e:5173`. (frontend-dev removes the host-resolver rewrite in `e2e/playwright.config.ts`.)
- **A4:** `make lint-api` (CI `lint` job) also runs `mypy --explicit-package-bases -p tests.tenancy`. New `make lint-e2e` (`docker compose --profile e2e run --rm --no-deps playwright npm run typecheck`, i.e. `tsc --noEmit` with `e2e/tsconfig.json`), run in the CI `e2e` job before the stack starts and included in `make ci`.
- **A5:** `test_every_route_registered` builds `create_app` for every `APP_ENV` value the `Settings` literal allows (`local`, `test`, `preview`, `staging`, `production`; read from the type, so a new env is picked up), with `model_copy` (skips the deployed-env secret/URL validators) and logging/Sentry setup patched out, and checks the union (an entry is stale only if no env serves it; `check_route_registry` now accepts several apps). The local-only dev routes `POST /api/jobs/_smoke` and `GET /api/cron/_smoke` are registered in `GLOBAL_ROUTES`. `test_route_scan_covers_every_env` proves the scan isn't vacuous (dev routes in `local`, not in `production`).
- **A7:** `setup-stack` takes a new `cache-export` input; only the listed targets get `cache-to`. Exactly one job exports each image: `test-api` → api, `test-web` → web, `e2e` → playwright, `secrets-scan` → tools. Every job still reads the cache.
- **A8:** comment grammar in `registry.py` fixed.
- **A9:** frontend-dev's step-4 notes moved from Review to Build notes and Test evidence; status set to `in-review`.
- **Coordinator item (e2e rate limit):** repeated local e2e runs hit the sign-up limit (10 per IP per hour; each run signs up twice from the playwright container's IP), because the counters stay in Redis. `make e2e` now first deletes the local stack's rate-limit keys only (`docker compose exec -T redis sh -c "redis-cli --scan --pattern 'rl:local:*' | xargs -r redis-cli DEL > /dev/null"`; prefix `RATE_LIMIT_PREFIX` default `rl`, `APP_ENV=local`), then runs Playwright. App code and limits are unchanged; pytest uses its own per-test prefixes. CI's `e2e` job already runs `make e2e`. README command rows (`lint-api`, new `lint-e2e`, `e2e`, `ci`) and CONTRIBUTING (local checks table; non-API routes are reported) updated.
- Deviation: `e2e/**` is owned by frontend-dev, so the reset lives in the Makefile, not in a Playwright global setup. Running the bare `docker compose --profile e2e run --rm playwright` does not reset; the README lists both commands for `make e2e`.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**backend-dev, 2026-12-12, in Docker (stack `hb-s0010`), after merging S0-007:**
- `docker compose run --rm api ruff check .`: all checks passed.
- `docker compose run --rm api ruff format --check .`: 106 files already formatted.
- `docker compose run --rm api mypy app`: no issues in 44 source files. Extra: `mypy --explicit-package-bases -p tests.tenancy`: no issues in 8 files.
- `docker compose run --rm api pytest`: **419 passed**.
- `make test-core` equivalent (`pytest --ignore=tests/tenancy --junitxml=.ci-artifacts/junit-core.xml`): 356 passed. `make test-isolation` equivalent (`pytest tests/tenancy --junitxml=.ci-artifacts/junit-isolation.xml`): **63 passed** (self-test 52, isolation 7, coverage 4). Both junit files were written to `backend/.ci-artifacts/`.
- AC4 break-it run: 2 failed as expected (see Build notes), then restored.
- `docker compose --profile e2e config --quiet`: OK. `ci.yml` and `action.yml` parse as YAML (PyYAML in the tools image).
- Not yet run: the GitHub Actions workflow itself (needs a PR), the playwright image build (needs step 4's `package.json`/lockfile), cold/warm timings, and the AC7/AC10 throwaway PR.

**Test evidence (AC6, local, stack `hb-s0010`):** `docker compose --profile e2e run --rm playwright`: 2 passed (desktop and mobile). `tsc` in the e2e container clean. `make` is not installed on this Windows host, so `make e2e` was not run; it is the same compose command. Web: lint, typecheck clean; `npm test` 144 passed (one earlier run showed 11 timeouts while Playwright ran in parallel; the rerun was green). CI run of the `e2e` job not yet recorded.

**backend-dev, review round 1 fixes, 2026-12-12, in Docker (stack `hb-s0010`):**
- `ruff check .`: all checks passed. `ruff format --check .`: 106 files already formatted.
- `mypy app`: no issues in 44 source files. `mypy --explicit-package-bases -p tests.tenancy`: no issues in 8 source files.
- `pytest`: **425 passed** (tenancy suite 72 passed: 63 before plus 8 route-discovery self-tests and the every-env scan test; `tests/test_table_registry.py` 4, down from 7).
- `docker compose --profile e2e run --rm --no-deps playwright npm run typecheck` (`make lint-e2e`): clean. `docker compose config --quiet`: OK; the `web` container has aliases `web`, `web-e2e`.
- e2e three times in a row with the `make e2e` commands (Redis reset, then `docker compose --profile e2e run --rm playwright`) through `web-e2e`: 2 passed each time (desktop and mobile); the `signup_ip` counter is 2 after each run instead of growing.
- **AC5/AC6 (CI):** PR #8 run https://github.com/dev-gyan-ai/homeboard/actions/runs/49007574206: all 7 jobs green (`lint`, `test-api`, `tenant-isolation`, `test-web`, `check-api`, `e2e` 3m47s, `secrets-scan`); first run ~3 min. These fixes are not yet pushed, so CI has not run them.

---

**CI evidence (orchestrator, 2026-12-12)**
- **AC7 / AC10, throwaway PR** [#9](https://github.com/dev-gyan-ai/homeboard/pull/9) (closed unmerged; run 49007617855). It removed the org filter from `orgs.service._load_member_for_update` and added an unrelated failing test.
  - `tenant-isolation`: red. `IsolationViolation: membership-update-service: A's context reached B's record …` and the same for `membership-delete-service`.
  - `test-api`: red, separately. `tests/test_throwaway_broken.py::test_deliberately_broken` failed, plus the S0-007 org tests that catch the same leak.
  - `lint`: red on the throwaway file.
  - `check-api`, `test-web`, `e2e` and `secrets-scan`: green.
  - Each failing job ran on its own and showed its own reason; the PR's status was failing.
  - This deliberately differs from the planned proof (break only `test-api` and keep `tenant-isolation` green): the leak turned both jobs red, each for its own reason. Since the jobs have no `needs:`, they ran independently.
  - Artifacts uploaded on failure: `tenant-isolation-49007617855-1`, `test-api-49007617855-1`, `lint-49007617855-1`.
  - Branch protection can't be enforced on this private repo without GitHub Pro/Team (the API returns "Upgrade to GitHub Pro or make this repository public"). The settings are documented in `.github/CONTRIBUTING.md`; the human decides whether to upgrade.
- **AC8, timings:**
  - Cold run 49006799528: 2 min 57 s (17:56:13 → 17:59:10), but its `e2e` job failed at image build after 30 s (no `e2e/package.json` yet), so it excludes the slowest job. Full green run on d09a852 (run 49010424563): 2 min 32 s.
  - Warm run 49007574206 (all 7 jobs green, `e2e` 3 min 47 s): 3 min 51 s.
  - Both are well under 15 min.
- **AC5 / AC6:** run 49007574206, all 7 jobs green.

## Review
*(code-reviewer)*

**code-reviewer, round 1 (2026-12-12): CHANGES REQUESTED.** Full review: [docs/reviews/S0-010-review-1.md](../reviews/S0-010-review-1.md). 1 blocking finding, 9 advisory.
- **B1:** `harness.py:245-248`: route discovery silently skips everything that isn't an `APIRoute` (mounted sub-apps, `add_route` routes, WebSockets). A probe in the `api` container confirmed a mounted tenant route goes unseen, so AC2 fails open. Fix: report non-API routes unless they are on a framework allowlist, and add self-tests.
- Verified sound: the isolation assertions (positive control, raw-SQL snapshot, 404-only, UUID leak scan), the AC4 self-test, table discovery against the migrated DB, and the CI basics (permissions, no secrets, SHA pins match their tags). Tenancy suite 63 passed; e2e 2 passed locally; PR #8 run 49007574206: all 7 jobs green.
- Evidence still owed for round 2: AC7/AC10 throwaway PR (a red check, and `test-api` red with `tenant-isolation` green in the same run), AC8 cold and warm times, and the artifact list of a failed run. Details are in the review file.

**code-reviewer, round 2 (2026-12-12): APPROVE.** Full review: [docs/reviews/S0-010-review-2.md](../reviews/S0-010-review-2.md). 0 blocking findings, 4 advisory.
- **B1 is fixed.** Route discovery now reports mounts (and every route inside them), raw Starlette routes, WebSocket, host and `frontend(...)` routes, and routes are checked across every `APP_ENV`. The docs exemption requires FastAPI's own endpoint, and an impostor `/docs` route is still reported. Self-tests plus a container probe confirm this, including nested mounts and `APIRouter.mount`. Round-1 advisories A1, A2, A3, A4, A5, A7, A8 and A9 are applied; A6 is carried as advisory.
- **Checks:** backend 425 passed; ruff, mypy (app and tests.tenancy) and e2e tsc clean; web 144 passed, with lint and typecheck clean; e2e 2/2 locally, after the `make e2e` rate-limit reset. PR #8 on `d09a852` (run 49010424563): all 7 checks green.
- **CI evidence checked against `gh`:**
  - AC7/AC10 are proven by PR #9 and run 49007617855: `tenant-isolation` failed with `IsolationViolation` and `test-api` failed on its own.
  - AC8: the artifacts contain `compose.log` and the junit files.
  - Advisories: the "cold" run 49006799528 excluded `e2e` (it failed after 30 s at image build), so reword the timing (A1). Note the AC10 variant (A2), and commit the evidence block (A3).
- **Human decision:** branch protection can't be enforced on the private repo without GitHub Pro/Team. Acknowledge the gap or upgrade.
