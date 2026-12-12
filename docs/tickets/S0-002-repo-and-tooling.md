# S0-002: Monorepo, Makefile and quality tooling

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork |
| Size | S |
| Dependencies | none |
| Branch | `ticket/S0-002-repo-and-tooling` |

---

## User story
As a **developer**, I want **a structured repo with one-command tasks and automatic quality checks on commit**, so that **every later ticket starts from the same conventions**.

## Context
Roadmap Phase 0 "Repo and tooling"; tech-stack §8 (monorepo, Conventional Commits, pre-commit hooks) and §6 (one-command workflows). The commands wrap container calls, so they only fully run once S0-003 exists. This ticket defines their names and the pre-commit setup. It must still be verifiable by itself.

## Acceptance criteria
- [ ] AC1: Given a fresh clone, then the top level contains `frontend/`, `backend/`, `api/`, `docs/`, a `README.md`, `.gitignore`, `.env.example` and `.editorconfig`.
- [ ] AC2: The `README.md` states that only Docker and git are needed, lists the first-run commands, and links to the constitution docs.
- [ ] AC3: A `Makefile` has documented targets (shown by `make help`) for: `up`, `down`, `reset`, `migrate`, `seed`, `test`, `test-web`, `e2e`, `lint`, `gen-api`. Each target maps to the matching command in tech-stack §6. Targets that depend on later tickets print a clear "not available yet" message and exit non-zero.
- [ ] AC4: Pre-commit hooks are configured for Ruff (lint and format), mypy, ESLint, Prettier and gitleaks. Given a staged file containing a fake secret (for example `AKIA...` style key), when committing, then the commit is rejected.
- [ ] AC5: Given a commit message that is not a Conventional Commit (for example "stuff"), when committing, then it is rejected. `feat: add x` is accepted.
- [ ] AC6: `.gitignore` excludes `.env`, `node_modules`, Python caches, build output and `.vercel`. `.env.example` is committed and contains no real secrets.
- [ ] AC7: A pull request template exists with checkboxes for: ticket ID, tests added, tenant-isolation considered, mobile checked at 375 px.
- [ ] AC8: Running the hook set against the whole repo (for example `pre-commit run --all-files`) passes on the clean tree.
- [ ] AC9: Edge case: the hooks run without a host Python or Node install (for example through a container or the hook framework's own environment). The README documents how.
- [ ] AC10: Windows developers do not need `make`. The `README.md` lists the plain `docker compose` command (or `git` command) for every Makefile target, next to the target's name, so the "only Docker and git" promise holds. Given a machine without `make`, a developer can run every target's documented command and get the same result. A review check confirms each target in `make help` has a matching README entry.

## Out of scope
- The Docker stack (S0-003) and any application code.
- CI workflow (S0-010).
- Dependabot and `pip-audit`/`npm audit` jobs (not in Phase 0; can be added with CI later).
- The Gantt library spike (not in Phase 0 scope for this plan; scheduling arrives in Phase 1 Sprint 4).
- Requiring or installing GNU `make` on Windows (the README lists the plain commands instead, AC10).

---

## Technical approach
*(cto-architect)*

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** no application code. This ticket creates the repo skeleton, the Makefile and the pre-commit setup. These conventions are binding for every later ticket.

*Layout after this ticket* (`.gitignore` and `.gitattributes` already exist; keep `* text=auto eol=lf`):
```
README.md  Makefile  .editorconfig  .env.example  .pre-commit-config.yaml  .gitleaks.toml
docker-compose.yml          # only the `tools` service for now; S0-003 adds the stack
backend/.gitkeep  frontend/.gitkeep  api/.gitkeep     # filled by S0-003/4/5
tools/
  Dockerfile                # the hook runner image
  git-hooks/pre-commit      # host shims (POSIX sh, committed with the executable bit:
  git-hooks/commit-msg      #   git update-index --chmod=+x)
  hooks/backend.sh          # runs ruff/mypy from backend's own lockfile
  hooks/frontend.sh         # runs eslint/prettier from frontend's own lockfile
  hooks/selftest.sh         # automated proof for AC1, AC4, AC5, AC6
.github/pull_request_template.md
```
`tools/` is a new top-level folder for developer tooling only (no product code). Mention it in the README; the human may want to add it to the CLAUDE.md layout list.

*How hooks run without a host Python or Node (AC9).* Git runs hooks on the host, so the hooks are two tiny shims, enabled with `git config core.hooksPath tools/git-hooks` (`make hooks`). The shims run the `pre-commit` framework inside the `tools` container. Git for Windows runs them with its bundled `sh`, so this works on Windows, macOS and Linux.
```sh
# tools/git-hooks/pre-commit
#!/bin/sh
# git commit -a / git commit <path> use a temporary index; pass it as a repo-relative path
[ -n "$GIT_INDEX_FILE" ] && GIT_INDEX_FILE=".git/$(basename "$GIT_INDEX_FILE")" && export GIT_INDEX_FILE
exec docker compose run --rm -T -e GIT_INDEX_FILE tools pre-commit run --hook-stage pre-commit
# tools/git-hooks/commit-msg: same, ending with
exec docker compose run --rm -T tools pre-commit run --hook-stage commit-msg --commit-msg-filename "$1"
```
The `tools` compose service, under profile `tools` so `docker compose up` never starts it:
```yaml
tools:
  build: ./tools
  image: builders-tools:local
  profiles: ["tools"]
  user: "${HOST_UID:-1000}:${HOST_GID:-1000}"
  working_dir: /repo
  volumes: [".:/repo", "tools-cache:/cache", "tools-node-modules:/repo/frontend/node_modules"]
# top-level: volumes: { tools-cache: {}, tools-node-modules: {} }
```
`tools/Dockerfile`: `python:3.12-slim-bookworm`, plus `git`; `uv` copied from `ghcr.io/astral-sh/uv:<pinned>`; Node 22 copied from `node:22-bookworm-slim` (`node`, `npm`, `npx`); the `gitleaks` v8.19+ binary copied from `zricethezav/gitleaks:<pinned>`; `pre-commit` pinned and installed with uv. Also: `git config --system --add safe.directory '*'`; `mkdir -m 1777 /cache /repo/frontend/node_modules` (so the empty named volumes are writable by a non-root user); `ENV HOME=/cache/home PRE_COMMIT_HOME=/cache/pre-commit UV_CACHE_DIR=/cache/uv UV_PROJECT_ENVIRONMENT=/cache/backend-venv npm_config_cache=/cache/npm`. Pin every image tag and tool version.

*`.pre-commit-config.yaml`.* The tool versions come from the project lockfiles (`backend/uv.lock`, `frontend/package-lock.json`), so the hooks and `make lint` can never disagree.
- Top level: `default_stages: [pre-commit]`, so only the commit-msg hook runs at the commit-msg stage.
- `pre-commit/pre-commit-hooks` (pinned): `trailing-whitespace`, `end-of-file-fixer`, `mixed-line-ending --fix=lf`, `check-yaml`, `check-toml`, `check-json` (exclude `tsconfig*.json`, which allow comments), `check-merge-conflict`, `check-added-large-files --maxkb=1024`.
- `compilerla/conventional-pre-commit` (pinned), `stages: [commit-msg]`, args `feat fix docs style refactor perf test build ci chore revert` (AC5).
- `local` hooks, all `language: system`:

| id | entry | files | notes |
|---|---|---|---|
| `gitleaks` | `gitleaks git --pre-commit --staged --redact --verbose --config .gitleaks.toml` | — | `pass_filenames: false` |
| `ruff-check` | `tools/hooks/backend.sh ruff-check` | `^(backend\|api)/.*\.py$` | `ruff check --fix --force-exclude` |
| `ruff-format` | `tools/hooks/backend.sh ruff-format` | same | `ruff format --force-exclude` |
| `mypy` | `tools/hooks/backend.sh mypy` | `^backend/.*\.py$` | `pass_filenames: false`; runs `mypy app` in `backend/` (whole package, same as `make lint`) |
| `eslint` | `tools/hooks/frontend.sh eslint` | `^frontend/.*\.(ts\|tsx\|js\|jsx\|mjs)$` | `eslint --max-warnings=0 --fix` |
| `prettier` | `tools/hooks/frontend.sh prettier` | `^frontend/` | `prettier --write --ignore-unknown` |

  The eslint and prettier hooks exclude `^frontend/src/(api/schema\.d\.ts|routeTree\.gen\.ts)$` (generated files).
- `backend.sh`: if `backend/pyproject.toml` is absent, print `skip: backend not initialised` and exit 0. Otherwise run `uv sync --project backend --frozen --quiet` (into the cached venv) and then the tool through `uv run --project backend --frozen --no-sync`.
- `frontend.sh`: if `frontend/package-lock.json` is absent, skip and exit 0. Otherwise, if the lockfile's sha256 differs from `frontend/node_modules/.lock-sha`, run `npm ci --prefix frontend` and write the stamp. Then strip the `frontend/` prefix from the file arguments and run the tool from `frontend/` with `npx --no-install`.
- Result: on this ticket's clean tree the language hooks skip, and AC8 passes. Once S0-004 and S0-005 land, the hooks become active with no config change.

*`.gitleaks.toml`.* `[extend] useDefault = true`, plus an allowlist **by exact regex** (never by path) for the documented local-only values that S0-003 adds to `.env.example` (for example the QStash dev-server keys). Add the helper target `make secrets-scan` = `gitleaks git` over the full history (used by S0-001 AC13 and later in CI).

*`Makefile`.* GNU make. Recipes contain only `docker …`/`git …` commands, `@echo` lines, or `$(error …)`, with no pipes, `&&`, quotes or shell conditionals, so the same file works under Windows `cmd` and POSIX `sh`. `.DEFAULT_GOAL := help`. `help` is a hand-maintained block of `@echo` lines (portable; no awk). Every target is `.PHONY`. A target that isn't available yet uses `$(error <target> is not available yet: it arrives with S0-00X)`, which prints the message and exits non-zero without needing a shell.

| Target | Command | Available from |
|---|---|---|
| `help` | list targets | S0-002 |
| `hooks` | `git config core.hooksPath tools/git-hooks` then `docker compose build tools` | S0-002 |
| `hooks-run` | `docker compose run --rm tools pre-commit run --all-files` | S0-002 |
| `hooks-selftest` | `docker compose run --rm tools sh tools/hooks/selftest.sh` | S0-002 |
| `secrets-scan` | `docker compose run --rm tools gitleaks git --redact --config .gitleaks.toml` | S0-002 |
| `build` | `docker compose build` | S0-003 |
| `up` | `docker compose up -d` | S0-003 |
| `down` | `docker compose down` | S0-003 |
| `reset` | `docker compose down -v --remove-orphans` | S0-003 |
| `logs` | `docker compose logs -f --tail=200` | S0-003 |
| `smoke` | `docker compose run --rm --no-deps api python -m devtools.smoke` | S0-003 |
| `lock-api` | `docker run --rm -v "$(CURDIR)/backend:/srv/backend" -w /srv/backend ghcr.io/astral-sh/uv:<pinned>-python3.12-bookworm-slim uv lock` | S0-003 |
| `lock-web` | `docker run --rm -v "$(CURDIR)/frontend:/srv/frontend" -w /srv/frontend node:22-bookworm-slim npm install --package-lock-only` | S0-003 |
| `migrate` | `docker compose run --rm api alembic upgrade head` | S0-004 |
| `migration` | `docker compose run --rm api alembic revision --autogenerate -m "$(m)"` | S0-004 |
| `test` | `docker compose run --rm api pytest` | S0-004 |
| `lint` | `lint-api` + `lint-web` | S0-004 / S0-005 |
| `lint-api` | `docker compose run --rm api ruff check .`, `… ruff format --check .`, `… mypy app` | S0-004 |
| `lint-web` | `docker compose run --rm web npm run lint`, `… npm run typecheck`, `… npm run format:check` | S0-005 |
| `fmt` | `api ruff format .` + `api ruff check --fix .`; `web npm run format` | S0-004 / S0-005 |
| `test-web` | `docker compose run --rm web npm test` | S0-005 |
| `gen-api` | `docker compose run --rm web npm run gen:api` | S0-005 |
| `check-api` | `docker compose run --rm web npm run check:api` | S0-005 |
| `seed` | `docker compose run --rm api python -m app.seed` | S0-009 |
| `e2e` | `docker compose --profile e2e run --rm playwright` | S0-010 |

Each later ticket replaces its own `$(error …)` stubs.

*README command table (AC10).* The README's "Commands" section has one row per Makefile target (every target in `make help`), in the same order, with columns `make target` | what it does | plain command(s) | available from.
- **The plain command is the recipe verbatim.** Multi-step targets (`hooks`, `lint`, `lint-api`, `lint-web`, `fmt`, and later `ci`) list each command on its own line, in order. Run them one by one, stopping at the first failure.
- **Write commands so they run unchanged in bash, zsh and PowerShell:**
  - `$(CURDIR)` becomes `${PWD}` (for example `docker run --rm -v "${PWD}/backend:/srv/backend" …`);
  - make variables become placeholders (`migration m=…` becomes `docker compose run --rm api alembic revision --autogenerate -m "<message>"`);
  - `ARGS` becomes "append extra pytest/Playwright arguments".
- `help` has no command; its row says "this table".
- Targets that aren't available yet still show their final command, with "from S0-00X" in the last column.
- **Rule for every later ticket:** a PR that adds or changes a Makefile target updates its README row in the same PR. The PR template gets a checkbox for this, and selftest enforces it (below).

*Other files.*
- `.editorconfig`: `root = true`; `charset = utf-8`, `end_of_line = lf`, `insert_final_newline = true`, `trim_trailing_whitespace = true`, `indent_style = space`, `indent_size = 2`; `[*.py] indent_size = 4`; `[Makefile] indent_style = tab`; `[*.md] trim_trailing_whitespace = false`.
- `.gitignore`: already covers AC6. Add `*.egg-info/` and `backend/.venv/`.
- `.env.example`: for now only `COMPOSE_PROJECT_NAME=builders`, `HOST_UID=1000`, `HOST_GID=1000`, with comments. S0-003 extends it.
- `.github/pull_request_template.md`: ticket ID (`S?-???`, linked to `docs/tickets/…`), Conventional Commit title; checkboxes for: tests added/updated with every AC mapped, tenant isolation considered (new tables have an isolation test), mobile checked at 375 px (or N/A), API client regenerated if endpoints changed, migrations backward-compatible, no secrets or `.env` committed, Makefile target added or changed → README command row updated.
- `README.md`:
  - prerequisites: Docker Desktop (WSL2 backend on Windows) or Docker Engine, and git. GNU make is optional (Windows: `winget install ezwinports.make`); without it, use the Commands table (AC10);
  - first-run commands shown both ways: `make …` and the plain commands;
  - first run: `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`), `make hooks`, `make up`, `make migrate`, open http://localhost:5173;
  - the "Commands" table (AC10, above);
  - how the hooks run in a container (AC9), and that the first commit downloads hook environments (about 1–3 min, then cached);
  - links to `docs/constitution/*.md`, `CLAUDE.md` and `docs/decisions/`.
  - S0-003 adds the ports and time-check sections.

**Frontend (routes, screens, components, API calls):** none. The ESLint and Prettier configs arrive with S0-005 (the hooks skip until then).

**Security and tenancy:**
- gitleaks runs on every commit.
- `.env` and `.env.*` are ignored except `.env.example`.
- The tools container runs as the host UID, not root, so it doesn't leave root-owned files on Linux.
- No secrets live in `.env.example`; its local values are dummies.

**Tests to write (mapped to ACs):** `tools/hooks/selftest.sh` runs inside the `tools` container. It works in a throwaway `git init` repo under `/tmp` that gets copies of the hook configs, so the real repo is never touched. **The fake key is assembled at runtime** (for example `"AKIA""$(…16 uppercase chars…)"`, avoiding gitleaks' allowlisted `…EXAMPLE` keys), so the secret never exists in our tree or history. It prints PASS/FAIL per check and exits non-zero on any FAIL.

| AC | Check |
|---|---|
| AC1 | selftest asserts that the listed top-level paths exist |
| AC2 | review checklist (README content) |
| AC3 | `make help` output recorded; `make e2e` prints the "not available yet" message with a non-zero exit (recorded) |
| AC4 | selftest: staging a file with the runtime-built AWS-style key makes `pre-commit run --hook-stage pre-commit` fail on the `gitleaks` hook |
| AC5 | selftest: the commit-msg stage rejects `stuff` and accepts `feat: add x` |
| AC6 | selftest: `git check-ignore` matches `.env`, `frontend/node_modules/x`, `backend/__pycache__/x`, `frontend/dist/x`, `.vercel/x`, and does **not** match `.env.example` |
| AC7 | the template file exists (review) |
| AC8 | `make hooks-run` exits 0 on the clean tree |
| AC9 | selftest and `hooks-run` run with no host Python or Node; README section |
| AC10 | selftest, with no `make` needed: it extracts target names from the `Makefile` with `grep -E '^[a-z][a-z0-9-]*:'`. It fails if any target is missing from the `make help` echo lines or has no README row starting with `` | `make <target>` | ``, or if the README lists a target that doesn't exist. Manual check on a machine without `make` (Windows PowerShell): run the plain commands for `hooks`, `hooks-run`, `hooks-selftest` and `secrets-scan` (the targets available in this ticket) and get the same exit codes as the `make` versions (recorded). Reviewer spot-checks that each README command matches its recipe |

**Risks / open questions:**
- **Windows has no `make` by default.** Resolved by AC10: the Makefile is a convenience, and the README command table is the source for make-less use. The remaining risk is the table drifting from the Makefile; the selftest catches missing or stale target names, and the PR checkbox plus review cover command text.
- Each commit pays a container start (about 2–4 s). The first run needs network access (hook repos, `uv sync`, `npm ci`).
- Partial and `-a` commits depend on the `GIT_INDEX_FILE` rewrite in the shim. Selftest should cover `git commit -a` once.
- GUI git clients must have `docker` on their PATH.

**Work split and order:** 1) backend-dev (owns the infra files): everything in this ticket, including README, `.editorconfig`, `tools/` and the PR template. 2) frontend-dev: nothing.

---

## Build notes
*(backend-dev / frontend-dev)*

**Files added:** `README.md`, `Makefile`, `.editorconfig`, `.env.example`, `.pre-commit-config.yaml`, `.gitleaks.toml`, `docker-compose.yml` (only the `tools` service, profile `tools`), `backend/.gitkeep`, `frontend/.gitkeep`, `api/.gitkeep`, `tools/Dockerfile`, `tools/git-hooks/{pre-commit,commit-msg}`, `tools/hooks/{backend.sh,frontend.sh,selftest.sh}` (all executable in the git index), `.github/pull_request_template.md`. `.gitignore` extended with `*.egg-info/` and `backend/.venv/`.

**Pins:** uv 0.13.14, gitleaks v8.30.1, node 22.24.0-bookworm-slim, python 3.12-slim-bookworm, pre-commit 4.7.0, pre-commit-hooks v6.0.0, conventional-pre-commit v4.5.0.

**Deviations:**
1. Local hook entries are `sh tools/hooks/<script>.sh <mode>` rather than a bare script path, so they work even when the bind mount drops the executable bit (Windows).
2. `make help` lines have no parentheses (`(from S0-003)` became `- from S0-003`). Unquoted parentheses are a syntax error in the POSIX shell that make uses. Verified with GNU make 4.4.1 in an alpine container, because the host has no `make`.
3. Running `pre-commit run --all-files` on the existing tree auto-fixed pure whitespace (trailing spaces on blank lines) in `docs/tickets/S0-007`, `S0-008`, `S0-011` (and CRLF to LF in the working copy of some docs, no content change). I kept these fixes, since AC8 requires a clean-tree pass.
4. `Dockerfile` also creates `/repo/frontend` (and `/repo`) so the `node_modules` volume mountpoint exists. The empty named volume at `frontend/node_modules` also creates an (ignored) empty `frontend/node_modules/` folder in the working tree.
5. The real `core.hooksPath` was NOT set in this clone (the auto-mode permission check denied the real-commit attempt). The shims were proven by `selftest.sh`, which runs the shim's `GIT_INDEX_FILE` rewrite line with a real `git commit -a` in a throwaway repo. Run `git config core.hooksPath tools/git-hooks` (or `make hooks`) to enable hooks here.

**Review round 1 fixes:** B1 `require_serial: true` on eslint, prettier, ruff-check, ruff-format (selftest now asserts it). A1 README note for Git Bash (`MSYS_NO_PATHCONV=1` and `$(pwd -W)`, or PowerShell) and the "run unchanged" claim narrowed. A4 both shims print "Docker is required for git hooks: start Docker Desktop" and exit 1 when docker is missing or the daemon is down (selftest strips that guard line when it reuses the shim in-container); README documents it.

**For later tickets:** S0-003 must add its allowlist regexes to `.gitleaks.toml`, extend `.env.example`, add services to `docker-compose.yml`, and replace its `$(error ...)` stubs in the `Makefile` (README rows already exist). `tools/` is not yet in any doc besides CLAUDE.md, which already lists it.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Host has no `make`; `make` itself was exercised in an `alpine` container (GNU Make 4.4.1) mounting the repo. Hook and selftest commands ran in the `tools` container with no host Python or Node.

| AC | Test / command | Result |
|---|---|---|
| AC1 | `docker compose run --rm tools sh tools/hooks/selftest.sh` (8 existence checks) | PASS |
| AC2 | Review of `README.md`: Docker and git only, first-run table, links to constitution, CLAUDE.md, decisions | Done (review) |
| AC3 | `make help` in alpine lists all 25 targets; `make e2e` prints `e2e is not available yet: it arrives with S0-010.` exit=2; `make lint` same, exit=2 | PASS |
| AC4 | selftest: staged runtime-built AKIA key fails the `gitleaks` hook; clean file passes; `git commit -a` with the shim's index rewrite rejects the key and accepts a clean change | PASS (4 checks) |
| AC5 | selftest: commit-msg stage rejects `stuff`, accepts `feat: add x` | PASS (2 checks) |
| AC6 | selftest: `git check-ignore` matches `.env`, `frontend/node_modules/x`, `backend/__pycache__/x`, `frontend/dist/x`, `.vercel/x`; not `.env.example`; no AKIA key in `.env.example` | PASS (7 checks) |
| AC7 | `.github/pull_request_template.md` exists with ticket ID, tests, tenant isolation, 375 px, plus the extra boxes | Done (review) |
| AC8 | `docker compose run --rm tools pre-commit run --all-files` | exit 0 (first run auto-fixed whitespace, see Deviation 3; second run clean) |
| AC9 | All of the above ran in the `tools` container; README "Git hooks" section | PASS |
| AC10 | selftest: every Makefile target is in the `make help` echo lines and has a README `` | `make <t>` | `` row, and no stale README targets (72 checks); plain commands `docker compose build tools`, `... pre-commit run --all-files`, `... sh tools/hooks/selftest.sh`, `... gitleaks git --redact --config .gitleaks.toml` all exit 0 | PASS |

Selftest total after review round 1: 100 PASS, 0 FAIL (adds 4 serial checks), `pre-commit run --all-files` exit 0, shim with docker off PATH prints the Docker message and exits 1.

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-11): CHANGES REQUESTED.** See [docs/reviews/S0-002-review-1.md](../reviews/S0-002-review-1.md). 1 blocking, 8 advisory.
- B1: the `eslint`/`prettier` hooks lack `require_serial: true`, so pre-commit runs `frontend.sh` in parallel batches. That gives up to N concurrent `npm ci` runs into the same `node_modules`, verified as 11 parallel runs, and it will break once S0-005 lands. Also set it on the `ruff-*` hooks (concurrent `uv sync`).
- Everything else holds. The host shims were verified on Windows/Git Bash in a throwaway repo: staged, `commit -a`, pathspec and partial-staging commits; commit-msg rejects `stuff` and accepts `feat: add x`; the hooks fail closed without Docker. No secrets, and no gitleaks allowlist. Advisory items: Git Bash path rewriting in the S0-003 `lock-*` README commands, `git worktree` incompatibility, a selftest blind spot at the Docker boundary, a friendlier no-Docker message, `make help` alignment, digest pinning.

**Round 2 (2026-12-11): APPROVE.** See [docs/reviews/S0-002-review-2.md](../reviews/S0-002-review-2.md). 0 blocking, 2 new advisory.
- B1, A1 and A4 are fixed and verified. I mutation-tested the `require_serial` selftest asserts, re-ran the host shims in a throwaway repo, and checked the Docker guard both with Docker missing from PATH and with the daemon unreachable.
- A2, A3, A5, A6 and A7 remain advisory. The new advisories: the selftest's `grep -A8` window is fragile (A9), and `docker info` adds a little latency to each hook (A10).
