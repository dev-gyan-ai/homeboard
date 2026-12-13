# Review: S1-004, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-004-lead-pipeline-kanban-board` @ `c232575` (diff `9974f58..c232575`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q tests/leads` → 361 passed; `docker compose run --rm web npm test` → 77 files, 768 passed; Playwright `--workers=1` (after clearing `rl:local:*`) → 33 passed, 1 skipped, 2 failed (both `public-lead-form.spec.ts` on `mobile-chromium`, a spec this ticket does not touch; the same failure is recorded in the Build notes). `lead-board.spec.ts` passed on desktop and mobile |

Scope: frontend board (`frontend/src/features/leads/board/**`), the e2e spec, one backend test, and the edited S1-003 `LeadsPage.test.tsx`. The S1-007 ticket note in the same commit was ignored as instructed.

## What was verified and is fine
- **Exact totals.** Column headers render `page.total_count` and `formatMoney(page.estimated_value_total)` straight from the API (`BoardColumn.tsx:91-95`); nothing in the diff sums money (no `reduce`, `Number(`, `parseFloat` on values). `applyMove` only changes `total_count` by ±1 and leaves the money string alone, dimming the column (`aria-busy`, `opacity-60`) until the refetch replaces it. When a column holds more leads than were loaded (open columns cap at 100, Won/Lost at 20), the header still shows the server's count and total for the whole column, and "Show all" appears, so the header never pretends to be the sum of the visible cards.
- **Possible spam.** Every column goes through `GET /api/v1/leads` without `possible_spam`, and `_filter_conditions` always adds `Lead.possible_spam IS false` unless asked (`service.py:523`), for both items and totals.
- **Moves** use the S1-003 `POST /leads/{id}/status` through the generated client; Lost always goes through `LostReasonDialog` (drag and menu); the same column is a no-op; the server's status change is row-locked and org-scoped. The backend AC9 test checks 404 for won and lost and that the foreign lead is unchanged.
- **Permissions.** `/leads`, `/leads/board` and every other leads route are wrapped in `RequirePermission(leads.manage)`, so no role without it ever sees cards or Move controls; the backend enforces `ctx.require(LEADS_MANAGE)` in `change_status`.
- **Query-key deviation.** Board keys `["org", orgId, "leads", "board", status, filters]` sit under `leadKeys.all`. Every lead mutation elsewhere (create, update, status, acknowledge, not-spam, archive (mark stale), S1-005 activity/follow-up) invalidates `leadKeys.all(orgId)`, so the board and list both refresh. No collision with the detail key (`[..., "leads", <uuid>]`). The deviation is sound.
- **Generated client only**, no `any`, no new library (native HTML5 DnD, existing Radix dropdown). Mobile: selector buttons and Move trigger are `min-h-11`/`size-11`; the desktop row scrolls inside its own `overflow-x-auto`; e2e checks no horizontal page scroll on both projects.
- **S1-003 test edits** are not weakened: the placeholder heading assertion is replaced by a real board region, and the tab test keeps every original check (44 px links, `List` href); only the "Coming soon" placeholder assertions were removed, which no longer applies.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `frontend/src/features/leads/board/Board.tsx:121-131` (with `LostReasonDialog.tsx:40-51`) | The board keeps one `LostReasonDialog` mounted for every lead and closes it by setting `lostFor` to null. The dialog clears its `reason` state only on Cancel or a user-initiated close (`onOpenChange`); `confirm()` never resets it, and a parent-driven `open=false` does not call `onOpenChange`. So the text typed for one lead is still in the textarea the next time any lead is moved to Lost. | A PM moves lead A to Lost with "Went with a competitor", then moves lead B to Lost and clicks "Mark as lost" straight away (the field looks filled in, and the reason is optional). Lead B is saved with A's reason in `leads.lost_reason` and in its status history row, which is the record of why the lead was lost. No test covers a second Lost move. | Remount the dialog for each request, for example `<LostReasonDialog key={lostFor?.id ?? "none"} …/>` in `Board.tsx` (no S1-003 file change needed), or reset `reason`/`localError` in the dialog when `open` turns true. Add a `Board.test.tsx` case: Lost with a reason on Lead 1, then open Lost for Lead 2 and assert the textbox is empty and the second body has `lost_reason: null`. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/leads/board/useMoveLead.ts:79-85` | Concurrent moves: each mutation's `onError` restores its own whole-board snapshot and each `onSettled` invalidates the whole leads prefix while other moves are still in flight. Verified by reading: if move A (lead 1) fails while move B (lead 2) is pending, A's rollback puts lead 2 back in its old column, and A's settle refetch (or a window-focus refetch, since `staleTime` is 0) can land before B commits, so the card flicks back and forward. It always converges after the last move settles, so not blocking. Standard fix: in `onSettled`, invalidate only when `queryClient.isMutating({ mutationKey: moveKey(orgId) }) === 1`, and on error roll back only the moved lead (remove it from the target, reinsert it in its source) instead of restoring the full snapshot. |
| A2 | `frontend/src/features/leads/board/useMoveLead.ts:33-52` | `applyMove` edits every cached board column under `boardKeys.all(orgId)`, including the columns of other filter combinations. The moved lead gets inserted (and counted +1) into the target column of filter sets it may not match (for example a referral lead into the cached `source=website_form` Contacted column). Those entries are stale and refetch on mount, but they flash the wrong card first. Restrict the update to the current `filters` key, or check `lead` against each key's filters. |
| A3 | `frontend/src/features/leads/board/Board.test.tsx:42-59` | The AC2 test can't fail on client-side float summing: a float sum of 0.10 + 0.20 also formats to `$0.30`. Make the server's total differ from the sum of the loaded cards (for example `total_count: 150`, `estimated_value_total: "12345.67"` with two loaded cards) and assert the header shows the server's values. |
| A4 | `frontend/src/features/leads/board/useMoveLead.ts:23-27` | The Technical approach listed a test that "the optimistic insert respects `created_at`"; `insertNewestFirst` has no test (the AC4 test only checks server order). Add a unit test, or a move test where the moved card lands between two older/newer cards before the refetch resolves. |
| A5 | `e2e/tests/lead-board.spec.ts:99-100` | The spec clicks "Move to Contacted" and calls `page.reload()` immediately. The POST is sent after an awaited `cancelQueries`, so the reload can abort it before it reaches the server and the test will fail intermittently. Wait for the response (`page.waitForResponse(/\/status$/)`) or for the card to disappear from New before reloading. |
| A6 | `frontend/src/features/leads/board/BoardCard.tsx:47-71`, `Board.tsx:128-131` | After a move by keyboard (menu or Lost dialog) the card remounts in another column, so focus falls to `<body>` and screen-reader users get no confirmation. Consider moving focus to the moved card's Move trigger (or the target column heading) and announcing "Moved <title> to <stage>" through a polite live region. |
| A7 | `frontend/src/features/leads/board/Board.tsx:108`, `BoardColumn.tsx:101-113` | While stored filters are being restored (`enabled=false`), columns render "Loading…" in the header but "No leads here" in the body (because `loading` is `isPending && enabled`). Show the skeleton whenever `page` is undefined and nothing failed. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `Board.test.tsx` AC1 (order, card fields); e2e |
| AC2 | yes (weak) | server string shown verbatim; backend total test exists in S1-003. See A3 |
| AC3 | yes | Move to, rejected move rollback plus toast, drop and same-column drop, Lost dialog; e2e move and reload (see A5). Second Lost move not covered (B1) |
| AC4 | partial | server order and "only one status POST" tested; optimistic insert position untested (A4) |
| AC5 | yes | `BoardCard.test.tsx`; e2e public-form lead shows New and clears after opening |
| AC6 | yes | `boardRoute.test.tsx` (remember board, restore stored filters, URL wins), `LeadsPage.test.tsx` redirect |
| AC7 | yes | limits 20/100 and "Show all" link with `status` and `view=list` |
| AC8 | yes | Office and Field get the not-allowed screen with no list request; backend 403 from S1-003 |
| AC9 | yes | `test_status_move_foreign_lead_404` (won and lost, foreign lead unchanged) |
| AC10 | yes | phone describe (selector, one column, no `draggable`, 44 px); e2e no horizontal scroll on mobile |
| AC11 | yes | "No leads here" and "Add your first lead" |
