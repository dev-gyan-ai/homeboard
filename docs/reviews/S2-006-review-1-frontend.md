# Review: S2-006 (frontend and backend advisory fixes), round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | worktree `C:\Code\hb-wt\S2-006`, uncommitted on top of `506205c` |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm web npx vitest run src/features/estimates` → 56 passed (6 files). `docker compose run --rm api pytest tests/estimates/lines` → 96 passed (includes `test_advisories.py`). The developer reports lint, typecheck and a full `npm test` (934) as green, and I did not rerun those. |

Scope: `frontend/src/features/estimates/sheet/*`, `editor/EstimateEditorBody.tsx`, `editor/EstimateEditorPage.tsx`, `editor/readOnlyBanner.ts`, the slot files (`sheet/slots/*`, `editor/slots/*`, `owner/slots/StartFromTemplateSlot.tsx`), `owner/OwnerEstimatesList.tsx`, `s2Placeholders.test.tsx`. On the backend, the fixes for the round 1 advisories A1–A4 in `estimates/lines/{schemas,service}.py` and `tests/estimates/lines/test_advisories.py`.

What I verified:
- **No float money:** amounts are only ever the server's strings, passed through `formatMoney`/`formatPercent`/`formatQuantity` (regex and string-based; no `Number`/`parseFloat`/`toFixed` anywhere in `sheet/` or `editor/`). User input stays a string and is checked with the shared S2-001 validators. A test spies on both `parseFloat` functions to confirm neither is called.
- **base_version and the queue:** every mutation goes through `enqueueSheetMutation`. That is one promise chain per `org:estimate`, and each task reads `lock_version` from the cached sheet when it starts, so it sees the result of the previous task. DELETEs send it as a query parameter. `setGlobalMarkup`/`setTaxRate` PATCH the header and then GET the sheet inside the same task. Tests assert the request bodies on every route and that serialisation happens (`[3, 4]`).
- **Cache:** on success, the returned sheet goes into the sheet key and `sheet.estimate` goes into the detail key, and the other estimate queries are invalidated. On failure nothing is written to the cache and the error is rethrown. Nothing is retried.
- **Stale and locked:** `estimate_stale` shows the toast "This estimate changed, reload to continue" with a Reload action that invalidates the estimates. `estimate_locked` invalidates, and the page turns read-only with the status banner (tested).
- **Error wording:** `sheetErrorMessage` maps codes and statuses to plain wording with a generic fallback. `sheetFieldErrors` maps detail codes to the shared money and number messages, with "Check this value." as the default. A test confirms server text is never shown in the line editor. See A-F2 for the add-line dialog.
- **Read-only:** `editable = estimate.editable && sheet.estimate.editable`. With `editable=false` there are no inputs, menus, add buttons or toolbar, and a banner names the status (Sent, Accepted or Superseded) or says "Read-only" for Office (both tested). A 403 on the sheet shows "You can't view the lines" without exposing any amounts.
- **Slot prop types:** these match the design exactly. `LineOptionsSlot {line, editable, onChange(LinePatch)}`, `TaxSettingsSlot {taxRatePct, editable, onChange}`, `TotalsExtrasSlot {totals, taxRatePct}`, `CatalogPickerSlot {estimateId, groups, editable}`, `LineCatalogInfoSlot {estimateId, line, editable}`, `VersionBarSlot`/`TemplateActionsSlot {estimate}`, and `StartFromTemplateSlot {owner}`, which `OwnerEstimatesList` passes for both leads and projects. The bodies still return `null`. The `const` annotation pins the signature for the tickets that fill them in.
- **Deviations:**
  1. `enqueueSheetMutation(queryClient, orgId, estimateId, run)` plus the `useEnqueueSheetMutation(estimateId)` hook is needed to reach the cache. It is a sound API for S2-007, S2-009 and S2-010.
  2. A single `LineItem` component (card below `md`, grid from `md`, CSS only) is acceptable.
  3. The global markup is edited only in the S2-005 header form and shown read-only in the totals panel. This is acceptable, with the side effect described in A-F1.
  4–6 are acceptable.
- **Backend A1–A4 fixed:**
  - A1: `field_validator`s now produce `body.<field>`, and `GroupCreate` reports `body.name`. `cost_code_id` is declared before `name` so `info.data` sees it.
  - A2: `_check_line_values` checks text length and control characters, the enums, strict booleans, and Decimal precision and range. `ensure_group` checks the new name. Every failure is a 422 with details.
  - A3: `duplicate_line` validates the source's cost code, so an archived code gives 422 `cost_code_archived`.
  - A4: `group_ids` has `max_length=MAX_GROUPS`.
  - Each fix has a test in `test_advisories.py`.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A-F1 | `frontend/src/features/estimates/sheet/useEstimateSheetActions.ts:39-41`, `header/queries.ts:112-130` | Since deviation 3, the header form's PATCH (name, global markup) runs **outside** the sheet queue, and the queue reads `lock_version` only from the sheet cache. Two short windows produce a false 409 "This estimate changed" for a single user. (a) A line save and a header save are in flight at the same time with the same version. (b) A line edit lands after a header save has updated the detail cache but before the sheet refetch finishes. Nothing is lost (it is a 409), but the message is wrong. Fix: run the header PATCH through `enqueueSheetMutation` (it already exists as `setGlobalMarkup`), or have the queue use `max(sheet.lock_version, detail.lock_version)`, and write the header response's estimate into the sheet cache. Worth doing before S2-008 adds the tax input. |
| A-F2 | `frontend/src/features/estimates/sheet/AddLineDialog.tsx:89-97` | `applyServerErrors` shows `detail.message`, which is the server's own text. The line editor (`sheetFieldErrors`) maps by code instead. Zod validates first, so this is rare, but a server-only error such as `too_many_lines` (field `body.description`) or a pydantic default message would appear verbatim. Map with `sheetFieldErrors` for consistency with the "never server text" rule. |
| A-F3 | `frontend/src/features/estimates/sheet/LineItem.tsx:93-109` | On `estimate_stale`, the user gets the toast and the same text inline. The typed draft also stays in the input after Reload (drafts override server values), so the field shows a value that was never saved while the totals show the server's. Clear the line's drafts on stale or locked, or after a reload. |
| A-F4 | AC12 | The 375 px layout is correct by construction and covered in tests (cards, `inputMode`, 44 px targets, expanding bar), but the manual 375 px check that the design requires has not been recorded yet (deviation 6). The orchestrator should do it during VERIFY and note it in Test evidence. |

## Acceptance-criteria coverage (frontend)
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `EstimateSheet.test.tsx` "shows the worked example exactly as the server sent it" |
| AC2 | yes | Blur and Enter saves, invalid input sends nothing, duplicate/move/delete via the menu, confirmation before deleting a group with lines, rename and reorder |
| AC3 | yes | Custom badge and global label; "Use global" sends `markup_pct: null` |
| AC4 | yes | Server strings rendered as sent; `parseFloat` spy |
| AC5 | yes | Worked example values |
| AC6 | yes | "adds a group by cost code". The archived note comes from `CostCodePicker` (S2-002). |
| AC7 | yes | Serialised queue with newer `base_version`; stale toast and Reload |
| AC8 | yes | Locked → refetch → Sent banner; Sent view has no controls |
| AC9 | yes | Office read-only notice and no controls; 403 load state |
| AC12 | partly | Keypads, 44 px fields, expanding totals bar tested; manual 375 px check pending (A-F4) |
| AC13 | yes | Empty state with "Add your first group" and one-tap "Add line" (no `group_id`); validation before send |
