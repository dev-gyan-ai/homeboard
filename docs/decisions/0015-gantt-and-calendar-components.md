# 0015: Gantt chart and schedule calendar components

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S4-002 (spike that validates this record), S4-007 (Gantt), S4-008 (calendar); reused read-only by S5-009 (client portal) and S6-010 (sub portal) |

## Context
`tech-stack.md` §2 says: "Gantt / calendar: **Frappe Gantt** or a custom SVG Gantt; **FullCalendar** for calendar views. Decided by a spike in the schedule sprint (license and fit)." MVP spec §8 requires the Gantt to handle 500 items per project smoothly; §11 asks "buy a commercial license (dhtmlx) or build". The roadmap lists "the Gantt scheduler takes longer than planned" as a key risk. Product constraint (S4-002): permissive license only (MIT, Apache, BSD), no per-seat or per-developer fee without a human decision.

What the Sprint 4 tickets need from the chart (S4-007 AC1 to AC15) is unusual for off-the-shelf Gantts:
- every drop or link **must not save** but go through our server-side shift preview and confirm dialog (S4-006), and bars snap to **our** workday calendar (organization work week plus holidays);
- dependents "ghost" to their new positions while dragging;
- touch: long-press picks up a bar while a swipe still scrolls; 44 px handles; a keyboard move mode;
- read-only reuse in the client and sub portals, where S5-001 AC6 forbids importing builder feature code;
- 500 items with about 400 links, no long task over 100 ms on a throttled CPU.

## Options considered (desk research 2026-12-12; numbers are to be measured by S4-002)

**Gantt**
1. **Frappe Gantt** (`frappe-gantt` 1.3.0, MIT, vanilla JS, about 0.5 MB unpacked, no runtime dependencies). Pros: permissive, small, has `holidays`/`ignore` for non-workdays, drag to move and resize, progress, arrows. Cons: **no drag-to-link**; **no TypeScript types**; imperative API we would wrap; its SVG chart draws every bar and arrow (no row virtualization); grouping only exists in its separate, newer HTML "Timeline" entry built for the Frappe desk; its own docs say drags work "with a mouse or pen; a finger scrolls", so touch dragging fails S4-007 AC9. **Fails hard requirements.**
2. **SVAR React Gantt** (`@svar-ui/react-gantt` 2.8.x, MIT core since 2.4, React 18/19, ships TypeScript types, virtualization, drag-to-link, weekend/holiday highlighting). Pros: closest open-source match; fast start. Cons: open-core: auto-scheduling, the working-time calendar, timeline markers (our "today" line), automatic summary progress and grouping by field are **PRO (paid)**, so we would intercept its store to stop it saving and re-implement snapping and phase rollups on top; about 16 `@svar-ui/*` runtime packages and its own pinned `date-fns` 3.6 (duplicate of ours); touch behavior (long-press vs. scroll) and keyboard move are undocumented; a small community (about 220 GitHub stars). Viable **fallback**.
3. **Commercial** (DHTMLX Gantt PRO, Bryntum Gantt). Pros: complete, proven at scale. Cons: per-developer licenses with yearly fees, needs a human money decision; heavy; we would still route every edit through our own engine. Rejected under the product constraint.
4. **Custom React Gantt (HTML bars plus one SVG layer for arrows), no library.** Pros: exactly our interaction model (drop, then preview, then confirm), our workday snapping, long-press and keyboard behavior under our control; a pure presentational component (`components/gantt/`, data in, events out) that the portals can import read-only; fixed-height rows make windowing a few lines of code (render only visible rows and the arrows touching them), so 500 or 1,000 items stay cheap; **no new dependency**. Cons: we own about 2,000 lines of TypeScript and their tests; touch details take care. The S4-007 ticket is already split into three increments (read-only, move and resize, link) so the effort is visible early.

**Calendar (month and week)**
1. **FullCalendar v7** standard plugins (`@fullcalendar/react@7` with the day-grid and list views; v7.0 June 2026, v7.1 September 2026; supports React 17 to 19). The standard plugins are **MIT**; only the premium plugins (resource, timeline, scheduler, print) are commercial, and we use none. Pros: multi-day bars laid out in lanes, "+N more" (`dayMaxEvents`), a `listWeek` view that is exactly the phone "vertical day list" (S4-008 AC12), locale-aware first weekday. Cons: about 40 to 60 KB gzipped in a lazily loaded chunk (to be measured); v7 is new, so we pin the minor version.
2. **Custom month grid.** Pros: no dependency. Cons: lane layout for multi-day bars and overflow handling are the hard part and FullCalendar already does them well.

## Decision
- **Gantt: build a custom React Gantt** in `frontend/src/components/gantt/` (HTML bars, one SVG overlay for arrows, row and column windowing, pointer events with a 400 ms long-press on touch). No Gantt library is added. Interactions call back into the schedule feature, which runs the server preview (S4-006) and debounced previews for ghosting (S4-007).
- **Calendar: FullCalendar v7 standard plugins only** (core, day grid, list; **no** interaction plugin, because the calendar is read-only; **no** premium plugin), loaded with a dynamic `import()` only when the Calendar view opens.
- **Fallback:** if the S4-002 prototype of the custom chart misses the budget below after its 1.5-day timebox, S4-007 uses **SVAR React Gantt (MIT core)**, with its store intercepted so nothing saves without our preview, and phases rendered as summary rows whose dates and progress we compute. If FullCalendar v7 fails the 375 px or 500-item checks, S4-008 builds a custom month grid and uses its own agenda list for the week view.

**Performance budget (proposed here, enforced as automated tests by S4-007 and S4-008):** measured in Chromium in the Playwright container with CPU throttling 4x (Chrome DevTools Protocol `Emulation.setCPUThrottlingRate`) and a `PerformanceObserver` for `longtask` entries:
| Check | Budget |
|---|---|
| Gantt, 500 items and 400 links: navigation to chart-ready mark | ≤ 2,000 ms |
| Gantt, 500 items: longest task during a scripted scroll through the whole chart, three zoom changes and one bar drag with ghosting | ≤ 100 ms |
| Gantt, 1,000 items: longest task during the same script | ≤ 500 ms |
| Gantt: DOM elements inside the chart at any time | ≤ 3,000 |
| Calendar, 500 items: month render | ≤ 1,000 ms |
| Lazy chunks (gzip, from the Vite manifest): Gantt chunk / calendar chunk | ≤ 60 KB / ≤ 80 KB |

**Portal reuse (S4-002 AC6):** yes. `components/gantt/` imports nothing from `features/**` and nothing from the API client; it takes `items`, `links`, `calendar`, `today` and `interactive: false | {callbacks}`. The client portal (S5-009) and sub portal (S6-010) render it with `interactive={false}` and audience-filtered data. Data shaping (items to rows, phases) lives in the component's pure `layout.ts`, so the portals don't need builder code.

## Consequences
- One new frontend runtime dependency: `@fullcalendar/react@7` (plus the core and plugin packages it requires at the same pinned minor version). No Gantt dependency; if the fallback is used, `@svar-ui/react-gantt` is added instead and this record is amended.
- We own the Gantt code; S4-007 must keep the chart pure (no data fetching) and cover snapping, windowing and keyboard handling with unit tests.
- The browser needs a small display-only workday helper for snapping (see DR-0018).
- `tech-stack.md` §2 Gantt/calendar row, once accepted: "Gantt / calendar | **Custom React Gantt** (`components/gantt`, no library); **FullCalendar v7** standard plugins (MIT, day grid and list, lazy-loaded) | DR-0015; budget tests in S4-007/S4-008". Spec §11 item 5 can be closed as "build".

## Spike results
*(filled by S4-002: measured numbers per candidate, yes/no table per requirement, screenshots, recommendation confirmed or switched to the fallback)*
