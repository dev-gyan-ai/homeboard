# S4-007: Gantt view (500 items smooth; drag to move, resize and link)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling |
| Size | L |
| Dependencies | S4-002 (accepted decision record), S4-004, S4-005, S4-006 |
| Branch | `ticket/S4-007-gantt-view-with-drag-move-resize-and-link` |

---

## User story
As a **project manager**, I want **to see the whole job as a Gantt chart and drag bars to slip a trade or draw a line to link two items**, so that **I can reshape the schedule in seconds and see what else moves**.

## Context
M6 views: "Gantt (drag to move or resize, drag to link)". Spec §8: the Gantt handles 500 items per project smoothly. The library approach is the one accepted in the S4-002 decision record. Built in three increments inside one branch (read-only chart, then move and resize, then linking) so each can be reviewed and merged as a commit; if time runs short the third increment can move to its own follow-up ticket. Interactions end in the S4-006 preview and confirm dialog. The chart takes items and links as plain input with an `interactive` switch so the client portal (Sprint 5, shared items only) and sub portal (Sprint 6) can reuse it read-only.

## Acceptance criteria
**A. Read-only chart**
- [ ] AC1: Given a project with items, when a user with `schedule.view` opens the Gantt view, then they see a left list (title, start, end) and a timeline with a bar per item in the item's color, a percent-complete fill, the title, and a marker for today in the organization's time zone.
- [ ] AC2: Items group under collapsible phase headings ("No phase" for the rest) showing the phase's date range and duration-weighted average progress; arrows draw each finish-to-start link and follow rows when phases collapse; weekends and holidays (S4-003) are shaded.
- [ ] AC3: Day, week and month zoom, a "Today" button, horizontal panning inside the chart with the left list fixed, opening fitted to the project's range; selecting a bar or row opens the item sheet (S4-004), editable according to the user's permissions.
- [ ] AC4: Performance: with 500 items and about 400 links, first render in under 2 seconds on the CI runner and no long task over 100 ms while scrolling the whole chart and zooming (automated browser test; thresholds from the decision record); with 1,000 items no long task over 500 ms.
- [ ] AC5: Accessibility: bars are focusable in date order with title, dates and progress read out; colors are never the only carrier of meaning; the List view is the text alternative.
- [ ] AC6: The chart takes plain items and links and an `interactive` switch; a test renders it read-only with only shared items and no editing controls.

**B. Move and resize**
- [ ] AC7: A `schedule.edit` user dragging a bar sees it follow the pointer, **snap to whole workdays** (never weekends or holidays) and show a tooltip with the new dates; dragging the right edge changes the duration (1 to 365). On drop the S4-006 preview runs: when others would move the dialog lists them and bars update only after Confirm; when none move it saves immediately; Cancel or Escape restores the bar.
- [ ] AC8: Dragging earlier stops at the earliest date predecessors allow with a message ("Can't start before Framing finishes"); dependents ghost to their new positions during the drag, smoothly at 500 items (no long task over 100 ms).
- [ ] AC9: Touch: a long press picks up a bar (a swipe still scrolls the chart), resize handles are at least 44 px, and two-finger gestures never move a bar. Keyboard: Enter on a focused bar starts move mode, arrows move one workday (Shift: a week), Enter confirms, Escape cancels, with the new dates announced.
- [ ] AC10: On failure (network, concurrent change) the bar returns to its saved position with a clear message; unsaved dates never appear saved.

**C. Link**
- [ ] AC11: Dragging from a bar's end handle to another bar creates a finish-to-start link with lag 0; a satisfied link saves, a violating one uses the S4-006 dialog; a cycle, self-link or duplicate removes the line and shows the S4-005 message.
- [ ] AC12: Clicking an arrow opens a panel ("Framing, then Roofing, +2 workdays") with a lag field (0 to 365) and Remove (removing moves nothing). Touch and keyboard alternative: the bar menu "Link to…" opens a full-screen searchable list of the project's items. Starting a link drag stays under a 100 ms long-task limit at 500 items.

**Cross-cutting**
- [ ] AC13: Permissions: bars are draggable, resizable and linkable only for `schedule.edit` holders; Field and Office get read-only bars (no handles), and forced API requests return 403 (tested at the API); Client and Sub get 403. Tenancy: another organization's project returns 404 and no data; interaction uses only the S4-005 and S4-006 endpoints, and a foreign item id cannot be linked or moved.
- [ ] AC14: Mobile: at 375 px the page has no horizontal scroll, the timeline pans inside its container, the list column can collapse, zoom and Today have 44 px targets, the default schedule view on phones remains List with Gantt one tap away, and dragging works inside the chart without blocking page scroll.
- [ ] AC15: Empty and edge states: no items shows the S4-004 empty state; same-start items sort stably; a one-day item is a visible, tappable bar; items far in the past or future do not break the range.

## Out of scope
- Critical path highlighting, baselines, resource view, printing, PDF export, dragging between phases, multi-select, undo.
- Dragging in the calendar, link types other than finish-to-start.
- Showing the chart in the client or sub portal (Sprints 5 and 6 reuse the component).

## Dependencies
- **Depends on:** S4-002 (library decision accepted), S4-004 (items), S4-005 (links, engine), S4-006 (preview and apply), S4-003 (calendar shading).
- **Blocks:** S4-016 (the e2e drags a bar).
- **Can be built in parallel with:** S4-008, S4-009, S4-010 to S4-015 (different files). Increment A can start as soon as S4-002, S4-004 and S4-005's link endpoints are merged, before S4-006.

---

## Technical approach
*(cto-architect)*

Built on **DR-0015** (custom React Gantt, no library; SVAR React Gantt MIT core as the fallback if S4-002 flips the decision) and **DR-0018** (`lib/workdays.ts` for snapping). **Owns:** `frontend/src/components/gantt/**` (portal-safe), `features/schedule/views/gantt/**` (fills the S4-001 `GanttView.tsx` slot), `e2e/tests/gantt-performance.spec.ts`. **Internal split (size L), one branch, three reviewed commits:** A read-only chart (AC1–AC6), B move and resize (AC7–AC10), C link (AC11–AC12); if time runs short C becomes a follow-up ticket "S4-007b".

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** none. The view uses existing endpoints only: `GET …/schedule-items?limit=1000` (S4-004), `GET …/schedule-links` (S4-005), `GET /schedule/calendar` (S4-003), `POST /schedule-items/{id}/shift-preview` and `shift-apply`, `POST …/schedule-links/preview` and `apply` (S4-006). Forced API calls by Field/Office are already 403 there (AC13 tested at the API in S4-004/S4-005/S4-006; one extra assertion here).

**Frontend (routes, screens, components, API calls):**

*`components/gantt/` (pure presentational; imports nothing from `features/**` or the API client; lint rule `no-restricted-imports` scoped to this folder):*
```ts
type GanttItem = {id: string; title: string; start: string; end: string; durationWorkdays: number; percent: number; color: ScheduleColor; phase: string | null};
type GanttLink = {id: string; predecessorId: string; successorId: string; lagWorkdays: number};
type GanttCalendar = {workdays: readonly number[]; holidays: readonly {date: string; name: string}[]};
type Zoom = "day" | "week" | "month";
type GanttInteractions = {
  onSelect(itemId: string): void;
  onMoveRequest(itemId: string, change: {start?: string; durationWorkdays?: number}): Promise<"saved" | "cancelled" | "failed">;
  onDragPreview(itemId: string, change: {start?: string; durationWorkdays?: number} | null): void;  // debounced by the caller
  onLinkRequest(predecessorId: string, successorId: string): Promise<"saved" | "cancelled" | "failed">;
  onLinkSelect(linkId: string): void;
  ghosts: ReadonlyMap<string, {start: string; end: string}>;                              // dependents' preview positions
  clampMessage: string | null;                                                           // "Can't start before Framing finishes"
};
type GanttChartProps = {items: readonly GanttItem[]; links: readonly GanttLink[]; calendar: GanttCalendar; today: string;
  zoom: Zoom; onZoomChange(z: Zoom): void; interactive: false | GanttInteractions; labels?: {noPhase: string}};
```
Files: `GanttChart.tsx` (layout shell: fixed left list column, collapsible below 768 px; scrolling timeline; toolbar with zoom segmented control and "Today", 44 px), `layout.ts` (pure: phase grouping with "No phase" last, collapse state, phase range and **duration-weighted** progress `round_half_up(sum(p*d)/sum(d))`, stable sort by start then title then id, x-scale: day 32 px / week 12 px / month 4 px per day, range = min start − 7 days to max end + 14 days, clamped to 5 years so far-past/far-future items don't explode, AC15), `windowing.ts` (pure: visible row slice from `scrollTop`, fixed 40 px rows + 8-row overscan; visible day range from `scrollLeft`), `Bars.tsx` (absolutely positioned HTML bars: color fill, percent fill, title, 1-day bars at least 12 px wide with a 44 px invisible hit area), `Arrows.tsx` (one `<svg>` overlay; only links with at least one end in the visible row slice; orthogonal path with arrowhead; links to collapsed phases attach to the phase row, AC2), `Shading.tsx` (non-workday columns and holiday tooltips via `lib/workdays.ts`; hidden at month zoom except holidays), `TodayLine.tsx`, `useBarDrag.ts`, `useLinkDrag.ts`, `useBarKeyboard.ts`.
- **Interaction model (B):** pointer events. Mouse: drag immediately. Touch: a 400 ms long-press (no more than 8 px movement) picks up a bar; until then `touch-action: pan-x pan-y` keeps native scrolling; after pickup the chart sets `touch-action: none` on the container and calls `preventDefault` on `pointermove`; a second pointer cancels (AC9). Positions snap to whole workdays: `start = cal.nextWorkday(dayAt(x))` and the bar end recomputed with `addWorkdays` (display only). Right-edge handle (44 px hit target) changes duration 1..365. A tooltip shows "Tue, Mar 4 – Fri, Mar 14". While dragging, `onDragPreview` fires when the snapped date changes; the view debounces it (150 ms, aborting the previous request) into `shift-preview` and passes back `ghosts` (dependents drawn as dashed outlines) and `clampMessage` (from `rejection`: the bar stops at `earliest_start`, AC8). On drop → `onMoveRequest`; the bar stays at the drop position in a "pending" style until the promise resolves; `cancelled` or `failed` animates it back (AC7, AC10). Escape during drag cancels.
- **Keyboard (AC5, AC9):** bars are `role="button"` in date order (`tabIndex` roving within the visible slice; the list column offers the full order), `aria-label="Framing, Mar 3 to Mar 7, 40% complete"`. Enter starts move mode, ArrowLeft/Right ±1 workday, Shift ±5 workdays, Enter confirms (`onMoveRequest`), Escape cancels; an `aria-live="polite"` region announces "Framing moved to Tue, Mar 4 to Mon, Mar 10".
- **Link (C, AC11–AC12):** a 44 px end handle on each bar; dragging draws a rubber-band line; dropping on another bar → `onLinkRequest(pred, succ)`. Clicking an arrow → `onLinkSelect`. Starting a link drag does no layout work beyond the overlay line.
- **Read-only (AC6):** `interactive={false}` renders no handles, no drag listeners, no keyboard move mode; bars still focusable with labels.

*`features/schedule/views/gantt/GanttView.tsx` (data wiring):* loads items, links and calendar (three parallel queries), maps to chart props, `today` from S3-001's `useOrgTimeZone()` (`lib/datetime.ts`) via `new Intl.DateTimeFormat("en-CA", {timeZone: tz}).format(new Date())` (no extra library), `zoom` from `search.zoom`; `interactive` only when `usePermission(PERM.scheduleEdit)` (AC13), else `false` with `onSelect` still opening the item sheet (`navigate({search: {item: id}})`; editable per the sheet's own permission rules, AC3). Interactions call `useScheduleChange(projectId).moveItem / addLink` (S4-006) and render its `dialog`; ghosts via `useMutation` on `shift-preview`. `views/gantt/LinkPanel.tsx`: "Framing, then Roofing, +2 workdays", lag stepper 0–365 (`changeLag`), Remove (`DELETE /schedule-links/{id}`, confirm, moves nothing). `views/gantt/LinkToSheet.tsx`: the bar menu "Link to…" opens a full-screen searchable item list (touch/keyboard alternative, AC12). Empty project → S4-004's `ScheduleEmptyState` (AC15). Loaded lazily (`React.lazy`) so the chunk is only fetched for the Gantt view.

*Performance (AC4):* `GanttChart` calls `performance.mark("gantt-ready")` after the first painted frame. `e2e/tests/gantt-performance.spec.ts` (Playwright, Chromium project, in the e2e CI job): seeds a project with 500 items and about 400 links through the API (batched creates + links as the PM; helper reusable with 1,000 items), sets CPU throttling 4x through CDP, opens the Gantt, asserts navigation→`gantt-ready` ≤ 2,000 ms (budget from DR-0015, CI runner noted), runs the scripted scroll/zoom/drag while a `longtask` observer collects entries and asserts max ≤ 100 ms (500 items) and ≤ 500 ms (1,000 items), and asserts chart DOM elements ≤ 3,000. S4-008's `scripts/postbuild-checks/chunk-sizes.mjs` (already lists the Gantt chunk) fails the build if it exceeds 60 KB gzip; this ticket does not edit that script.

**Security and tenancy:**
- The chart only renders what the S4-004/S4-005 endpoints return for the signed-in organization; another organization's project 404s at those endpoints and the view shows the frame's not-found state (AC13).
- No client-side save path: every move or link goes through S4-006's server preview and apply, which recheck permission, tenancy and the plan signature.
- `components/gantt` takes plain data, so portals can reuse it without importing builder code (S5-001 AC6).

**Tests to write (mapped to ACs):** Vitest + RTL next to the components; Playwright as named.
| AC | Tests |
|---|---|
| AC1 | `GanttChart.test.tsx`: list columns, one bar per visible item with color class, percent fill width, today line at the org-local date (time zone where UTC differs) |
| AC2 | `layout.test.ts`: phase grouping, "No phase", phase range and weighted progress; collapse hides rows and re-anchors arrows; shading for weekends and holidays from the calendar |
| AC3 | zoom switch changes scale; "Today" scrolls to today; initial scroll fits the project range; bar click calls `onSelect`; GanttView opens the sheet via `item` search param |
| AC4 | `e2e/tests/gantt-performance.spec.ts` (budgets above); `windowing.test.ts` (row and column slices, overscan) |
| AC5 | focus order by date, `aria-label` text, colors also carried by phase text/labels; List view link present |
| AC6 | `GanttChart.readonly.test.tsx`: `interactive={false}` with shared-only items renders no handles and ignores pointer drags |
| AC7 | `useBarDrag.test.ts` (snap skips weekend/holiday, resize 1..365, tooltip text); GanttView: drop with moves opens the S4-006 dialog and bars stay until Confirm; drop without moves saves; Cancel/Escape restores |
| AC8 | clamp at `earliest_start` with message; ghosts rendered from preview response (mocked) |
| AC9 | touch: long-press 400 ms picks up, a quick swipe does not (pointer event simulation); two pointers cancel; handles ≥ 44 px; keyboard move mode and live-region text |
| AC10 | network failure and 409 return the bar with a message (mocked `moveItem` outcomes) |
| AC11 | `useLinkDrag.test.ts`: drop on bar calls `onLinkRequest`; cycle/self/duplicate `rejected` removes the line and shows the server message |
| AC12 | `LinkPanel.test.tsx` (lag stepper, Remove confirm), `LinkToSheet.test.tsx` (search, 44 px rows); perf script includes a link-drag start |
| AC13 | GanttView: Field/Office get `interactive={false}`; one API test `tests/schedule/test_items_permissions.py::test_field_forced_shift_apply_403` (backend-dev adds it alongside S4-006's suite) |
| AC14 | mobile tests at 375 px: no page horizontal scroll (timeline scrolls inside), list column collapse, 44 px zoom/Today; default view List on phones (S4-001 test) |
| AC15 | empty state reuse; same-start stable order; 1-day bar visible and tappable; far-past/future range clamp |

**Risks / open questions:**
1. Touch long-press behaves differently on iOS Safari; a real-phone check on both platforms is part of Test evidence (S4-002 learnings apply).
2. Ghosting depends on preview latency (typically 100–300 ms); the dragged bar itself always follows the pointer locally.
3. If DR-0015 switches to SVAR, `components/gantt` wraps SVAR behind the same props and this design's interaction rules (intercept updates, our snapping, our dialog) still apply.

**Work split and order:** frontend-dev only (plus the one backend test noted for AC13): increment A, then B, then C, each a reviewed commit; perf spec with A. Starts after S4-006 merges and DR-0015 is accepted (increment A may start after S4-005). **Parallel with** S4-008, S4-009, S4-010 to S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
