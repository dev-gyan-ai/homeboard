# Review: S1-004, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-004-lead-pipeline-kanban-board` @ `e9d6cd3` (fix diff `e146428..e9d6cd3`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm web npx vitest run src/features/leads/board` → 3 files, 18 passed; `npm run lint` clean; `npm run typecheck` clean. A throwaway probe test (written, run in Docker and deleted at once; the tree is clean) checked the focus behaviour in A8 and A9 |

Scope: the round-1 fix commit only (`Board.tsx`, `BoardCard.tsx`, `Board.test.tsx`, `e2e/tests/lead-board.spec.ts`, ticket notes).

## Round-1 findings re-checked
- **B1 fixed.** `Board.tsx:139` gives the dialog `key={lostFor?.id ?? "none"}`. Every close (confirm or cancel) sets `lostFor` to null, so the key goes to `"none"` and the dialog remounts with empty `reason` and `localError`. The next Lost move remounts it again, including moving the *same* lead to Lost a second time (key `A` → `none` → `A`). The new test "a second Lost move starts with an empty reason and saves its own" asserts the textbox is empty and that the second body is `lost_reason: null`; it would fail without the key. The S1-003 `LeadDetail` use of the dialog is untouched.
- **A3 fixed.** The AC2 test now uses a server count and total (150, `$12,345.67`) that differ from the loaded cards and asserts `$0.30` is absent, plus a 13-digit total that a float can't format exactly.
- **A5 fixed.** The e2e test waits for the `/status` POST and checks it's ok before reloading.
- **A6 partly fixed.** Focus returns to the card after "Move to" on desktop (tested). It doesn't return after the Lost dialog, and on a phone the leftover focus target causes a new focus jump. See A8 and A9.
- A1, A2, A4 and A7 are still open as advisory follow-ups, as agreed.

No stale state found: `focusLead` is a ref, so it causes no re-render. The effect has no dependency list, but it returns at once while the ref is null. Drag moves pass `keepFocus=false`. A rejected move's rollback happens after the ref was cleared, so it doesn't move focus.

## Blocking findings
None.

## Advisory findings
| # | File:line | Problem and failure scenario | Suggested fix |
|---|---|---|---|
| A8 | `frontend/src/features/leads/board/Board.tsx:33-43, 47` | **New with the fix.** `focusLead` is cleared only once the card is found in the DOM. On a phone only one column is rendered, so after "Move to Contacted" from New the card is not on screen and the id stays in the ref. Verified with a probe: focus falls to `<body>` after the move. When the user later taps the "Contacted" stage button, the effect moves focus from that button to "Move Lead 1 to another stage". This is an unexpected focus change on a stage tap, which screen-reader users notice. No data is affected and it fires once per move, so it isn't blocking. | Clear the ref when the target column isn't shown (on a phone, `!desktop && to !== stage`), or always clear it in the effect after one attempt following the optimistic update. Another option on a phone: focus the selected stage button and announce the move in a polite live region. Add a phone test. |
| A9 | `frontend/src/features/leads/board/Board.tsx:47, 33-43` with `:139-148` | The commit message and Build notes say focus returns to the card after the Lost dialog. It doesn't. When `setLostFor` opens the dialog, the effect runs while the card is still in its old column, focuses its old Move button and clears the ref. The dialog then takes focus. On "Mark as lost" the card remounts in Lost, and the dialog's focus return targets the detached old button, so focus ends on `<body>` (verified with a probe). No test covers this path. | Set `focusLead` in the dialog's `onConfirm` (and for Cancel, leave it to Radix's focus return) instead of in `requestMove` for `to === "lost"`. Add a test like the "Move to" focus test for the Lost dialog. |

## Acceptance-criteria coverage (changes since round 1)
| AC | Covered by test? | Notes |
|---|---|---|
| AC2 | yes | The test now distinguishes server totals from a client-side sum |
| AC3 | yes | A second Lost move in a row is now covered (B1) |
