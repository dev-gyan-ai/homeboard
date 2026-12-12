# Tech Stack

*Part 2 of the project constitution: Mission · **Tech Stack** · Roadmap*
*Adopted 2026-12-11 · Revised 2026-12-11 (hosting moved to Vercel; Google and Apple sign-in; container-only development)*
*Revised 2026-12-12: DR-0001 (Chainguard MinIO image as the local S3 stand-in), DR-0002 (Vercel installs from an exported `api/requirements.txt`), DR-0003 (auth libraries, in-house `uuid7()`) and DR-0004 (`pillow-heif` for HEIC thumbnails, `pdfjs-dist` in-app PDF viewer, `tzdata` time-zone data) accepted*
*Revised 2026-12-12: DR-0010 (Dancing Script signature font; `pypdf`, `vitest-axe`, `@axe-core/playwright` as dev-only tools), DR-0011 (document access links), DR-0015 (custom React Gantt, FullCalendar v7 standard plugins), DR-0016 (app-shell-only service worker), DR-0018 (display-only workday helper in the browser), DR-0021 (client portal identity), DR-0025 (Stripe Connect Express direct charges, hosted Checkout, two webhook endpoints, no live mode in Phase 1), DR-0026 (sub contact-scoped sessions) and DR-0027 (Stripe testing levels) accepted; DR-0017 rejected, so daily-log weather is entered manually and Open-Meteo is not used*

---

## Guiding decisions

| Decision | Choice |
|---|---|
| Frontend | **React + TypeScript**, built as a single-page app with **Vite** |
| Backend | **Python + FastAPI** |
| Database | **PostgreSQL** (Neon, through the Vercel Marketplace) |
| Auth | **Built into our own backend**: sign up and sign in with **Google** or email (**Apple** deferred, added later without schema changes); no vendor auth service |
| Hosting | **Vercel**: the frontend as static files on Vercel's CDN, the FastAPI backend as **Vercel Python Functions**, in one Vercel project and one domain |
| Developer machine | **Only Docker is required.** The app, database, tests and tools all run in containers |
| Portability | Dockerfiles are kept and production-ready, so the same backend can move to a container host (e.g., AWS) later without code changes |

**Why these fit the [mission](mission.md):**
- **Simple beats complete.** No servers to manage: push to git and Vercel builds, deploys and scales. Every pull request gets its own preview URL.
- **Your data is yours.** Our own auth, standard Postgres and S3-compatible storage mean no lock-in, and a self-hosted container edition stays possible.
- **Field-first.** A fast, installable PWA served from a global CDN reaches every phone without an app store.

---

## 1. Architecture overview

```
                         ┌──────────────── Vercel project (one domain) ────────────────┐
 Browser / PWA  ───────► │  /           → static React build (Vercel CDN)               │
 (builder, client,       │  /api/*      → FastAPI app as a Vercel Python Function       │
  sub portals)           │  /api/cron/* → same app, triggered by Vercel Cron Jobs       │
                         │  /api/jobs/* → same app, called back by the job queue        │
                         └──────┬──────────────┬───────────────┬──────────────┬─────────┘
                                │              │               │              │
                        Neon Postgres   Upstash Redis   Upstash QStash   Cloudflare R2
                        (pooled)        (rate limits,   (background      (files, photos,
                                         cache)          jobs)            PDFs; S3 API)
                     External: Stripe · Resend (email) · Twilio · Sentry
```

- **A modular monolith.** One FastAPI codebase split into domain modules (leads, projects, estimates, schedule, financials, portals…) with clear boundaries. No microservices.
- **Same origin.** The frontend and `/api` share one domain, so session cookies are simple and no CORS setup is needed.
- **Stateless functions.** Each request may run on a fresh function instance. No in-memory state, no long-lived worker processes: background work goes through the queue and scheduled work through cron.
- **The API contract is the source of truth.** FastAPI publishes OpenAPI, from which we generate a typed TypeScript client for the frontend.
- **Multi-tenant from day one.** Every tenant-owned table has `organization_id`, every query is scoped by it, and automated tests check that one organization can never see another's data.

---

## 2. Frontend

| Concern | Choice | Notes |
|---|---|---|
| Language | **TypeScript** (strict mode) | No `any` in committed code |
| Framework | **React 19** | |
| Build tool | **Vite** | Fast dev server; outputs static assets that Vercel serves from its CDN |
| Routing | **TanStack Router** | Type-safe routes; separate route trees for the builder app, client portal and sub portal. Vercel rewrites unknown paths to `index.html` |
| Server state | **TanStack Query** | Caching, retries, optimistic updates |
| API client | **Generated from OpenAPI** (`openapi-typescript` + `openapi-fetch`, or `orval`) | Regenerated in CI; a build fails if it drifts from the API |
| Forms | **React Hook Form + Zod** | Zod schemas mirror the API models |
| UI components | **Tailwind CSS + shadcn/ui** (Radix primitives) | Accessible, themeable; builder branding in the client portal comes from CSS variables |
| Tables | **TanStack Table** | Estimates, budgets, lists |
| Gantt / calendar | **Custom React Gantt** (`components/gantt`, no library); **FullCalendar v7** standard plugins only (MIT; core, day grid and list; lazy-loaded; no premium plugins) | DR-0015; performance budget tests in S4-007/S4-008. Fallback if the S4-002 spike misses the budget: SVAR React Gantt (MIT core), with DR-0015 amended |
| Rich text | **Tiptap** | Proposals, daily-log notes |
| Charts | **Recharts** | Dashboards, budget vs. actual |
| PDF viewing | **pdfjs-dist** (PDF.js) | In-app PDF paging and zoom on phones; runs with `isEvalSupported: false` and a same-origin worker (DR-0004) |
| Signatures | **signature_pad**; typed signatures use the self-hosted **Dancing Script** font (OFL), also embedded in signature PDFs | Drawn or typed e-signature capture (DR-0010) |
| PWA | **vite-plugin-pwa** (Workbox, app-shell precache only; no API, user-data or file caching) | Installable, camera upload, fast repeat loads. No offline read cache in the MVP; offline mode (Phase 6) needs a new decision record (DR-0016) |
| Dates | **date-fns** | Workday rules are computed on the backend; a display-only mirror (`lib/workdays.ts`) is kept equal to it by shared golden cases (DR-0018) |
| Analytics | **Vercel Web Analytics** + **Speed Insights**; **PostHog** for product funnels | |
| Testing | **Vitest + React Testing Library** (+ `vitest-axe`), **Playwright** (+ `@axe-core/playwright`) for end-to-end | axe tooling is dev-only (DR-0010) |
| Lint / format | **ESLint + Prettier** | |

---

## 3. Backend

| Concern | Choice | Notes |
|---|---|---|
| Language | **Python 3.12+** | Type hints required; checked with **mypy** (strict on new modules) |
| Framework | **FastAPI** | Async, automatic OpenAPI docs |
| Runtime | **Vercel Python Functions** (Fluid compute) in production; **Uvicorn** in the local container | The same ASGI `app` object runs in both |
| Validation / schemas | **Pydantic v2** | Request and response models; settings with `pydantic-settings` |
| ORM | **SQLAlchemy 2.0** (async, typed `Mapped[]` models) | Uses Neon's **pooled** connection string; no large in-process pool, because functions are short-lived |
| Migrations | **Alembic** | Every schema change is a reviewed migration, run by CI against Neon's direct (unpooled) connection before a deployment is promoted |
| DB driver | **asyncpg** (app), **psycopg 3** (Alembic and scripts) | |
| Background jobs | **Upstash QStash** | The API publishes a job; QStash calls back a signed `/api/jobs/...` endpoint, with retries and delays. Used for emails, PDFs, schedule-shift notifications and Stripe webhook follow-up work. A thin `enqueue()` interface hides the provider |
| Scheduled jobs | **Vercel Cron Jobs** → `/api/cron/...` | Invoice reminders, daily digests, trial expiry; endpoints check Vercel's cron secret |
| PDF generation | **xhtml2pdf** (pure Python, built on ReportLab) with **Jinja2** HTML templates | Proposals, change orders, invoices, signature audit pages. Chosen over WeasyPrint because WeasyPrint needs native system libraries that aren't in the Vercel Python runtime |
| Images | **Pillow** | Thumbnails, EXIF handling for job photos |
| HEIC images | **pillow-heif** | Decodes iPhone HEIC photos for thumbnails and previews (DR-0004) |
| Time zones | **tzdata** | IANA time-zone data for `zoneinfo`, since slim images and Vercel may not ship it (DR-0004) |
| File storage | **boto3 → Cloudflare R2** (S3-compatible), presigned upload and download URLs | The browser uploads directly to storage, so large files never pass through a function (functions have request-size limits) |
| Payments | **Stripe Python SDK** (`StripeClient`, async, HTTPX): Billing Checkout and Customer Portal for subscriptions; **Connect Express with direct charges through Stripe-hosted Checkout** for client payments | Two webhook endpoints (platform and Connect) with separate secrets, verified and handled idempotently; amounts cross to Stripe only as integer cents via `core/minor_units`; live keys are refused in every environment in Phase 1 (live mode is a Phase 2 human decision) (DR-0025) |
| Email | **Resend** (Vercel Marketplace) behind our own `EmailSender` interface | Domain set up with SPF, DKIM and DMARC; also registered with Apple's private relay service |
| SMS | **Twilio** (P1) | Sub assignments, schedule changes |
| Rate limiting / cache | **Upstash Redis** | |
| Weather | Not used: daily-log weather is entered manually | DR-0017 (Open-Meteo autofill) was rejected |
| HTTP client | **httpx** | |
| Logging | **structlog** (JSON logs) → Vercel logs (Log Drain to a log service later) | Each log line carries a request ID, org ID and user ID |
| Errors / APM | **Sentry** (backend and frontend) | |
| Testing | **pytest**, **pytest-asyncio**, **httpx AsyncClient**, **factory-boy**, `pypdf` for PDF assertions (dev only); run inside the `api` container against a compose-managed test Postgres | DR-0010 |
| Lint / format | **Ruff** (lint and format) + **mypy** | |
| Dependencies | **uv** | Lockfile committed; Vercel installs from `api/requirements.txt`, exported from the lockfile and drift-checked in CI (DR-0002) |
| IDs | In-house `uuid7()` (`app/core/ids.py`) | Until Python 3.14's `uuid.uuid7()` (DR-0003) |

**Serverless rules for backend code:**
- Keep every request well under the function time limit. Anything slow (big PDFs, bulk email, imports) goes to a QStash job.
- Keep the dependency bundle lean: no heavy native packages, because Vercel limits the size of a Python function.
- Never write to local disk except the temporary directory, and never rely on it between requests.

### Backend layout

```
backend/
  app/
    main.py              # FastAPI app factory, middleware, routers (the ASGI entry point)
    core/                # config, security, db session, tenancy, permissions, errors, enqueue()
    modules/
      auth/  orgs/  contacts/  leads/  projects/  estimates/  proposals/
      schedule/  tasks/  daily_logs/  files/  change_orders/  budget/
      invoices/  payments/  portal/  comments/  notifications/  billing/
        ├── models.py    # SQLAlchemy models
        ├── schemas.py   # Pydantic request/response
        ├── service.py   # business logic (no HTTP here)
        └── router.py    # FastAPI routes
    jobs/                # handlers behind /api/jobs/* (QStash callbacks)
    cron/                # handlers behind /api/cron/* (Vercel Cron)
    templates/           # Jinja2 email and PDF templates
  migrations/            # Alembic
  tests/
api/
  index.py               # Vercel entry point: imports app.main:app
vercel.json              # build settings, rewrites (/api/* → api/index.py, SPA fallback), cron schedule
```

**Rules:** routers stay thin and business logic lives in `service.py`; modules talk to each other through services, never by reaching into another module's models; every service function takes the current `TenantContext` (organization and user).

---

## 4. Authentication and authorization (in-house)

| Concern | Approach |
|---|---|
| Builder team sign-up and login | **Continue with Google** (OpenID Connect), **Sign in with Apple** (OpenID Connect), or email + password (hashed with **Argon2id** via `argon2-cffi`). Social login is handled by `authlib` in our backend |
| Social login rules | Accounts are keyed by the provider's stable user ID (`sub`), stored in an `auth_identities` table, so one user can link Google, Apple and a password. Only a **provider-verified email** is used to match an existing account; otherwise we ask the user to confirm. Apple's "Hide My Email" relay addresses are accepted as normal emails, and outgoing mail must be sent through a domain registered with Apple's private relay service. Apple sends the user's name only on the first sign-in, so we save it then. authlib handles the OAuth client; PyJWT handles all JWT signing and verification (DR-0003) |
| Social login setup | Google: an OAuth client in Google Cloud Console. Apple: an **Apple Developer Program** membership ($99/yr), a Services ID, and a private key used to sign the client secret (a JWT the backend regenerates before it expires). Apple requires pre-registered HTTPS redirect URLs on a real domain, with no `localhost`. Because Vercel preview URLs change with every deployment, Apple sign-in is tested on a **fixed staging domain** (e.g., `staging.ourapp.com`) |
| Client and sub portal login | **Clients:** users with a `client` membership plus a `portal_accesses` row; magic link (S0-009 purpose `portal_access`) or password, and Google or Apple if their email matches the invitation; portal API under `/api/v1/portal/orgs/{organization_id}` with `get_portal_context`; builder routes require `app.access`, so portal roles can never call them (DR-0021). **Subs:** magic link only, contact-scoped sessions per organization (`sub_sessions`, own cookie, API under `/api/v1/sub/{organization_id}`), no user account and no password (DR-0026) |
| Magic links | Single-use, signed, expiring tokens (stored as hashes); clients may optionally set a password |
| Document links | Multi-use, expiring, revocable links for account-less client documents (proposals; possibly invoices): HMAC-derived tokens stored as hashes, sent in the `Authorization` header, never a session (`access_links`, DR-0011) |
| Sessions | Short-lived **access JWT** (about 15 min) plus a rotating **refresh token** in `HttpOnly`, `Secure`, `SameSite=Lax` cookies. Refresh tokens are stored in Postgres so they can be revoked |
| CSRF | Double-submit token for cookie-authenticated state-changing requests |
| Email verification and password reset | Signed, single-use tokens sent by email |
| Rate limiting | Upstash Redis limits on login, magic-link and reset endpoints, plus the **Vercel Firewall** for abusive traffic |
| Authorization | Role-based (Owner, PM, Field, Office, Client, Sub) with a role → permission map, enforced in a FastAPI dependency layer **and** in service functions; project membership checked for clients and subs |
| Multi-factor | TOTP (`pyotp`) for builder accounts, P1 |
| Audit | Login events, permission changes, signatures and financial changes are written to `audit_log` |

---

## 5. Data

| Concern | Choice |
|---|---|
| Primary database | **PostgreSQL 16 on Neon** (serverless Postgres, set up through the Vercel Marketplace): autoscaling, point-in-time restore, and **a database branch per preview deployment**. A plain Postgres container locally |
| Connections | The app uses Neon's pooled endpoint; migrations and admin scripts use the direct endpoint |
| Keys | UUIDv7 primary keys (sortable, safe to expose in URLs) |
| Money | `NUMERIC(14,2)` in the database and `Decimal` in Python, **never floats**; amounts go to the frontend as strings |
| Tenancy | `organization_id` on every tenant table, composite indexes led by `organization_id`; Postgres Row-Level Security as a second safety net (P1) |
| Search | Postgres full-text search plus `pg_trgm` for contacts, leads and projects |
| Soft delete | `deleted_at` on user-facing records; financial records and signatures are never hard-deleted |
| Cache | **Upstash Redis** (rate limits, short-lived cache). Nothing important lives only in Redis |
| Files | **Cloudflare R2**: private bucket, organized as `org/{org_id}/project/{project_id}/…`, presigned URLs only. R2 charges nothing for downloads, which suits photo-heavy portals |
| Backups | Neon point-in-time restore, plus a nightly `pg_dump` to R2 run by a scheduled GitHub Action, so we hold a copy outside the database provider |

---

## 6. Containers and local development

**Images (multi-stage Dockerfiles), used for local development, CI, and any future container host:**
- `api`: Python slim base, dependencies installed with `uv`, runs Uvicorn as a non-root user. The same image runs the local job runner and cron runner.
- `web`: Node image for the Vite dev server and builds.

### Developer box: containers only

**The only thing a developer installs is Docker** (Docker Desktop on Windows/macOS, Docker Engine on Linux) plus git. No local Python, Node, Postgres or Redis. Source code is bind-mounted into the containers, so edits hot-reload. Every cloud service has a local stand-in, so the whole product works offline.

**`docker-compose.yml` (local):**

| Service | Purpose | Stands in for |
|---|---|---|
| `web` | Vite dev server with hot reload (http://localhost:5173), proxies `/api` to `api` | Vercel CDN |
| `api` | FastAPI with `--reload` (http://localhost:8000, docs at `/docs`) | Vercel Python Functions |
| `postgres` | Local database, data in a named volume | Neon |
| `redis` + `redis-http` | Redis plus an Upstash-compatible REST proxy (e.g., `hiett/serverless-redis-http`) | Upstash Redis |
| `qstash` | Upstash's local QStash development server, which calls back the `api` container | Upstash QStash |
| `cron` | A tiny scheduler that calls `/api/cron/*` on the schedule in `vercel.json` | Vercel Cron Jobs |
| `minio` | S3-compatible storage (files and photos) (image: `cgr.dev/chainguard/minio`, since upstream MinIO CE is retired; SeaweedFS is the fallback, DR-0001) | Cloudflare R2 |
| `mailpit` | Catches all outgoing email (magic links, invoices) with a web inbox at http://localhost:8025 | Resend |
| `mock-oidc` | A fake Google/Apple sign-in provider, so social login works with no real accounts (see below) | Google, Apple |
| `stripe-cli` | Optional profile; forwards Stripe test-mode webhooks | Stripe webhooks |

**One-command workflows** (wrapped in a `Makefile` / `justfile`, so nobody has to remember the flags):

| Task | Command (runs inside containers) |
|---|---|
| Start everything | `docker compose up` |
| Run DB migrations | `docker compose run --rm api alembic upgrade head` |
| Seed demo data (sample builder, projects, client, sub) | `docker compose run --rm api python -m app.seed` |
| Backend tests | `docker compose run --rm api pytest` |
| Frontend unit tests | `docker compose run --rm web npm test` |
| End-to-end tests | `docker compose --profile e2e run --rm playwright` (official Playwright image, against the running stack) |
| Lint and type-check | `docker compose run --rm api ruff check . && mypy app`, `docker compose run --rm web npm run lint` |
| Regenerate the TypeScript API client | `docker compose run --rm web npm run gen:api` |
| Reset everything | `docker compose down -v` |

**Tests use real services in containers:** backend tests run against a dedicated `postgres-test` database in the same compose project (created fresh per test run, each test wrapped in a rolled-back transaction), not SQLite and not a host install. CI runs the exact same compose commands, so "passes on my machine" means "passes in CI."

**Social login on a developer box:**
- Default: the `mock-oidc` container (e.g., `navikt/mock-oauth2-server`) plays both Google and Apple. The login buttons work and you pick any test identity, with no internet or real accounts needed. The backend points at it purely through environment variables (`GOOGLE_OIDC_ISSUER`, `APPLE_OIDC_ISSUER`).
- Real Google also works locally, because Google allows `http://localhost` redirect URLs.
- Real Apple can't redirect to `localhost`, so it's tested on the **staging domain**, or locally through a tunnel (e.g., Cloudflare Tunnel or ngrok) when needed.
- A `DEV_LOGIN=true` flag (refused at startup outside `local`) adds a "log in as seeded user" shortcut for quick manual testing.

**Configuration:** 12-factor environment variables, read through `pydantic-settings`. Locally they come from `.env` (with a committed `.env.example`). On Vercel they're **Vercel Environment Variables**, set separately for Development, Preview and Production; Marketplace integrations (Neon, Upstash, Resend) fill in their own. Secrets are never committed.

---

## 7. Deployment on Vercel

| Component | Choice |
|---|---|
| Frontend | Vite build output served from **Vercel's CDN**, with an SPA fallback rewrite |
| Backend | **FastAPI on Vercel Python Functions** with Fluid compute, from `api/index.py`, routed by `/api/*` rewrites |
| Database | **Neon Postgres** (Vercel Marketplace), a branch per preview |
| Queue / cron | **Upstash QStash** (Vercel Marketplace) / **Vercel Cron Jobs** |
| Cache / rate limits | **Upstash Redis** (Vercel Marketplace) |
| Files | **Cloudflare R2** |
| Email | **Resend** (Vercel Marketplace) |
| Domain / HTTPS | Custom domain on Vercel with automatic HTTPS; `app.` for production, `staging.` for a fixed staging environment |
| Security | Vercel Firewall / WAF rules; Deployment Protection on preview URLs |
| Logs / monitoring | Vercel runtime logs and Observability, Sentry for errors, a Log Drain later for longer retention |
| Plan | **Vercel Pro** (needed for commercial use, longer function durations and more cron jobs) |

**Deploy flow (GitHub + Vercel Git integration):**
1. **Pull request:** GitHub Actions runs the same `docker compose` checks as a developer box (lint, type-check, unit, integration and end-to-end tests, API-client freshness). At the same time Vercel builds a **preview deployment** with its own URL and its own Neon database branch, and Alembic migrations run against that branch.
2. **Merge to `main`:** GitHub Actions runs `alembic upgrade head` against production Neon (direct connection), then Vercel builds and promotes the production deployment. Migrations must be backward-compatible (add first, remove in a later release), because old and new code can briefly run side by side.
3. **After deploy:** a smoke test hits `/api/health`. Rolling back is Vercel's **Instant Rollback** to the previous deployment; migrations are written so the previous code still works.

**Environments:** `local` (Docker Compose) → `preview` (one per pull request) → `staging` (fixed domain, used for Apple sign-in and Stripe test-mode runs) → `production`.

**Known trade-offs of Vercel, and how we handle them:**

| Constraint | How we handle it |
|---|---|
| Function time and size limits | Slow work goes to QStash jobs; dependencies stay lean; files upload directly to R2 |
| No long-running workers | QStash callbacks plus Vercel Cron replace worker containers |
| Cold starts on rarely used endpoints | One FastAPI app means one warm function; Fluid compute reuses instances |
| Costs grow with traffic | Monitor function and bandwidth usage; static assets and R2 downloads keep function work small |
| Lock-in | Our code depends only on interfaces (`enqueue()`, `EmailSender`, S3 storage, plain Postgres). The `api` Dockerfile can run the same app on any container host (AWS ECS/EC2, Fly.io, Render) if we outgrow Vercel |

---

## 8. Quality, security and conventions

- **Monorepo:** `/frontend`, `/backend`, `/api` (Vercel entry point), `/docs`, plus `vercel.json` and `docker-compose.yml` at the root.
- **Branching:** trunk-based; short-lived branches; pull requests need CI to pass, a working preview deployment, and one review.
- **Commits:** Conventional Commits (`feat:`, `fix:`…).
- **Pre-commit hooks:** Ruff, mypy, ESLint, Prettier, secret scanning (`gitleaks`).
- **Testing bar:** service-layer unit tests for all money logic (estimates, change orders, budgets, invoices); API integration tests against real Postgres; Playwright end-to-end tests for the core loop (lead → proposal signed → change order approved → invoice paid). Stripe: fakes in backend tests (never a real Stripe call when `APP_ENV=test`); Level 1 e2e with real test-mode Checkout sessions and signed synthetic webhooks on PRs; Level 2 hosted Checkout with `stripe-cli` nightly and before phase gates; no `stripe-mock` (DR-0027).
- **Security:** OWASP ASVS L1 as a baseline; dependency scanning (Dependabot, `pip-audit`, `npm audit`); security headers set in `vercel.json`; Stripe, QStash and cron request signatures always verified; all file access through presigned URLs; encryption at rest on Neon and R2.
- **Accessibility:** WCAG 2.1 AA for the client and sub portals.
- **API style:** REST, JSON, `/api/v1/...`; cursor pagination; consistent error envelope; idempotency keys on payment and invoice-send endpoints.

---

## 9. Explicitly not using (for now)

| Not using | Reason |
|---|---|
| Next.js / server-side rendering | The Python API is the only backend; the SPA keeps one server runtime |
| Microservices | A modular monolith is enough for the MVP team and scale |
| Self-managed servers (EC2, Kubernetes) | Vercel removes server operations; the Dockerfiles keep the door open if we need them later |
| Managed auth (Cognito, Clerk, Auth0) | Avoids lock-in and per-user cost, and keeps self-hosting possible; Google and Apple sign-in are standard OpenID Connect we can own |
| Vercel Blob for files | S3-compatible R2 gives one code path with MinIO locally, free downloads, and portability |
| WeasyPrint for PDFs | It needs native system libraries the Vercel Python runtime doesn't provide |
| Host-installed toolchains | Every developer and CI runs the same containers; no "works on my machine" Python/Node version drift |
| GraphQL | REST + OpenAPI + generated client is simpler and fully typed |
| Native mobile apps | PWA first; React Native / Expo is a v2 option that reuses TypeScript skills |

---

*Changing any decision in this document requires a short written decision record (`docs/decisions/NNNN-title.md`) explaining the context, the options and why we changed.*
