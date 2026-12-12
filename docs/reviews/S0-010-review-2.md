# Review: S0-010, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-010-tenant-isolation-harness-and-ci` @ `d09a852` (draft PR #8), plus the uncommitted "CI evidence" block in the ticket |
| Reviewed | 2026-12-12 |
| Checks run | Worktree, compose project `hb-s0010`: `docker compose run --rm api pytest` → **425 passed** (71 s). `ruff check .` and `ruff format --check .` clean; `mypy app` (44 files) and `mypy --explicit-package-bases -p tests.tenancy` (8 files) clean. `playwright npm run typecheck` (the new `lint-e2e`) clean. `web npm test` → **144 passed / 21 files** (8.2 s); `web npm run typecheck` and `lint` clean. The rate-limit reset line from `make e2e` (1 `rl:local:*` key → 0, exit 0) followed by `docker compose --profile e2e run --rm playwright` → **2 passed** (desktop and mobile). A route-discovery probe script ran in the `api` container (below). `gh`: PR #8 on `d09a852` is run **49010424563**, with all 7 checks green (wall time 2 min 32 s). I also checked runs 49007617855, 49006799528 and 49007574206, and downloaded the 49007617855 artifacts. |

Scope: full review, round 2. I read the round-1 fix diff (`git diff 196d14a d09a852`) and the uncommitted ticket evidence, and I re-checked the AC evidence against `gh`.

## Round-1 findings: status
| # | Status | Verified how |
|---|---|---|
| B1 route discovery fails open | **Fixed** | See the next section. |
| A1 duplicate table classification | Fixed | `tests/test_table_registry.py` now keeps only the audit-log and membership rules. The three classification tests were removed, and the docstring points at `tests/tenancy/registry.py`. CONTRIBUTING names one registry. |
| A2 loose e2e assertion | Fixed | `signup-create-org.spec.ts:19-23` checks the URL is `/`, the `Home` heading, and exact-text company and `Owner` (one membership, so there is no switcher button). It passed locally (2/2) and in CI. |
| A3 Chromium-only host rewrite | Fixed | `docker-compose.yml` gives `web` the network alias `web-e2e`, and `E2E_BASE_URL` is `http://web-e2e:5173`. The playwright config has no `--host-resolver-rules` and no URL rewrite. `"web"` was dropped from `allowedHosts`. |
| A4 CI type-check gaps | Fixed | `lint-api` adds `mypy -p tests.tenancy`. The new `lint-e2e` (`tsc --noEmit` in the playwright image, `--no-deps`) runs in the `e2e` job and in `make ci`. Both are clean locally and in CI. |
| A5 only the test-env app scanned | Fixed | `test_every_route_registered` checks the union of `create_app(...)` for every `APP_ENV` literal, which `get_args` reads from `Settings`, so a new env is picked up automatically. `test_route_scan_covers_every_env` pins the 5 envs and shows the local-only smoke routes are present in `local` and absent in `production`. The 2 dev smoke routes are registered as global. `app/main.py` has no other conditional mounts. |
| A6 index/FK checks read model metadata | Open (advisory, carried) | Not addressed; still advisory. |
| A7 cache exported from every job | Fixed | The new `cache-export` input: `api` is exported by `test-api`, `web` by `test-web`, `playwright` by `e2e` and `tools` by `secrets-scan`. Each target is exported once per run, and every job still reads the cache. |
| A8 comment grammar | Fixed | `registry.py:79-80`. |
| A9 ticket sections and status | Fixed | Status is `in-review`. The Review section now holds only the review entries. |

## B1 verification (route discovery fails closed)
- `harness.py:256` `_walk_routes` walks `iter_route_contexts` and recurses into `Mount`. Each kind of route is reported:
  - each `Mount`, and every API or raw route inside it, with its full served path;
  - `Host`;
  - `WebSocketRoute` and `APIWebSocketRoute`;
  - raw `Route`;
  - any unknown route type.
- `unsupported_routes` (`:308`) also reports FastAPI's low-priority `frontend(...)` routes. These live outside `app.routes`. They are reached through the private `_iter_low_priority_routes` (`:317`). If FastAPI renames that hook, `test_route_registry_flags_frontend_routes` fails, so the check doesn't fail open silently.
- `check_route_registry` (`:330`) turns each unsupported entry into a problem. The test asserts `problems == []`, so the build goes red.
- **Docs exemption** (`:241-253`): the route must be exactly a Starlette `Route`, its full path must be in `FRAMEWORK_ROUTES`, **and** its endpoint must be defined in `fastapi.applications`. `test_framework_docs_routes_are_the_only_exemption` shows that an app route at `/docs` is still reported, and `test_shipped_app_docs_routes_are_not_reported` shows the shipped test-env app reports nothing. The only way past it is to deliberately reassign an endpoint's `__module__` (my probe confirmed that works). That takes intent, not an accident, so it isn't a finding. Docs moved to a non-default path are reported, which is the fail-closed direction.
- **Self-tests:** `test_harness_selftest.py:534-660` covers:
  - a mounted FastAPI sub-app, with its inner API and raw routes;
  - an opaque ASGI mount;
  - raw routes at the top level and inside an included router;
  - WebSockets at the top level and in a router;
  - frontend routes at the top level and in a router;
  - the docs exemption and the impostor;
  - the multi-app union (an env-only route isn't stale, and if it is unregistered it is reported).
- **My probe** (in the `api` container), beyond the self-tests, covered `APIRouter.mount(...)` of a Starlette `Router`, a `Mount` nested in a `Mount` holding a FastAPI app with an API route, `app.host(...)` and a `Route` appended straight to `app.router.routes`. All were reported, and `app_routes` correctly returned no API routes for them.

## Other changes verified
- **`make e2e` rate-limit reset** (`Makefile:127-129`): keys are `{prefix}:{app_env}:...` (`app/core/ratelimit.py:3,38`), the default prefix is `rl` (`config.py:56`), and the compose app runs as `local`, so `rl:local:*` is the right pattern. `xargs -r` skips `DEL` when there are no keys. Only the local dev stack's counters are cleared; the limits are unchanged, and pytest uses its own prefixes. The step works in CI: the `e2e` job is green on `d09a852`, and `redis` starts through `api → redis-http → redis`.
- **Frontend test stability** (`frontend/vite.config.ts`): `autoCodeSplitting: mode !== "test"` turns lazy route chunks off only under Vitest (mode `test`). `vite dev` and `vite build` keep code splitting. `testTimeout: 15_000` only raises the per-test ceiling, and testing-library's 1 s `findBy`/`waitFor` timeout is unchanged, so slow UI still fails. Assertions aren't weakened. The suite passes (144/144).

## CI evidence check (against `gh`)
| AC | Claim in ticket | What `gh` shows | Accepted? |
|---|---|---|---|
| AC7 | Throwaway PR #9 (run 49007617855): the PR shows failing checks | PR #9 is `CLOSED` and unmerged. Run conclusion is `failure`: `tenant-isolation`, `test-api` and `lint` failed, and the other 4 passed. | Yes. The branch-protection gap (a private repo without Pro/Team) is a **human decision**: acknowledge it or upgrade. It is not a code finding. |
| AC10 | Each failing job ran on its own and showed its own reason | `tenant-isolation` log: `IsolationViolation: membership-update-service: A's context reached B's record …`. `test-api` log: `FAILED tests/test_throwaway_broken.py::test_deliberately_broken - assert 1 == 2`, plus 2 S0-007 org tests. The jobs have no `needs:`. | Yes. This variant differs from the planned one (see A2 below), but it meets the AC text. |
| AC8 artifacts | 3 artifacts on failure | `tenant-isolation-49007617855-1` holds `compose.log` and `backend/.ci-artifacts/junit-isolation.xml`. `test-api-…` holds `compose.log` and `junit-core.xml`. `lint-…` is also present. | Yes |
| AC8 timings | Cold 49006799528 2 min 57 s; warm 49007574206 3 min 51 s | The times match `createdAt`/`updatedAt`. But in 49006799528, **`e2e` failed after 30 s at image build** (`"/package.json": not found`, because `e2e/` wasn't committed at `30ed8cf`). See A1. | Yes on substance. Every run is far under 15 min, including run 49007574206, where the playwright image had never been cached before. The cold label is inaccurate (A1). |
| AC5/AC6 | Run 49007574206, all green | Confirmed. The latest head `d09a852` is run 49010424563, also all 7 green. | Yes |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `docs/tickets/S0-010-tenant-isolation-harness-and-ci.md:383` | The "cold run 49006799528: 2 min 57 s" figure leaves out the `e2e` job, the slowest one: it failed after 30 s building the playwright image because `e2e/package.json` didn't exist yet at `30ed8cf`. Reword it accurately. For example: "first run, api/web/tools cold, 2 min 57 s (e2e not yet buildable); first playwright image build in 49007574206, e2e job 3 min 47 s, run 3 min 51 s; latest head 49010424563, 2 min 32 s". Every figure is far under 15 min, so AC8 is met either way. |
| A2 | same block, AC10 bullet | The design's AC10 proof was "`test-api` red while `tenant-isolation` runs **and passes**". The throwaway PR broke both on purpose, so each job showed its own reason instead. That meets the AC text, and the jobs have no `needs:`, but add a sentence saying the variant was deliberate so a later reader doesn't think a step was skipped. |
| A3 | ticket file | The "CI evidence" block is uncommitted in the worktree. Commit it to the PR branch before merging. |
| A4 | `backend/tests/tenancy/harness.py:141-156` | Carried from round 1 (A6): the FK and organization-led index checks read model metadata rather than the migrated schema. Not urgent while models and migrations are autogenerated together. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `tenant_world` and `TenantWorld.call`, unchanged since round 1 |
| AC2 | yes | Tables as in round 1. Routes: API routes across every `APP_ENV`, and non-API routes (mounts, raw, WebSocket, host, frontend) reported with self-tests. B1 is closed |
| AC3 | yes | `test_isolation.py`, unchanged |
| AC4 | yes | `test_harness_selftest.py`, plus the throwaway PR #9 real-code leak caught in CI |
| AC5 | yes | Run 49010424563 on `d09a852`: all 7 jobs green. The new test and e2e code is now type-checked in CI |
| AC6 | yes | Tightened spec: 2/2 locally, green in CI |
| AC7 | yes (evidence) | PR #9 shows failing checks. The branch protection that can't be enforced is a human decision |
| AC8 | yes (evidence) | Artifacts verified by download. Timings are far under 15 min, but the cold label needs a fix (A1) |
| AC9 | yes | Unchanged; `secrets-scan` green |
| AC10 | yes (evidence) | Separate job, no `needs:`, its own failure reason visible in run 49007617855 |
