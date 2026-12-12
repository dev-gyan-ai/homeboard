# S0-003: Local Docker stack with all services

| Field | Value |
|---|---|
| Status | approved |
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

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
