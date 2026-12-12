# 0018: A display-only workday helper in the browser, checked against the backend's golden cases

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S4-003 (owns both implementations), S4-004 (end-date preview in the item form), S4-007 (Gantt drag snapping) |

## Context
`tech-stack.md` §2 Dates row says "**date-fns** | Workday calculations live on the backend". The schedule rules (start on the next workday, end date from a duration in workdays, finish-to-start with lag) are computed by the backend's pure functions (S4-003) and the shift engine (S4-005), which are the only source of truth for anything saved.

Two Sprint 4 screens need the same arithmetic **while the user's finger is moving**, where a server round trip per frame is impossible:
- S4-007 AC7: a dragged Gantt bar "snaps to whole workdays (never weekends or holidays)" and shows a tooltip with the new dates; resizing changes the duration in workdays.
- S4-004 AC1/AC3: the item form can show the computed end date and the "moved to Monday" notice before saving.

## Options considered
1. **A small TypeScript mirror for display only** (`frontend/src/lib/workdays.ts`: `isWorkday`, `nextWorkday`, `addWorkdays`, `endDate`, `countWorkdays`, `workdaysBetween`), fed by the organization's calendar from the API. Every save still goes to the server, which recomputes and is authoritative; the preview dialog shows the server's dates. Kept honest by one shared list of **golden cases** that both test suites run. Pros: smooth dragging, tiny code (no dependency). Cons: two implementations to keep equal.
2. **Server round trip on every snapped position** (debounced). Pros: one implementation. Cons: bars would lag 100 to 300 ms behind the finger and stutter on weak connections; fails the "follows the pointer" requirement.
3. **Compile the Python rules to WebAssembly or share via a code generator.** Cons: heavy tooling for about 80 lines of arithmetic.

## Decision
Use **option 1**. The golden cases live in `backend/tests/schedule/workday_cases.json` (S4-003): each case has a calendar (work week, holidays), a function name, inputs and the expected output. The backend test runs them against `schedule/calendar/workdays.py`; a byte-identical copy at `frontend/src/lib/workdays.cases.json` is run by `workdays.test.ts`; `tools/check-workday-cases.sh` (run by the pre-commit hook and CI) fails if the two files differ. The helper is used only for display (snapping, tooltips, end-date preview); request bodies send the user's chosen start date and duration, never a computed end date. Ghost positions of dependents during a drag come from the server preview (S4-006), not from the browser.

**If rejected:** the Gantt snaps to whole calendar days only during the drag and shows the server's workday-correct dates after the debounced preview; the item form shows the end date only after saving.

## Consequences
- `tech-stack.md` §2 Dates row, once accepted: "date-fns | Workday rules are computed on the backend; a display-only mirror (`lib/workdays.ts`) is kept equal to it by shared golden cases (DR-0018)".
- Any change to the workday rules must update both implementations and the golden file in the same pull request (the check script enforces equality of the case files; the two test suites enforce behavior).
