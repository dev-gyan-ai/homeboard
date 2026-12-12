# S3-014: End-to-end test of the sprint demo (send, sign on a phone, lead becomes a project)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5, M2, M15 (sprint gate) |
| Size | M |
| Dependencies | S3-001 to S3-013 |
| Branch | `ticket/S3-014-e2e-sign-and-convert-demo` |

---

## User story
As the **team**, I want **an automated test that plays the sprint demo as a builder and a homeowner would**, so that **we know the "Win" loop works end to end and keeps working**.

## Context
Roadmap Sprint 3 demo: "The client signs a proposal on their phone; the lead becomes a project with its estimate." This becomes the first steps of the Phase 1 exit-criteria test. It runs in the Playwright container against the running stack with Mailpit as the inbox. Preconditions (organization, owner, lead with a contact, an estimate with known amounts) are created through the real API or a seed helper, because the estimate builder is tested in Sprint 2; everything from proposal creation onward is driven through the UI.

## Acceptance criteria
- [ ] AC1: Setup and send. Signed in as the Owner (DEV_LOGIN), the test adds the starter proposal template, creates a proposal from the estimate with "Groups only", confirms the default template is applied, sends it to the contact's email, and asserts the proposal shows Sent and the lead shows Proposal Sent.
- [ ] AC2: Email link. From Mailpit's API the test extracts the link and asserts the email has the organization name and the link and no prices.
- [ ] AC3: Mobile client view. A fresh browser context with a 375 px touch viewport, **no cookies and no login**, opens the link and sees the total (2 decimals), group names but no line descriptions, no cost or margin text, and no horizontal scroll (scroll width equals client width). An axe scan reports no serious or critical violations.
- [ ] AC4: Viewed. The builder context shows the proposal as viewed with a time, the bell shows a "viewed" notification and a Mailpit email arrives.
- [ ] AC5: Sign by typing. On the mobile context the test taps "Review and sign", types a name, ticks consent, taps "Sign and accept", and sees "Thank you" with the fingerprint and focus on the heading. An axe scan of the sign and confirmation states has no serious or critical violations.
- [ ] AC6: Lead becomes a project. Within a bounded wait (polling a UI condition, no fixed sleeps) the builder sees the lead as Won with a link to the new project `P-0001`, which has the contact as client, status Pre-construction, the estimate attached and contract value equal to the proposal total.
- [ ] AC7: Notifications and signed copy. The bell shows "Proposal signed" with the total; Mailpit holds the builder's signed email and the homeowner's signed-copy email; the signed PDF download returns a file beginning with `%PDF` with size above zero.
- [ ] AC8: Signed twice. Opening the link again (second context) shows the signed summary with no sign button, and a direct signing request returns 409 with exactly one signature in the database.
- [ ] AC9: Drawn signature. A second scenario draws with pointer events on the canvas, signs, and the builder's signature details show method "drawn".
- [ ] AC10: Link problems. After a revise, the old link shows "This proposal has been updated" and cannot be signed; a link tampered with by one character shows "This link isn't valid".
- [ ] AC11: Permissions. A Field user sees no Proposals navigation and a "not allowed" page at the address; an Office user sees the proposal but no Send or Convert buttons.
- [ ] AC12: Tenancy. A second organization's Owner gets a not-found page on the first organization's proposal and never sees its notifications.
- [ ] AC13: Reliability. Passes three times in a row on a clean stack, no fixed sleeps, under 4 minutes, unique organization per run, and on failure saves a trace, screenshots and the Mailpit messages. It is wired into the e2e command and the CI e2e job, and the sprint report states pass counts.

## Out of scope
- The estimate builder UI (Sprint 2), the rest of the Phase 1 loop (later sprints), visual regression, performance testing.
- Comments and mentions beyond an optional smoke assertion that a mention notifies.

## Dependencies
- **Depends on:** S3-001 to S3-013, S2 estimates (to create the fixture), S0-009 (DEV_LOGIN), the Playwright container from S0-003.
- **Blocks:** the Sprint 3 gate and the Phase 1 core-loop test.
- **Can be built in parallel with:** it can be written early against the agreed screens and Mailpit API, but can only pass once the others merge.

---

## Technical approach
*(cto-architect)*

Ownership: `e2e/tests/win-demo.spec.ts`, `e2e/helpers/{mailpit,sales,a11y,signature}.ts` (frontend-dev); `backend/app/dev/e2e_sales_fixtures.py` (new), one `include_router` line in `backend/app/dev/router.py`, `backend/tests/dev/test_e2e_sales_fixtures.py` (backend-dev). Reuses S2-014's `e2e/helpers/fixtures.ts` (`createOrg`, `signInAs`) and its dev-endpoint guard pattern. Uses `@axe-core/playwright` (DR-0010). No product code changes.

### Data
None (fixtures go through services into a fresh organization per test).

### Backend (test support only)
`e2e_sales_fixtures.py`, guarded exactly like S2-014's fixture router (refused at startup outside `local`; each handler re-checks `settings.dev_login and settings.app_env == "local"`, else 404; listed in tenancy `GLOBAL_ROUTES` with reason "dev-only e2e fixture, 404 unless DEV_LOGIN in local"):
- `POST /api/v1/dev/e2e/sales-fixture {organization_id, owner_user_id, label}` → `{lead_id, lead_title, contact_id, contact_name, contact_email, estimate_id, estimate_total}`: through services only, as the given Owner (a `TenantContext` built by the dev module from the membership): a client contact with a unique email `e2e+client-<uuid7>@example.com`, a lead (status Contacted, salesperson = owner) linked to it, and an estimate on the lead with two groups and four priced lines including one taxable line and one optional line not included (S2 services; tax rate 8.25), so the total has cents. `estimate_total` is the S2 grand total string (the spec compares the proposal's total to it; it is not used to compute expectations for estimates).
- `GET /api/v1/dev/e2e/proposals/{proposal_id}/signature-count?organization_id=` → `{count}` (AC8: "exactly one signature in the database"; reads `signatures.service.system_get_signature_record`/a count query through the signatures service).

### E2E helpers
- `mailpit.ts`: `waitForMessage(request, { to, subjectIncludes }, timeoutMs = 30_000)` polling `GET {MAILPIT_API_URL}/api/v1/search?query=to:"<addr>"` with `expect.poll` (no sleeps), then `GET /api/v1/message/{ID}` → `{ subject, text, html }`; `extractProposalLink(text)` (regex `/\/p\/[A-Za-z0-9_-]{43}/`); `dumpMessagesFor(request, addresses, testInfo)` attaches raw messages on failure. Addresses are unique per run, so parallel or repeated runs never read each other's mail.
- `sales.ts`: `createSalesFixture(request, org)`; `toAppUrl(link)` keeps the path of an emailed link and applies the Playwright `baseURL` (the email contains `APP_BASE_URL`).
- `a11y.ts`: `expectNoSeriousA11y(page, label)` = `new AxeBuilder({ page }).analyze()` filtered to impact `serious` and `critical`; failing results are attached as JSON.
- `signature.ts`: `drawSignature(canvas: Locator)` with `page.mouse` down/move×20/up inside the canvas box (Chromium emits pointer events).

### Spec `e2e/tests/win-demo.spec.ts` (role and label selectors only; polling with `expect(...).toPass()` / `expect.poll` bounded at 30 s; no `waitForTimeout`)
**Test 1 "send, sign on a phone, lead becomes a project"** (fresh org via `createOrg`):
1. AC1: `signInAs(owner)`; Settings → Proposal templates → "Add the standard starter template"; lead page → Proposals → "New proposal" → choose the fixture estimate, detail "Groups only" → Create; assert the Scope section shows the starter text (default template applied) and the total equals `estimate_total` formatted; "Send" → choose the contact → Send; assert the status badge "Sent" and, on the lead, status "Proposal Sent".
2. AC2: `waitForMessage({ to: contact_email })`; text contains the organization name and a `/p/` link; neither text nor HTML matches `/\$\s?\d/`.
3. AC3: `client = await browser.newContext({ viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true })` (no storage state, no cookies); open `toAppUrl(link)`; total shown with 2 decimals; both group names visible; no fixture line description visible; page text does not match `/cost|margin|markup/i`; `scrollWidth === clientWidth`; `expectNoSeriousA11y`.
4. AC4: builder page: timeline shows "Viewed" with a time (`toPass`); bell badge then popover item "… viewed …"; Mailpit has a "viewed" email to the owner.
5. AC5: client page: tap "Review and sign"; `expectNoSeriousA11y` on the open sheet; fill "Full name"; tick the consent checkbox; tap "Sign and accept"; heading "Thank you, …" is focused (`toBeFocused`), "Fingerprint" with 12 hex characters; `expectNoSeriousA11y`.
6. AC6: builder: lead page shows "Won" and "Converted to project P-0001" (`toPass`, 30 s); the project shows status "Pre-construction", the contact under clients, the estimate under the Estimate tab, contract value equal to the signed total text; the proposal's automation slot links to P-0001.
7. AC7: bell item "Proposal signed: …, $…" with the same total; Mailpit: the owner's "Proposal signed" email and the client's signed-copy email; on the proposal, "Download signed PDF" → `page.waitForEvent("download")` → saved file starts with `%PDF` and size > 0.
8. AC8: a second fresh context opens the link: "Signed on …" summary and no "Review and sign"; `request.post("/api/v1/public/proposal/sign", { headers: { Authorization: "Bearer <token>" }, data: <valid typed capture> })` → 409; dev count endpoint → `1`.

**Test 2 "drawn signature and link problems"** (fresh org, two fixtures):
- AC9: proposal A sent; mobile context draws with `drawSignature`, signs; builder's signature card shows method "Drawn" and an image.
- AC10: proposal B sent; capture link B1; builder "Revise" (confirm) then Send again (link B2); open B1 → "This proposal has been updated" and no sign button; open B2 with one character changed → "This link isn't valid".

**Test 3 "permissions and tenancy"** (fresh org; reuses one sent proposal created through the API by the Owner's request context):
- AC11: Field: no "Proposals" in navigation; `/proposals/<id>` shows "You don't have access to this page". Office: proposal visible; no "Send", "Revise", "Void" or "Convert to project" buttons; lead convert slot absent.
- AC12: other-org Owner: `/proposals/<id>` shows the not-found page; the bell list contains none of the first org's notifications.
- AC10 of S3-013 (bell at 375 px): in a 375 px builder context, tapping the "viewed" notification opens the proposal detail.

**Reliability (AC13).** Each test creates its own organization; `test.describe.configure({ retries: 0 })`; config already keeps `trace: "retain-on-failure"` and `screenshot: "only-on-failure"` (add if missing); an `afterEach` that, on failure, calls `dumpMessagesFor`. Budget: `test.setTimeout(240_000)` for the file, and a `duration_ms` annotation per test. The file sits in `e2e/tests/`, so `docker compose --profile e2e run --rm playwright` and the CI e2e job pick it up with no wiring change; the orchestrator records three consecutive clean runs (`--repeat-each=3`) in Test evidence.

### Security and tenancy
The fixture endpoints are dev-only (startup refusal, per-handler guard, 404 otherwise) and use services, never models. The client context has no cookies; AC12 checks cross-organization isolation in the browser.

### Tests to write
| AC | Test |
|---|---|
| AC1–AC8 | `win-demo.spec.ts` test 1 steps |
| AC9, AC10 | test 2 |
| AC11, AC12 | test 3 |
| AC13 | three-run evidence; failure artifacts verified once by forcing a failing assertion locally |
| fixture | `backend/tests/dev/test_e2e_sales_fixtures.py`: 404 when DEV_LOGIN is off; creates the lead, contact and estimate in the given org only; count endpoint returns 0 then 1 |

### Risks and open questions
1. **Hosts inside the Playwright container:** emailed links use `APP_BASE_URL` and presigned PDF links are signed for `S3_PUBLIC_ENDPOINT_URL` (`localhost:9000`). Links are rewritten to `baseURL` by path (safe, the token is in the path). For the PDF, if the Playwright service does not already share the host network, add Chromium `launchOptions.args: ["--host-resolver-rules=MAP localhost:9000 minio:9000"]` in the e2e config so the browser download hits MinIO with the signed `Host` unchanged. backend-dev confirms which applies (one config line either way).
2. Queued jobs (PDF, conversion, notifications) run through the local QStash container; the 30 s bounded polls cover their latency. If the suite nears 4 minutes, test 3 moves to its own file.

### Work split and order
1. backend-dev: sales fixture and count endpoints with tests.
2. frontend-dev: helpers and spec; run after S3-001 to S3-013 are merged.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
