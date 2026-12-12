# S0-003: Local Docker stack with all services

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork |
| Size | L |
| Dependencies | S0-002 |
| Branch | `ticket/S0-003-local-docker-stack` |

---

## User story
As a **developer**, I want **`docker compose up` to start the whole product environment with only Docker installed**, so that **I can work offline within 30 minutes of cloning**.

## Context
Roadmap Phase 0 "Local stack" and exit criterion 1; tech-stack §6 lists the services. The `api` and `web` services may run a minimal placeholder process until S0-004 and S0-005 replace it. Each service must be reachable and checked so later tickets can rely on them.

## Acceptance criteria
- [ ] AC1: Given a clean machine with Docker and git only, when running `cp .env.example .env && docker compose up`, then these services start and report healthy: `web`, `api`, `postgres`, `postgres-test`, `redis`, `redis-http`, `qstash`, `cron`, `minio`, `mailpit`, `mock-oidc`.
- [ ] AC2: `stripe-cli` exists only under an optional compose profile and does not start by default.
- [ ] AC3: These URLs respond from the host: `http://localhost:5173` (web), `http://localhost:8000` (api), `http://localhost:8025` (Mailpit inbox), the MinIO console, and the mock-oidc discovery document.
- [ ] AC4: A smoke command (for example `make smoke`) checks each service and prints pass or fail per service, exiting non-zero if any fail. It covers: a Postgres query, a Redis ping through the REST proxy, an object put and get on MinIO, a message sent to Mailpit and seen through its API, a QStash publish that calls back the `api`, and a `cron` tick that reaches an `api` endpoint.
- [ ] AC5: The `api` and `web` images are multi-stage and run as a non-root user. Source is bind-mounted so an edit shows up without a rebuild.
- [ ] AC6: Data in `postgres` and `minio` persists across `docker compose down` and `up`. `docker compose down -v` (or `make reset`) removes it.
- [ ] AC7: `postgres-test` is a separate database from `postgres`, and test runs never touch the dev data.
- [ ] AC8: `.env.example` documents every variable the compose file needs, including `GOOGLE_OIDC_ISSUER` and `APPLE_OIDC_ISSUER` pointing at `mock-oidc`, with working local defaults. No real secrets.
- [ ] AC9: The cron schedule is read from `vercel.json` (or a file derived from it), so local and Vercel schedules cannot drift.
- [ ] AC10: Edge case: if a host port is already used, the README explains how to change it through `.env`.
- [ ] AC11: A time check is recorded in the README: first start from a clean clone to a working `http://localhost:5173` is under 30 minutes on a normal connection, excluding image download time.

## Out of scope
- Real application behavior in `api` and `web` (S0-004, S0-005).
- Playwright e2e profile (added with the first e2e test, S0-010).
- Production Vercel config (S0-011).

---

## Technical approach
*(cto-architect)*

**Data / migrations:** none. Two Postgres 16 containers:
- `postgres`: dev data, database `builders`, named volume.
- `postgres-test`: database `builders_test`, on tmpfs so every stack start begins empty.

**Backend (module, services, endpoints, permissions, jobs):** infrastructure, plus a placeholder `api` that S0-004 replaces.

*New files*
```
docker-compose.yml                # extends the S0-002 file (keeps `tools`)
vercel.json                       # minimal for now: {"$schema": "https://openapi.vercel.sh/vercel.json", "crons": []}; S0-011 completes it
backend/Dockerfile  backend/.dockerignore
backend/pyproject.toml  backend/uv.lock      # minimal: fastapi, uvicorn, httpx; dev group: watchfiles, croniter, boto3, pytest (S0-004 expands)
backend/app/__init__.py  backend/app/main.py # placeholder FastAPI app (below)
backend/devtools/__init__.py  cron_runner.py  cron.local.json  smoke.py  init_storage.py
backend/tests/devtools/test_cron_runner.py
frontend/Dockerfile  frontend/.dockerignore  frontend/docker-entrypoint.sh   # backend-dev (infra)
frontend/package.json  package-lock.json  index.html  vite.config.ts  src/main.ts   # frontend-dev, placeholder only
```
`backend/devtools/` holds local-only stand-ins and scripts. It is **not** part of `app/`, so it never ships in the Vercel bundle (S0-011 bundles only `backend/app/**`).

*`backend/Dockerfile` (multi-stage; build context `./backend`)*
```
FROM python:3.12-slim-bookworm AS base
  COPY --from=ghcr.io/astral-sh/uv:<pinned> /uv /uvx /bin/
  ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH=/opt/venv/bin:$PATH
  RUN useradd --uid 1000 --create-home app && mkdir /opt/venv && chown app /opt/venv
  WORKDIR /srv/backend
FROM base AS dev        # local, CI, cron runner
  COPY pyproject.toml uv.lock ./ ; RUN uv sync --frozen --all-groups --no-install-project
  USER app ; CMD uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir app --no-access-log
FROM base AS prod       # portable container host (not used by Vercel)
  COPY pyproject.toml uv.lock ./ ; RUN uv sync --frozen --no-dev --group migrate --no-install-project
  COPY app ./app ; COPY migrations ./migrations ; COPY alembic.ini ./
  USER app ; CMD uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=* --no-access-log
```
- The venv lives at `/opt/venv`, outside the bind mount. After a `uv.lock` change, run `make build`.
- `migrate`, `migrations` and `alembic.ini` arrive in S0-004. Until then the `prod` stage copies only `app`.

*`frontend/Dockerfile` (build context `./frontend`)*
```
FROM node:22-bookworm-slim AS base ; WORKDIR /srv/frontend ; RUN chown node:node /srv/frontend
FROM base AS deps ; COPY package.json package-lock.json ./ ; RUN npm ci ; RUN sha256sum package-lock.json | cut -d' ' -f1 > node_modules/.lock-sha
FROM deps AS dev  ; USER node ; ENTRYPOINT ["/srv/frontend/docker-entrypoint.sh"] ; CMD ["npm","run","dev"]
FROM deps AS build ; COPY . . ; RUN npm run build     # CI parity; Vercel builds on its own
```
- Run `npm ci` and copy the files as the `node` user (uid 1000) so that `node_modules` is owned by `node`.
- `docker-entrypoint.sh` (sh): if `sha256(package-lock.json)` differs from `node_modules/.lock-sha`, run `npm ci` and rewrite the stamp, then `exec "$@"`. This is needed because the `web-node-modules` named volume would otherwise keep stale packages after a rebuild.

*Compose services.* Host ports bind to `${BIND_ADDRESS:-127.0.0.1}`, so default-credential services are not exposed on the LAN. Set `BIND_ADDRESS=0.0.0.0` to test from a phone. Pin every image tag (no `latest`, except where DR-0001 forces it).

| Service | Image / build | Host port (env var, default) → container | Healthcheck | Volumes / notes |
|---|---|---|---|---|
| `web` | `./frontend`, target `dev` | `WEB_PORT` 5173 → 5173 | `node -e "fetch('http://localhost:5173/').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"` | `./frontend:/srv/frontend`, `web-node-modules:/srv/frontend/node_modules`; env `VITE_API_PROXY_TARGET`, `OPENAPI_URL`, `WATCH_POLLING`, `CHOKIDAR_USEPOLLING=${WATCH_POLLING}`; `depends_on: api (service_started)` |
| `api` | `./backend`, target `dev` | `API_PORT` 8000 → 8000 | `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=3)"` | `./backend:/srv/backend`, `./api:/srv/api:ro`, `./vercel.json:/srv/vercel.json:ro`; `env_file: .env`; `WATCHFILES_FORCE_POLLING=${WATCH_POLLING}`; `depends_on`: `postgres`, `postgres-test` (healthy), `redis-http` (healthy) |
| `postgres` | `postgres:16-alpine` | `POSTGRES_PORT` 5432 → 5432 | `pg_isready -U $POSTGRES_USER -d $POSTGRES_DB` | `postgres-data:/var/lib/postgresql/data` |
| `postgres-test` | `postgres:16-alpine` | not published | `pg_isready` | `tmpfs: /var/lib/postgresql/data`; `command: postgres -c fsync=off -c synchronous_commit=off -c full_page_writes=off`; `POSTGRES_DB=builders_test` |
| `redis` | `redis:7-alpine` | not published | `redis-cli ping` | no volume (cache only) |
| `redis-http` | `hiett/serverless-redis-http:<pinned>` | `REDIS_HTTP_PORT` 8079 → 80 | busybox overlay: `wget -q -O- http://127.0.0.1:80/` | `SRH_MODE=env`, `SRH_TOKEN=${UPSTASH_REDIS_REST_TOKEN}`, `SRH_CONNECTION_STRING=redis://redis:6379` |
| `qstash` | `public.ecr.aws/upstash/qstash:<pinned>`, `command: qstash dev -port=8080` | `QSTASH_PORT` 8088 → 8080 | busybox overlay: TCP or HTTP check on 8080 | in-memory; calls back `http://api:8000/api/jobs/...` over the compose network |
| `cron` | same build as `api` (target `dev`), `command: python -m devtools.cron_runner` | none | `python -c "import os,sys,time; sys.exit(time.time()-os.path.getmtime('/tmp/cron-heartbeat')>90)"` | `./backend:/srv/backend`, `./vercel.json:/srv/vercel.json:ro`; `env_file: .env`; `depends_on: api (healthy)` |
| `minio` | per **DR-0001 (accepted)**: `cgr.dev/chainguard/minio:latest` + busybox overlay; `command: server /data --console-address :9001` | `MINIO_PORT` 9000, `MINIO_CONSOLE_PORT` 9001 | `wget -q -O- http://127.0.0.1:9000/minio/health/live` | `minio-data:/data`; `MINIO_ROOT_USER=${S3_ACCESS_KEY_ID}`, `MINIO_ROOT_PASSWORD=${S3_SECRET_ACCESS_KEY}`, `MINIO_API_CORS_ALLOW_ORIGIN=http://localhost:${WEB_PORT:-5173}` |
| `minio-init` | same build as `api`, `command: python -m devtools.init_storage`, `restart: "no"` | none | one-shot (exits 0) | creates `${S3_BUCKET}` if missing (idempotent, boto3); `depends_on: minio (healthy)` |
| `mailpit` | `axllent/mailpit:<pinned v1.x>` | `MAILPIT_UI_PORT` 8025 → 8025 (SMTP 1025 internal only) | `["CMD","/mailpit","readyz"]` | `MP_SMTP_AUTH_ACCEPT_ANY=1`, `MP_SMTP_AUTH_ALLOW_INSECURE=1` |
| `mock-oidc` | `ghcr.io/navikt/mock-oauth2-server:<pinned 2.x>` + busybox overlay | `MOCK_OIDC_PORT` 8090 → 8080 | `wget -q -O- http://127.0.0.1:8080/google/.well-known/openid-configuration` | `SERVER_PORT=8080`, `JSON_CONFIG={"interactiveLogin":true}`; issuers are path-based: `/google`, `/apple` |
| `stripe-cli` | `stripe/stripe-cli:<pinned>`, `profiles: ["stripe"]` | none | none | `command: listen --api-key ${STRIPE_SECRET_KEY} --forward-to api:8000/api/webhooks/stripe` (the path may be renamed by the billing ticket) |
| `tools` | from S0-002 | none | none | profile `tools` |

- **Busybox overlay** (for images with no shell, curl or wget): `build: { dockerfile_inline: "FROM <image>\nCOPY --from=busybox:1.37-musl /bin/busybox /busybox" }`, and the healthcheck uses `["CMD","/busybox","wget",…]`. If an image already ships `wget` or `curl`, use it and drop the overlay. Verify each image.
- **Named volumes:** `postgres-data`, `minio-data`, `web-node-modules`, `tools-cache`, `tools-node-modules`.
- `docker compose down` keeps the volumes; `make reset` (`down -v`) removes them (AC6).

*Placeholder `backend/app/main.py`* (S0-004 replaces it and moves the receivers into `app/dev/router.py`):
- `GET /api/health` returns `{"status":"ok"}`.
- Only when `APP_ENV == "local"`, with `include_in_schema=False`, two smoke receivers:
  - `POST /api/jobs/_smoke`, body `{"nonce": str}`: `SET smoke:qstash:<nonce> 1 EX 300`.
  - `GET /api/cron/_smoke`: requires `Authorization: Bearer ${CRON_SECRET}` (otherwise 401); `SET smoke:cron:last <unix-ts> EX 300`.
- Both write through the **Upstash REST proxy** with httpx (`POST ${UPSTASH_REDIS_REST_URL}` with a JSON command array and the bearer token), so they also exercise `redis-http`.
- Real QStash signature verification arrives with `enqueue()`. These routes are local-only and harmless (they write a nonce with a TTL).

*`devtools/cron_runner.py` (AC9).*
- Loads `crons` (`[{path, schedule}]`) from `/srv/vercel.json`, plus local-only extras from `devtools/cron.local.json`. The extras hold just `{"path":"/api/cron/_smoke","schedule":"* * * * *"}`, so the smoke heartbeat never ships to Vercel.
- Evaluates the schedules in **UTC** with `croniter`, the way Vercel does.
- For each due entry: `GET ${CRON_TARGET_URL:-http://api:8000}{path}` with `Authorization: Bearer ${CRON_SECRET}` and `User-Agent: vercel-cron/1.0` (the same as Vercel).
- Reloads `vercel.json` when its mtime changes, logs one JSON line per call, and touches `/tmp/cron-heartbeat` on every loop iteration.
- Structure it as pure functions (`load_schedule(paths) -> list[CronEntry]`, `due_entries(entries, last, now)`) plus a thin loop, so it can be unit-tested.

*`devtools/smoke.py` (AC4, AC7).*
- Runs via `make smoke` (`docker compose run --rm --no-deps api python -m devtools.smoke`) against the running stack, over the compose network.
- Prints one `PASS|FAIL <service> <detail> (<ms>)` line per check and exits 1 if any check fails.
- Checks:
  - `postgres` and `postgres-test`: `SELECT current_database()` returns `builders` and `builders_test` respectively (AC7).
  - `redis-http`: `PING` through REST.
  - `minio`: put, get and delete `smoke/<nonce>.txt`.
  - `minio-console`: `GET http://minio:9001/` returns 200.
  - `mailpit`: send through `smtplib` to `mailpit:1025` with subject `smoke <nonce>`, then find it with `GET /api/v1/search?query=subject:"smoke <nonce>"`.
  - `qstash`: `POST ${QSTASH_URL}/v2/publish/http://api:8000/api/jobs/_smoke` (bearer `QSTASH_TOKEN`), then poll Redis for `smoke:qstash:<nonce>` for up to 20 s.
  - `cron`: poll `smoke:cron:last` for a value at most 120 s old, waiting up to 75 s.
  - `api`: `GET /api/health`.
  - `web`: `GET http://web:5173/`.
  - `mock-oidc`: both discovery documents.

*`.env.example` (AC8).* Every value is a working local default. Group and comment the variables.
```
# Compose / host
COMPOSE_PROJECT_NAME=builders  BIND_ADDRESS=127.0.0.1  HOST_UID=1000  HOST_GID=1000  WATCH_POLLING=true
WEB_PORT=5173  API_PORT=8000  POSTGRES_PORT=5432  REDIS_HTTP_PORT=8079  QSTASH_PORT=8088
MINIO_PORT=9000  MINIO_CONSOLE_PORT=9001  MAILPIT_UI_PORT=8025  MOCK_OIDC_PORT=8090
# App
APP_ENV=local  LOG_LEVEL=INFO
POSTGRES_USER=builders  POSTGRES_PASSWORD=builders  POSTGRES_DB=builders
DATABASE_URL=postgresql://builders:builders@postgres:5432/builders            # same names Neon injects on Vercel
DATABASE_URL_UNPOOLED=postgresql://builders:builders@postgres:5432/builders
TEST_DATABASE_URL=postgresql://builders:builders@postgres-test:5432/builders_test
UPSTASH_REDIS_REST_URL=http://redis-http:80  UPSTASH_REDIS_REST_TOKEN=local-redis-token
QSTASH_URL=http://qstash:8080  QSTASH_TOKEN=…  QSTASH_CURRENT_SIGNING_KEY=…  QSTASH_NEXT_SIGNING_KEY=…   # "User 1" values printed by the pinned `qstash dev`
CRON_SECRET=local-cron-secret
S3_ENDPOINT_URL=http://minio:9000  S3_PUBLIC_ENDPOINT_URL=http://localhost:9000  S3_REGION=auto
S3_BUCKET=builders-local  S3_ACCESS_KEY_ID=builders  S3_SECRET_ACCESS_KEY=builders-local-secret
SMTP_HOST=mailpit  SMTP_PORT=1025  MAILPIT_API_URL=http://mailpit:8025  EMAIL_FROM="Builders (local) <no-reply@builders.local>"
GOOGLE_OIDC_ISSUER=http://localhost:8090/google  GOOGLE_OIDC_CLIENT_ID=local-google  GOOGLE_OIDC_CLIENT_SECRET=local-google-secret
APPLE_OIDC_ISSUER=http://localhost:8090/apple    APPLE_OIDC_CLIENT_ID=local-apple
MOCK_OIDC_INTERNAL_URL=http://mock-oidc:8080
SENTRY_DSN=  VITE_SENTRY_DSN=  STRIPE_SECRET_KEY=
VITE_API_PROXY_TARGET=http://api:8000  OPENAPI_URL=http://api:8000/openapi.json
```
- One variable per line in the real file. Later tickets add their own variables (for example `SECRET_KEY` in S0-006, `DEV_LOGIN` in S0-009).
- Add the QStash dev keys to the `.gitleaks.toml` allowlist as exact regexes.
- `S3_PUBLIC_ENDPOINT_URL` exists because presigned URLs must be **signed** against the host the browser uses (`localhost:9000`). A signed URL can't be rewritten afterwards.

*Placeholder frontend* (frontend-dev):
- `package.json` with `vite`, `typescript`, and scripts `dev`/`build`.
- `index.html` and a `src/main.ts` that renders "Builders: starting up".
- `vite.config.ts` with `server: { host: true, port: 5173, strictPort: true, proxy: { "/api": { target: process.env.VITE_API_PROXY_TARGET ?? "http://api:8000", changeOrigin: false } }, watch: { usePolling: process.env.WATCH_POLLING === "true" } }`.
- `changeOrigin: false` keeps `Host: localhost:5173`, so cookies behave as same-origin later.
- Generate the lockfile with `make lock-web`. S0-005 replaces the placeholder.

*Makefile.* Enable `build`, `up`, `down`, `reset`, `logs`, `smoke`, `lock-api` and `lock-web` (S0-002 table).

*README additions:*
- service and URL table: web 5173, API 8000 and `/docs`, Mailpit 8025, MinIO console 9001, mock-oidc discovery `http://localhost:8090/google/.well-known/openid-configuration`;
- "Port already in use" (AC10): change the `*_PORT` variable in `.env`. If you change `MOCK_OIDC_PORT`, also change the two `*_OIDC_ISSUER` values;
- Windows note: keep `WATCH_POLLING=true` for files on NTFS (`C:\…`); set it to `false` when the clone is inside the WSL2 filesystem (faster, less CPU);
- the recorded time check (AC11).

**Frontend (routes, screens, components, API calls):** only the placeholder above.

**Security and tenancy:**
- Ports bind to 127.0.0.1 by default.
- `api` and `web` run as uid 1000 (not root).
- Smoke and dev receivers mount only when `APP_ENV=local` and are hidden from OpenAPI.
- `.env.example` holds dummy values only.
- No tenant data yet.

**Tests to write (mapped to ACs):**

| AC | Test / evidence |
|---|---|
| AC1 | `docker compose ps` shows every listed service `healthy` (recorded), and `make smoke` passes |
| AC2 | `docker compose config --services` (no profile) does not list `stripe-cli`; `--profile stripe` does |
| AC3 | README host check, recorded: `curl.exe -fsS` (Windows) or `curl -fsS` against the five URLs |
| AC4 | `make smoke` passes; stopping `mailpit` makes it FAIL that line and exit 1 (recorded) |
| AC5 | `docker compose exec api id -u` and `exec web id -u` print 1000; editing `app/main.py` and `src/main.ts` reloads without a rebuild (recorded) |
| AC6 | documented run: put a marker object and row, `down`/`up` and they remain, `make reset` and they're gone |
| AC7 | smoke checks `current_database()` on both; the S0-004 conftest guard refuses non-test databases |
| AC8 | `docker compose --env-file .env.example config -q` exits 0 |
| AC9 | `backend/tests/devtools/test_cron_runner.py`: entries load from a `vercel.json` fixture and merge the local extras; `due_entries` fires `* * * * *` once per minute in UTC and skips entries that aren't due |
| AC10, AC11 | README sections; the time check is recorded in Build notes |

**Risks / open questions:**
- **MinIO CE is retired upstream.** DR-0001 (accepted) picks Chainguard's free image (unpinned `latest`) with SeaweedFS as the fallback. If the spike forces the SeaweedFS fallback (a follow-up decision record), AC1/AC3 wording ("MinIO console") needs a product-manager tweak.
- **The mock-oidc issuer host differs between the browser and the backend.** The browser reaches `localhost:8090` and containers reach `mock-oidc:8080`, and the mock server puts the request host into `iss`. The variable names are fixed here; S0-008 must design the back-channel (for example, fetch discovery, token and JWKS through `MOCK_OIDC_INTERNAL_URL` while sending `Host: localhost:${MOCK_OIDC_PORT}`). Flagged for S0-008.
- The QStash dev server's predefined test-user keys may change between image versions. Pin the image tag and copy the "User 1" values from its startup output.
- QStash dev must be allowed to deliver to a non-public host (`api:8000`). Verify this early.
- File-watch polling on Windows bind mounts uses CPU. The documented alternative is cloning into WSL2.

**Work split and order:** 1) backend-dev: compose, both Dockerfiles, `frontend/docker-entrypoint.sh`, minimal `backend/pyproject.toml` + `uv.lock`, the placeholder `app/main.py`, `devtools/*`, `vercel.json` stub, `.env.example`, `.gitleaks.toml` allowlist, Makefile targets, README sections. 2) frontend-dev: the placeholder Vite app and lockfile (small). 3) backend-dev: bring the stack up, run `make smoke`, record the evidence and the time check.

---

## Build notes
*(backend-dev / frontend-dev)*

### Step 1 (backend-dev, infrastructure): done 2026-12-11
Files: `docker-compose.yml`, `vercel.json`, `.env.example`, `.gitleaks.toml`, `Makefile`, `README.md`, `backend/{Dockerfile,.dockerignore,pyproject.toml,uv.lock}`, `backend/app/{__init__,main}.py`, `backend/devtools/{__init__,cron_runner,smoke,init_storage}.py` + `cron.local.json`, `backend/tests/devtools/test_cron_runner.py`, `frontend/{Dockerfile,.dockerignore,docker-entrypoint.sh}`.

Pinned images: `postgres:16-alpine`, `redis:7-alpine`, `hiett/serverless-redis-http:0.0.10`, `public.ecr.aws/upstash/qstash:v2.44.2`, `axllent/mailpit:v1.35.0`, `ghcr.io/navikt/mock-oauth2-server:2.3.0`, `stripe/stripe-cli:v1.56.3`, `busybox:1.37-musl` (overlay), `cgr.dev/chainguard/minio:latest` (DR-0001; the only unpinned image). QStash "User 1" keys copied from the v2.44.2 startup output into `.env.example`.

Image facts found while verifying: `redis-http` ships `wget` (no overlay); `qstash` has bash but no wget/curl (healthcheck is a bash `/dev/tcp` connect, no overlay); `minio` and `mock-oidc` get the busybox overlay and their healthchecks pass.

Deviations:
- **AC8 (Apple deferred, human decision 2026-12-11):** `.env.example` has only `GOOGLE_OIDC_*` (+ `MOCK_OIDC_INTERNAL_URL`); no `APPLE_OIDC_*`. The smoke `mock-oidc` check covers the Google discovery document only. mock-oidc is path-based, so `/apple` can be added later without compose changes.
- **`lock-api` / `lock-web`:** the S0-002 README/Makefile image `ghcr.io/astral-sh/uv:0.13.14-python3.12-bookworm-slim` does not exist. Both targets now run in the already pinned `tools` image (`docker compose run --rm tools sh -c "cd backend && uv lock"`, same for `frontend` with `npm install --package-lock-only`). This also removes every container path from the Makefile, so the Git Bash path-conversion problem (S0-002 advisory A1) cannot occur; the README note was reworded. Needs `.env` to exist (A7, now stated in README step 1 and in `.env.example`).
- **`frontend/docker-entrypoint.sh`:** the image copies it to `/usr/local/bin/` and runs it with `sh` (instead of executing `/srv/frontend/docker-entrypoint.sh` from the bind mount), so it needs no executable bit on a Windows checkout and survives the bind mount.
- **Dockerfiles:** `USER app`/`node` is set before `uv sync`/`npm ci` so the venv and `node_modules` are owned by uid 1000 (same intent as the design).
- **Compose:** `api`, `cron` and `minio-init` share one build via a YAML anchor and `image: builders-api:local`. `api`/`cron`/`minio-init` use `env_file: .env`, so `.env` must exist for any compose command (documented).
- **`pyproject.toml`:** the dev group also holds `ruff`, `mypy` (needed by the S0-002 hooks and the CLAUDE.md commands) and `psycopg[binary]` (smoke Postgres check). `migrate = []` is an empty placeholder group for S0-004. `uvicorn[standard]` is used so `--reload` uses watchfiles.
- README "Time to first run" holds a `TIME_CHECK_PLACEHOLDER` to be replaced in step 3 with the measured time (AC11).
- Stray empty directories `backend;C`, `Builders_Management;R`, `Builders_Management;W` (from an earlier Git Bash path mishap, not from this ticket) exist next to or inside the repo; `backend;C` is untracked and empty. Not touched.

What frontend-dev must provide (step 2): `frontend/package.json` (scripts `dev`, `build`; Node 22), a committed `frontend/package-lock.json` (generate with `make lock-web`; `npm ci` must pass), `index.html`, `src/main.ts`, `vite.config.ts` with `server: {host: true, port: 5173, strictPort: true, proxy: {"/api": {target: process.env.VITE_API_PROXY_TARGET ?? "http://api:8000", changeOrigin: false}}, watch: {usePolling: process.env.WATCH_POLLING === "true"}}`. `npm run dev` must serve `/` with HTTP 200 on 5173 (the healthcheck and `smoke` fetch `/`). The `web` image build (`docker compose build web`) fails until `package.json` and `package-lock.json` exist.

### Step 2 (frontend-dev, placeholder Vite app): done 2026-12-11
Files: `frontend/{package.json,package-lock.json,index.html,tsconfig.json,vite.config.ts,eslint.config.js,.prettierrc.json,.prettierignore}`, `frontend/src/main.ts`; removed `frontend/.gitkeep`. Vanilla TypeScript, no React (S0-005 replaces it). The page shows "HomeBoard — local stack is running" and fetches `/api/health` through the Vite proxy to show the API status.
- `vite.config.ts` server block exactly as specified. `build` script is `tsc --noEmit && vite build`.
- Dev dependencies: vite, typescript, @types/node, plus eslint, @eslint/js, typescript-eslint and prettier. These are required because `tools/hooks/frontend.sh` runs `npx --no-install eslint|prettier`, which fail without them once a lockfile exists. Flat `eslint.config.js` (recommended JS + TS rules), prettier printWidth 100.
- Lockfile generated with `docker compose run --rm tools sh -c "cd frontend && npm install --package-lock-only"`.
- Untracked files are skipped by `pre-commit run --all-files`; the eslint/prettier hooks were run with `--files` and pass.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Step 2 (2026-12-11, frontend-dev):
- `docker compose build web`: OK (`npm ci` against the lockfile passes in the image). `docker compose up -d web`: healthy within ~10 s. Host `curl http://localhost:5173/` is 200; `curl http://localhost:5173/api/health` is 200 `{"status":"ok"}` (proxy to api works); `docker compose exec web id -u` prints 1000.
- AC5 web half: editing `frontend/src/main.ts` on the host was served by the running dev server within 3 s with no rebuild (polling on). Edit reverted.
- `docker compose run --rm web npm run build` OK; `npx tsc --noEmit` and `npx eslint --max-warnings=0 .` clean.
- `pre-commit run --all-files` green. `pre-commit run --files frontend/...` (eslint, prettier, check-json, gitleaks included): all passed.

Step 1 (2026-12-11, Windows 11, Docker Desktop 29.9.3, Compose v5.7.0):
- `docker compose run --rm --no-deps api ruff format .` / `ruff check . --fix` / `mypy app devtools`: clean (mypy: 6 source files, no issues).
- `docker compose run --rm --no-deps api pytest -q`: 6 passed (AC9 cron runner tests).
- `docker compose config --services`: `stripe-cli` absent; `--profile stripe` lists it (AC2). `docker compose --env-file .env.example config -q`: exit 0 (AC8).
- `docker compose up -d api cron minio-init mailpit mock-oidc qstash` (pulls in postgres, postgres-test, redis, redis-http, minio): all healthy; `minio-init` exited 0 ("bucket builders-local created").
- `docker compose run --rm --no-deps api python -m devtools.smoke`: 10/11 PASS (postgres, postgres-test, redis-http, minio, minio-console, mailpit, mock-oidc, api, qstash, cron); `web` FAIL as expected (no frontend yet).
- Host `curl`: `:8000/api/health`, `:8025/`, `:9001/`, `:8090/google/.well-known/openid-configuration` all 200.
- `docker compose exec api id -u` prints 1000. Editing `app/main.py` made uvicorn log "WatchFiles detected changes ... Reloading" (AC5, api half).
- `docker compose run --rm tools sh tools/hooks/selftest.sh`: all checks passed. `pre-commit run --all-files`: green (new files are untracked, so also ran `pre-commit run --files <new files>`: green, including gitleaks, ruff, mypy). `gitleaks dir` over the working tree: no leaks (allowlist is exact per-line regexes).
- `make` is not installed on this host, so Makefile recipes were run as their plain commands.

### Step 3 (backend-dev, 2026-12-11): evidence per acceptance criterion
Fix found in step 3: the smoke `web` check got 403 from Vite (it rejects the unknown `Host: web`). `check_web` in `backend/devtools/smoke.py` now sends `Host: localhost:5173`. No change to frontend code.

| AC | Evidence |
|---|---|
| AC1 | `docker compose up -d` with `.env` copied from `.env.example`: `docker compose ps` shows api, cron, mailpit, minio, mock-oidc, postgres, postgres-test, qstash, redis, redis-http and web `healthy`; `minio-init` exited 0 (one-shot). Full smoke: `11/11 checks passed`. |
| AC2 | `docker compose config --services` omits `stripe-cli`; with `--profile stripe` it is listed. |
| AC3 | `curl` from the host: `:5173/` 200, `:8000/api/health` 200, `:8025/` 200, `:9001/` 200, `:8090/google/.well-known/openid-configuration` 200. |
| AC4 | Smoke prints PASS/FAIL per service, 11 of 11 pass. With `docker compose stop mailpit` it printed `FAIL mailpit gaierror: [Errno -2] Name or service not known`, `9/11 checks passed` (web was failing then, before the Host fix), and exited 1. Mailpit was started again. Covers Postgres query, Redis PING via REST, MinIO put/get/delete, Mailpit send and search, QStash publish with api callback, cron tick reaching the api. |
| AC5 | `docker compose exec api id -u` = 1000, `exec web id -u` = 1000, `exec cron id -u` = 1000. Multi-stage Dockerfiles (`base`/`dev`/`prod`, `base`/`deps`/`dev`/`build`). api reload on edit of `app/main.py` shown in step 1; web reload shown by frontend-dev. |
| AC6 | Created table `persist_probe` (row 42) in `postgres` and object `marker.txt` in MinIO; `docker compose down` then `up -d`: row `42` and `marker.txt` (`b'hi'`) still there. `docker compose down -v --remove-orphans` then `up -d`: `to_regclass('persist_probe')` is NULL and the bucket has 0 objects. |
| AC7 | Smoke: `current_database()` = `builders` via `DATABASE_URL` and `builders_test` via `TEST_DATABASE_URL` (separate server). `postgres-test` runs on tmpfs (`inspect` shows `Tmpfs` on `/var/lib/postgresql/data`), publishes no host port, and holds only `builders_test`; the dev table `persist_probe` never appeared there. The pytest guard that refuses non-test databases arrives with S0-004 (no DB tests exist yet). |
| AC8 | `docker compose --env-file .env.example config -q` exits 0. Only Google OIDC variables, per the deferral (see deviation above). |
| AC9 | `backend/tests/devtools/test_cron_runner.py`: 6 tests pass (merge of `vercel.json` and local extras, empty/missing files, invalid schedule, once-per-minute in UTC, not-due skipped, UTC evaluation). The `cron` container loaded `/srv/vercel.json` and fired `/api/cron/_smoke` every minute with 200. |
| AC10 | README "Port already in use" lists every `*_PORT` variable and the two follow-ups (`GOOGLE_OIDC_ISSUER`, `S3_PUBLIC_ENDPOINT_URL`). |
| AC11 | From a clean state (project containers, volumes and the four `builders-*` images removed; base images already pulled): `docker compose build --no-cache` 21 s, `up -d` to HTTP 200 on :5173 20 s, total 41 s. Recorded in README "Time to first run". |

Final checks after all changes: `ruff format` (7 files unchanged), `ruff check` clean, `mypy app devtools` clean, `pytest` 6 passed; `selftest.sh` all checks passed; `pre-commit run --all-files` green; `pre-commit run --files <untracked files incl. frontend>` green. `backend/.gitkeep` removed with `git rm` (staged deletion; `frontend/.gitkeep` deletion is from frontend-dev).

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-12): APPROVE.** See [docs/reviews/S0-003-review-1.md](../reviews/S0-003-review-1.md). 0 blocking, 10 advisory.
- Re-verified in Docker: smoke 11/11 PASS, pytest 6 passed, all 11 services healthy, api/web uid 1000, `uv lock --check` clean, the `prod` backend stage builds and runs non-root, and the smoke receivers are absent unless `APP_ENV=local`. Published ports bind to 127.0.0.1.
- Advisory items: the gitleaks allowlist regexes are unanchored (verified: a fake token on the same line as `QSTASH_TOKEN=` is suppressed), so anchor them `^...$`. The placeholder `fetch("/api/health")` must go in S0-005 (rule 5). Pass the Stripe key via `STRIPE_API_KEY` env, not argv. Drop the uv cache from images (171 MB dev). Linux hosts with uid != 1000 can't write to the bind mounts. AC8 text still names `APPLE_OIDC_ISSUER` (PM to amend). Use `hmac.compare_digest` for cron auth in S0-004. Scope mypy `ignore_missing_imports`. `--forwarded-allow-ips=*` in the prod stage. The README calls the placeholder "React".

Orchestrator follow-up (2026-12-12): A1 fixed (allowlist regexes now `(?m)^…[ \t]*\r?$`; `.env.example` scans clean and a probe token on a QStash line is caught as `github-pat`). A3 fixed (`stripe-cli` takes the key from the `STRIPE_API_KEY` env var, not argv). Carried forward: A2 → S0-005 replaces the hand-written `fetch` with the generated client; A7 → S0-004 uses `hmac.compare_digest` for cron auth; A6 → product-manager to drop `APPLE_OIDC_ISSUER` from AC8 text. A4, A5, A8, A9, A10 left as backlog advisories.
