# S5-016: End-to-end test: the client approves a change order in the portal (sprint demo)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M10, M11, M13 (Playwright) |
| Size | M |
| Dependencies | S5-002, S5-005 to S5-007, S5-011, S5-012, S5-013, S5-015 |
| Branch | `ticket/S5-016-e2e-client-approves-change-order-demo` |

---

## User story
As a **product owner**, I want **the sprint demo to run as an automated browser test**, so that **"the client approves a change order in the portal; the budget and contract value update" is proven on every build**.

## Context
Sprint 5 demo (roadmap). This is the Sprint 5 slice of the Phase 1 exit test (lead, estimate, signed proposal, schedule, daily log, approved change order, invoice, payment); Sprint 6 extends it. It runs with the Playwright profile (`docker compose --profile e2e run --rm playwright`), local Mailpit for emails, the real signature flow and the `DEV_LOGIN` shortcut for the builder only (the client uses the real emailed magic link). Seed data is created through the API or a test seed (a project with a client contact, a known contract value of 250,000.00, an original budget built from an accepted estimate, a cost code, a catalog item, a schedule item with a dependent and an invited client). Test data is created fresh per run in its own organization.

## Acceptance criteria
- [ ] AC1: **Happy path.** Given the seeded project, when the test (as the builder, signed in via DEV_LOGIN as Project Manager) creates change order "CO-001 Add pantry" with one catalog line (quantity 2, unit cost 500.00, markup 10 %: price 1,100.00, cost 1,000.00), 3 days of schedule impact linked to a schedule item, and internal notes, then sends it to the client, the status shows Pending client approval.
- [ ] AC2: Given Mailpit, then exactly one email to the client arrives containing the number, title and total (1,100.00) and a link; the test opens the link in a fresh browser context (no builder session), presses Continue, and lands on the portal change order inside the builder's branded portal at 375 px viewport width.
- [ ] AC3: Given the portal page, then the client sees the title, lines with prices, total and 3 days impact, and does **not** see unit cost, markup, margin or the internal notes (text assertions on the page and the network responses recorded by the test).
- [ ] AC4: Given the signing step, then the client ticks consent, types a signature name and submits; the page shows "Approved"; the status changes to Approved in the client's list.
- [ ] AC5: Given the builder opens the project again (builder context), then the contract value shows 251,100.00 (250,000.00 plus 1,100.00), the change order shows Approved with signer name, time and a downloadable signed PDF, and the Budget tab shows the change-order column with 1,000.00 (cost) for the line's cost code and revised budget increased by 1,000.00; the audit entries for the approval and contract change exist (checked through the builder UI or API).
- [ ] AC6: **Negative check, budget invisibility.** Given the client's session, then the test (a) finds no Budget tab or budget text in the portal, (b) navigates directly to the builder's budget address and receives the not-allowed or not-found result, and (c) calls the budget API with the client's cookies and receives 403 or 404 with no amounts in the body.
- [ ] AC7: **Negative check, stale link.** Given a second change order sent and then edited by the builder (withdraw and edit), then the client's old email link shows the "being updated" or changed state, and a submit with the old revision is refused (409, nothing approved).
- [ ] AC8: **Decline path.** Given a third change order, when the client declines with a reason, then the builder sees Declined with that reason, and the contract value and budget are unchanged.
- [ ] AC9: **Schedule extension.** Given the first change order linked a schedule item with the extend option on, then after approval the item's end date moves by 3 workdays and a dependent item shifts, visible in the builder's schedule view.
- [ ] AC10: Given an axe scan on the portal change-order list, detail and signing screens at 375 px, then there are no serious or critical violations.
- [ ] AC11: The test is deterministic (waits on UI states and Mailpit polling with timeouts, no fixed sleeps), runs in under 4 minutes, passes three times in a row in CI, and each run uses its own organization so parallel runs do not collide. Failure artifacts (screenshots, trace, Mailpit message) are saved.
- [ ] AC12: Given a product-owner review, the demo script in the test file's header comment matches the roadmap sentence, so a human can follow the same steps by hand.

## Out of scope
- Invoice creation and Stripe payment (S6) and the full Phase 1 loop test; sub portal; the Invoices tab; visual regression screenshots; performance tests; real email providers.

## Dependencies
- **Depends on:** S5-002 (invitation, sign-in, branding), S5-005, S5-006, S5-007 (change orders and sending), S5-011 (portal view and decision), S5-012 (effects, schedule extension), S5-013 (budget view), S5-015 (safety net), plus S3 signatures and S4 schedule. S5-003 provides the budget the test starts from.
- **Blocks:** the Sprint 5 review and the phase gate input.
- **Can be built in parallel with:** nothing late in the sprint; its fixtures, page objects and the first steps (AC1 to AC2) can be started as soon as S5-007 and S5-002 are merged and extended as the rest land.

---

## Technical approach
*(cto-architect)*

Owns: `e2e/tests/change-and-track-demo.spec.ts`, `e2e/helpers/{money,networkGuard,portal}.ts`, `e2e/pages/{builder,portal}/**` (page objects), the local-only seed `backend/app/dev/e2e_sprint5_fixtures.py` and its one include line in `backend/app/dev/router.py` (the S3-014 pattern; last wave, no parallel conflict). Reuses the S3-014 helpers `e2e/helpers/{mailpit,a11y,signature}.ts` without editing them. No product code.

### Seed (`POST /api/v1/dev/e2e/sprint5-seed`)
- Mounted through the existing S3-014 dev router, so it has exactly the same gating (local environment only, never in preview or production) and the same registry treatment as `e2e_sales_fixtures.py`. A unit test asserts the route is absent with production settings.
- Creates, **through the real services** (never raw SQL), a fresh organization per call (`E2E Builders <run id>`, slug `e2e-<run id>`), an Owner and a PM (DEV_LOGIN users), a cost code `06-100 Carpentry`, a catalog item "Pantry shelving" (unit cost 500.00, markup 10 %), a project with contract value 250,000.00, a client contact (`client-<run id>@example.test`) linked to the project, an accepted estimate and its original budget (`budget.service.system_create_original_budget`), two schedule items "Pantry framing" (shared) and "Paint" (finish-to-start dependent), and the client invited (`portal.service.system_ensure_client_access`).
- Returns `{organization_id, org_slug, project_id, project_number, pm_email, owner_email, client_email, schedule_item_ids, catalog_item_id, cost_code_id}`. Run id from the request body (Playwright `testInfo` worker + timestamp) so parallel runs never collide (AC11).

### Spec (`e2e/tests/change-and-track-demo.spec.ts`)
Header comment: the roadmap demo sentence and numbered steps a human can follow (AC12). Steps:
1. **Builder (DEV_LOGIN as PM):** create "Add pantry", add the catalog line, set quantity 2 (price 1,100.00, cost 1,000.00), internal notes "ZZLEAK-internal-note", 3 days linked to "Pantry framing", extend on, send to the client; assert "Pending client approval" (AC1).
2. **Mailpit (S3-014 `e2e/helpers/mailpit.ts`):** poll for the message to the client with subject containing CO-001 (500 ms, up to 30 s); exactly one message; body contains "CO-001", "Add pantry", "$1,100.00"; extract the `/portal/<slug>/magic?next=…#token=…` link (AC2).
3. **Client context** (`browser.newContext({ viewport: { width: 375, height: 812 } })`, no builder cookies): open the link, press Continue, land on the change-order detail with the brand header (AC2). `e2e/helpers/networkGuard.ts` records every `/api/` JSON response in this context and, at the end, asserts none contains keys matching the forbidden list (TS copy of the backend patterns) or the `ZZLEAK` prefix (AC3). Page text assertions: title, line, $1,100.00, "3 working days"; no "500.00", "markup", "Internal" (AC3).
4. **Approve:** open Approve, type the name and sign with the S3-014 `e2e/helpers/signature.ts` helper, tick consent, Sign; "Approved. Thank you."; back in the list the status reads Approved (AC4). Axe scan with S3-014 `e2e/helpers/a11y.ts` (DR-0010) on list, detail and signing dialog (AC10).
5. **Builder again:** project overview contract value "$251,100.00"; change order shows Approved, signer and time; signed PDF link appears (wait for "Download signed PDF", up to 60 s) and downloads (`page.waitForEvent("download")`); Budget tab change-order column shows 1,000.00 for 06-100 and revised = original + 1,000.00 (values compared with `e2e/helpers/money.ts`, which parses "$1,234.50" to integer cents with `BigInt`, never floats); audit entries checked through the API (`GET /api/v1/audit?…` if S0/S1 exposes an audit read; otherwise via the change-order history in the UI showing "approved" and the effects block showing contract before/after) (AC5).
6. **Schedule:** builder schedule view shows "Pantry framing" end moved by 3 workdays and "Paint" shifted (dates computed in the test from the seed's dates and the org's Mon–Fri week) (AC9).
7. **Budget invisibility (client context):** no "Budget" text or tab in the portal; `page.goto("/projects/<id>/budget")` shows the not-allowed/not-found page; `request.get("/api/v1/projects/<id>/budget", { headers: { "X-Organization-Id": org } })` with the client's cookies → 403/404 and body without digits matching money (AC6).
8. **Stale link:** builder creates and sends CO-002; test reads its email link; builder withdraws, edits and leaves it in Draft; client opens the old link → "being updated"; the test then posts approve with the old revision through `request` → 409 and CO-002 not approved (AC7).
9. **Decline:** CO-003 sent; client declines with "Too expensive"; builder sees Declined with the reason; contract value still $251,100.00 and budget unchanged (AC8).
- Waits only on UI states, `expect.poll` and Mailpit polling (no `waitForTimeout`); `test.setTimeout(240_000)`; `retries: 0` for this spec in CI and a CI job that runs it three times (`--repeat-each=3`) on the merge branch (AC11). Artifacts: `trace: "retain-on-failure"`, screenshots, and the Mailpit message saved with `testInfo.attach` on failure.

### Security
The seed endpoint is the only new route; disabled by default and outside local; it uses the real services so tenancy and validation still apply.

### Tests to write
| AC | Covered by |
|---|---|
| AC1–AC9 | steps 1–9 above |
| AC10 | axe scans in step 4 |
| AC11 | per-run org, polling helpers, repeat-each job, artifacts |
| AC12 | spec header comment reviewed by the PM |
| seed safety | `backend/tests/dev/test_sprint5_seed.py` (absent outside local, creates a fresh org per run id) |

### Risks / open questions
- Depends on S3 conversion/estimate acceptance services being callable from the seed; if acceptance requires a signature, the seed marks the estimate accepted through S2-009's status service.
- An audit read API may not exist for the builder; step 5 then relies on the UI history and effects block (decided at build, noted in Build notes).

### Work split and order
1. backend-dev: seed module, settings flag, tests. 2. frontend-dev: page objects, support helpers, spec, CI job.
**After:** everything else in Sprint 5 (fixtures can start after S5-002 and S5-007 merge).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
