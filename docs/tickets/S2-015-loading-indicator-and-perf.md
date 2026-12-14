# S2-015: Global loading indicator and page performance investigation

| Field | Value |
|---|---|
| Status | in-review (approved by the human's request 2026-12-13) |
| Sprint / Phase | Sprint 2 |
| MVP module | Cross-cutting (app shell, performance) |
| Size | M |
| Dependencies | none (no new tables) |
| Branch | `ticket/S2-015-loading-and-perf` |

---

## User story
As a **builder using the app**, I want **a visible loading indicator and faster page loads**, so that **I know the app is working and don't wait on blank or stalled screens**.

## Context
Pages sometimes take a long time to load on localhost, with no feedback while they do. This ticket (1) adds a global thin progress bar and (2) measures where time goes and fixes only clear, low-risk causes. Larger changes become follow-up tickets. It supports the mission principle of a simple, trustworthy experience for non-technical users.

## Acceptance criteria
- [ ] AC1: Given a route navigation or any query or mutation that finishes in under the delay (about 150-200 ms), when it runs, then no progress bar is rendered.
- [ ] AC2: Given a route is pending (TanStack Router) or at least one query or mutation is in flight (`useIsFetching` / `useIsMutating`) for longer than the delay, when the delay elapses, then a thin bar is shown at the top of the page.
- [ ] AC3: Given the bar is visible, when all pending routes, queries and mutations complete, then the bar is removed.
- [ ] AC4: Accessibility: the bar has `role="progressbar"` with an accessible name, and a polite live region announces "Loading…" while visible.
- [ ] AC5: Given `prefers-reduced-motion: reduce`, when the bar is shown, then it has no animation (static indicator).
- [ ] AC6: The bar uses Tailwind only and adds no new dependency; Vitest tests cover AC1 to AC5 using fake timers.
- [ ] AC7: `docs/reviews/S2-015-performance-findings.md` exists with a table (page, what's slow, measured time, cause, fix) covering Home dashboard, Leads board, Projects, Estimates list, estimate editor sheet and catalog. It also records SQL query counts per endpoint (N+1 check), Vite dev first-load time, Windows bind-mount polling effect and api container cold start.
- [ ] AC8: Each fix applied (indexes, N+1, dev config only) records a before and after timing in the findings doc. Bigger changes are listed as proposed follow-ups, not implemented.
- [ ] AC9: No API response shape changes (OpenAPI schema unchanged, API client not regenerated), any new migration only adds indexes, and all existing backend and frontend tests, lint and type-checks stay green.

## Out of scope
- CI backend test speed
- e2e files and Playwright tests
- Production infrastructure and Vercel settings
- Caching layers, pagination redesigns or other larger changes (propose as follow-ups)
- New tables or API shape changes

---

## Technical approach
*(cto-architect)*

Orchestrator (measure-first, no CTO design needed: no tables, endpoints or stack changes). Global bar: one `GlobalLoadingBar` in the root route reading TanStack Router pending state and `useIsFetching`/`useIsMutating`, 200 ms show delay, Tailwind only. Performance: measured in a throwaway stack, see `docs/reviews/S2-015-performance-findings.md`; the fixes are dev-server config only (`frontend/vite.config.ts`): DNS cache for the `/api` proxy agent, 1 s polling interval, `server.warmup`. No backend change was justified by the numbers.

## Build notes

Frontend (loading bar):
- `frontend/src/components/GlobalLoadingBar.tsx`: busy = router `status === "pending" || isLoading` OR `useIsFetching() + useIsMutating() > 0`. A 200 ms timer (`LOADING_BAR_DELAY_MS`) must elapse in continuous busy state before it renders; the timer cleanup resets it, so any idle gap restarts the delay. Fixed top, 3 px, `z-[100]`, `pointer-events-none`, `bg-primary`, no layout shift. `role="progressbar"` `aria-label="Loading"` plus a visually hidden `aria-live="polite"` "Loading…".
- Motion: `motion-safe:animate-loading-bar` (sliding 40% bar) and `motion-reduce:w-full motion-reduce:animate-none` (static full bar). Keyframe `loading-bar` and `--animate-loading-bar` added to `frontend/src/styles/globals.css` in a Tailwind v4 `@theme` block.
- Mounted once in `frontend/src/routes/__root.tsx`.
- `frontend/vite.config.ts` (orchestrator): DNS cache for the `/api` proxy agent (10 s, refreshed in the background, failures never cached), chokidar polling interval 1 s, `server.warmup`; the frontend developer added only lint fixes to it.
- Only polling in the app: files/photos lists refetch every 5 s while a thumbnail is pending (`PENDING_REFETCH_MS`); these count as fetching but are usually under the delay.

## Test evidence

`frontend/src/components/GlobalLoadingBar.test.tsx` (7 tests):
- AC1: "does not show when busy for less than the delay (AC1)"
- AC2: "shows after the delay while a query is in flight...", "shows while a mutation is in flight...", "shows while a route is pending..."
- AC3: same tests assert removal when idle
- AC4: "has an accessible name and a polite live region (AC4)"
- AC5/AC6: "is non-animated under reduced motion and does not block clicks or layout (AC5, AC6)"

## Review

**Round 1 (light review, code-reviewer, 2026-12-13): APPROVE.** 0 blocking, 6 advisory. See [docs/reviews/S2-015-review.md](../reviews/S2-015-review.md). Advisories: A1 Build notes misdescribe the `vite.config.ts` change; A2 `cachedLookup` returns `[]` instead of `ENOTFOUND` for an empty family match and ignores string families; A3 stale IP can be used up to ~30 s after an api container IP change, plus an unguarded cache overwrite in the failure handler; A4 findings doc quotes slightly different numbers for the same measurement; A5 background refetches can flash the bar; A6 AC5 tested by class names only. Loading bar tests: 7 passed in Docker.

**Fixes after round 1 (orchestrator):** A1 Build notes corrected. A2 empty family match now returns `ENOTFOUND` (also with `all`), and the string families `"IPv4"`/`"IPv6"` are honoured. A3 TTL lowered to 10 s (refresh stays in the background) and the failure handler only touches the cache when its own entry is still current. A4 the findings doc now says the numbers come from separate runs. A5 kept: the human asked for any query or mutation to count; 200 ms delay hides fast background refetches. A6 kept as a note (jsdom cannot evaluate media queries; the bar was checked in a real browser: it appeared at about 190 ms, 3 px high and animated, and hid when idle).
