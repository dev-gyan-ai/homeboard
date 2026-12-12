# S1-004: Lead pipeline Kanban board

| Field | Value |
|---|---|
| Status | approved |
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

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
