# 0002: Packaging the FastAPI function on Vercel (dependencies from an exported requirements file)

| Field | Value |
|---|---|
| Status | accepted |
| Date | 2026-12-11 (proposed and accepted) |
| Author | cto-architect |
| Related tickets | S0-011 (Vercel deployment); S0-003/S0-004 (uv lockfile, `api/index.py`) |

## Context
`tech-stack.md` §3 says "Dependencies: **uv**. Lockfile committed; Vercel installs from it", and §3/§7 put the Vercel entry point at `api/index.py`, routed by `vercel.json` rewrites. S0-004 put the Python project (`pyproject.toml`, `uv.lock`) in `backend/`.

How Vercel actually finds Python dependencies (checked against the current Vercel docs and the `@vercel/python` builder source, Dec 2026):
- For a function file, the builder looks for a manifest in the **entry point's directory and then each parent directory up to the repo root**. It never looks at sibling directories. Within a directory the order is `pyproject.toml` (+ `uv.lock`), `Pipfile.lock`, `Pipfile`, then `requirements*.txt`.
- So for `api/index.py` it checks `api/` and then the repo root. It **never finds `backend/pyproject.toml` or `backend/uv.lock`**.
- When it syncs a `pyproject.toml` project, the builder doesn't filter dependency groups. uv's default (`default-groups = ["dev"]`) would put pytest, mypy and ruff into the function bundle.
- Vercel's newer **Services** model (`"services": {...}` in `vercel.json`, a service root per subdirectory) solves monorepos natively. But it is **Beta**, it replaces the `api/index.py` + rewrite model in the tech stack, and the build/runtime keys move into each service.

## Options considered
1. **Commit `api/requirements.txt`, exported from `backend/uv.lock`** (`uv export --frozen --no-default-groups --no-emit-project --no-hashes`). Add a `make export-reqs` target, a pre-commit hook and a CI drift check (`make check-reqs`). Pros: works with the documented `/api` model and keeps `api/index.py` exactly as S0-004 designed it. The lockfile stays the single source of truth, the bundle gets runtime dependencies only, and there are no beta features. Cons: one generated file to keep in sync (enforced by CI).
2. **Move `pyproject.toml`/`uv.lock` to the repo root, or add a root uv workspace.** Pros: Vercel reads uv.lock directly. Cons: this changes the S0-002/3/4 layout, the Dockerfile build context and the hook scripts. It also needs `[tool.uv] default-groups = []` to keep dev tools out of the bundle, and it mixes the backend into the repo root.
3. **Vercel Services (Beta)** with `backend/` as the service root. Pros: native monorepo support, and Vercel's own Vite + FastAPI example uses it. Cons: Beta status, a different routing and config model from the tech stack, and less community knowledge of how cron, Deployment Checks and the Neon integration interact with it. Worth revisiting once it is GA.

## Decision
Use option 1. Vercel installs the function's dependencies from `api/requirements.txt`, which is generated from `backend/uv.lock` and checked for drift in CI. The `api/.python-version` file pins Python 3.12. `api/index.py` and the `vercel.json` rewrites stay as the tech stack describes. Revisit option 3 when Services is generally available.

## Consequences
- The lockfile is still the only place where versions are decided. `api/requirements.txt` is a build artifact that we commit, and nobody edits it by hand.
- `make lock-api` must be followed by `make export-reqs` (the hook and CI catch it if not).
- The function bundle contains runtime dependencies only: no `dev` or `migrate` groups.
- `tech-stack.md` §3, Dependencies row, once accepted: "uv. Lockfile committed; Vercel installs from `api/requirements.txt`, exported from the lockfile and drift-checked in CI (DR-0002)."
