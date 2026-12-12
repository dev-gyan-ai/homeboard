# S4-016: End-to-end test of the Sprint 4 demo (apply template, slip a task, post a log from a phone)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6, M7, M8 (acceptance of the sprint) |
| Size | M |
| Dependencies | S4-001 to S4-013 and S4-015 (see below for the minimum set) |
| Branch | `ticket/S4-016-e2e-sprint-demo` |

---

## User story
As the **team**, I want **the sprint demo to run as an automated browser test on every change**, so that **"apply a template, slip a task, watch dependents move, post a log from a phone" never silently breaks**.

## Context
Roadmap Sprint 4 demo: "Apply a schedule template, slip a task and watch the dependent tasks move; post a daily log from a phone." Phase 1's exit criterion is a full-loop Playwright test (lead to payment); this is its schedule-to-daily-log segment and follows earlier end-to-end tests. It runs in the Docker Playwright profile against the local stack (mail catcher, local storage stand-in, queue running; weather is entered by hand, no weather service exists after the 2026-12-12 decision). The **last ticket of the sprint**, built after the others merge.

## Acceptance criteria
- [ ] AC1: Setup through the test login shortcut and factories only (no manual database edits): a Project Manager and a Field user (on the project), a project with a known start date (a Monday), a holiday on a known workday in the following weeks, and a team member who will be assigned the first dependent trade.
- [ ] AC2: **Apply template (desktop 1280x800, PM):** the Schedule tab's empty state says "No schedule yet"; "Apply template" with "Starter: Kitchen or bath remodel" and the chosen start date shows the summary (item count, finish date) and, on Confirm, the List view shows every item and the Gantt shows bars and arrows; the first item starts on the chosen date.
- [ ] AC3: **Slip a task:** the PM changes an item with dependents to start three workdays later (once through the item form, once by dragging its Gantt bar) and sees the **confirmation dialog listing the dependents** with old and new dates; the test asserts the list equals the expected set; after Confirm, through screen and API, every dependent moved exactly as far as needed skipping the weekend and the holiday, items with slack and non-downstream items did not move; a second pass with Cancel changes nothing.
- [ ] AC4: **Notification:** the assignee of a moved item received exactly one email about the shifted dates in the local mail catcher and one in-app notification naming the item and new date; the PM who made the change received none.
- [ ] AC5: **Permissions:** as the Field user, bars are not draggable, date fields are read-only, a direct API request to move an item returns 403, and the percent-complete quick control works and persists after reload.
- [ ] AC6: **Daily log from a phone (375x812, Field user, touch):** the bottom bar is visible; "+", "+ Log", project pick, notes in the rich-text field, a crew member, delays switched to yes (blocked until a reason is entered) and a photo through the file chooser with a fixture image (the camera is simulated by the chooser); after Save the log appears in the Daily logs tab with notes, Delay badge and photo thumbnail; the page never scrolls horizontally and the Save button is visible without scrolling.
- [ ] AC7: **Weather (manual):** while posting the phone log the Field user picks "Rain", enters high 54 and low 41 and sets precipitation to Yes; after Save the log detail shows "Rain, 54/41 °F, precipitation"; entering a low above the high shows the field error and blocks Save until fixed; editing the log to clear the weather shows "No weather recorded".
- [ ] AC8: **Visibility:** new items and logs are not shared by default; after the PM shares the log, the client-audience service (used by the portals) returns it with its photo while an unshared log is absent.
- [ ] AC9: **Punch from a photo (375x812, Field user):** "+ Punch item" with a fixture image, assigned to themselves, appears in My Tasks in the right group and completes with one tap.
- [ ] AC10: **Tenancy smoke:** a user of a second organization gets 404 opening the first project's schedule, tasks and logs by address. **Install smoke:** the manifest and service worker are served and the manifest has the required fields.
- [ ] AC11: Stability: dates are relative to the chosen Monday (no dependence on the real clock); three consecutive CI runs pass without retries; under 5 minutes; screenshots and trace saved on failure. The test joins the CI end-to-end job and its helpers (apply template, shift dialog, post log) are reusable by the Phase 1 full-loop test.

## Out of scope
- Sub portal, client portal, payment and change-order steps (later sprints).
- Any weather service (none exists), real phones, visual regression, performance measurement (covered in S4-007).

## Dependencies
- **Depends on (minimum set merged):** S4-001, S4-003, S4-004, S4-005, S4-006, S4-007, S4-009, S4-010, S4-011, S4-012, S4-013, S4-015. S4-008 and S4-014 are not required but should be merged first if ready.
- **Blocks:** Sprint 4 demo sign-off and the Sprint 4 phase gate.
- **Can be built in parallel with:** nothing unmerged; it can be written in steps as dependencies land (AC2 and AC3 after S4-009 and S4-007, AC6 after S4-015).

---

## Technical approach
*(cto-architect)*

Follows the S2-014 / S3-014 pattern (fresh organization per test through a local-only dev endpoint, dev login, role and label selectors, no retries). **Owns:** `e2e/tests/sprint4-demo.spec.ts`, `e2e/helpers/{schedule,scheduleExpect,dailyLog}.ts` (frontend-dev); `backend/app/dev/e2e_schedule_fixtures.py`, one `include_router` line in `backend/app/dev/router.py`, `backend/tests/dev/test_e2e_schedule_fixtures.py` (backend-dev). Reuses `e2e/helpers/fixtures.ts` (`createOrg`, `signInAs`, S2-014) and `e2e/helpers/mailpit.ts` (S3-014). No product code changes.

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** test support only, guarded exactly like S2-014's fixture (404 unless `DEV_LOGIN` and `APP_ENV == "local"`; registered in tenancy `GLOBAL_ROUTES` with reason "dev-only fixture").
- `POST /api/v1/dev/e2e/sprint4-project {organization_id}` → `{project_id, start_monday, holiday_date, users: {pm, field, trade}}`, all through services: a trade user (Field role, "Tara Trade") added to the organization; project "E2E Kitchen" (PM as manager, Field and trade on the team); `start_monday` = the first Monday at least 14 days after the organization's today; `holiday_date` = `start_monday + 9 days` (the Wednesday of the second week) created with S4-003's `add_holiday`; no schedule items (the test applies the template through the UI).
- `GET /api/v1/dev/e2e/audience-logs?project_id=…&audience=client` → calls S4-012's `list_logs_for_audience` with a system context of the project's organization and returns its JSON (AC8; there is no portal screen yet).
- The `e2e` compose profile already runs the queue and Mailpit. There is no weather setting or stub (manual weather only).

**Frontend (routes, screens, components, API calls):** e2e only.
- `e2e/helpers/scheduleExpect.ts`: an **independent oracle** (no import from the app, like S2-014's `decimal.ts`): `addWorkdays`, `workdayAfter`, `nextWorkday` for a Monday-to-Friday week plus the given holidays; `expectedMoves(items, links, changedId, newStart) -> Map<id, {start, end}>` (descendants only, earliest start = workday after predecessor end + lag, slack absorbs, 100% items stay). Inputs (items, links) are read through the API with the page's cookies after the template is applied; expected dates are never copied from server previews.
- `e2e/helpers/schedule.ts`: `applyTemplate(page, name, startDate)`, `openItem(page, title)`, `shiftDialog(page) -> {rows: {title, from, to}[], confirm(), cancel()}`, `dragBarBy(page, title, workdays)` (day zoom, pointer drag computed from bar boxes; the oracle gives the target date).
- `e2e/helpers/dailyLog.ts`: `postLogFromPhone(page, {project, notes, crew, delayReason, photo, weather?: {condition, high, low, precipitation}})`.
- `e2e/tests/sprint4-demo.spec.ts` (`test.describe.configure({retries: 0})`), steps:
  1. **AC1:** `createOrg` then `sprint4-project`; `signInAs` per role in separate browser contexts.
  2. **AC2 (desktop-chromium 1280x800, PM):** Schedule tab shows "No schedule yet"; Apply template → "Starter: Kitchen or bath remodel" → start `start_monday`; summary shows item count and a finish date; Confirm; List view row count equals the template's item count; switch to Gantt: one bar per item and at least one arrow; first item's start equals `start_monday`.
  3. Preparation through the UI: assign "Tara Trade" to the first dependent (successor) of the item to slip; add an item "E2E slack check" starting 30 workdays after its predecessor (a link with slack) so AC3's "slack did not move" is asserted on a known item.
  4. **AC3:** pick the first item that has successors; change its start +3 workdays in the item form → dialog rows equal `expectedMoves` (titles and dates, as a set) and at least one expected move crosses `holiday_date`; Confirm; assert every item's dates via the API equal the oracle (moved ones exactly, slack and non-downstream items unchanged). Then drag the same bar +3 workdays in the Gantt → dialog equals the new oracle → Confirm → API check. Then a third change (+1) → Cancel → API shows nothing changed.
  5. **AC4:** Mailpit: messages to Tara with subject "Schedule changed" equal 1 after the first apply (and 2 after the drag); the first contains the item title and new date; Tara's in-app notifications (`GET /api/v1/notifications` with Tara's context) contain one entry naming the item and the new date for that batch; messages to the PM with that subject = 0.
  6. **AC5 (Field):** in the Gantt, bars have no drag handles and a drag leaves dates unchanged; the item sheet's date inputs are read-only; `request.post("/api/v1/schedule-items/{id}/shift-apply", …)` with Field cookies → 403; set percent to 50 with the quick control, reload, still 50.
  7. **AC6 (mobile-chromium 375x812, Field, `hasTouch`):** bottom bar visible; "+" → "+ Log" → project (preselected or picked) → notes typed in the rich-text box with one bold word → crew: Tara → Delays on: Save shows the reason error until a reason is typed → photo with `setInputFiles` on "Choose from library" (the camera input is the same chooser) → weather (step 8) → Save (asserted `toBeInViewport()` before tapping); the log card shows the notes excerpt, "Delay" and a thumbnail; `scrollWidth <= 375` on each screen.
  8. **AC7 (inside the step 7 form):** first enter low 60 with high 54 → the low field shows "Low can't be above high" and Save is blocked; correct to low 41, condition "Rain", precipitation "Yes"; after Save the log detail shows "Rain, 54/41 °F, precipitation" and the card shows "Rain 54/41 °F"; then edit the log, clear the weather fields, save → detail shows "No weather recorded". No network request leaves for any non-app host (`page.on("request")` guard).
  9. **AC8:** API as PM: the new log and items have `visible_to_client: false`; `audience-logs` does not list the log; PM opens the log, turns on "Show to client", saves; `audience-logs` lists it with one media entry; a second unshared log is absent.
  10. **AC9 (mobile, Field):** "+" → "+ Punch item" with a fixture image → title "E2E punch", assignee self, due today → My Tasks shows it in "Due today" → one tap on its checkbox → it leaves the group and appears under "Done recently".
  11. **AC10:** the other-org owner opens `/projects/<id>/schedule`, `/tasks`, `/daily-logs` → the not-found screen each time. **Install smoke** (separate test, `E2E_PREVIEW_URL` = S4-015's `web-preview` service, because the dev server has no generated worker): `/manifest.webmanifest` has name, short name, start URL, standalone display, 192/512 icons; `/sw.js` returns 200 and a page load registers it.
- Fixtures: `e2e/fixtures/site-photo.jpg` (small JPEG with EXIF), reused for punch.

**Security and tenancy:** the fixture endpoints are dev-only (startup refusal plus per-handler guard), create data through services and never run outside local. The spec asserts the cross-organization 404 in the browser and the API 403 for Field.

**Tests to write (mapped to ACs):**
| AC | Test |
|---|---|
| AC1–AC10 | `e2e/tests/sprint4-demo.spec.ts` steps above (install smoke as its own test) |
| AC3 oracle | `e2e/helpers/scheduleExpect.spec.ts` (no browser): weekend skip, holiday skip, lag, slack, diamond, 100% item stays; same golden cases as `backend/tests/schedule/workday_cases.json` read through a read-only mount if convenient (backend-dev adds `./backend/tests/schedule:/fixtures/schedule:ro` to the `playwright` service), otherwise hand-written |
| AC11 | `retries: 0`; `test.step` durations with a total under 300,000 ms assertion; trace and screenshot `retain-on-failure` (already in the config); the orchestrator records three consecutive CI runs and `--repeat-each=3` locally |
| fixture | `backend/tests/dev/test_e2e_schedule_fixtures.py`: 404 when `DEV_LOGIN` off; creates the project, the trade member and the holiday; `start_monday` is a Monday ≥ 14 days ahead; audience route 404 outside local |

**Risks / open questions:**
1. Gantt drags in CI can be flaky; `dragBarBy` uses `page.mouse` with intermediate steps and waits for the preview response before releasing. If it stays flaky, the drag step uses keyboard move mode (S4-007 AC9), which exercises the same apply path.
2. The log date is the real "today" (logs cannot be future-dated), so the log and My Tasks steps use today; schedule steps use only fixture-relative dates (AC11).
3. AC4 says "exactly one email": the test checks the count per apply (one per user per batch), since the demo applies twice.

**Work split and order:** 1) backend-dev: fixture endpoints, router line, compose mount (optional), tests. 2) frontend-dev: helpers, oracle and its unit spec, demo spec. Written in steps as dependencies merge (AC2–AC5 after S4-007 and S4-009; AC6, AC9 after S4-015 half B; AC7 after S4-013); last to merge in the sprint.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
