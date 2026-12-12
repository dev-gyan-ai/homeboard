# S4-002: Spike: choose the Gantt and calendar approach (decision record)

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling (spike) |
| Size | S |
| Dependencies | none (can start on day 1) |
| Branch | `ticket/S4-002-gantt-and-calendar-library-spike` |

---

## User story
As a **developer building the schedule views**, I want **a measured, written decision on the Gantt and calendar components**, so that **the Gantt ticket (S4-007) and the calendar ticket (S4-008) start on a library that meets our performance, touch, license and typing needs, instead of finding out halfway**.

## Context
The tech stack says "Frappe Gantt or a custom SVG Gantt; FullCalendar for calendar views, decided by a spike in the schedule sprint (license and fit)". The roadmap lists "the Gantt scheduler takes longer than planned" as a key risk, and MVP spec §8 requires the Gantt to handle 500 items per project smoothly. Spec §11 asks whether to buy a commercial component (dhtmlx) or build. Product constraint: no per-seat or per-developer commercial license without a human decision (honest pricing, small team). This ticket produces a **decision record**, not shipped UI. The prototype code is throwaway and is **not merged** into `main`; its measured numbers and screenshots go into the ticket and the record.

## Acceptance criteria
- [ ] AC1: Given the candidate approaches (Frappe Gantt, a custom SVG or canvas Gantt, and at least one other open-source option the developer finds worth testing), when the spike is done, then each is prototyped in the real React and TypeScript app shell with the **same 500-item test project** (about 40 phases, a mix of chains and parallel items, about 400 dependency links).
- [ ] AC2: For each candidate the ticket records measured numbers: time to first render of 500 items, longest frame or long task while scrolling and zooming through the whole chart, and DOM node count; measured on the same machine with 4x CPU throttling, so results are comparable.
- [ ] AC3: For each candidate the ticket records a yes/no with evidence for every requirement: drag to move and resize bars snapping to whole workdays, non-workday shading from a supplied calendar, drag from one bar to another to create a link, dependency arrows, progress fill, grouping by phase, today marker, zoom levels (day, week, month), works with touch (long-press to drag without blocking page scroll) at 375 px, keyboard alternative for moving a bar, strict TypeScript types without `any`, license (must be permissive: MIT, Apache or BSD; no paid license), bundle size added, and can be lazy-loaded.
- [ ] AC4: FullCalendar is checked the same way for month and week views: license of the packages we would use (core, day grid, time grid, list) with any premium-only plugin excluded, bundle size, 500 items in a month, a list-style week view that works at 375 px, and strict typing. If it fails a requirement, one alternative is evaluated.
- [ ] AC5: Given the evidence, the CTO writes a decision record in `docs/decisions/` (next free number) that names the chosen Gantt approach and calendar library, the rejected options with reasons, the added dependencies and bundle cost, and **how the 500-item budget will be enforced as an automated test** (the budget numbers are proposed here and approved by the human).
- [ ] AC6: The record states whether the chosen Gantt component can be reused read-only for the client portal (Sprint 5, shared items only) and the sub portal (Sprint 6), and what that implies for how the chart is split (data in, rendering out).
- [ ] AC7: If no open-source option meets the requirements, the record says so plainly with a cost and time estimate for the custom build and for a commercial license, and the human decides before S4-007 starts. S4-007 and the calendar half of S4-008 are not started until the record is accepted.

## Out of scope
- Shipping any production UI, API or tests beyond the throwaway prototypes.
- Critical path, baselines and cross-project scheduling (deferred by the roadmap).
- Choosing the rich-text editor (already Tiptap in the tech stack).

## Dependencies
- **Depends on:** nothing. It needs only the existing frontend skeleton (S0-005).
- **Blocks:** S4-007 and the calendar half of S4-008 (they need the accepted decision record), and indirectly S4-016.
- **Can be built in parallel with:** every backend ticket (S4-001, S4-003 to S4-006), S4-009 to S4-013 and S4-015. It touches no shared files.

---

## Technical approach
*(cto-architect)*

**Desk research is done** (2026-12-12) and recorded in **DR-0015 (proposed)**: build a **custom React Gantt** (no library), **FullCalendar v7 standard plugins** for month/week, **SVAR React Gantt (MIT core)** as the Gantt fallback. Findings that settle part of the question without code: Frappe Gantt 1.3.0 has no drag-to-link, no TypeScript types, no row virtualization in its SVG chart, and its own docs say a finger scrolls rather than drags (fails AC3 hard gates); DHTMLX/Bryntum are per-developer commercial licenses (excluded by the product constraint); SVAR's MIT core lacks the working-time calendar, timeline markers and automatic summary progress (PRO). What desk research **cannot** settle is whether the custom chart meets the 500-item budget and the long-press/scroll behavior on a phone within reasonable effort. So this ticket stays, **timeboxed to 1.5 developer-days**, as a prototype that validates or flips DR-0015. It is not folded into S4-007.

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** none. Test data comes from a static fixture generator, not the API.

**Frontend (routes, screens, components, API calls):** throwaway branch `spike/S4-002-gantt` (kept, **not merged**; S4-007 may copy code from it):
- `frontend/src/spike/fixture.ts`: deterministic generator (seeded PRNG) for the AC1 project: 500 items, 40 phases, about 400 finish-to-start links (chains plus parallel branches), US federal holidays for one year, Monday to Friday.
- A dev-only route `/__spike/gantt?lib=custom|svar|frappe` and `/__spike/calendar` (registered only when `import.meta.env.DEV`).
- **Custom candidate** (the bulk of the timebox): fixed 40 px rows, HTML bars, one SVG overlay for arrows of visible rows, vertical and horizontal windowing, day/week/month zoom, weekend/holiday shading, today line, pointer-event drag with a 400 ms long-press on touch (`touch-action: pan-x pan-y` on the chart, switched to `none` only after the long-press fires), snapping to workdays with a throwaway workday helper, a link drag between two bars. No API calls, no preview dialog.
- **SVAR candidate** (about 2 hours): `@svar-ui/react-gantt` with the fixture mapped to tasks and summary rows, `api.intercept("update-task")` returning `false` to prove a drop can be stopped; measure only.
- **Frappe candidate** (about 1 hour): render the fixture once and measure first render and DOM size; requirement table filled from the evidence above.
- **Calendar:** `@fullcalendar/react@7` with day-grid month and `listWeek`, 500 fixture items, at 375 px and 1280 px; check `dayMaxEvents`, locale first weekday, multi-month spans.
- **Measurement harness** (`e2e/spike/measure.spec.ts`, Playwright in the Docker profile, not added to CI): CDP `Emulation.setCPUThrottlingRate {rate: 4}`, `performance.mark("chart-ready")` after the first paint of rows, a `PerformanceObserver({type: "longtask", buffered: true})`, a scripted scroll top-to-bottom and left-to-right, three zoom changes and one bar drag; DOM count via `document.querySelectorAll("[data-gantt] *").length`; bundle size from `vite build` + `dist/.vite/manifest.json` (gzip measured with `zlib` in the script). Touch: Playwright mobile Chromium with `hasTouch` (long-press = `touchscreen` down, 450 ms wait, move) plus one manual check on a real phone (recorded with screenshots).

**Security and tenancy:** no real data; the spike route never ships (dev-only and on an unmerged branch).

**Tests to write (mapped to ACs):**
| AC | Evidence |
|---|---|
| AC1 | the three candidates and the calendar run on the same fixture in the app shell (screenshots in the ticket) |
| AC2 | a table in "Test evidence": first render (ms), longest task (ms), DOM nodes, per candidate, 4x throttling, same machine |
| AC3 | the yes/no requirement table per candidate with a one-line evidence note each (code link, doc link or measurement) |
| AC4 | FullCalendar license per package (MIT for core, daygrid, list; no premium plugin imported), gzip size, 500-item month render time, `listWeek` at 375 px screenshot, TypeScript strict build passing |
| AC5 | the CTO fills DR-0015 "Spike results" and confirms or switches the decision; the budget table in DR-0015 is proposed for human approval |
| AC6 | DR-0015 "Portal reuse" paragraph confirmed by the custom prototype (component takes plain props, `interactive={false}` renders without handles) |
| AC7 | if both the custom prototype and SVAR miss the budget, DR-0015 is amended with the custom-build estimate and a commercial quote, and the human decides before S4-007 starts |

**Risks / open questions:**
1. Long-press drag vs. native scroll differs between iOS Safari and Android Chrome; the real-phone check is mandatory, emulation alone is not enough.
2. FullCalendar v7 moved plugin imports to sub-paths of the React package; confirm the exact package names at install and pin the minor version.
3. **Suggestion for product-manager:** AC1/AC3 ask to "prototype" every candidate; for Frappe, which fails hard gates on paper, a render-and-measure pass (no interaction work) is proposed as sufficient evidence.

**Work split and order:** 1) frontend-dev only: fixture, three prototypes (custom first), calendar check, measurement script, numbers and screenshots into Test evidence (1.5 days max). 2) cto-architect: fill DR-0015 "Spike results", keep or switch the decision, hand to the human for acceptance. No backend work. **Parallel with** every S4 ticket; blocks S4-007 and the calendar part of S4-008 until DR-0015 is accepted.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
