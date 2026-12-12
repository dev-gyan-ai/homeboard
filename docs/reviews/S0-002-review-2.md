# Review: S0-002, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-002-repo-and-tooling`, staged changes on top of `main` @ `b10b1e5` (not yet committed) |
| Reviewed | 2026-12-11 |
| Checks run | `docker compose run --rm -T tools sh tools/hooks/selftest.sh` → 100 PASS, all checks passed. `gitleaks git --pre-commit --staged` → no leaks. **Mutation test of the new selftest asserts:** deleting each of the 4 `require_serial: true` lines one at a time makes exactly the matching `serial: <id>` check FAIL. **Host shims, re-run** in a fresh throwaway repo built from the staged tree (own `git init`, `core.hooksPath` set only there; scratch volumes removed afterwards): staged fake key → rc=1; `git commit -a` with the key → rc=1; message `stuff` → rc=1; `feat: add x` → rc=0; `docker` removed from PATH → `Docker is required for git hooks: start Docker Desktop`, rc=1; daemon unreachable (`DOCKER_HOST=tcp://127.0.0.1:1`) → same message, rc=1. **A1 workaround:** `MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W)/backend:/srv/backend:ro" -w /srv/backend alpine ls -a` works from Git Bash. |

## Round-1 findings: status
| # | Status | Notes |
|---|---|---|
| B1 | Fixed | `.pre-commit-config.yaml:37,43,55,62`: `require_serial: true` on `ruff-check`, `ruff-format`, `eslint` and `prettier`. `mypy` still runs once (`pass_filenames: false`). The selftest asserts it, and the asserts fail under mutation. |
| A1 | Fixed | `README.md:64`: Git Bash note (`MSYS_NO_PATHCONV=1` plus `$(pwd -W)`, or use PowerShell). I checked that the workaround works. S0-003 should keep this note when it implements `lock-api` and `lock-web`. |
| A4 | Fixed | `tools/git-hooks/pre-commit:2`, `tools/git-hooks/commit-msg:2`: guard with `command -v docker` and `docker info`. Both the missing binary and the unreachable daemon print a clear message and reject the commit. The README "Git hooks" section documents this (`README.md:72`). |
| A2, A3, A5, A6, A7 | Open (advisory) | Not addressed. They remain non-blocking; see round 1. |
| A8 | No action needed | |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A9 | `tools/hooks/selftest.sh` (the `serial:` loop) | `grep -A8` looks at a fixed 8-line window after `- id: <id>`. It works today and catches each deletion, but a future hook block shorter than 8 lines could let the next hook's `require_serial` satisfy the check. A sturdier option is to parse the YAML in Python, since `pre-commit`'s own Python is in the image (for example `python -c 'import yaml…'` with pre-commit's venv), or to cap the window at the next `- id:`. |
| A10 | `tools/git-hooks/pre-commit:2`, `commit-msg:2` | `docker info` adds a daemon round-trip to each hook, two per commit. That's acceptable. Consider `docker version --format '{{.Server.Version}}'`, which is lighter, if commit latency is noticeable. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | selftest |
| AC2 | review | unchanged from round 1; the Git Bash note was added |
| AC3 | yes (recorded) | Makefile unchanged since round 1 |
| AC4 | yes | selftest plus host re-run (staged and `-a`) |
| AC5 | yes | selftest plus host re-run |
| AC6 | yes | selftest |
| AC7 | review | unchanged |
| AC8 | yes | orchestrator re-run `pre-commit run --all-files` → exit 0 |
| AC9 | yes | container-only tooling; the shims need only `sh` and `docker`, and now fail with a clear message without Docker |
| AC10 | yes | selftest parity checks; the Git Bash caveat is now documented |

No regressions found: the changed files are limited to the two shims, `.pre-commit-config.yaml`, `selftest.sh`, `README.md`, and the staged round-1 review file.
