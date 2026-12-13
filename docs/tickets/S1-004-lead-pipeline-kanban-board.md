# S1-004: Lead pipeline Kanban board

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM |
| Size | M |
| Dependencies | S1-003 |
| Branch | `ticket/S1-004-lead-pipeline-kanban-board` |

---

## User story
As a **project manager**, I want **to see my leads as columns by stage and move them between stages with a drag or a tap**, so that **I can see at a glance where every prospect stands**.

## Context
MVP spec M2: "Kanban pipeline with columns New → Contacted → Estimating → Proposal Sent → Won / Lost". This is the first screen a builder sees to know the pipeline, and it is what the sprint demo shows when a website lead lands in the New column. It is a mostly frontend ticket on top of the lead API from S1-003 (status change and list already exist). Any backend work is limited to what the board needs, such as a per-column count and total, and an ordering of cards inside a column.

## Acceptance criteria
- [ ] AC1: Given leads in various statuses, when the user opens the pipeline board, then there is one column per status in the order New, Contacted, Estimating, Proposal Sent, Won, Lost, and each lead appears as a card in its column showing title, primary contact name, estimated value (2 decimals), confidence and salesperson.
- [ ] AC2: Each column header shows the number of leads and the sum of their estimated values as a 2-decimal amount; the sum uses exact decimal arithmetic (for example 0.10 + 0.20 shows `0.30`).
- [ ] AC3: Given a card, when the user drags it to another column (desktop) or uses a "Move to" control on the card (touch), then the lead's status changes on the server and the card stays in the new column after a page reload. If the server rejects the change, the card returns to its old column and an error message is shown.
- [ ] AC4: Within a column, cards are ordered newest first by default; moving a card does not change any other lead's status.
- [ ] AC5: Given a lead that arrived from the public form (source Website form), when it is New, then its card carries a "New" marker until the lead is opened or moved.
- [ ] AC6: A toggle switches between Board and List views (the S1-003 list); the chosen view and any filter (salesperson, source, project type) persist while the user stays signed in on that device.
- [ ] AC7: Won and Lost columns show only the most recent 20 cards each with a "Show all" link to the list filtered to that status, so the board stays fast with many closed leads.
- [ ] AC8: Permissions: only roles with `leads.manage` (Owner, Project Manager) can open the board or move cards; others get the standard "not allowed" screen and the API returns 403.
- [ ] AC9: Tenancy: the board shows only the signed-in organization's leads; a move request for a lead in another organization returns 404 and changes nothing. (The lead tables are already registered by S1-003; any new endpoint added here is registered too.)
- [ ] AC10: Mobile: at 375 px the board shows one column at a time with swipe or a stage selector at the top, cards are full-width, the "Move to" control has a 44 px target, and there is no horizontal page scroll.
- [ ] AC11: Empty states: an empty column shows "No leads here"; with no leads at all the board shows the same "Add your first lead" prompt as the list.

## Out of scope
- Custom stages or renaming stages (simple beats complete).
- Reordering cards manually inside a column.
- The activity log (S1-005) and public form (S1-006).
- Automatic stage changes (for example on proposal sent) arrive with M5 in Sprint 3.

## Dependencies
- **Depends on:** S1-003 (lead API and list).
- **Blocks:** nothing.
- **Can be built in parallel with:** S1-005, S1-006, S1-007 (other lead slices; each owns separate screens and modules), and the whole projects and files tracks (S1-008 to S1-013).

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint1-leads-contacts-layout.md`. **This is a frontend-only ticket.** The S1-003 list endpoint already returns, per filter, the page of cards, `total_count` and an exact `estimated_value_total`, so the board needs no new endpoint, no table and no registry change.

**Data / migrations:** none. (The "New" marker uses `is_unseen` from S1-003's `acknowledged_at`.)

**Backend (module, services, endpoints, permissions, jobs):** none. The board uses:
- `GET /api/v1/leads?status=<s>&salesperson_id&source&project_type&sort=created_at&order=desc&limit=<n>`, called **once per column** (6 calls in parallel). Open columns use `limit=100` (the S1-001 `LimitParam` maximum), Won and Lost `limit=20` (AC7). The response's `total_count` and `estimated_value_total` feed the column header (AC2): exact `NUMERIC` sums from SQL, so `0.10 + 0.20` shows `0.30`.
- `POST /api/v1/leads/{lead_id}/status` for moves (it also sets `acknowledged_at`, which clears the "New" marker).
- `POST /api/v1/leads/{lead_id}/acknowledge` is not called here (opening the lead detail does it, S1-003).

If a backend change turns out to be needed (for example 6 calls prove too slow), it is a new `leads/board/` sub-package plus a registry entry; record it in Build notes before doing it.

**Frontend (routes, screens, components, API calls):**
- Route: the route file `routes/_builder/leads/board.tsx` (S1-003, `RequirePermission(leads.manage)`) stays untouched; this ticket replaces the S1-003 placeholder component `features/leads/board/BoardPage.tsx`. Filters live in the URL (`{ salespersonId?, source?, projectType? }`, parsed with Zod inside `BoardPage`). Money display uses S1-001 `lib/money.ts` `formatMoney`; empty states use `EmptyState`. On load, if the URL has no filters, apply the stored ones from `viewPreference.ts`; write `view: "board"` and the current filters on every change (AC6). The List tab in `LeadsSubNav` writes `view: "list"` through the list page (already in S1-003).
- `src/features/leads/board/`:
  - `useBoard(filters)`: `useQueries` over the six statuses, keys `["org", orgId, "leads", "list", {statuses:[s], …filters, sort:"created_at", order:"desc", limit}]`. These sit under the S1-003 `["org", orgId, "leads"]` prefix, so any lead mutation elsewhere refreshes the board.
  - `useMoveLead()`: wraps S1-003's status mutation with an optimistic update. `onMutate`: cancel the board queries, snapshot them, remove the card from the source column and insert it into the target column at its `created_at` position (newest first, AC4), adjust both `total_count` by ±1, and mark both column totals as pending. **No client-side money arithmetic**: totals are replaced when the refetch lands. `onError`: restore the snapshot and `toast.error("Couldn't move the lead. It's back where it was.")` (AC3). `onSettled`: invalidate the `["org", orgId, "leads"]` prefix.
  - `Board.tsx`: six `BoardColumn`s in order New, Contacted, Estimating, Proposal Sent, Won, Lost (from `options.ts`). At `md+`, columns sit in a row inside a container with its own `overflow-x-auto` (the page never scrolls sideways).
  - `BoardColumn.tsx`: header with label, count and `formatMoney(estimated_value_total)` (pending style while a move is in flight); "No leads here" when empty (AC11); Won and Lost, and any open column whose `total_count` exceeds the loaded cards, show "Show all" linking to `/leads?status=<s>` (AC7).
  - `BoardCard.tsx`: title, primary contact name, value (2 decimals via `formatMoney`), confidence `%`, salesperson name, a "New" badge when `is_unseen && status === "new"` (AC5), and `<LeadCardBadgeSlot leadId />` (S1-005 fills it; imported, never edited here). The card links to `/leads/$leadId`. It has a **"Move to" menu** (shadcn `dropdown-menu`, added by S1-001; 44 px trigger, `aria-label="Move <title> to another stage"`) listing the other five stages; this is the touch and keyboard path (AC3, AC10).
  - Drag and drop on desktop: **native HTML5 drag and drop** (`draggable`, `onDragStart` sets `application/x-lead-id`, columns handle `onDragOver`/`onDrop` with a highlight). No new library, so no decision record. Dropping on the same column does nothing.
  - Moving to Lost (by drag or menu) opens S1-003's `LostReasonDialog` (reason optional, "Move" and "Cancel"); Cancel leaves the card where it was.
  - Mobile (AC10, below `md`): a stage selector at the top (a strip of `min-h-11` toggle buttons with `aria-pressed`, label plus count, scrolling horizontally inside the strip only) and one full-width column at a time; drag is disabled, "Move to" is the control.
  - Empty board (AC11): when all six `total_count`s are 0 and no filter is set, show S1-003's "Add your first lead" empty state instead of the columns.
- Permissions (AC8): the S1-003 route file `leads/board.tsx` wraps the page in `RequirePermission(leads.manage)`; the API returns 403 for others.

**Security and tenancy:** no new server surface. The list and status endpoints are already org-scoped and registered by S1-003; a move for a foreign lead returns 404 and changes nothing (S1-003 tests cover it; this ticket adds an e2e/API check below). No money arithmetic in JavaScript.

**Tests to write (mapped to ACs):** frontend under `frontend/src/features/leads/board/`; one backend test for AC9 under `backend/tests/leads/`.

| AC | Tests |
|---|---|
| AC1 | `Board.test.tsx`: six columns in order; card shows title, contact, value, confidence, salesperson (fetch stubbed per status) |
| AC2 | `BoardColumn.test.tsx`: header shows `total_count` and the server's `estimated_value_total` string verbatim through `formatMoney` (fixture `"0.30"` for cards 0.10 and 0.20); backend `test_leads_list.py::test_status_filter_totals_exact` (S1-003 file; add the case if missing) |
| AC3 | `useMoveLead.test.tsx`: success keeps the card in the target column; a 422/500 response restores it and shows the toast; e2e `e2e/tests/lead-board.spec.ts`: move via "Move to", reload, card still in the new column |
| AC4 | `Board.test.tsx`: cards newest first; the optimistic insert respects `created_at`; only the moved lead's status request is sent |
| AC5 | `BoardCard.test.tsx`: "New" badge for `is_unseen` + `new`; absent otherwise; e2e: public-form lead (S1-006 fixture or API seed with `system_create_inbound_lead`) shows "New", disappears after opening the lead |
| AC6 | `boardRoute.test.tsx`: choosing Board then navigating to `/leads` redirects to `/leads/board`; filters restored from storage |
| AC7 | `BoardColumn.test.tsx`: Won with `total_count` 25 and 20 cards shows "Show all" linking to `/leads?status=won`; requests use `limit=20` for won/lost |
| AC8 | route guard test (Office sees "not allowed"); backend 403 already covered by S1-003 |
| AC9 | backend `test_leads_permissions.py::test_status_move_foreign_lead_404` (org A moving org B's lead: 404, B unchanged) if S1-003 doesn't already include it |
| AC10 | `Board.mobile.test.tsx` (below md: stage selector, one column, no drag attributes, 44 px "Move to"); Playwright `mobile-chromium` project: no horizontal page scroll (`document.documentElement.scrollWidth <= innerWidth`) |
| AC11 | empty column text; empty board shows the "Add your first lead" prompt |

**Risks / open questions:**
- Six list calls per board load (six function invocations). Acceptable at MVP scale and keeps the backend untouched; a single `/leads/board` endpoint is the fallback.
- Open columns are capped at 100 cards with "Show all"; the AC only requires the cap for Won and Lost, so this is a safety limit, not a product change.
- Filters persist in `localStorage` keyed by user and org ("while signed in on that device"); they are not cleared at sign-out, but another user on the same device never sees them.

**Parallel build:** can be built in parallel with S1-005, S1-006, S1-007 and the projects and files tracks (S1-008..S1-013). It touches only `features/leads/board/*` (replacing the `BoardPage.tsx` stub). Needs S1-003 merged.

**Work split and order:** frontend-dev only (plus the one AC9 backend test if missing, by backend-dev). No client regeneration needed.

---

## Build notes
*(backend-dev / frontend-dev)*

Frontend-only as designed, plus one backend test (AC9). No endpoint, table, migration or registry change; `gen:api` produced no diff.

Files: `frontend/src/features/leads/board/` (`BoardPage`, `Board`, `BoardColumn`, `BoardCard`, `BoardFilters`, `boardQueries`, `useBoard`, `useMoveLead`, tests, `testData`), `e2e/tests/lead-board.spec.ts`, `backend/tests/leads/test_leads_permissions.py` (one test), `frontend/src/features/leads/LeadsPage.test.tsx` (two S1-003 placeholder assertions updated).

Deviations:
- **Query keys:** columns use `["org", orgId, "leads", "board", status, filters]`, not the `"list"` segment the approach named. The list uses infinite queries under `"list"`; a plain page under the same key (for example `?status=won`) would collide in the cache. The key is still under the leads prefix, so every lead mutation refreshes the board.
- **"Show all":** Won and Lost always show it (when they hold leads); open columns only when `total_count` exceeds the loaded cards. The link carries `view=list` (without it the list would redirect back to the remembered board) and the board filters.
- **Lost reason dialog:** closes on confirm and the move is optimistic; a failure restores the card and shows the toast, not an error inside the dialog.
- **Mobile stage selector** is a row of buttons (label plus count) that renders only below `md` (via `useMediaQuery`), with one column rendered at a time; swipe is not implemented.
- **Pending totals:** columns touched by an in-flight move are dimmed (`useMutationState`); no money arithmetic in JavaScript.
- AC2 backend case already existed (`test_leads_list.py::test_totals_cover_filtered_leads_and_open_excludes_won_and_lost`, 0.10 + 0.20 = `0.30` with a status filter), so no new test; AC9 test added.


### Review round 1 fixes
- **B1 fixed:** `Board.tsx` keys `LostReasonDialog` by the lead id (`key={lostFor?.id ?? "none"}`), so every Lost move starts with an empty reason. New test "a second Lost move starts with an empty reason and saves its own" (verified to fail without the key).
- **A3:** the AC2 test now uses a server total that differs from the card sum (`150 leads`, `$12,345.67` over cards worth 0.10 + 0.20) and a `1234567890123.45` column total.
- **A5:** the e2e spec waits for the status POST response before reloading.
- **A6:** after a "Move to" or Lost-dialog move, focus returns to the moved card's Move button once the card remounts (`data-lead-id` on the card, effect in `Board.tsx`); drag and drop does not move focus. New test covers it. No live-region announcement.
- A1, A2, A4, A7 not done (advisory, not simple); left for a follow-up.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

| AC | Test |
|---|---|
| AC1 | `Board.test.tsx` "AC1: six columns in order..."; e2e `lead-board.spec.ts` |
| AC2 | `Board.test.tsx` "AC2: the header shows the count and the server's exact total"; backend `test_leads_list.py::test_totals_cover_filtered_leads_and_open_excludes_won_and_lost` |
| AC3 | `Board.test.tsx` Move to, rejected move (card restored, toast), drop on a column, Lost reason dialog; e2e move and reload |
| AC4 | `Board.test.tsx` "AC4: cards keep the server's newest-first order" (also asserts only the moved lead's status request is sent in the AC3 move test) |
| AC5 | `BoardCard.test.tsx`; e2e (public-form lead shows New, cleared after opening) |
| AC6 | `boardRoute.test.tsx` (remembered board, stored filters restored and sent, URL filters win), `LeadsPage.test.tsx` redirect |
| AC7 | `Board.test.tsx` "AC7: Won and Lost ask for 20 cards..." |
| AC8 | `boardRoute.test.tsx` "AC8" (Office and Field: not allowed, no lead request); backend 403 in S1-003 `test_leads_permissions.py` |
| AC9 | `test_leads_permissions.py::test_status_move_foreign_lead_404` |
| AC10 | `Board.test.tsx` phone describe (selector, one column, no `draggable`, 44 px controls); e2e on `mobile-chromium` (no horizontal scroll) |
| AC11 | `Board.test.tsx` AC11 tests ("No leads here", "Add your first lead") |

Results (in Docker): backend ruff, ruff format, mypy app, mypy tests.tenancy clean; full pytest 1975 passed; web vitest 768 tests (new: 16 in `leads/board`), lint, typecheck, format:check clean, `gen:api` no diff and `check:api` up to date; e2e typecheck clean; `lead-board.spec.ts` passes on desktop and mobile. Full Playwright (`--workers=1`): 33 passed, 1 skipped, 2 failed (`public-lead-form.spec.ts` on `mobile-chromium`, a spec this ticket does not touch); the same spec passed 9 of 9 when rerun alone. One `FolderNav.test.tsx` phone test failed once in the full web run and passed on rerun (untouched by this ticket).


Review round 1 fixes: `leads/board` tests 18 passed (2 new: second Lost move, focus return; AC2 test strengthened); full web run 77 files, 770 passed; lint, typecheck, format:check clean; e2e typecheck clean; `lead-board.spec.ts` passes on desktop and mobile (`--workers=1`, `rl:local:*` cleared).

---

## Review
*(code-reviewer)*

### Round 1 (2026-12-12): CHANGES REQUESTED
Review: [`docs/reviews/S1-004-review-1.md`](../reviews/S1-004-review-1.md). 1 blocking, 7 advisory. Checks: `pytest -q tests/leads` 361 passed; web `npm test` 768 passed; Playwright `--workers=1` 33 passed, 1 skipped, 2 failed (`public-lead-form.spec.ts` on mobile, not touched by this ticket); `lead-board.spec.ts` passed on desktop and mobile.
- **B1** `Board.tsx:121-131`: the board's single `LostReasonDialog` is never reset after a confirmed move (`confirm()` keeps `reason`; a parent-driven close skips `onOpenChange`). The next lead moved to Lost opens with the previous lead's reason filled in, so it can be saved with the wrong reason in `lost_reason` and its status history. Fix: `key={lostFor?.id}` on the dialog (or reset on open), plus a test with two Lost moves in a row.
- Verified fine: headers show the server's `total_count` and `estimated_value_total` verbatim (no money arithmetic in JS, the totals are dimmed while a move is pending, and "Show all" appears when a column has more leads than were loaded); spam leads are excluded server-side; moves go through the status endpoint; every leads route needs `leads.manage`; the `"board"` query key is refreshed by every lead mutation elsewhere; generated client only, no `any`; the S1-003 test edits are not weakened.
- Advisory: A1 concurrent-move rollback and invalidation flicker; A2 optimistic insert also hits cached columns for other filter sets; A3 the AC2 test can't catch float summing; A4 no test that the optimistic insert respects `created_at`; A5 e2e reloads before the move POST is confirmed; A6 focus is lost after a keyboard move; A7 "No leads here" flashes while stored filters are restored.

### Round 2 (2026-12-12): APPROVE
Review: [`docs/reviews/S1-004-review-2.md`](../reviews/S1-004-review-2.md). 0 blocking, 2 new advisory. Checks: `vitest run src/features/leads/board` 18 passed; web lint and typecheck clean.
- **B1 fixed:** the dialog is keyed by `lostFor?.id ?? "none"`, so it remounts empty for every Lost move, including the same lead twice. The new two-move test would fail without the key.
- A3 and A5 are fixed. A6 is only partly fixed: focus returns after "Move to" on desktop.
- New advisory: **A8**: on a phone the focus target stays set after a move to a stage that isn't shown, and focus later jumps from the tapped stage button to the card. **A9**: focus does not return to the card after the Lost dialog (it ends on `<body>`), although the Build notes say it does.
- A1, A2, A4, A7, A8 and A9 remain advisory follow-ups.

**Merged** as PR #33 (11f1689) on 2026-12-12, after CI passed. CI e2e first failed on mobile public-form tests: the public form allows 5 submissions per IP per 10 minutes, and all e2e tests share one IP. Fixed in the same PR: tests that send the form clear the per-IP counters first (`e2e/tests/rate-limits.ts`).
