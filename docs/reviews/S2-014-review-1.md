# Review: S2-014, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:/Code/hb-wt/S2-014`, uncommitted changes on `9c963fe` (tree = `main` `68f9e6c`) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose -p hb-s2014 run --rm api pytest tests/dev tests/tenancy -q` → 320 passed; `ruff check` + `ruff format --check` (app/dev, tests/dev, tests/tenancy) clean; `mypy app/dev` clean; e2e `tsc` clean; `playwright test tests/estimate-demo.spec.ts tests/decimal.spec.ts` (both projects, once) → 12 passed, 2 skipped (project-specific), desktop demo 2.8 min, phone 2.1 min |

## Fixture endpoint: fail-closed analysis (priority)

- **Registration:** `e2e_fixtures.router` is imported only by `app/dev/router.py`; `app/dev/router.py` is included only inside `if settings.app_env == "local"` in `app/main.py:63-64`. Nothing else imports either (grep). `api/index.py` imports `app.main:app`, built from deployed settings (`APP_ENV` preview/staging/production), so the route is never mounted on Vercel.
- **Startup refusal:** `Settings._dev_login_only_locally` (`app/core/config.py:196-198`) raises for `DEV_LOGIN=true` with any `APP_ENV` other than `local`; the test `test_startup_refused_when_fixture_flag_on_outside_local` proves it for test/preview/staging/production through `load_settings()`.
- **Handler re-check:** `settings.dev_login_enabled` (`dev_login and app_env == "local"`) → `NotFoundError` (404); tested with `DEV_LOGIN` off.
- **Absence:** `test_route_absent_outside_local` builds the app with `model_copy` (validator skipped, so even a forced flag) for all four non-local envs and asserts absence from routes, OpenAPI and a 404. `include_in_schema=False` locally too, so the generated client is unchanged.
- **Services, tenancy, data:** users via `auth.service.create_user(password=None, verified=True)`, orgs via `orgs.service.create_organization` (seeds role permissions and writes the `org.created` audit row), members via `orgs.service.system_add_member`. No model is touched directly. Emails are `e2e+<role>-<uuid7 hex>@example.test` (reserved TLD, nothing is sent). No secrets. Registered in tenancy `GLOBAL_ROUTES`.
- **CSRF deviation:** acceptable. The route sets no cookies and reads none, so double-submit protects nothing here, and the route does not exist outside local. Drive-by risk against a developer's stack: a page the developer visits can send a cross-site "simple" POST (no body, no preflight) to `localhost:8000`/`5173` and create throwaway users and orgs; it can't read the response (no CORS), and can't sign in as them because dev-login needs the CSRF double-submit. Impact is junk rows in a local DB. DNS rebinding could read the ids, but the existing dev-login `GET /users` list already exposes the same. See A1 for a cheap hardening.
- **CI:** the `e2e` job runs `setup-stack`, which copies `.env.example` (`APP_ENV=local`, `DEV_LOGIN=true`) to `.env`, and the job doesn't override them, so the fixture and dev-login answer in CI. The new playwright volume mounts `backend/app/modules/seeding/packs` from the checkout, which CI has.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| none | | | | |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/dev/e2e_fixtures.py:62` | Make the fixture non-simple so browsers must preflight it: require a custom header (e.g. `X-E2E-Fixture: 1`) or a JSON body, and send it from `e2e/helpers/fixtures.ts:createOrg`. With no CORS allowance, a web page the developer visits can then no longer create accounts on the local stack. Low effort, local-only risk. |
| A2 | `backend/app/dev/e2e_fixtures.py:47-49` with `backend/app/modules/auth/service.py:919-925` | The "Log in as..." list shows the first 50 users ordered by email. `e2e+...` sorts before the seeded `owner.acme@example.com` etc., and each demo run adds 10 users (a 10x repeat adds 100), so after a few runs the dev-login panel shows only e2e users and the seeded demo users disappear from it. Suggest a sortable-last prefix (e.g. `zz-e2e+...`), or have the dev-login list order seeded/non-`@example.test` users first. |
| A3 | `backend/app/modules/orgs/service.py:586-589` | `system_add_member` says "Never call it from a request path"; the fixture is a (local-only) request path, and the membership writes no audit row. Acceptable for throwaway test data that the ticket's design prescribed, but update the docstring to name the dev fixture as the one allowed request-path caller so the rule stays enforceable in review. |
| A4 | `e2e/tests/estimate-demo.spec.ts:448-463` | AC8's "no Estimate tab on a project" for Field is not in the browser test. It is covered at component level (`frontend/src/features/projects/frame/projectFrame.test.tsx:83-110`, Field sees only Overview and Files; direct `/projects/<id>/estimate` not allowed). Map that test in the ticket's Test evidence; optionally add the browser check later (Owner creates a project, adds Field to the team in People, Field sees no Estimate tab). |
| A5 | Ticket Test evidence | The full-suite run had 5 failures in older specs (load flakiness under 8 workers). Not caused by this diff as far as I can see (the new specs pass and the older ones don't use dev-login or the new fixture), but confirm the CI `e2e` job is green on the PR before merging. The CI job timeout is 20 minutes and the demo test alone takes about 3 minutes. |
| A6 | `e2e/tests/estimate-demo.spec.ts:191-197` | AC3 checks every expected-totals figure except `tax` (the template is "0.00" and the tax row is hidden at a 0% rate). Fine today; if a template ever gets a tax rate, add `expected.tax`. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | Fresh org with four roles via the fixture, dev-login, lead through the Leads screens. "Nothing exists at the start" is shown by the first load's "0 skipped". |
| AC2 | yes | Non-zero added counts, second load all skipped, top-level divisions, five cost types (filter, rows checked), "Kitchen remodel" in Templates. |
| AC3 | yes | v1 Draft, groups, every figure equals `expected_totals.json` (read from the mounted file S2-011 asserts) as exact strings, plus a BigInt recomputation. |
| AC4 | yes | Quantity, markup, two catalog items, an optional line, tax 8.25; half-cent 2.5 x 19.99 = 49.975 → 49.98; every figure compared as exact strings after each edit. |
| AC5 | yes | Reload, "Optional total (not included)", include switch grows the grand total by price + tax. |
| AC6 | yes | Sent and locked, v2, history Superseded with old total and signed delta, accepted, list shows Accepted, no Status menu. |
| AC7 | yes | Save as template, second lead, equal totals. |
| AC8 | partly (browser) | Office read-only with totals; Field nav and direct address; outsider list and 404. Field's project Estimate tab only at component level (A4). |
| AC9 | yes | `duration_ms` annotation and `< 300 000` ms assertion. |
| AC10 | yes | 375 x 812 asserted; edit a quantity, totals bar updates to the exact computed string; no sideways scroll; 44 px tap targets on the line card controls. |
| AC11 | yes | Own org per test, `retries: 0`, role/label selectors (test ids only for version label, totals panel, delta), messages name the expected figure and Playwright prints the actual; no sleeps. Evidence: 10x repeat, 120 passed, 20 skipped, 0 failed; one reviewer run passed. In the CI job via `make e2e`. |
| AC12 | yes | No float money; BigInt helper with unit tests in `e2e/tests/decimal.spec.ts`. |
