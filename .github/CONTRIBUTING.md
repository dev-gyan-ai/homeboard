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
| End-to-end tests (type-check, then run; `make e2e` clears the local rate-limit counters first) | `make lint-e2e`, `make e2e` | `e2e` |
| Everything except e2e, in CI order | `make ci` | |

`make help` lists all targets. Each target wraps a plain `docker compose run --rm ...` command (see the README Commands table). Run `make fmt` before committing and `make hooks` once per clone.

## Register every new table and route

Every new table and every new route must be registered in `backend/tests/tenancy/registry.py` in the same PR, either:

- as **tenant-scoped**, with isolation coverage (a `TenantResource` with a sample-row factory and the service functions and API routes that read, list, update or delete it), or
- as **explicitly global**, with a reason a reviewer can check (`GLOBAL_TABLES` / `GLOBAL_ROUTES`).

Routes are checked as the app is built for every `APP_ENV`. Serve routes from an `APIRouter`: mounted sub-apps, raw Starlette routes (`add_route`), WebSocket routes and `frontend(...)` routes can't be classified, so the check reports them (only FastAPI's own docs routes are exempt).

`backend/tests/tenancy/test_registry_coverage.py` fails the `tenant-isolation` job when something is missing or stale. Do not weaken the harness to make a table pass.

## Endpoint rules

- Builder-app endpoints use `BuilderTenant` (from `app.core.tenancy`) or a stricter `require_permission(Perm.X)` (from `app.core.permissions`). Never query a tenant table outside `TenantContext`.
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
