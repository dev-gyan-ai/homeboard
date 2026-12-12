# S0-011: Vercel deployment with preview branches and staging domain

| Field | Value |
|---|---|
| Status | approved (deferred to after Sprint 1 by the human 2026-12-12) |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork |
| Size | L |
| Dependencies | S0-001, S0-010 (and S0-008 for the real social-login check) |
| Branch | `ticket/S0-011-vercel-deployment-previews-staging` |

---

## User story
As a **developer and reviewer**, I want **every pull request to get a working preview, and every merge to `main` to reach production automatically**, so that **we ship small changes safely and Apple sign-in can be tested on a real domain**.

## Context
Roadmap Phase 0 "CI/CD" and exit criteria 2 and 3; tech-stack §7 (one Vercel project, `/api/*` rewrites to a Python function, a Neon branch per preview, migrations before promotion, smoke test, Instant Rollback) and §4 (Apple only works on a fixed HTTPS domain). Needs the accounts from S0-001. It is the only Phase 0 ticket that touches real cloud services.

## Acceptance criteria
- [ ] AC1: A `vercel.json` defines the build, the `/api/*` rewrite to the function in `api/index.py`, the single-page-app fallback for non-API paths, the cron schedule, and security headers. The same cron schedule file is used by the local `cron` service (S0-003).
- [ ] AC2: Given a pull request, when it is opened, then Vercel builds a preview. The preview URL serves the frontend, and `/api/health` returns ok with the database flag true against **that preview's own Neon branch**.
- [ ] AC3: Migrations are applied automatically to the preview's Neon branch before the preview is used (using the direct, unpooled connection). A migration failure fails the deployment check.
- [ ] AC4: Given a merge to `main`, then GitHub Actions runs `alembic upgrade head` on production Neon, Vercel promotes the production deployment, and a smoke test calls `/api/health` on the production URL. A failed smoke test fails the workflow and notifies the team.
- [ ] AC5: The production and staging domains (`app.` and `staging.`) serve over HTTPS. Staging is a fixed environment with its own Neon database and its own environment variables.
- [ ] AC6: On the staging domain, email/password sign-up works end to end, a user can create an organization, and a real verification email arrives through Resend with SPF, DKIM and DMARC passing.
- [ ] AC7: On the staging domain, Sign in with Google works with the real provider (new user and returning user), and a user can then create an organization. The test is recorded in the build notes with date and results.
- [ ] AC8: Preview URLs are protected by Deployment Protection. Preview deployments do not use production data or production secrets.
- ~~AC8a: On staging, only the Apple callback URL registered with Apple passes Deployment Protection, through a dedicated, revocable bypass secret (`apple-callback-staging`), so Apple's cross-site POST can reach the app. Every other staging request stays protected: an unauthenticated request to `/`, `/api/health`, the Google callback, or the Apple callback *without* the secret returns the Vercel login (401 or redirect). The secret, its exposure and its rotation steps are documented in `.github/DEPLOYMENT.md`. Previews are unaffected.~~ *Deferred with Apple sign-in (scope change 2026-12-11). Google's callback is a normal redirect, so it needs no exemption: testers are signed in to Vercel when they use staging.*
- [ ] AC9: With `DEV_LOGIN` set on any deployed environment, the app refuses to start (verified in a preview deployment). Environment variables are set per environment (Development, Preview, Production), and the list of names is documented without values.
- [ ] AC10: Rollback: the documented procedure (Instant Rollback) is performed once on staging and `/api/health` stays ok afterwards. Migration compatibility rule (add first, remove later) is written into the contributing guide.
- [ ] AC11: Sentry receives a test error from the deployed backend and frontend (if S0-001 AC10 is done), and the structured log line with the request ID appears in Vercel logs.
- [ ] AC12: Function bundle size is within the Vercel limit, and the measured cold-start time of `/api/health` is recorded in the build notes.

## Out of scope
- Stripe webhooks and Connect (first needed in Phase 1). QStash *is* in scope as configuration only (integration variables plus the `qstash-jobs` bypass secret on preview and staging), because S0-006 sends auth emails through it; new job types beyond auth emails start in Phase 1.
- Custom marketing site and public pricing (Phase 3).
- Nightly `pg_dump` backup action (a later ops ticket) and log drain.
- Making the whole staging domain public or restricting staging sign-up to an allowlist.
- Apple sign-in and its `apple-callback-staging` bypass secret (deferred, scope change 2026-12-11).
- Production data seeding.

---

## Technical approach
*(cto-architect)*

Facts below were checked against the current Vercel and Neon docs and the `@vercel/python` builder source (Dec 2026). The packaging choice follows **DR-0002 (accepted)**.

**Data / migrations:**
- No new tables.
- **Three Neon projects**, all created through the Vercel Marketplace (human, S0-001 AC3):

| Neon project | Connected to Vercel env | Branches | Why |
|---|---|---|---|
| `builders-production` | Production | `main` only | real data; its roles and passwords never reach previews |
| `builders-staging` | Custom env `staging` (Marketplace resources can target custom environments) | `main` | fixed staging DB (AC5) |
| `builders-preview` | Preview, with "create a branch per preview" on | default `main` kept **empty** (never migrated); the integration creates `preview/<git-branch>` from it | Neon always branches previews from the project's default branch. Branching from production would copy production data and credentials into previews (breaks AC8). An empty parent also avoids Alembic revision skew |

- The integration injects `DATABASE_URL` (pooled) and `DATABASE_URL_UNPOOLED` (direct) into each environment. These are the names S0-003/S0-004 already use.
- **When migrations run:**
  - **Preview and staging:** in the Vercel build (`tools/vercel-build.sh`, below) with `alembic upgrade head` over `DATABASE_URL_UNPOOLED`, before the frontend build. A migration error fails the build, so the Vercel check on the PR is red (AC3). Preview branches start empty, so each new preview migrates from base, and later pushes to the same PR apply only new revisions.
  - **Production:** **never** in the Vercel build. The GitHub Actions job `migrate-production` runs `alembic upgrade head` against production's direct URL on every push to `main`. Vercel **Deployment Checks** (Production → require GitHub check `migrate-production`) hold the new production deployment off the production domain until the job passes (AC4). Old code keeps serving while the migration runs, which is why migrations must be backward-compatible.
- **Migration compatibility rule (expand/contract):** add first, remove in a later release. Write it into `.github/CONTRIBUTING.md` (AC10):
  - Add columns as nullable or with a server default.
  - Backfill in a separate step.
  - Switch reads and writes in the code.
  - Only in a **later** release: add `NOT NULL`, drop or rename columns and tables.
  - Never rename in place.
- The rule is enforced by `backend/tests/test_migration_safety.py`. It parses `migrations/versions/*.py` with `ast` and fails if `upgrade()` calls `op.drop_column`, `op.drop_table`, `op.rename_table`, `op.alter_column(..., new_column_name=…)` or `op.alter_column(..., nullable=False)`, or `op.execute` with `DROP`/`RENAME` (regex). A file can opt out only with the comment `# migration-safety: contract-step (expand step shipped in <ticket>)`.

**Backend (module, services, endpoints, permissions, jobs):**

*Function packaging (DR-0002).* The Vercel builder looks for Python manifests only in the entry point's directory and its ancestors, so it never sees `backend/uv.lock`. Therefore:
- `api/requirements.txt` is **generated** from `backend/uv.lock`, committed, and never hand-edited.
- `make export-reqs` = `docker compose run --rm tools uv export --project backend --frozen --no-default-groups --no-emit-project --no-hashes --output-file api/requirements.txt` (runtime dependencies only: no `dev`, no `migrate`).
- `make check-reqs` = `docker compose run --rm tools sh tools/check-requirements.sh` (export to `/tmp`, then `cmp` with the committed file; on drift print "api/requirements.txt is stale: run `make export-reqs`" and exit 1). Add it to the `lint` CI job (S0-010) and to `make ci`.
- Pre-commit local hook `requirements-export`, triggered on `^backend/(pyproject\.toml|uv\.lock)$`: runs the export (it modifies the file, so the commit stops and the developer re-adds it).
- `api/.python-version` contains `3.12`. Vercel reads `.python-version` along the same path walk.
- `api/index.py` is unchanged from S0-004. Vercel passes the **original request path** to the ASGI app after a rewrite, so FastAPI keeps seeing `/api/...`. This is verified by the deploy smoke test (unknown `/api/v1/...` returns the FastAPI 404 envelope, not Vercel's page).
- Python bundle limit: **500 MB uncompressed**. Runtime dependencies are about 40 MB today; record the measured size in the build notes (AC12). There's no tree-shaking, so `excludeFiles` matters (below).

*`vercel.json` (replaces the S0-003 stub)*
```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "framework": null,
  "installCommand": "npm ci --prefix frontend",
  "buildCommand": "sh tools/vercel-build.sh",
  "outputDirectory": "frontend/dist",
  "regions": ["iad1"],
  "fluid": true,
  "trailingSlash": false,
  "functions": {
    "api/index.py": {
      "maxDuration": 30,
      "includeFiles": "backend/app/**",
      "excludeFiles": "{frontend/**,e2e/**,docs/**,tools/**,backend/tests/**,backend/devtools/**,backend/migrations/**,**/__pycache__/**,**/node_modules/**}"
    }
  },
  "rewrites": [
    { "source": "/api/:path*", "destination": "/api/index" },
    { "source": "/((?!api/|assets/).*)", "destination": "/index.html" }
  ],
  "headers": [
    { "source": "/(.*)", "headers": [
      { "key": "Strict-Transport-Security", "value": "max-age=63072000; includeSubDomains" },
      { "key": "X-Content-Type-Options", "value": "nosniff" },
      { "key": "Referrer-Policy", "value": "strict-origin-when-cross-origin" },
      { "key": "X-Frame-Options", "value": "DENY" },
      { "key": "Cross-Origin-Opener-Policy", "value": "same-origin" },
      { "key": "Permissions-Policy", "value": "camera=(self), geolocation=(self), microphone=(), payment=(), usb=()" },
      { "key": "Content-Security-Policy", "value": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://*.r2.cloudflarestorage.com; connect-src 'self' https://*.sentry.io https://*.r2.cloudflarestorage.com; font-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self' https://accounts.google.com https://appleid.apple.com" }
    ]},
    { "source": "/api/(.*)", "headers": [ { "key": "Cache-Control", "value": "no-store" } ] },
    { "source": "/assets/(.*)", "headers": [ { "key": "Cache-Control", "value": "public, max-age=31536000, immutable" } ] }
  ],
  "crons": []
}
```
- `framework: null`: no root manifest, so Vercel won't auto-detect FastAPI or Vite. `api/index.py` becomes the only file-based function. Static files are served before rewrites apply, so the SPA fallback never shadows real assets.
- `regions` must match the Neon region (human picks AWS `us-east-1`, which pairs with `iad1`; change both together).
- `crons` stays empty until the first scheduled job; the local `cron` runner already reads this file (S0-003 AC9). Vercel runs crons **only on production deployments**.
- Set the Node.js version to 22.x in Project Settings (human) to match the Docker image.
- `.vercelignore`: `docs/`, `e2e/`, `.github/`, `backend/tests/` (smaller upload; `tools/` must stay because the build script lives there).

*`tools/vercel-build.sh` (POSIX sh, `set -eu`)*
1. Require `APP_ENV` (fail: "APP_ENV must be set for every Vercel environment").
2. `preview` or `staging`:
   - require `DATABASE_URL_UNPOOLED`. Fail message: "Neon variables missing; the first build of a new branch can race the Neon webhook; click Redeploy";
   - `python3 -m venv /tmp/uvtool && /tmp/uvtool/bin/pip install -q uv==<pinned, same as Dockerfile>`;
   - `UV_PROJECT_ENVIRONMENT=/tmp/migrate-venv uv sync --project backend --frozen --no-default-groups --group migrate --no-install-project`. The `migrate` group pulls in alembic and psycopg; runtime dependencies are included because env.py imports the models;
   - log the target DB **hostname only** (no credentials), so the build log proves which Neon branch was migrated (AC2);
   - `cd backend && /tmp/migrate-venv/bin/alembic upgrade head`.
3. `production`: echo "migrations run in GitHub Actions (migrate-production)" and skip.
4. Any other value: exit 1.
5. `cd frontend && npm run build`.

*Ops endpoint for AC11.* `GET /api/ops/sentry-test` in the system module, with `include_in_schema=False`. It requires `Authorization: Bearer ${CRON_SECRET}` (otherwise 404, so it isn't advertised) and then raises `RuntimeError("sentry test")`; the middleware turns it into a 500 envelope. Register it in S0-010's `GLOBAL_ROUTES` ("ops: secret-gated Sentry test"). `/api/ops/*` joins `/api/health`, `/api/cron/*` and `/api/jobs/*` as unversioned ops paths.

*Apple callback exemption on staging (AC8a).* Vercel can't exempt a single path:
- Deployment Protection Exceptions work per **domain**, so they would make all of staging public.
- The OPTIONS Allowlist covers only CORS preflight requests.

The only per-request bypass is a **Protection Bypass for Automation** secret. Vercel accepts it as the query parameter `x-vercel-protection-bypass` on any method, which is how it documents webhook URLs. Vercel also allows several named secrets per project, each revocable on its own. So:
- The human creates a dedicated bypass secret named `apple-callback-staging`. It's used for nothing else, and it isn't the one Vercel exposes as `VERCEL_AUTOMATION_BYPASS_SECRET`.
- The staging Return URL registered with Apple is `https://staging.homeboard.live/api/v1/auth/oidc/apple/callback?x-vercel-protection-bypass=<secret>`.
- The staging-only variable `APPLE_OIDC_REDIRECT_URI` (Sensitive) holds the same full URL. S0-008 uses it as `redirect_uri` in both the authorization request and the code exchange. Production doesn't set it, because production domains aren't protected.
- **Result:** Apple's cross-site POST passes protection. Every other staging URL still requires Vercel login, including the bare callback path, the Google callback, `/` and `/api/health`. Previews are unaffected.
- **Exposure (accepted; written in DEPLOYMENT.md):**
  - Where the secret is visible: the Apple authorize URL in the tester's browser (testers have already passed Vercel login to reach `/start`), the Apple Developer console, and Vercel's request logs. Our own logs record `path` without the query string (S0-004).
  - The secret works on any path of any deployment in the project, so **rotate it** after the AC7 test run and whenever someone with access leaves. To rotate: create a new secret, update the Apple Return URL and `APPLE_OIDC_REDIRECT_URI`, redeploy staging, then revoke the old secret.
- **Verification** (manual unauthenticated `curl`, outputs recorded in Build notes; `$SECRET` is read from the environment so it stays out of shell history):
  1. `curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" https://staging.homeboard.live/` returns the Vercel login (401, or a redirect to vercel.com).
  2. The same for `/api/health`.
  3. The same for `GET /api/v1/auth/oidc/google/callback`, and for `POST /api/v1/auth/oidc/apple/callback` **without** the secret.
  4. `curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" -X POST --data "state=x" "https://staging.homeboard.live/api/v1/auth/oidc/apple/callback?x-vercel-protection-bypass=$SECRET"` returns **our** 303 to `/sign-in?error=oidc_failed&provider=apple`. This proves the request reached FastAPI and that the callback fails safely without a transaction cookie.
  5. An unauthenticated request to a preview URL returns the Vercel login.
  6. Finally, the real Apple run for AC7.

*Background jobs on deployed environments.*
- **Why QStash is needed now:** S0-006 sends every auth email (verification, reset, sign-up notice) through `enqueue()`, and the `inline` backend is refused outside `local`/`test`. So AC6 (a verification email on staging) needs QStash on preview, staging and production in Phase 0. This is configuration only: the Upstash integration (S0-001 AC4) injects `QSTASH_*`. Further Phase 1 job work stays out of scope.
- **Callback target:** QStash calls back `{APP_BASE_URL}/api/jobs/{name}`, because `JOBS_CALLBACK_BASE_URL` defaults to `APP_BASE_URL`.
- **Deployment Protection:** preview and staging URLs are protected, so set `JOBS_PROTECTION_BYPASS_SECRET` there to a second dedicated bypass secret, `qstash-jobs`. `enqueue()` sends it as `Upstash-Forward-x-vercel-protection-bypass` (S0-006), and QStash passes it on as the bypass header. The job endpoint still verifies the QStash signature. Production is unprotected and doesn't set the variable.

*GitHub Actions (all job names unique across workflows: Deployment Checks and branch protection match by name)*

| Workflow / job | Trigger | What it does | Secrets / vars |
|---|---|---|---|
| `deploy.yml` / `migrate-production` | push to `main` | `environment: production`; `concurrency: migrate-production` (never cancel); bake the `api` **prod** target (gha cache, scope `api-prod`); `docker run --rm -e APP_ENV=production -e DATABASE_URL -e DATABASE_URL_UNPOOLED builders-api:prod alembic upgrade head`, with both URL variables set to the direct URL | env secret `PRODUCTION_DATABASE_URL_UNPOOLED` (plus any other variable `Settings` requires at import, for example `SECRET_KEY`, as env secrets) |
| `deploy.yml` / `sync-staging` | push to `main` | `permissions: contents: write`; `git push origin ${{ github.sha }}:refs/heads/staging` (fast-forward only). The `staging` custom environment tracks branch `staging`, so Vercel builds staging, migrating the staging DB in the build | none (GITHUB_TOKEN) |
| `smoke.yml` / `deploy-smoke` | `deployment_status` with `state == 'success'` (Vercel posts these) | `python3 tools/deploy_smoke.py --url "$environment_url" --sha "$sha" --bypass-secret-env VERCEL_AUTOMATION_BYPASS_SECRET`. If the environment contains `Production`, also `--wait-for-promotion "$PRODUCTION_URL" --timeout 900`. On failure (Production or staging only): `gh issue create --label deploy-failure` with the run link (`permissions: issues: write`); GitHub's failure email also goes out | secret `VERCEL_AUTOMATION_BYPASS_SECRET`; vars `PRODUCTION_URL`, `STAGING_URL` |
| `neon-preview-cleanup.yml` / `delete-preview-db` | `pull_request: closed` | `neondatabase/delete-branch-action` for `preview/${{ github.head_ref }}`; "not found" is OK. Otherwise Neon only deletes preview branches when the deployments expire (6 months) | secret `NEON_API_KEY` (scoped to the preview project); var `NEON_PREVIEW_PROJECT_ID` |

*`tools/deploy_smoke.py`* (Python stdlib only, so it runs on the runner's `python3` and in the `tools` container; it sends the `x-vercel-protection-bypass` header when a secret is given). It checks:
1. `GET /api/health`: 200, `status == "ok"`, `database is true`, `commit == --sha` when given.
2. `GET /api/v1/__smoke_not_found`: 404 with JSON `error.code == "not_found"`. This proves the rewrite keeps the `/api` path and reaches FastAPI.
3. `GET /` and `GET /projects/deep/link`: 200 `text/html` (SPA fallback).
4. Response headers include HSTS, `x-content-type-options` and `content-security-policy`.
5. `--wait-for-promotion URL`: poll `URL/api/health` every 15 s until `commit` matches (proves Deployment Checks released it), otherwise fail at the timeout.

It prints PASS/FAIL per check and exits non-zero on any failure. `--skip-headers` allows a local run: `make smoke-deploy url=http://web:5173` = `docker compose run --rm tools python3 tools/deploy_smoke.py --url $(url) --skip-headers`.

*Environment variables (names only; record this matrix in `.github/DEPLOYMENT.md`, AC9).* Vercel's Development environment stays empty: local uses `.env`.

| Variable | Preview | staging (custom) | Production | Source |
|---|---|---|---|---|
| `APP_ENV` | `preview` | `staging` | `production` | manual |
| `APP_BASE_URL` | **unset** (derived from `VERCEL_BRANCH_URL`, S0-006) | `https://staging.homeboard.live` | `https://app.homeboard.live` | manual |
| `CLIENT_IP_HEADER` | `x-real-ip` | `x-real-ip` | `x-real-ip` | manual |
| `DATABASE_URL`, `DATABASE_URL_UNPOOLED` | per-branch (`builders-preview`) | `builders-staging` | `builders-production` | Neon integration |
| `SECRET_KEY`, `CRON_SECRET` | own value | own value | own value | manual, random, 32+ bytes |
| `UPSTASH_REDIS_REST_URL` / `_TOKEN` (or `KV_REST_API_*`) | nonprod DB | nonprod DB | prod DB | Upstash integration |
| `S3_*` (S0-001 list) | preview bucket | staging bucket | prod bucket | manual |
| `RESEND_API_KEY`, `EMAIL_FROM` | nonprod key | nonprod key | prod key | Resend integration / manual |
| `GOOGLE_OIDC_*`, `APPLE_OIDC_*` | **unset** (preview URLs change; providers can't pre-register them) | set | set | manual |
| `APPLE_OIDC_REDIRECT_URI` | unset | callback URL carrying the `apple-callback-staging` secret (AC8a) | **unset** | manual, Sensitive |
| `QSTASH_URL`, `QSTASH_TOKEN`, `QSTASH_CURRENT_SIGNING_KEY`, `QSTASH_NEXT_SIGNING_KEY` | nonprod | nonprod | prod | Upstash integration |
| `JOBS_PROTECTION_BYPASS_SECRET` | the `qstash-jobs` secret | the `qstash-jobs` secret | **unset** | manual, Sensitive |
| `SENTRY_DSN`, `VITE_SENTRY_DSN`, `VITE_APP_ENV` | set | set | set | manual (`VITE_*` are build-time) |
| `DEV_LOGIN` | **never** | **never** | **never** | — |
| `STRIPE_*` | not yet (Phase 1) | not yet | not yet | — |

`VERCEL_GIT_COMMIT_SHA` is a system variable ("expose system environment variables" stays on) and feeds `/api/health` `commit`.

**Frontend (routes, screens, components, API calls):**
- frontend-dev confirms the production build needs **no inline scripts** (`script-src 'self'`) and no third-party origins beyond the CSP above. If something needs more, change the CSP in the same PR, never with `unsafe-eval`.
- Add `VITE_APP_ENV` to `vite-env.d.ts`.
- Add a route `/ops/sentry-test` that throws during render, registered only when `import.meta.env.VITE_APP_ENV !== "production"` (AC11, frontend half).
- No other screens.

**Security and tenancy:**
- Previews use a separate Neon project, so no production data or credentials ever reach them. Their secrets are separate values, and OIDC and DEV_LOGIN are unset (AC8).
- **Deployment Protection:** Standard Protection with Vercel Authentication on previews, staging and generated URLs. There are three dedicated bypass secrets, each with one use and revocable on its own:
  - the automation secret, kept in GitHub secrets for the smoke job;
  - `apple-callback-staging`, used only in Apple's staging Return URL (AC8a);
  - `qstash-jobs`, used only for job callbacks on preview and staging.

  No domain is added to Deployment Protection Exceptions.
- Disable the Vercel Toolbar on previews (human setting), or the strict CSP blocks it.
- The production DB URL exists only in the GitHub `production` environment (restricted to `main`, optional required reviewer) and in Vercel Production.
- Workflows use least-privilege `permissions` and SHA-pinned actions.
- The function bundle excludes tests, devtools and migrations.
- OpenAPI and docs stay off outside local/test (S0-004).
- `DEV_LOGIN` refusal is enforced by S0-009's startup check; AC9 verifies it on a real preview.

**Human-only steps** (no agent has or may get these credentials), written as a checklist in `.github/DEPLOYMENT.md`:
1. Vercel Pro project: import the repo, Root Directory = repo root, Node 22.x. The first deployment is always Production, so set the Production env vars **before** importing.
2. Three Neon resources (table above) in the same region as `regions`. Turn on preview branching only on `builders-preview`.
3. Upstash and Resend integrations; R2 buckets and keys; all env var **values**.
4. Custom environment `staging`: branch tracking `staging`, domain `staging.homeboard.live`. Production domain `app.homeboard.live`. DNS records at the registrar.
5. Production settings: keep auto-assign of production domains on, and add the Deployment Check `migrate-production` (GitHub provider).
6. Deployment Protection: Standard + Vercel Authentication; create the automation bypass secret (exposed as `VERCEL_AUTOMATION_BYPASS_SECRET`) plus the `apple-callback-staging` and `qstash-jobs` secrets; no Deployment Protection Exceptions; disable the Toolbar on previews.
7. GitHub: environment `production` (secret `PRODUCTION_DATABASE_URL_UNPOOLED`, restricted to `main`); repo secrets `VERCEL_AUTOMATION_BYPASS_SECRET` and `NEON_API_KEY`; vars `PRODUCTION_URL`, `STAGING_URL`, `NEON_PREVIEW_PROJECT_ID`; label `deploy-failure`; allow `github-actions[bot]` to push `staging` (protect `staging` against everyone else); add the Vercel preview status to `main`'s required checks.
8. Google and Apple redirect URIs for `staging.` and `app.`, path `/api/v1/auth/oidc/{provider}/callback` (S0-008). The **staging Apple** Return URL carries `?x-vercel-protection-bypass=<apple-callback-staging secret>` (AC8a). Do this first: if Apple's console refuses a Return URL with a query string, stop and escalate (see Risks).
9. Run the manual ACs: AC6 and AC7 sign-ins, the AC8a `curl` checks, the AC9 DEV_LOGIN check (a branch-scoped Preview variable `DEV_LOGIN=true` on a throwaway branch), and the AC10 rollback drill. Record date and results.

**Agent-buildable (backend-dev unless noted):** `vercel.json`, `.vercelignore`, `api/requirements.txt`, `api/.python-version`, `tools/vercel-build.sh`, `tools/check-requirements.sh`, `tools/deploy_smoke.py`, the pre-commit hook, Makefile targets (`export-reqs`, `check-reqs`, `smoke-deploy`, plus `lock-api` now also runs the export), each with its plain command added to the README command table (S0-002 AC10), the three workflows, `/api/ops/sentry-test`, `test_vercel_config.py`, `test_migration_safety.py`, `.github/CONTRIBUTING.md` (migration rule) and `.github/DEPLOYMENT.md` (env matrix, human checklist, rollback runbook). frontend-dev: the CSP check, `VITE_APP_ENV`, `/ops/sentry-test`.

*Rollback runbook (in DEPLOYMENT.md):*
- **Production:** Instant Rollback to the previous production deployment from the dashboard (Pro can pick any earlier one). After a rollback, Vercel **stops auto-assigning** new production deployments until someone uses "Undo Rollback" or promotes one. The runbook says so explicitly.
- Rolling back never rolls back the schema; expand/contract makes that safe.
- **Staging (the AC10 drill):** reassign `staging.homeboard.live` to the previous staging deployment (dashboard rollback or promote for the environment if offered, else `vercel alias set <previous-staging-url> staging.homeboard.live`), then run `deploy_smoke.py` against staging. Record which method worked.

**Tests to write (mapped to ACs):**

| AC | Test / evidence |
|---|---|
| AC1 | `backend/tests/deploy/test_vercel_config.py` (reads `/srv/vercel.json`): the api rewrite comes before the SPA rewrite; the SPA regex `re.fullmatch`es `/projects/1` and `/portal/x` but not `/api/v1/x` or `/assets/a.js`; `functions["api/index.py"].includeFiles` covers `backend/app/**`; the security header keys are present; every `crons[].path` starts with `/api/cron/` and its schedule parses with croniter. The local cron runner already reads the same file (S0-003 test) |
| AC2 | `deploy-smoke` green on the PR's preview (link); build log shows the `preview/<branch>` host; Neon console screenshot noted |
| AC3 | a throwaway PR with a broken migration shows a failed Vercel build check (recorded) |
| AC4 | first merge: `migrate-production` green, deployment promoted after the check, `deploy-smoke` with `--wait-for-promotion` green (links); `deploy_smoke.py` tested locally with `make smoke-deploy` |
| AC5 | `curl -I https://app.homeboard.live` and `https://staging.homeboard.live` over HTTPS (recorded); env matrix in DEPLOYMENT.md |
| AC6 | manual staging run: sign up, create an org, verification email received with SPF/DKIM/DMARC pass in its headers (recorded). The email arriving also proves the QStash callback to protected staging works (forwarded bypass header); the unit test is in S0-006 `test_jobs.py` |
| AC7 | manual: Google and Apple, new and returning user, then create an org (date and results recorded) |
| AC8 | review of the Neon and env matrix (previews have their own Neon project, nonprod keys, no OIDC or `APPLE_OIDC_REDIRECT_URI`); an unauthenticated `curl` of a preview URL returns the Vercel login (401/redirect) |
| AC8a | the six verification steps above, outputs recorded: `/`, `/api/health`, the Google callback and the secret-less Apple callback all return the Vercel login; the Apple callback URL with the secret reaches FastAPI (our 303); a preview stays protected. Reviewer checks that DEPLOYMENT.md documents the exemption, its exposure and the rotation steps, and that no domain sits in Deployment Protection Exceptions |
| AC9 | throwaway branch with `DEV_LOGIN=true`: `/api/health` fails and the runtime log shows S0-009's startup error (recorded); S0-009's unit test covers the logic |
| AC10 | staging rollback drill recorded and `deploy_smoke.py` passes afterwards; `test_migration_safety.py` (a destructive op without the marker fails; with the marker passes); CONTRIBUTING section |
| AC11 | `curl -H "Authorization: Bearer …" https://staging…/api/ops/sentry-test` produces a Sentry event; `/ops/sentry-test` in the browser produces a frontend event; the Vercel log line with `request_id` (recorded) |
| AC12 | function size from the deployment's build output (recorded); cold start: three `curl -w "%{time_starttransfer}"` samples on staging after at least 30 min idle, plus 10 warm samples, p50 recorded |

**Risks / open questions:**
- **PM: AC8a wording.** Vercel can't exempt a path, only a domain or a secret-bearing request. The design exempts only requests to the Apple callback URL registered with Apple, through a dedicated bypass secret. Every check AC8a lists holds. Suggested rewording: "only the Apple callback URL registered with Apple passes Deployment Protection (through a dedicated, revocable bypass secret)".
- **Apple may refuse a Return URL with a query string.** Apple's documentation doesn't say either way. Human checklist step 8 tests this first. If Apple refuses it, or strips the query on its POST (step 4 of the verification and the AC7 run would show it), there's no other path-level option on Vercel. Stop and bring it back to the human and product-manager; don't fall back to a public staging.
- **The Apple bypass secret is project-wide** while it's valid (see Exposure above). Mitigated by a dedicated secret, rotation and visibility limited to team members.
- **PM: Out of scope says "QStash production wiring (first needed in Phase 1)".** S0-006's emails need QStash on every deployed environment now, or AC6 can't pass and sign-up would return 503. The design wires the configuration only (integration variables plus one bypass secret). Product-manager should narrow that out-of-scope line to "Phase 1 job work beyond auth emails".
- **Neon env race:** the first build of a brand-new branch can start before the Neon webhook adds the variables. The build fails with a clear "click Redeploy" message.
- **Amended migrations in an open PR:** the preview branch keeps the old revision. Remedy, in the runbook: delete `preview/<branch>` in Neon and redeploy. Never edit a migration after it has merged.
- Previews start with empty databases; reviewers sign up. Seeded preview data can come later.
- **For S0-006/S0-008:**
  - the email sender must pick Resend when `RESEND_API_KEY` is set (SMTP locally);
  - Google and Apple buttons must hide when their `*_OIDC_CLIENT_ID` is unset (previews);
  - `Settings` must not require OIDC variables in `preview`.
- The CSP may need adjustment once R2 is reached through a custom domain or Sentry uses a regional ingest host.
- Vercel cron runs only on production; staging cron endpoints are tested by calling them manually with `CRON_SECRET`.
- Pro includes exactly one custom environment (`staging`); more cost extra.

**Work split and order:**
1. backend-dev (offline, can start now): `api/requirements.txt` + `make export-reqs`/`check-reqs` + the hook, `vercel.json`, `.vercelignore`, `tools/vercel-build.sh`, `tools/deploy_smoke.py`, the ops endpoint, `test_vercel_config.py`, `test_migration_safety.py`, the three workflows, CONTRIBUTING and DEPLOYMENT docs.
2. frontend-dev: CSP compatibility, `VITE_APP_ENV`, `/ops/sentry-test`.
3. Human: the checklist in steps 1–8.
4. backend-dev and human: first preview, first merge to production, staging sync. Record AC2–AC5, AC8, AC11 and AC12 evidence.
5. Human, with an agent assisting from the runbook: AC6, AC7, the AC8a checks, AC9 and the AC10 drill. This needs S0-008 merged (with `APPLE_OIDC_REDIRECT_URI`) for AC7 and AC8a.

---

## Build notes
*(backend-dev / frontend-dev)*

- **Follow-up from S1-001 (2026-12-12, review A4):** S1-001 skipped its `vercel.json` header split because `vercel.json` had no header rules yet. When this ticket adds the security headers, write them as three entries so S1-006 and S1-013 never edit the same one: (1) `{"source": "/(.*)"}` with the headers that apply everywhere (`Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `Permissions-Policy`); (2) `{"source": "/((?!f/).*)"}` with the app policy (`X-Frame-Options: DENY` and the `Content-Security-Policy`), which only S1-013 may edit (PDF viewer CSP); (3) **no** `/f/(.*)` entry, which S1-006 adds itself (its CSP with `frame-ancestors *`, no `X-Frame-Options`). Keep the `/api/(.*)` and `/assets/(.*)` cache entries as they are, and add a test that parses `vercel.json` and checks that entry 2 excludes `/f/x` and matches `/`, `/projects/1` and `/api/v1/x`. Full layout: S1-001 Technical approach, "`vercel.json` headers".

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
