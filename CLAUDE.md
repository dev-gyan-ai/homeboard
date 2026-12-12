# CLAUDE.md

Self-serve construction management platform for small builders and remodelers (an alternative to Buildertrend). This file holds the rules that **every** Claude session and agent in this repo follows.

## Source of truth (read before deciding anything)

| Document | What it governs | Owner |
|---|---|---|
| `docs/constitution/mission.md` | Who we serve, promises, principles, non-goals | The human (CEO) |
| `docs/constitution/tech-stack.md` | Every technology choice and convention | `cto-architect` |
| `docs/constitution/roadmap.md` | Phases, sprints, exit criteria | `product-manager` (the human approves changes) |
| `docs/MVP_SPEC.md` | Module-level functional specs (M1–M15) and data model | `product-manager` |
| `docs/decisions/` | Decision records that amend the tech stack | `cto-architect` |
| `docs/tickets/` | One file per unit of work; the shared memory between agents | Everyone appends to their own section |

If a request conflicts with the constitution, stop and say so. Don't quietly work around it. Changing the tech stack needs a decision record (`docs/decisions/NNNN-title.md`) first.

## How work flows (multi-agent system)

The **main session is the orchestrator** (engineering manager). It calls the specialist agents in `.claude/agents/` and passes work between them **through ticket files, not chat**. Subagents can't call other subagents, so only the orchestrator delegates.

| Agent | Role | May write |
|---|---|---|
| `product-manager` | Turns roadmap items into tickets with acceptance criteria | `docs/tickets/**`, roadmap status checkboxes |
| `cto-architect` | Technical approach for each ticket, decision records, guards the tech stack | `docs/tickets/**` (Technical approach section), `docs/decisions/**`, `docs/architecture/**` |
| `backend-dev` | FastAPI, SQLAlchemy, Alembic, backend unit and integration tests; also owns infrastructure until a DevOps agent exists | `backend/**`, `api/**`, `docker-compose*.yml`, `vercel.json`, `.github/**`, `Makefile`, `.env.example`, `tools/**` |
| `frontend-dev` | React/TypeScript SPA, frontend tests, Playwright end-to-end tests | `frontend/**`, `e2e/**` |
| `code-reviewer` | Correctness, security, tenancy, money and constitution review; **never edits code** | `docs/reviews/**`, Review section of the ticket |

**Pipeline per ticket:** PLAN (PM) → DESIGN (CTO) → *gate: human approves the ticket* → BUILD (backend, then frontend) → VERIFY (tests in Docker) → REVIEW → FIX loop (at most 2 rounds, then escalate to the human) → PR → *gate: human merges*.

**Fast track (the human asked for speed, 2026-12-12):**
- **Plan ahead:** while one sprint is being built, the PM and CTO plan and design the next sprint in the background. The human still approves its tickets.
- **Parallel builds:** approved tickets whose dependencies are `done` and that touch different files are built at the same time, each in its own git worktree and branch. Two tickets that edit the same files are never built in parallel.
- **Light review** for small, low-risk tickets (size S, no auth, tenancy, money, signatures, permissions or migrations of existing data): one review round, and related small tickets may be reviewed together. **Full review** (up to 2 rounds) stays mandatory for anything touching auth, tenancy, money, signatures, permissions or client visibility.
- **Developer model:** tickets touching auth, tenancy, permissions, money, signatures, file storage or public endpoints are built with the developer agents on **opus** (pass the model override); routine UI and CRUD tickets stay on the agents' default (sonnet). Developers confirm their **pre-review checklist** (in their agent files) before handing off.
- **Parallel sessions:** independent approved tickets each run in their own Claude session and git worktree (one branch and PR per ticket); the orchestrator session only plans, verifies, reviews and merges. Each session gets a brief naming its ticket, files it owns and the merge rules for generated files and Alembic heads.
- **Fresh orchestrator per sprint:** start each sprint (or the second half of a long one) in a new orchestrator session; the tickets, reviews and this file carry the state, not chat history.
- **Merging:** the human has delegated merging of reviewer-approved PRs whose checks pass. Critical decisions (money, credentials, accounts, production data, mission or tech-stack changes, scope changes, unresolved blocking findings) still go to the human.

Slash commands: `/plan-sprint <n>`, `/build-ticket <id>`, `/review`, `/phase-gate <n>`.

**Ticket status values:** `draft` → `designed` → `approved` → `in-progress` → `in-review` → `done` (or `blocked`).

**Human-only decisions:** changes to `mission.md`, approving tickets, merging to `main`, passing a phase gate, anything involving real money, credentials or production data.

## Repository layout

```
frontend/   React + TypeScript + Vite SPA
backend/    FastAPI app (app/core, app/modules/<domain>/{models,schemas,service,router}.py, migrations/, tests/)
api/        Vercel entry point (index.py imports app.main:app)
e2e/        Playwright tests
tools/      Developer tooling only (hook runner image, git hook shims, deploy/smoke scripts)
docs/       constitution/, tickets/, decisions/, reviews/, architecture/
.claude/    agents/, commands/
```

## Development rules

**Everything runs in Docker.** Never install Python, Node or Postgres on the host, and never run `pip`, `npm`, `pytest` or `alembic` outside a container.

| Task | Command |
|---|---|
| Start the stack | `docker compose up -d` |
| Migrations | `docker compose run --rm api alembic upgrade head` |
| New migration | `docker compose run --rm api alembic revision --autogenerate -m "<msg>"` |
| Backend tests | `docker compose run --rm api pytest` |
| Backend lint and types | `docker compose run --rm api ruff check . && docker compose run --rm api mypy app` |
| Frontend tests | `docker compose run --rm web npm test` |
| Frontend lint and types | `docker compose run --rm web npm run lint && docker compose run --rm web npm run typecheck` |
| Regenerate the API client | `docker compose run --rm web npm run gen:api` |
| End-to-end tests | `docker compose --profile e2e run --rm playwright` |

(Until Phase 0 creates these files, the commands above are the target, not the current state.)

## Non-negotiable code rules

1. **Tenancy:** every tenant-owned table has `organization_id`; every query is scoped through `TenantContext`. Every new table needs a tenant-isolation test.
2. **Money:** `NUMERIC(14,2)` in the database, `Decimal` in Python, strings in JSON. **Never floats.**
3. **Layering:** routers are thin; business logic lives in `service.py`; modules call other modules' services, never their models.
4. **Types:** strict TypeScript (no `any`); Python type hints everywhere; mypy clean.
5. **API contract:** the frontend uses only the client generated from FastAPI's OpenAPI. No hand-written fetch calls to `/api`.
6. **Serverless-safe backend:** no in-memory state between requests, no local disk except the temp directory, slow work goes to a queued job (`enqueue()`), files go directly between the browser and storage.
7. **Visibility:** client- and sub-facing data respects the `visible_to_client` and `visible_to_subs` flags; budgets and margins are never exposed to clients.
8. **Audit:** signatures, financial changes and permission changes write to `audit_log`. Financial records and signatures are never hard-deleted.
9. **Secrets:** never committed. Use `.env` locally (keep `.env.example` updated) and Vercel environment variables in deployed environments.
10. **Tests:** every acceptance criterion in a ticket maps to at least one test. Money logic needs unit tests.

## Definition of done (per ticket)

- [ ] All acceptance criteria are met and each one maps to a test
- [ ] Backend and frontend tests, lint and type-checks pass in Docker
- [ ] The API client is regenerated if endpoints changed
- [ ] Migrations are backward-compatible (add first, remove in a later release)
- [ ] No blocking findings left from `code-reviewer`
- [ ] The ticket file is updated: build notes, test evidence, review outcome, status

## Git conventions

- Trunk-based: branch per ticket, named `ticket/<id>-<slug>` (e.g., `ticket/S1-003-lead-pipeline`).
- Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`), mentioning the ticket ID.
- Never push to `main` directly, never force-push, never skip hooks.
