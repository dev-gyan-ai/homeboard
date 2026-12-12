# S6-017: Phase 1 exit test: full core loop end to end, plus onboarding in under 3 minutes

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid"), phase gate |
| MVP module | All money-loop modules; M1 |
| Size | L (the only unavoidable L: it spans every sprint's flows; split by spec file if needed) |
| Dependencies | S6-016, S6-015, S6-002, S6-014, S6-011, S6-012, S6-009, S6-010; S1 to S5 flows |
| Branch | `ticket/S6-017-phase1-core-loop-e2e` |

---

## User story
As the **human approver at the Phase 1 gate**, I want **one automated test that runs the whole core loop and one that proves a new builder is ready in under 3 minutes**, so that **I can pass the phase with evidence, not trust**.

## Context
Roadmap Phase 1 exit criteria: "The full core loop passes as a Playwright end-to-end test: lead -> estimate -> signed proposal -> schedule -> daily log -> approved change order -> invoice -> Stripe test payment", and "A new builder reaches the dashboard with seeded templates in under 3 minutes." Also tech-stack §8 testing bar. This is the last ticket of Phase 1 and is the evidence for `/phase-gate 1`. It reuses the payment approach of S6-016 (Level 1 on every pull request, Level 2 hosted-Checkout run nightly and once before the gate; see S6-016 Context for the open question). Test mode only.

## Acceptance criteria
- [ ] AC1: Core loop spec, in one continuous scenario starting from a brand-new organization: (1) a visitor submits the public lead form and the lead appears in the pipeline; (2) the Owner builds an estimate from the seeded template; (3) a proposal with a payment schedule is generated and sent; (4) the client opens the emailed link on a 375 px phone viewport and signs it; the lead becomes Won and a project with the contract value and estimate exists; (5) a schedule template is applied to the project and a task slip shifts its dependents; (6) a Field user posts a daily log with a photo from the phone viewport; (7) the Owner creates a change order and the client approves it in the portal, the contract value and budget update, and a draft invoice for the change order is created (S6-002 AC28); (8) the deposit milestone invoice and the change-order invoice are sent; (9) the client pays by Stripe test payment (per S6-016 levels) and the invoice shows Paid (card within 60 seconds; an ACH variant, nightly only, within 5 minutes), with the builder notified.
- [ ] AC2: Assertions at each hand-off are about visible results (status labels, amounts to 2 decimals, emails in Mailpit, items in the portal), not only about pages loading; contract value after the change order equals original plus change order to 2 decimals; the invoiced and paid totals on the job dashboard match.
- [ ] AC3: Visibility checks in the same run: the client portal never shows the budget, cost, margin or internal notes; items not flagged for the client or subs do not appear; a Field user cannot open invoices or estimates; another organization created in the same run sees none of this data.
- [ ] AC4: Onboarding timing spec: from submitting the sign-up form to the dashboard showing seeded templates (cost codes, an estimate template, a schedule template and a proposal template present) after the wizard (S6-015) with scripted default choices, elapsed time is under 180 seconds on the CI runner, measured and written to the test report; a regression of over 120 seconds produces a warning in the report.
- [ ] AC5: Optional sub scenario (separate spec, included in the nightly run): the Owner assigns a sub contact to a schedule item flagged for subs and a task, sends the access link, the sub opens it on a 375 px viewport, sees only their item and task, marks the task done with a photo, and cannot see an unflagged item or another sub's work; the Owner revokes access and the sub's next request fails.
- [ ] AC6: Plans and trial spec: a Starter-plan organization is stopped on the sixth active project with the upgrade prompt (S6-014); an organization with an expired trial (test hook, S6-011 AC10) is read-only but the client can still pay an already-sent invoice (S6-011 AC15); subscribing with the Stripe test card (Level 2 nightly only, S6-012) restores editing.
- [ ] AC7: The core loop passes three runs in a row on a clean stack, in under 10 minutes for Level 1, with no shared state between specs; failures keep traces and screenshots only.
- [ ] AC8: CI: Level 1 specs run on every pull request touching backend, frontend or e2e; nightly runs add Level 2, the sub scenario and the plans spec; the Phase 1 gate checklist (`/phase-gate 1`) links the latest green nightly run. Required secrets are documented; no secret is printed.
- [ ] AC9: Mobile-first criterion from the roadmap ("every field workflow works one-handed on a phone"): the daily log, a task completion and photo upload, and the schedule view are exercised at 375 px with 44 px target checks in these specs.

## Out of scope
- Load, security and accessibility audits (separate gate checks), live Stripe, real devices, fixing the bugs the test finds (those become their own tickets, and any P0 or P1 blocks the gate).

## Dependencies
- **Depends on:** S6-016 (payment approach and fixtures), S6-015 (onboarding), S6-002 (change-order draft), S6-014 and S6-011 and S6-012 (plan specs), S6-009 and S6-010 (sub scenario), and all of Sprints 1 to 5 flows.
- **Blocks:** the Phase 1 gate.
- **Can be built in parallel with:** nothing meaningful; it is the last ticket. The core-loop spec can be written progressively as Sprints 1 to 5 land.

---

## Technical approach
*(cto-architect)*

Reuses DR-0027 and the S6-016 helpers (`e2e/helpers/stripe.ts`, Mailpit helpers, the connected-account link). **Split into two PRs by spec file** (the size-L split): PR 1 = `core-loop.spec.ts` + flow modules; PR 2 = `onboarding-timing.spec.ts`, `sub-scenario.spec.ts`, `plans.spec.ts` + nightly wiring. Owns `e2e/specs/phase1/**`, `e2e/flows/**`, `e2e/helpers/{viewport,visibility,timing}.ts`; backend-dev owns the CI edits (path filters, nightly tags). frontend-dev builds it.

### Data / migrations
None. Every spec starts from a brand-new organization made through the UI or the public API (no shared state; AC7).

### Backend
No product code. Dev-only routes used (local stack): S0-009 dev login (secondary users only; the Owner signs up through the UI in the timing spec), S6-006 link test account, S6-011 `dev/trial-end` and `dev/plan`. CI (backend-dev): the PR e2e job runs `--grep-invert "@nightly|@level2"` when paths under `backend/`, `frontend/`, `e2e/` change; the nightly workflow from S6-016 runs everything with `STRIPE_E2E_LEVEL=2`; the JSON report and the `onboarding_seconds` annotation are uploaded as artifacts.

### Frontend (e2e)
**Flow modules (`e2e/flows/*.ts`)**, one per stage, each taking contexts and returning ids, written so the core loop can grow as Sprints 1-5 land: `publicLead`, `estimateFromTemplate`, `proposalSendAndSign`, `scheduleApplyAndShift`, `dailyLogWithPhoto`, `changeOrderApprove`, `invoiceAndPay`.

**`core-loop.spec.ts` (AC1, AC2, AC3, AC9)**, one `test` with `test.step`s:
1. A visitor submits the public lead form (anonymous context); the lead appears in the pipeline.
2. The Owner builds an estimate from the seeded template (organization created with the wizard's default choices via `onboarding` flow).
3. A proposal with a payment schedule (Deposit 10 %, rest) is generated and sent.
4. The client (375 px) opens the email link, signs; the lead shows Won; the project exists with the contract value equal to the proposal total.
5. A schedule template is applied; a task slip shifts dependents (assert new dates).
6. A Field user (375 px) posts a daily log with a photo (`setInputFiles` on the camera input; 44 px check on the submit control).
7. The Owner creates a change order; the client approves it in the portal; contract value = original + change order (integer-cent arithmetic in the test); the budget shows the change; a draft invoice for the change order exists (S6-002 AC28).
8. The deposit and change-order invoices are sent.
9. The client pays the deposit with the S6-016 Level 1 (PR) or Level 2 (nightly) method; the invoice shows Paid; the builder has the paid notification; the job dashboard's invoiced and paid totals match the invoices.
- **Visibility (AC3):** `helpers/visibility.ts` records every `/api/v1/portal/` and `/api/v1/sub/` JSON response in the client and sub contexts and asserts that none contains sentinels planted in step 2-7 (a budget line name, an internal note, a cost amount string, an item and a file not shared with clients; the same sentinel values as S5's `tests/helpers/seeders/` where practical); a Field context gets the no-access page for `/invoices` and `/estimates`; a second organization created in the run gets 404 on the project, estimate and invoice ids.
- **Mobile (AC9):** `helpers/viewport.ts` `expectTapTarget(locator, 44)`; daily log, task completion with photo (sub spec) and schedule view are checked at 375 px.

**`onboarding-timing.spec.ts` (AC4):** `t0` at sign-up submit; email verification through Mailpit if required; organization name; wizard with defaults (Remodeler, no markup or tax, apply templates, skip invites); stop when the dashboard is visible; then (untimed) assert that cost codes, an estimate template, a schedule template and a proposal template exist. `helpers/timing.ts` writes `{onboarding_seconds}` as a test annotation and attachment; fail at >= 180 s; add a warning annotation at > 120 s.

**`sub-scenario.spec.ts` (AC5, `@nightly`):** Owner adds a sub, assigns them to a sub-visible schedule item and a task, plus an unflagged item and another sub's task; sends the access link; the sub (375 px) opens it via Mailpit, Continue, sees only their item and task, marks the task done with a photo; the visibility helper asserts the unflagged item and the other sub's names never appear; the Owner revokes; the sub's next navigation shows "Your access was removed".

**`plans.spec.ts` (AC6):** organization set to Starter via `dev/plan`; five projects through the API, the sixth through the UI shows the upgrade prompt; a second organization sends an invoice, then `dev/trial-end` in the past: builder buttons disabled and the read-only banner shown, the client still pays the already-sent invoice (Level 1 method); `@level2`: the Owner subscribes with the test card on Stripe's hosted page and editing returns after the forwarded webhook.

**Playwright config:** `retries: 0` for these specs (flakiness must be visible), `trace: "retain-on-failure"`, `screenshot: "only-on-failure"`; the payment specs run with `workers: 1`.

### Security and tenancy
- Test-mode keys only; secrets from CI secrets or env and never printed (S6-016 helper rules).
- Cross-organization and client/sub visibility assertions are part of the gate evidence.

### Tests to write
| AC | Covered by |
|---|---|
| AC1, AC2 | `core-loop.spec.ts` steps 1-9 |
| AC3 | visibility helper assertions in core loop (and sub spec) |
| AC4 | `onboarding-timing.spec.ts` |
| AC5 | `sub-scenario.spec.ts` |
| AC6 | `plans.spec.ts` |
| AC7 | `--repeat-each=3` run on a clean stack recorded in Test evidence; Level 1 total under 10 minutes |
| AC8 | CI path filters and nightly workflow; secrets list in `e2e/README.md` |
| AC9 | viewport helper checks in core loop and sub spec |

### Risks / open questions
1. The core loop depends on every S1-S5 flow being merged and stable; each failure becomes its own ticket (P0/P1 block the gate).
2. **Gate checklist link (AC8):** `.claude/commands/phase-gate.md` is not developer-owned; the orchestrator adds the "latest green nightly run" link step, or the human records it at the gate.
3. ACH timing in Level 2: up to 5 minutes (S6-016 AC4 as updated).
4. Onboarding timing on CI runners varies; the 120-second warning gives early notice before the 180-second hard limit.

### Work split and order
1. PR 1 (frontend-dev, core loop) can start as soon as S6-016 merges; it is extended as remaining S6 tickets land.
2. PR 2 (frontend-dev specs; backend-dev CI): after S6-009..S6-015.
3. Last ticket of Phase 1.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
