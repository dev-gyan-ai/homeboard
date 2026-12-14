# S2-014: End-to-end test: build a kitchen-remodel estimate from a template (sprint demo)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 (demo of the sprint) |
| Size | M |
| Dependencies | S2-006, S2-007, S2-008, S2-009, S2-010, S2-011, S2-012, S2-013 |
| Branch | `ticket/S2-014-e2e-kitchen-remodel-estimate-demo` |

---

## User story
As the **product team**, I want **an automated browser test of the sprint demo**, so that **we know on every change that a builder can build a kitchen-remodel estimate from a template in minutes and that the totals are right**.

## Context
Roadmap Sprint 2 demo: "Build a $250k kitchen-remodel estimate from templates in under 15 minutes." This is also the first part of the Phase 1 exit criterion (the full core loop as a Playwright test: lead, estimate, signed proposal, and so on). It is test-only work (no product behavior) run through the Playwright container against the full local stack with seeded users.

## Acceptance criteria
- [ ] AC1: Setup: the test starts from a fresh organization with an Owner, a Project Manager and an Office user (using the dev login shortcut) and one lead created through the leads screens. No cost codes, items or templates exist at the start.
- [ ] AC2: Starter set: as the Owner, the test opens Catalog, loads the **Remodeler** starter set, and asserts the success summary shows non-zero counts, that Cost codes shows a tree with the expected top-level divisions, that Items has entries of all five cost types, and that Templates includes "Kitchen remodel". Loading it a second time reports everything as skipped.
- [ ] AC3: From template: as the Project Manager, the test opens the lead, creates an estimate from the "Kitchen remodel" template and asserts it is a Draft v1 whose lines and groups appear, and whose grand total equals the exact figure recorded by S2-011's total assertion (read from the same documented value, not recomputed with floats).
- [ ] AC4: Edit: the test changes one quantity, changes one line's markup, adds two items from the catalog, adds an optional line (not included) and sets a tax rate, then asserts the exact resulting cost total, markup total, margin %, price subtotal, tax and grand total (2-decimal strings) against values computed in the test with decimal arithmetic using the S2-003 half-up rules. At least one rounding case (a half-cent) is among the checked lines.
- [ ] AC5: Reload and round trip: after a page reload the same totals are shown; the optional total is displayed separately and is not in the grand total; switching the optional line to included changes the grand total by its price plus tax.
- [ ] AC6: Status and versions: the test marks the estimate as sent, confirms editing is locked, creates version 2, changes it, and asserts v1 shows Superseded with its old total while v2 shows the new total and the signed difference in the history. It then accepts v2 and confirms that the project-or-lead accepted estimate lookup (visible as "Accepted" in the Estimates list) reflects it and that Accepted cannot be reopened.
- [ ] AC7: Template round trip: the test saves the edited estimate as a new template, starts a second estimate on another lead from it, and asserts equal totals.
- [ ] AC8: Permissions in the browser: an Office user sees the estimate read-only with totals and no edit controls; a Field user has no Catalog or Estimates navigation, no Estimate tab on a project, and a direct address returns the "not allowed" screen; a second organization's user cannot see any of these estimates through the list or by direct address (404 screen).
- [ ] AC9: Speed: the scripted run, from the start of AC2 to the accepted v2 in AC6, completes in under 5 minutes of test time, and the test records its duration so a regression against the "15 minutes for a human" demo is visible.
- [ ] AC10: Mobile: the same test file includes a 375 px viewport check that opens the estimate on a phone-size screen, edits a quantity and sees the totals bar update, with no horizontal scroll and 44 px tap targets on the edit controls.
- [ ] AC11: Stability: the test is independent (own data, no order dependency), passes 10 consecutive runs locally in the Playwright container without retries, uses accessible role-based selectors, fails with a readable message that names the expected and actual total, and runs in the CI e2e job.
- [ ] AC12: No test hard-codes a floating-point money value; expected numbers are strings or computed with a decimal library in the test.

## Out of scope
- Proposals, signatures and lead-to-project conversion (Sprint 3); the full core-loop test (end of Phase 1); visual regression screenshots; performance benchmarking beyond AC9.

## Dependencies
- **Depends on:** S2-006, S2-007, S2-008, S2-009, S2-010, S2-011, S2-012, S2-013 (and through them S2-001 to S2-005).
- **Blocks:** the Sprint 2 sign-off (demo).
- **Can be built in parallel with:** nothing it depends on; it can be written against the finished screens as each merges, and completed when the last feature ticket lands. It owns only the end-to-end test files (plus the small dev-only fixture endpoint and compose mount below).

---

## Technical approach
*(cto-architect)*

Ownership: `e2e/tests/estimate-demo.spec.ts`, `e2e/helpers/{decimal,fixtures,estimate}.ts` (frontend-dev); `backend/app/dev/e2e_fixtures.py`, one line in `backend/app/dev/router.py`, one volume line on the `playwright` service in `docker-compose.yml`, and `backend/tests/dev/test_e2e_fixtures.py` (backend-dev).

**Data / migrations:** none.

**Backend (test support only)**
- **Fresh organization per test (AC1, AC11).** Team invitations don't exist yet, so a dev-only endpoint creates the users. `POST /api/v1/dev/e2e/organization` → `E2EOrgOut{organization_id, users: {owner, project_manager, office, field: {user_id, email}}, other_org_owner: {user_id, email}}`. It uses services only (`auth.service.create_user(verified=True)`, `orgs.service.create_organization`, `orgs.service.system_add_member`), with unique emails `e2e+<role>-<uuid7>@example.com`, and a second organization for the isolation check. Guards exactly like S0-009's DEV_LOGIN: refused at startup outside `local` (existing validator) and each handler re-checks `settings.dev_login and settings.app_env == "local"`, else 404. Registered in tenancy `GLOBAL_ROUTES` with reason "dev-only fixture, 404 unless DEV_LOGIN in local". The test signs in with S0-009's `POST /api/v1/auth/dev-login {user_id}` (AC1 "dev login shortcut").
- The CI `e2e` job sets `DEV_LOGIN=true` for the `api` service (APP_ENV is `local` in the compose stack). backend-dev confirms this in `.github/workflows` (one env line) if not already set.
- **Expected kitchen total (AC3):** add a read-only mount to the `playwright` service: `./backend/app/modules/seeding/packs:/fixtures/packs:ro`. The spec reads `/fixtures/packs/expected_totals.json` (`template:kitchen-remodel`), the same file S2-011's test asserts. No value is duplicated.

**Frontend / e2e** (frontend-dev)
- `e2e/helpers/decimal.ts` (AC4, AC12; no new npm dependency): exact decimal math on **BigInt** scaled integers: `parse(s: string, scale): bigint`, `mulRoundHalfUp(a: bigint, aScale, b: bigint, bScale, outScale): bigint`, `pctOf(amount, pct)`, `format(v: bigint, scale): string`. Implements S2-003's rules (line cost = round(qty × unit cost), markup = round(cost × pct / 100), tax once on the taxable subtotal, margin = markup/price, half-up). Unit tests in `e2e/helpers/decimal.spec.ts` run in the same Playwright project (no browser): `0.005 → 0.01`, `49.975 → 49.98`, S2-003's worked examples.
- `e2e/helpers/fixtures.ts`: `createOrg(request)` (calls the dev endpoint) and `signInAs(page, userId)`.
- `e2e/tests/estimate-demo.spec.ts`, steps mapped to ACs (role/label selectors only):
  1. AC1: create org; as Owner create a lead "E2E Kitchen" through the Leads screens.
  2. AC2: Owner → Catalog → Starter sets → Remodeler → Load; assert non-zero added counts; Cost codes shows the expected top-level divisions (e.g. "Demolition", "Cabinetry"); Items shows all five cost type labels (filter by each); Templates lists "Kitchen remodel". Load again → all skipped.
  3. AC3: as PM open the lead → Estimates → Start from template → "Kitchen remodel" → Create; assert "v1", "Draft", groups/lines visible, grand total text equals `formatMoney(expected.grand_total)` from the JSON.
  4. AC4: change one quantity (to a value producing a half cent, e.g. `2.5` on a `19.99` line), set one line's markup, add two items from the catalog picker, add an optional line (not included), set tax rate `8.25`; compute expected cost total, markup total, margin %, subtotal, tax and grand total with `decimal.ts` from the starting sheet (read once via `GET /api/v1/estimates/{id}/sheet` with the page's cookies: inputs only, never totals) plus the edits; assert each displayed figure equals the expected string. Failure messages name expected vs actual.
  5. AC5: reload; same figures; "Optional total" shown and not in the grand total; switch "Include in total" → grand total grows by price + its tax (computed with `decimal.ts`).
  6. AC6: Mark as sent → inputs disabled and "Sent" banner; Create new version → v2 Draft; change a quantity; history shows v1 Superseded with its old total and v2's signed difference (`formatMoneyDelta`); Mark as sent, Mark as accepted (confirm); Estimates list shows "Accepted"; no "Reopen" action on Accepted.
  7. AC7: Save as template "E2E Kitchen v2"; create a second lead and start an estimate from it; grand totals equal.
  8. AC8: Office: open the estimate → totals visible, no inputs or edit buttons; Field: no Catalog/Estimates nav, no Estimate tab on a project, `/estimates/<id>` shows "You don't have access to this page"; other-org Owner: list doesn't contain the estimate and `/estimates/<id>` shows the not-found screen.
  9. AC9: `test.step` timings; `testInfo.annotations.push({type: "duration_ms", …})` from step 2 start to the accepted v2; `expect(duration).toBeLessThan(300_000)`.
  10. AC10: a separate test in the same file using the `mobile-chromium` project (375 × 812): open the estimate, edit a quantity on a line card, the sticky totals bar updates; assert `document.documentElement.scrollWidth <= 375` and edit controls' bounding boxes ≥ 44 px high.
- AC11: each test creates its own org; no retries in the config for this file (`test.describe.configure({ retries: 0 })`); the orchestrator records 10 consecutive local runs (`make e2e ARGS="--repeat-each=10 tests/estimate-demo.spec.ts"`).

**Security and tenancy:** the fixture endpoint is dev-only (startup refusal + per-handler guard, 404 otherwise) and creates data through services; it never runs in preview/staging/production. The spec checks the cross-organization 404 in the browser (AC8).

**Tests to write (mapped to ACs):**
| AC | Test |
|---|---|
| AC1–AC9, AC11, AC12 | `e2e/tests/estimate-demo.spec.ts` steps above; `e2e/helpers/decimal.spec.ts` |
| AC10 | `estimate-demo.spec.ts` mobile test |
| fixture | `backend/tests/dev/test_e2e_fixtures.py`: 404 when DEV_LOGIN off; creates org with four roles and a second org; emails unique |

**Risks / open questions:**
- AC4 reads the starting sheet's line inputs through the API to compute expectations (the template content may be tuned later). Expected totals are still computed independently with decimal math, never copied from server totals.
- Flakiness risk around debounced inputs: steps wait for the "Updating…" indicator to disappear (S2-006) before asserting.

**Work split and order:** 1) backend-dev: fixture endpoint + guard test, compose mount, CI env check. 2) frontend-dev: helpers, spec, mobile test; run 10× and record.

---

## Build notes
*(backend-dev / frontend-dev)*

**frontend-dev (2026-12-13)**
- Files: `e2e/tests/estimate-demo.spec.ts` (desktop demo test, phone test, one `test.fixme`), `e2e/tests/decimal.spec.ts` (no-browser unit tests; it sits in `tests/` because the Playwright `testDir` is `./tests`, so the ticket's `helpers/decimal.spec.ts` would never run), `e2e/helpers/{decimal,estimate,fixtures}.ts`, `e2e/tsconfig.json` (now includes `helpers/`).
- `docker-compose.yml`: one read-only volume on the `playwright` service (`./backend/app/modules/seeding/packs:/fixtures/packs:ro`) so the spec reads `expected_totals.json`, the same file S2-011 asserts. The ticket assigned this line to backend-dev, but it was missing and the spec cannot run without it. Nothing else outside `e2e/` changed.
- `decimal.ts` is BigInt scaled integers with half-up rounding (S2-003 rules). `estimate.ts` prices lines from their inputs (quantity, unit cost, markup, flags) read through `GET /api/v1/estimates/{id}/sheet`; totals are never read from the server. Added catalog lines take their unit cost and markup from the server (the item's values); what was typed is asserted as saved.
- Desktop test (project `desktop-chromium` only) covers AC1 to AC7, AC9, AC12 and the second-organization part of AC8; the phone test (project `mobile-chromium` only, 375 x 812) covers AC10 and the review advisories for S2-001, S2-005, S2-006, S2-007, S2-008, S2-009, S2-010, S2-012 and S2-013 screens: no sideways scroll on each screen and 44 px height on the controls named in the spec. The estimate card on the list is measured as the `li` because its link stretches over the card with a pseudo-element.
- Half-cent case: 2.5 x 19.99 = 49.975, rounded to 49.98 (S2-003). The version 2 change moves that line to quantity 4.
- AC9: the duration from the start of the starter set to the accepted v2 is attached as a `duration_ms` annotation and must stay under 300 000 ms. Expect timeouts are 30 s because the Vite dev server compiles each route on its first load.
- `retries: 0` is set for the file with `test.describe.configure`.
- **Fixture endpoint (update):** `POST /api/v1/dev/e2e/organization` now exists. `createOrg` calls it (fresh org per test), `signInAs` uses `GET /auth/csrf` plus `POST /auth/dev-login` with the CSRF header (dev-login is a POST and needs it). The Owner creates the lead and loads the starter set, the Project Manager does AC3 to AC7, Office and Field are checked in their own browser contexts, and `other_org_owner` is the outsider. `.env` needs `DEV_LOGIN=true` (in `.env.example`; added to this worktree's `.env`). The `test.fixme` is gone. Not covered: the "no Estimate tab on a project" part of Field's check (a Field user needs a project assignment first); Field's nav and direct address are checked.

**backend-dev (2026-12-13)**
- Files: `backend/app/dev/e2e_fixtures.py` (new), `backend/app/dev/router.py` (one `include_router` line), `backend/tests/dev/test_e2e_fixtures.py` (new), `backend/tests/tenancy/sections/core.py` (GLOBAL_ROUTES entry). CI: no change needed (the `e2e` job copies `.env.example`, which has `DEV_LOGIN=true`); compose playwright mount verified present.
- `POST /api/v1/dev/e2e/organization` (no body, no cookies) returns `{organization_id, users: {owner, project_manager, office, field: {user_id, email}}, other_org_owner: {user_id, email}}`. Users and orgs are created via `auth.create_user`, `orgs.create_organization`, `orgs.system_add_member`; emails `e2e+<role>-<uuid7 hex>@example.test`, no password. Sign in with `POST /api/v1/auth/dev-login {user_id}`.
- Fail closed: the route lives on the dev router, which is mounted only when `APP_ENV=local`; startup already refuses `DEV_LOGIN=true` outside local (existing validator); the handler re-checks `settings.dev_login_enabled` (404 otherwise).
- Deviation: the router is included on the dev router with prefix `/v1/dev/e2e` (path as specified) instead of under the `/v1` router, so it sits outside the CSRF check (no cookies are involved). Hidden from OpenAPI, so no client regeneration. Email domain `example.test` instead of `example.com`.

- Review round 1 fixes (A1-A3): the fixture requires the header `X-E2E-Fixture: 1` (404 otherwise; the frontend `createOrg` must send it); fixture emails are `zz-e2e+<role>-<hex>@example.test` so seeded users stay inside the dev-login list's 50 limit (tested); `system_add_member` docstring names the fixture as the one allowed request-path caller.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**frontend-dev, in Docker (`docker compose -p hb-s2014 --profile e2e run --rm playwright`)**

| AC | Test |
|---|---|
| AC1 (org with four roles, lead) | `estimate-demo.spec.ts` step "AC1" |
| AC2 | step "AC2" (counts, second load all skipped, cost code tree, all five cost types, Templates) |
| AC3 | step "AC3" (template card total, v1 Draft, groups, every figure equals `expected_totals.json` and the recomputation) |
| AC4, AC12 | step "AC4" (quantity, markup, half-cent line, optional line, two catalog items, tax 8.25%; each figure checked after each edit) |
| AC5 | step "AC5" (after reload; "Optional total (not included)"; Include in total) |
| AC6 | step "AC6" (sent and locked, v2, history Superseded and signed delta, accepted, list, no Status menu) |
| AC7 | step "AC7" (saved template, second lead, equal totals) |
| AC8 | step "AC8" (Office read-only with totals, Field no nav and "not allowed", other organization empty list and "Estimate not found") |
| AC9 | `duration_ms` annotation and the 300 000 ms bound |
| AC10 | "Sprint 2 on a phone" test |
| AC11 | `retries: 0`; own organization per test; role/label selectors |
| helper | `decimal.spec.ts` (5 tests) |

Runs (fixture endpoint version): new specs, both projects, `--repeat-each=10 --workers=4`: 120 passed, 20 skipped (project-specific tests), 0 failed, no retries. Full suite once: 46 passed, 3 skipped, 5 failed. The failures were older desktop specs (`file-folders`, `file-previews`, `lead-form-settings`, `public-lead-form` x2), a different set from the earlier full run, which points to load flakiness under 8 parallel workers on the dev server; the new specs passed. `tsc` clean; e2e files formatted with the frontend Prettier config.

Review round 1 changes: `createOrg` sends `X-E2E-Fixture: 1` (emails are now `zz-e2e+<role>-<hex>@example.test`; nothing in the e2e code depends on the email prefix). AC3 now also asserts tax: the sheet's `totals.tax` equals `expected_totals.json`'s `tax` string ("0.00"), the rate is "0.00" and no tax row is shown. Re-run after these changes: 3 consecutive runs of the new specs, 12 passed and 2 skipped each time; typecheck and Prettier clean.

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-13): APPROVE.** 0 blocking, 6 advisory. The fixture endpoint fails closed: it is mounted only when `APP_ENV=local`, the app won't start with `DEV_LOGIN=true` anywhere else, the handler returns 404 when the flag is off, and it never appears in OpenAPI or on Vercel. Cookie-less and outside CSRF is acceptable for a local-only route; A1 suggests a custom header so a web page can't trigger it. Advisories: A1 custom header, A2 e2e emails crowd the dev-login list, A3 `system_add_member` docstring, A4 Field's project Estimate tab is covered only at component level (`projectFrame.test.tsx`), A5 confirm CI e2e is green, A6 AC3 doesn't check tax. Checks: pytest tests/dev + tests/tenancy 320 passed; ruff, mypy and e2e tsc clean; new specs 12 passed, 2 skipped. Review file: [docs/reviews/S2-014-review-1.md](../reviews/S2-014-review-1.md).
