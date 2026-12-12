# Contributing

Branch per ticket (`ticket/<id>-<slug>`), Conventional Commits that mention the ticket ID, one PR per ticket. Never push to `main` directly. Everything runs in Docker; do not install Python, Node or Postgres on your machine.

## Run the checks locally

CI runs the same commands, so a green local run predicts a green PR.

| Check | Command | CI job |
|---|---|---|
| Lint and types (backend and frontend) | `make lint` | `lint` |
| Backend tests except the isolation suite | `make test-core` | `test-api` |
| Tenant-isolation suite | `make test-isolation` | `tenant-isolation` |
| Frontend unit tests | `make test-web` | `test-web` |
| Generated API client is current | `make check-api` | `check-api` |
| End-to-end tests (type-check, then run; `make e2e` clears the local rate-limit counters first; the local `.env` sets `SIGNUP_MAX_PER_IP=100` because every spec signs up a new user, which the app allows only with `APP_ENV=local`) | `make lint-e2e`, `make e2e` | `e2e` |
| Everything except e2e, in CI order | `make ci` | |

`make help` lists all targets. Each target wraps a plain `docker compose run --rm ...` command (see the README Commands table). Run `make fmt` before committing and `make hooks` once per clone.

## Register every new table and route

Every new table and every new route must be registered in the tenancy registry in the same PR. Entries live in **section files**, one per module area: add your own `backend/tests/tenancy/sections/<module>_<area>.py` (for example `contacts.py`, `leads_core.py`, `files_media.py`). Never edit `registry.py`, `harness.py` or another ticket's section; sections are discovered automatically and a key registered twice fails the coverage test. Each section exports `RESOURCES`, `GLOBAL_TABLES`, `GLOBAL_ROUTES` and `SCOPED_ROUTES` (types from `tests.tenancy.spec`). Register each table or route:

- as **tenant-scoped**, with isolation coverage: a `TenantResource` with a sample-row factory and the service functions and API routes that read, list, update or delete it. `create` may return a `RecordRef(id, path_params)` for nested routes (`/projects/{project_id}/files`). For a nested by-id route (`/projects/{project_id}/files/{id}`), the harness also calls every mix of A's and B's path values (A's project with B's file, B's project with A's file): each must be a 404 that echoes no B id and leaves B's row unchanged, so look the child up **under** the parent and the organization, never by `id` alone. Other `{id}`-addressed routes (status changes, rotate, download links) go in `ApiOps.actions` / `ServiceOps.actions`. Several resources may share one table;
- as a **scoped route** (`ScopedRoute(route, proof)`) for creates and aggregates that have no single target record: the route must resolve the tenant context and `proof` is the pytest node id of a test showing that A's user acting on B's ids gets 404 and B's rows are unchanged; or
- as **explicitly global**, with a reason a reviewer can check (`GLOBAL_TABLES` / `GLOBAL_ROUTES`). Every public route (`/api/v1/public/...`) goes here.

Routes are checked as the app is built for every `APP_ENV`. Serve routes from an `APIRouter`: mounted sub-apps, raw Starlette routes (`add_route`), WebSocket routes and `frontend(...)` routes can't be classified, so the check reports them (only FastAPI's own docs routes are exempt).

`backend/tests/tenancy/test_registry_coverage.py` fails the `tenant-isolation` job when something is missing or stale. Do not weaken the harness to make a table pass.

## Sprint 1 module conventions

- Module wiring is frozen after S1-001: add routes, models and jobs only inside your module (`router.py` or the sub-router stub it already includes, `models.py`, `jobs.py`). Do not edit `app/main.py`, `app/modules/registry.py`, `app/jobs/registry.py` or `app/models_registry.py`.
- Module routers have no prefix; declare full paths. Route function names are unique within the module (operation ids are `<tag>_<function>`).
- Test fixtures and factories for a module live in `tests/<module>/conftest.py` and `tests/<module>/factories.py`. Do not edit `tests/conftest.py` or `tests/factories.py`.
- Shared helpers: `app.core.money.MoneyInput` (strict request amounts), `app.core.pagination` (`CursorPage`, cursors, limits), `app.core.localtime` and `orgs.service.org_today` / `get_org_timezone` (organization-local dates), `orgs.service.list_team_members` / `get_team_member` / `get_display_names`, `require_any_permission`.
- Cursor values are sort bounds inside a query already scoped to the organization, never lookup ids (no `db.get(Model, cursor_id)`). `get_display_names` only names users tied to the organization; still validate a picked person (salesperson, assignee) with `get_team_member` first.

## Endpoint rules

- Builder-app endpoints use `BuilderTenant` (from `app.core.tenancy`) or a stricter `require_permission(Perm.X)` or `require_any_permission(Perm.X, Perm.Y)` (from `app.core.permissions`). Never query a tenant table outside `TenantContext`.
- Check permissions in the dependency and again in the service.
- Another organization's id returns 404, not 403.

## Migrations

Migrations must be backward-compatible: add first, remove in a later release. Never drop or rename a column or table in the same release that stops using it. Check that `alembic upgrade head` and a downgrade both work (`make migrate`).

## Branch protection on `main` (human setup)

Enable these under Settings, Branches (or Rules, Rulesets) for `main`:

- Require a pull request before merging.
- Require status checks to pass, and require branches to be up to date. Required checks, by job name from `.github/workflows/ci.yml`: `lint`, `test-api`, `tenant-isolation`, `test-web`, `check-api`, `e2e`, `secrets-scan`.
- Block force pushes and deletion of `main`.

Note: on a private repository, GitHub's branch-protection API returns "Upgrade to GitHub Pro or make this repository public". Branch protection (and rulesets) on private repos needs GitHub Pro/Team or higher, or a public repository. Until then, the checks still run on every PR but nothing enforces them; merge only when all of them are green.
