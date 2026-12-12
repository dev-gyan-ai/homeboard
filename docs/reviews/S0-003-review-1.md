# Review: S0-003, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-003-local-docker-stack`, uncommitted working tree on top of `main` @ `4a67fab` |
| Reviewed | 2026-12-12 |
| Checks run | Against the running stack: `docker compose run --rm --no-deps api python -m devtools.smoke` → 11/11 PASS. `docker compose run --rm --no-deps api pytest -q` → 6 passed. `docker compose ps` → all 11 services healthy. `exec web id -u` / `exec api id -u` → 1000 / 1000. `uv lock --check` → consistent. `docker build --target prod backend` → builds, runs as uid 1000, imports `app.main`, dev-only `croniter` absent (image removed afterwards). `/api/cron/_smoke` → 401 with no token and with a wrong token; `/openapi.json` has no `_smoke` routes; with `APP_ENV=production` the app exposes only `/api/health` plus docs. `docker port` → postgres bound to `127.0.0.1:5432`. **gitleaks allowlist probe** (`gitleaks stdin --config .gitleaks.toml` in the `tools` image): a fake `ghp_` token alone → 1 leak; the same token on the same line as the allowlisted `QSTASH_TOKEN=...` → **no leaks** (see A1). |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `.gitleaks.toml:9-15` | The allowlist uses `regexTarget = "line"` with **unanchored** regexes, so any finding on a line that *contains* one of the three QStash strings is suppressed. Verified: `QSTASH_TOKEN=eyJ...n0= # ghp_<fake>` scans clean, while the same `ghp_` token alone is reported. It also doesn't match the file's own "by EXACT regex" contract or the S0-002 template (`^exact-value$`). Impact is low (it needs a real secret on the same line), but the fix is trivial: anchor each entry, e.g. `'''^QSTASH_TOKEN=eyJ...n0=$'''`. Note that the default ruleset doesn't flag these three values today (verified without the config), so the allowlist is precautionary. Keep it, but make it exact. |
| A2 | `frontend/src/main.ts:11` | `fetch("/api/health")` is a hand-written call to `/api`, which conflicts with CLAUDE.md rule 5. It is also beyond the design, which only asked the placeholder to render a heading. The generated client can't exist yet, so this isn't blocking. Either drop the fetch now, or S0-005 must remove it when it replaces the placeholder (add it to S0-005's checklist). |
| A3 | `docker-compose.yml` (`stripe-cli` `command`) | `--api-key ${STRIPE_SECRET_KEY}` puts the key in the container's command line, where `docker inspect`, `docker compose config` output and process listings show it. The Stripe CLI reads `STRIPE_API_KEY` from the environment, so pass it as `environment: { STRIPE_API_KEY: ${STRIPE_SECRET_KEY:-} }` and drop `--api-key`. |
| A4 | `backend/Dockerfile:20,27` | `uv sync` leaves its download cache in the image: 171 MB in `/home/app/.cache` (dev) and 37 MB (prod), measured. Add `--no-cache` or use `RUN --mount=type=cache,target=/home/app/.cache/uv,uid=1000 ...`. |
| A5 | `docker-compose.yml` (`api`, `cron`, `minio-init`, `web`) | These services run as a fixed uid 1000 and write into the bind mounts (`.ruff_cache`, `.mypy_cache`, `.pytest_cache`, `ruff format` rewrites). On a Linux host whose user isn't uid 1000, those writes fail, and `HOST_UID`/`HOST_GID` (already in `.env.example`) are only used by `tools`. Either document "Linux: uid 1000 expected" in the README or honor `HOST_UID` (this needs the venv and `node_modules` to stay readable). Docker Desktop on Windows and macOS isn't affected. |
| A6 | `docs/tickets/S0-003-local-docker-stack.md:28` (AC8) | AC8 still requires `APPLE_OIDC_ISSUER`. The omission is correct per the human decision in `b10b1e5` (Apple deferred; tech-stack and S0-008 were updated), but the AC text wasn't. The product-manager should amend AC8 so the ticket and the delivered work agree. |
| A7 | `backend/app/main.py:49` | The cron bearer check uses `!=`. That's fine for a local-only receiver, but when S0-004 moves it to `app/dev/router.py` and the real `/api/cron/*` auth is written, use `hmac.compare_digest`. |
| A8 | `backend/pyproject.toml:42` | A global `ignore_missing_imports = true` under `strict` silently turns every untyped or missing import into `Any`, including future typos in app imports. Scope it with `[[tool.mypy.overrides]] module = ["boto3.*", "botocore.*", "croniter.*"]`. |
| A9 | `backend/Dockerfile:29` | The `prod` stage runs `--proxy-headers --forwarded-allow-ips=*`, which trusts `X-Forwarded-For` from any peer. This follows the design and only matters on a portable container host, but if that host is ever reachable without a proxy in front, client IPs (and IP-based rate limits) can be spoofed. Restrict it to the proxy's address when the stage is actually used. |
| A10 | `README.md` (service table, `web` row) | Calls `web` a "React app", but the placeholder is vanilla TypeScript until S0-005. This is cosmetic. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes (smoke + `compose ps`) | All 11 listed services healthy (re-verified); `minio-init` is a one-shot. |
| AC2 | yes (recorded `config --services`) | `stripe-cli` is under `profiles: ["stripe"]` only. |
| AC3 | yes (recorded host `curl`) | Ports bind to `127.0.0.1` by default (verified for postgres). |
| AC4 | yes (`devtools/smoke.py`) | Re-run: 11/11 PASS. The mailpit-stopped negative run is recorded (exit 1). Covers every check AC4 lists. |
| AC5 | yes (recorded) | Multi-stage on both images; uid 1000 re-verified; reload on edit is recorded for api and web. Prod stage builds and runs non-root (verified). |
| AC6 | yes (recorded manual run) | Named volumes `postgres-data` and `minio-data`; `make reset` = `down -v`. |
| AC7 | partial, by design | Separate server on tmpfs, not published; smoke asserts `current_database()` on both. The pytest guard is specified in S0-004 (line 259, test at line 274). |
| AC8 | yes (`config -q` with `.env.example`) | Apple variables are omitted per the human decision; see A6 for the ticket text. |
| AC9 | yes (`tests/devtools/test_cron_runner.py`, 6 tests) | Tests are meaningful: the merge, invalid schedule, exactly 3 fires in 3 minutes, not-due skip, and UTC evaluation would all fail on a wrong implementation. `cron.local.json` keeps the heartbeat out of `vercel.json`. |
| AC10 | yes (README) | Lists every `*_PORT` plus the `GOOGLE_OIDC_ISSUER` and `S3_PUBLIC_ENDPOINT_URL` follow-ups. |
| AC11 | yes (README) | 41 s measured, base images pre-pulled, as the AC allows. |

## Other checks (no finding)
- **Serverless safety of what ships:** `app/main.py` imports only `fastapi`, `httpx` and `pydantic` (all runtime deps), keeps no module state, and does one bounded (5 s) HTTP call per smoke request. The smoke receivers are default-deny (mounted only when `APP_ENV == "local"`, hidden from OpenAPI; verified absent under `APP_ENV=production`). `devtools/` is outside `app/`. `vercel.json` holds only an empty `crons`.
- **Secrets:** `.env` is git-ignored; `.env.example` holds only local dummies and the public QStash dev "User 1" values; the Dockerfiles' `.dockerignore` excludes `.env*`. No secrets appear in logs (the cron runner logs path, schedule and status only).
- **Exposure:** every published port uses `${BIND_ADDRESS:-127.0.0.1}`; `redis`, `postgres-test` and SMTP 1025 aren't published.
- **Cron runner logic:** `due_entries` uses the half-open interval `(last, now]` in UTC, so there's no double-fire on a boundary and no backfill after a stall (matches Vercel).
- **Lockfiles:** `uv lock --check` is consistent; `npm ci` passes in the image build.
- **Untracked build artefacts:** `backend/.mypy_cache`, `.ruff_cache`, `.pytest_cache` and `frontend/dist` exist on disk but are git-ignored (verified with `git check-ignore`).
