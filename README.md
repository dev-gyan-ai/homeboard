# Builders Management

Self-serve construction management platform for small builders and remodelers.

## What you need

- **Docker** (Docker Desktop with the WSL2 backend on Windows, or Docker Engine) and **git**. Nothing else: no host Python, Node or Postgres.
- GNU `make` is optional. On Windows you can skip it (or `winget install ezwinports.make`); every target has a plain command in the [Commands](#commands) table.

## First run

| Step | With make | Plain commands |
|---|---|---|
| 1. Create your env file | `cp .env.example .env` | `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`) |
| 2. Enable git hooks | `make hooks` | `git config core.hooksPath tools/git-hooks` then `docker compose build tools` |
| 3. Start the stack | `make up` | `docker compose up -d` |
| 4. Apply migrations (from S0-004) | `make migrate` | `docker compose run --rm api alembic upgrade head` |
| 5. Open the app | | http://localhost:5173 |

**Step 1 must come first.** Every `docker compose` command, including `make hooks` and the git hooks, reads `.env`, and compose stops with "env file not found" if it is missing.

Until S0-004 lands, step 4 does not work yet.

### Seed data (local only)

`make seed` (plain: `docker compose run --rm api python -m app.seed`) creates two organizations and four email-verified users. It is idempotent (run it again any time) and refuses to run unless `APP_ENV=local`.

| Email | Organization | Role |
|---|---|---|
| `owner.acme@example.com` | Acme Builders | owner |
| `pm.acme@example.com` | Acme Builders | project_manager |
| `field.acme@example.com` | Acme Builders | field |
| `owner.beta@example.com` | Beta Remodeling | owner |

All four share the password **`local-password-1`** (public, local only). With `DEV_LOGIN=true` in `.env` (the default in `.env.example`), the sign-in screen also shows a "Log in as…" list for one-click sign-in. The app refuses to start with `DEV_LOGIN=true` unless `APP_ENV=local`.

Sign-in links ("Email me a sign-in link") arrive in Mailpit and expire after `MAGIC_LINK_TTL_MINUTES` (default 30).

## The local stack

`docker compose up -d` starts the whole product environment. Host ports bind to `127.0.0.1` only (set `BIND_ADDRESS=0.0.0.0` in `.env` to reach it from a phone on your network).

| Service | URL from your machine | What it is |
|---|---|---|
| `web` | http://localhost:5173 | React app (Vite dev server) |
| `api` | http://localhost:8000 (docs at `/docs`) | FastAPI backend |
| `mailpit` | http://localhost:8025 | Inbox for every email the app sends |
| `minio` | console http://localhost:9001 (login `builders` / `builders-local-secret`), S3 API http://localhost:9000 | Local stand-in for Cloudflare R2 |
| `mock-oidc` | http://localhost:8090/google/.well-known/openid-configuration | Fake Google sign-in server |
| `postgres` | `localhost:5432`, database `builders` | Dev database, kept in a Docker volume |
| `postgres-test` | not published | Empty database for tests (in memory, wiped on every start), never shares data with `postgres` |
| `redis`, `redis-http` | `redis-http` at http://localhost:8079 | Cache and its Upstash-style REST proxy |
| `qstash` | http://localhost:8088 | Local job queue; calls back the `api` |
| `cron` | none | Calls `/api/cron/*` on the schedule in `vercel.json` (plus a local-only heartbeat) |
| `minio-init` | none | One-shot: creates the storage bucket, then exits |
| `stripe-cli` | none | Only with `docker compose --profile stripe up stripe-cli` |

Check everything with `make smoke` (plain: `docker compose run --rm --no-deps api python -m devtools.smoke`). It prints PASS or FAIL per service and exits non-zero if any fail. `docker compose ps` should show every service `healthy` (`minio-init` exits 0).

Your edits show up without a rebuild: `backend/` and `frontend/` are bind-mounted and both servers reload. Rebuild (`make build`) only after changing `backend/uv.lock` or `frontend/package-lock.json` (the web container also notices a changed lockfile and re-installs on start).

`docker compose down` keeps your data (the `postgres` and `minio` volumes); `make reset` deletes it.

### Signing in with Google locally

"Continue with Google" goes to the `mock-oidc` container instead of Google. On its login page, the **username** becomes the account's stable ID (`sub`), so reuse it to sign in as the same person again, and paste the identity into **claims**:

```json
{"email":"jane@example.com","email_verified":true,"name":"Jane Builder"}
```

Use `example.com` addresses (`.test` and `.local` are rejected as email domains). `"email_verified":false` with the address of an existing password account shows the "sign in with your password first" message. Real Google needs only different `GOOGLE_OIDC_ISSUER`, `GOOGLE_OIDC_CLIENT_ID` and `GOOGLE_OIDC_CLIENT_SECRET` values (and an unset `MOCK_OIDC_INTERNAL_URL`); register `{APP_BASE_URL}/api/v1/auth/oidc/google/callback` as the redirect URI. Keep that callback path stable.

### Port already in use

If `docker compose up` fails with "port is already allocated", set another host port in `.env` and run `docker compose up -d` again. The variables are `WEB_PORT`, `API_PORT`, `POSTGRES_PORT`, `REDIS_HTTP_PORT`, `QSTASH_PORT`, `MINIO_PORT`, `MINIO_CONSOLE_PORT`, `MAILPIT_UI_PORT` and `MOCK_OIDC_PORT`. Containers talk to each other on fixed internal ports, so only the host side changes. Two follow-ups: if you change `MOCK_OIDC_PORT`, also change the port inside `GOOGLE_OIDC_ISSUER`; if you change `MINIO_PORT`, also change `S3_PUBLIC_ENDPOINT_URL`.

### Windows notes

- Keep `WATCH_POLLING=true` (the default) when the clone is on NTFS (`C:\...`): Windows bind mounts do not deliver file-change events. Set it to `false` when the clone lives inside the WSL2 filesystem (faster, less CPU).
- Use Docker Desktop with the WSL2 backend.

### Time to first run

Target: from a clean clone (`cp .env.example .env`, then `docker compose up -d`) to a working http://localhost:5173 in under 30 minutes on a normal connection, not counting the one-time download of base images.

Measured 2026-12-11 on Windows 11 with Docker Desktop (WSL2 backend), fast broadband, base images already pulled: all project images and volumes removed, then `docker compose build --no-cache` took 21 s and `docker compose up -d` until http://localhost:5173 returned 200 took 20 s, 41 s in total. The first start also installs Python and npm packages (inside that figure); a slow connection or the base-image pull adds a few minutes, so the 30-minute target holds with a wide margin.

## Repository layout

```
frontend/   React + TypeScript + Vite SPA
backend/    FastAPI app
api/        Vercel entry point
docs/       constitution, tickets, decisions, reviews, architecture
tools/      developer tooling only (hook runner image, git hook shims, hook scripts)
```

## Commands

One row per Makefile target, in the same order as `make help`. The plain command is the recipe verbatim: multi-step targets list each command in order, so run them one by one and stop at the first failure. The commands run unchanged in bash, zsh and PowerShell. Git Bash on Windows rewrites container paths, see the note under the table. A PR that adds or changes a Makefile target updates its row here.

| make target | what it does | plain command(s) | available from |
|---|---|---|---|
| `make help` | list targets | this table | S0-002 |
| `make hooks` | enable git hooks, build the hook runner image | `git config core.hooksPath tools/git-hooks`<br>`docker compose build tools` | S0-002 |
| `make hooks-run` | run all hooks on the whole repo | `docker compose run --rm tools pre-commit run --all-files` | S0-002 |
| `make hooks-selftest` | prove the hook and tooling setup | `docker compose run --rm tools sh tools/hooks/selftest.sh` | S0-002 |
| `make secrets-scan` | scan the full git history for secrets | `docker compose run --rm tools gitleaks git --redact --config .gitleaks.toml` | S0-002 |
| `make build` | build all images | `docker compose build` | S0-003 |
| `make up` | start the stack | `docker compose up -d` | S0-003 |
| `make down` | stop the stack | `docker compose down` | S0-003 |
| `make reset` | stop the stack and delete its data | `docker compose down -v --remove-orphans` | S0-003 |
| `make logs` | follow the logs | `docker compose logs -f --tail=200` | S0-003 |
| `make smoke` | stack smoke check | `docker compose run --rm --no-deps api python -m devtools.smoke` | S0-003 |
| `make lock-api` | refresh `backend/uv.lock` | `docker compose run --rm tools sh -c "cd backend && uv lock"` | S0-003 |
| `make lock-web` | refresh `frontend/package-lock.json` | `docker compose run --rm tools sh -c "cd frontend && npm install --package-lock-only"` | S0-003 |
| `make migrate` | apply database migrations | `docker compose run --rm api alembic upgrade head` | S0-004 |
| `make migration` | create a migration (`m=<message>`) | `docker compose run --rm api alembic revision --autogenerate -m "<message>"` | S0-004 |
| `make test` | all backend tests (`ARGS=` adds pytest arguments) | `docker compose run --rm api pytest` | S0-004 |
| `make test-core` | backend tests except the tenant-isolation suite | `docker compose run --rm api pytest --ignore=tests/tenancy` | S0-010 |
| `make test-isolation` | tenant-isolation suite (`tests/tenancy`) | `docker compose run --rm api pytest tests/tenancy` | S0-010 |
| `make lint` | lint backend and frontend | the `lint-api` commands, then the `lint-web` commands | S0-004 / S0-005 |
| `make lint-api` | Ruff and mypy (`app` and `tests.tenancy`) | `docker compose run --rm api ruff check .`<br>`docker compose run --rm api ruff format --check .`<br>`docker compose run --rm api mypy app`<br>`docker compose run --rm api mypy --explicit-package-bases -p tests.tenancy` | S0-004 / S0-010 |
| `make lint-e2e` | type-check the Playwright tests | `docker compose --profile e2e run --rm --no-deps playwright npm run typecheck` | S0-010 |
| `make lint-web` | ESLint, typecheck, Prettier check | `docker compose run --rm web npm run lint`<br>`docker compose run --rm web npm run typecheck`<br>`docker compose run --rm web npm run format:check` | S0-005 |
| `make fmt` | format backend and frontend | `docker compose run --rm api ruff format .`<br>`docker compose run --rm api ruff check --fix .`<br>`docker compose run --rm web npm run format` | S0-004 / S0-005 |
| `make test-web` | frontend unit tests | `docker compose run --rm web npm test` | S0-005 |
| `make gen-api` | regenerate the TypeScript API client | `docker compose run --rm web npm run gen:api` | S0-005 |
| `make check-api` | check the API client is current | `docker compose run --rm web npm run check:api` | S0-005 |
| `make seed` | load the local seed users and organizations (see "Seed data") | `docker compose run --rm api python -m app.seed` | S0-009 |
| `make e2e` | Playwright end-to-end tests (`ARGS=` adds Playwright arguments; needs `make up` and `make migrate` first). Clears the local rate-limit counters first, so repeated runs don't hit the sign-up limit | `docker compose exec -T redis sh -c "redis-cli --scan --pattern 'rl:local:*' | xargs -r redis-cli DEL > /dev/null"`<br>`docker compose --profile e2e run --rm playwright` | S0-010 |
| `make ci` | what CI runs, in order (CI runs them as separate jobs) | the `lint` commands, then `lint-e2e`, `test`, `test-web` and `check-api` | S0-010 |

**Git Bash on Windows:** MSYS rewrites arguments that look like Unix paths (for example `-w /srv/backend` or `--entrypoint /bin/sh`). No row above passes a container path, so they all work as written. If you run your own `docker run -v ... -w ...` command, prefix it with `MSYS_NO_PATHCONV=1` and use `$(pwd -W)` instead of `${PWD}`, or use PowerShell.

Targets marked with a later ticket print "not available yet" and exit non-zero under `make` until that ticket lands.

## Git hooks (no host Python or Node)

Git runs two tiny shell shims from `tools/git-hooks/` (enabled by `make hooks`). They run the [pre-commit](https://pre-commit.com) framework **inside the `tools` container** (Python, uv, Node and gitleaks live in `tools/Dockerfile`), so nothing is installed on your machine. Git for Windows runs the shims with its bundled `sh`; GUI git clients need `docker` on their PATH.

Docker must be running for commits to succeed. If it is not, the hook prints a clear message and the commit is rejected (use `git commit --no-verify` only in an emergency).

On every commit the hooks run:

- file hygiene (whitespace, line endings, YAML/TOML/JSON syntax, merge markers, large files);
- gitleaks, which rejects commits containing secrets;
- Ruff (lint and format) and mypy for `backend/` and `api/`, and ESLint and Prettier for `frontend/`, using each project's own lockfile. They skip until those projects exist;
- the commit message must be a [Conventional Commit](https://www.conventionalcommits.org) (`feat: add x`, `fix: ...`, `docs: ...`; types: feat fix docs style refactor perf test build ci chore revert).

The first commit downloads the hook environments (about 1 to 3 minutes, then cached in a Docker volume). Each later commit pays a container start of a few seconds.

## Documentation

- [Constitution: mission](docs/constitution/mission.md)
- [Constitution: tech stack](docs/constitution/tech-stack.md)
- [Constitution: roadmap](docs/constitution/roadmap.md)
- [CLAUDE.md](CLAUDE.md): rules for every Claude session and agent
- [Decision records](docs/decisions/)
- [Tickets](docs/tickets/)
