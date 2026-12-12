# Review: S0-010, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S0-010-tenant-isolation-harness-and-ci` @ `196d14a` (draft PR #8) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest tests/tenancy` → 63 passed (6.4 s). `docker compose --profile e2e run --rm playwright` → 2 passed (desktop and mobile). Route-discovery probe script run in the `api` container (FastAPI 0.168.0, see B1). `gh api repos/<action>/git/ref/tags/<tag>` for all 4 pinned actions → every SHA matches its tag. PR #8 run 49007574206: `lint`, `test-api`, `tenant-isolation`, `test-web`, `check-api`, `secrets-scan` green; `e2e` green too (3m47s): all 7 jobs pass. |

Scope: full review (tenancy harness and CI). I read the whole diff (`git diff main...HEAD`), the ticket, and the S0-007 services and routers the registry points at.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/tests/tenancy/harness.py:245-248` (`app_routes`) | Route discovery skips every route that isn't an `APIRoute` (`if not isinstance(original, APIRoute): continue`). Mounted sub-apps, raw Starlette routes (`app.add_route`, `Route`) and WebSocket routes are dropped without any message, so AC2 ("discovers every route in the app") fails open. I checked this in the `api` container: on an app with one `APIRouter` route, a mounted sub-app whose route uses `CurrentTenant` (`app.mount("/api/v2", sub)`), a raw `app.add_route("/api/raw/{id}", ...)` and an `@app.websocket("/api/ws")`, `app_routes()` returned only `['GET /api/ok']`. `check_route_registry` would pass with all three unregistered. | A later ticket adds a Stripe or QStash webhook as a raw Starlette route (common, because it needs the raw body for signature checks), a realtime WebSocket, or a mounted sub-app. None of them appear in the scan, so `test_every_route_registered` stays green. Nobody has to classify the route as tenant or global, and nothing prompts an isolation test for it. That is exactly the "forgot to register" case this ticket exists to make a red build. | Make discovery fail closed. In `app_routes` (or a companion check called by `check_route_registry`), walk `iter_route_contexts(app.routes)` and also check each top-level and nested entry. Report any route that isn't an `APIRoute` (`Mount`, `Route`, `WebSocketRoute`/`APIWebSocketRoute`, `Host`) unless its path is on a short explicit allowlist of framework routes (`/openapi.json`, `/docs`, `/docs/oauth2-redirect`; all mounted only when `app_env in ("local","test")`, `app/main.py:28`). Add self-tests in `test_harness_selftest.py`: an unregistered `Mount`, an `add_route` route and a WebSocket route each produce a violation, and the shipped app's docs routes don't. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/tests/test_table_registry.py:8-24` vs `backend/tests/tenancy/registry.py:131-138`, `.github/CONTRIBUTING.md:23-28` | Tables are now classified in two places. A new table must be added to both registries, or `test-api` fails on `test_every_table_is_classified`. CONTRIBUTING mentions only `tests/tenancy/registry.py` and only the `tenant-isolation` job, so the next developer gets a confusing red `test-api`. The file's own docstring says it was a stopgap "until S0-010's registry exists". Suggest deleting the classification tests (`test_every_table_is_classified`, `test_global_tables_have_no_organization_column`, `test_tenant_tables_have_a_non_null_organization_column`), which the new harness covers more strictly, and keeping the audit-specific ones (append-only, the `(organization_id, created_at)` index). Deviation 6 left this decision to the reviewer, and this is my recommendation. |
| A2 | `e2e/tests/signup-create-org.spec.ts:19-20` | The final assertions are loose. `getByText(company).first()` and `getByText("Owner").first()` (substring, case-insensitive) don't prove AC6's "see the **dashboard**". The test would still pass if the redirect went somewhere else that renders the org switcher, and "Owner" would also match a future "E2E Owner" user-name display. Suggest `await expect(page).toHaveURL("/")`, `getByRole("heading", { name: "Home" })` (`routes/_builder/index.tsx:11`), and `getByRole("button", { name: \`Switch company. Current: ${company}, Owner\` })` (`OrgSwitcher.tsx:53`). That is one role selector that checks both the company name and the role. |
| A3 | `e2e/playwright.config.ts:3-9,22`, `frontend/vite.config.ts:16` | The `web-e2e` workaround uses `--host-resolver-rules`, which is Chromium-only. If a WebKit or Firefox project is added later, the run breaks, and the URL rewriting hides the real host. A compose network alias is cleaner: under `web`, add `networks: { default: { aliases: [web-e2e] } }`, set `E2E_BASE_URL: http://web-e2e:5173` on the `playwright` service, and drop the rewrite and launch flag from the config. That leaves one source of truth (compose) and works for every browser engine. Keep `web-e2e` in `allowedHosts`, and you can then drop `"web"` from it if nothing else browses by that name. |
| A4 | `Makefile:94`, `Makefile:96-99` | CI lint doesn't cover the new code. `mypy app` doesn't check `tests/tenancy` (the build notes ran `mypy -p tests.tenancy` by hand), and `e2e/` TypeScript (`tsc --noEmit`) runs in no job. A harness typing regression or a broken spec type would only surface at run time. Suggest adding `mypy --explicit-package-bases -p tests.tenancy` to `lint-api` and `docker compose --profile e2e run --rm playwright npm run typecheck` to the `e2e` job (or to `lint`, which would then need the playwright bake target). |
| A5 | `backend/tests/tenancy/test_registry_coverage.py:40-44`, `backend/app/main.py:48-49` | Only the `test`-env app is scanned. Routers mounted conditionally (today `dev_router`, local only) are never classified. If a later ticket mounts something only when `app_env == "production"` (or only outside `test`), it escapes the registry. Suggest parametrizing `test_every_route_registered` over `create_app(settings.model_copy(update={"app_env": env}))` for every env value, and registering the two dev smoke routes as global ("local only, never mounted in deployed envs"). |
| A6 | `backend/tests/tenancy/harness.py:141-156` | The FK and `organization_id`-led index checks read the **model** metadata, not the live schema. A migration that omits the index while the model declares `index=True` would pass. Unless an alembic drift check already catches this (S0-004), consider reading `pg_indexes`/`pg_constraint` for tenant tables. |
| A7 | `.github/actions/setup-stack/action.yml:244-257` | Every job exports `cache-to ... mode=max` for the same scope (`api` is built in 5 jobs, `web` in 4), so each run uploads the same layers several times in parallel and adds export time to every job. Consider exporting only from one job per target, or only on `push` to `main` (PRs can still read main's cache). Not needed to meet AC8 if the measured times are fine. |
| A8 | `backend/tests/tenancy/registry.py:79-81` | Comment grammar: "S0-007's `require_permission` is and `BuilderTenant` ... are built on". |
| A9 | `docs/tickets/S0-010-tenant-isolation-harness-and-ci.md:348-354` | frontend-dev's step-4 build notes and test evidence were written under **Review**. Move them to Build notes and Test evidence. Status is still `in-progress`; it should be `in-review` while this review is open. |

## Things verified as sound (no finding)
- **Isolation assertions (AC3):**
  - Each op has a positive control on A's own record, so a "blind" service can't pass vacuously.
  - The row snapshot uses raw SQL, independent of module code, so it catches write-then-404 ("sneaky").
  - 403 is rejected, and only 404 with the `not_found` envelope passes.
  - The 404 body and list text are searched for every B UUID (org, owner, all records).
- **Service and API coverage:** both layers are exercised for what exists today: organization get/list at the service layer and `GET /organizations/current` through `X-Organization-Id` at the API layer, plus membership update/delete at the service layer.
- **Registry claims:** `role_permissions` really has no read path besides `resolve_membership`, which joins on the membership's org (`orgs/service.py:98-127`), and `tests/orgs/test_tenant_isolation.py::test_role_permissions_isolated` exists. `audit_log` has no read path yet, and its `nullable_reason` is documented.
- **AC4 self-test:** this is a real proof. The throwaway `_isolation_probe` table lives in the rolled-back transaction on a separate `MetaData`. `scoped` passes at both layers. `leaky` is caught at both layers for all four ops, and `test_leaky_update_really_changed_b_row` shows the reported leak is real. `blind`, `forbidden` and `sneaky` are caught. The header-selected root works with both a scoped and a leaky selector. The real-code break-it run (unscoped `_load_member_for_update` → 2 failures) is recorded.
- **Table discovery fails closed:**
  - The test DB is built by `alembic upgrade head` (`tests/conftest.py:70`), so migration-only tables are seen.
  - `test_scan_is_not_vacuous` asserts that the four tenant tables and two known routes are discovered.
  - A missing `iter_route_contexts` would raise `ImportError`, which is fail closed.
- **Nested-router discovery:** the deviation to `iter_route_contexts` is justified. A flat `app.routes` scan sees only `_IncludedRouter`, as I confirmed in the probe.
- **CI basics:**
  - `permissions: contents: read`, `pull_request` (not `_target`) and `persist-credentials: false`.
  - No `secrets.` references; inputs reach the shell through `env`, not by interpolation.
  - All four actions are pinned to full SHAs that match their version tags.
  - No path filters, and `tenant-isolation` is its own job (AC10).
- **CI jobs:**
  - Every job except `secrets-scan` uploads `compose.log` and junit or Playwright output on failure, with `include-hidden-files` and 7-day retention. gitleaks prints to the job log, so this is fine.
  - gitleaks runs over full history with `--redact`.
  - Jobs call the same `make` targets as a developer box.
- **E2E spec:** role and label selectors, and unique per-project and per-worker email and company name. The image tag and the `@playwright/test` version are both pinned to 1.66.0.

## Evidence still owed (not blocking this round)
I'll accept these for AC5/AC7/AC8/AC10 in round 2:
- **AC5/AC6:** satisfied by run 49007574206 (all 7 jobs green); record the link in Test evidence.
- **AC7:** a throwaway PR (closed afterwards) with a deliberately failing assertion, showing a red required check. Record the PR link plus `gh pr checks <n>` output in Test evidence. Branch protection is documented in CONTRIBUTING; on a private repo without GitHub Pro/Team it can't be enforced. The human needs to acknowledge that as a known gap (or upgrade).
- **AC10:** in the same throwaway PR, break `tests/test_health.py` and show `test-api` red while `tenant-isolation` runs and is green in the same run (run link).
- **AC8:** a cold time (first run, or after deleting the gha cache entries) and a warm time, as total wall time from `gh run view --json createdAt,updatedAt`, both under 15 minutes. Also the artifact list of one failed run (for example the AC7 run, via `gh api repos/:owner/:repo/actions/runs/<id>/artifacts`) showing `compose.log` plus junit or Playwright files.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `tenant_world` fixture; `TenantWorld.call` tested by `test_world_call_is_a_against_b` and the probe-world variant |
| AC2 | partial | Tables: yes (models plus live DB, org-column, FK, index, nullable, stale and duplicate entries). Routes: `APIRoute`s only. Non-API routes are silently skipped (**B1**) |
| AC3 | yes | `test_isolation.py`: organization get/list (service) and get (API, header-selected), membership update/delete (service). Role permissions and audit log have no access path, with reasons checked |
| AC4 | yes | `test_harness_selftest.py` (permanent) plus the recorded real-code break-it run |
| AC5 | yes | All 7 jobs green on PR #8 (run 49007574206). New test and e2e code isn't type-checked in CI (A4) |
| AC6 | yes (weak assertion) | Passes locally (2/2) and in CI; tighten the dashboard assertion (A2) |
| AC7 | pending evidence | CONTRIBUTING documents the settings; throwaway-PR evidence owed |
| AC8 | partial | gha layer cache and failure artifacts are configured; timings and the artifact list are owed |
| AC9 | yes | No `secrets.` in `ci.yml`; `secrets-scan` job green |
| AC10 | yes (structure) | Separate `tenant-isolation` job; throwaway-PR proof owed |
