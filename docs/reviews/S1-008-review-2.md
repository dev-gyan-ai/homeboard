# Review: S1-008, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-008-projects-core` @ `04b3fa3` (round-1 fixes on top of `c2f1d82`); reviewed `git show 04b3fa3` plus the surrounding code |
| Reviewed | 2026-12-12 |
| Checks run | Worktree `C:\Code\hb-wt\S1-008`, compose project `hb-s1008`. `api`: `ruff check .` clean, `ruff format --check .` 188 files formatted, `mypy app` clean (89 files), `pytest -q` → **948 passed** (251 s). `web`: `npm test` → **413 passed / 42 files**, `npm run lint`, `npm run typecheck` clean, `npm run check:api` → "API client is up to date". E2E (web up, `rl:local:*` cleared): `playwright test tests/projects.spec.ts tests/sprint1-shell.spec.ts --workers 2` → **4 passed** (desktop-chromium and mobile-chromium 375×812). A read-only probe (scratch dir mounted at `/probe:ro`, copied to `/tmp`, importing `tests.conftest` and `tests.projects.conftest`) re-ran the B1 cursors and more edge cursors through the real route as Field, and called `add_team_member_rows` directly (results below). |

Scope: closing round 1's B1, verifying A1–A5 and the `sprint1-shell.spec.ts` change, and scanning `04b3fa3` for new problems. This is the last allowed round, so only merge-blocking problems count as blocking.

## Blocking findings
None.

## Round-1 findings: status
| # | Status | Evidence |
|---|---|---|
| B1 | **Closed** | `service.py` `_cursor_datetime` parses, requires an offset and calls `astimezone(UTC)` inside the `try`, catching `ValueError` and `OverflowError`. Probe (Field, real route): `0001-01-01T00:00:00+14:00`, `9999-12-31T23:59:59-14:00`, `+23:59` at year 1, `-23:59` at year 9999, `±23:59:59.999999` offsets at both ends, `+24:00`, `T24:00:00Z`, `NaN`, `[]`, `{}`, `true`, `1.5`, arity 1 or 3, an object payload and `!!!` all give **422 `invalid_cursor`**. In-range extremes (`0001-01-01T00:00:00-14:00`, `…Z`, `9999-12-31T23:59:59.999999+00:00`, `9999-12-31T23:59:59+14:00`) give 200 with an empty page. Oversized cursors (5,000-character timestamp, 20,000-character raw cursor) give 422 `validation_error` from the query length limit. No 500 anywhere. The regression cases are in `test_cursor_pagination` (`BAD_CURSOR_TIMESTAMPS`). |
| A1 | **Done as decided** | Backend unchanged: `contract_type` is returned to every viewer and editable with `projects.manage`. Frontend: the Overview shows "Contract type" to all roles; the "Contract value" fact still renders only when the API sends the key (`contractValueOf`). The form shows the type select to everyone who can edit; the value field renders only with `financials.view` (`ProjectFormDialog.tsx:268`), and `createBody` and `updateBody` still add `contract_value` only when `canSeeMoney`. Tests: `ProjectOverview.test.tsx` (Field sees the type, no "Contract value", no `$`), `ProjectFormDialog.test.tsx` (PM without `financials.view`: POST body is exactly `{name, contract_type}`), `form.test.ts` (create and update bodies never carry `contract_value` without the permission). The API also strips `contract_value` for those roles and rejects writes without `financials.view` (round 1), so there's defence in depth. |
| A2 | **Closed** | `min-w-0` plus `[overflow-wrap:anywhere]` on the name link text, link (`max-w-full min-w-0`), address line, team names, Overview `dd` and header `h1`. `e2e/tests/projects.spec.ts` passed on both projects in my run. It checks page scroll width, element bounds outside the table's own scroller, and text spilling from `li`/`dd`/`h1`/`a`/`span`, across the create sheet, the list (cards at 375 px) and the project page, using a 120-character unbroken name and a 200-character unbroken street. I didn't re-run the builder's "revert the classes and watch it fail" experiment (it needs a code edit), but the assertions are concrete and would flag a 996 px page overflow. |
| A3 | **Closed** | `add_team_member_rows` now filters `user_ids` to `orgs.service.list_team_members(db, ctx)` (current Owner, PM, Field and Office memberships of `ctx.organization_id`). It can't drop a legitimate member: a legitimate team member *is* a current builder-side member, and the creator's row is inserted directly in `create_project`, not through this helper. Probe through a PM ctx: `[pm, office, field, owner]` on a project that already has the owner → returns `[pm, office, field]` and the team is the four of them; `[]` → `[]`. The only planned caller, S1-009 (`add_team_members`), validates each id with `get_team_member` first (422 `not_a_team_member`, nothing saved) and audits "each newly inserted row only", which matches the helper returning only the ids it actually inserted. Test: `test_team_rows_only_take_org_teammates` (another org's user, Client, Sub and an unknown id ignored). |
| A4 | **Closed** | U+202A–U+202E and U+2066–U+2069 are rejected on name, number, street, city, state, postal code (create and PATCH) and `q`, with nothing saved (`test_bidi_controls_rejected`, 9 parametrised characters). The frontend `hasControlChars` mirrors the same ranges, and the test checks that the neighbours U+2065 and U+206A stay allowed. |
| A5 | **Closed** | `test_cursor_pagination` sets distinct `created_at` values out of id order plus one tie, and pages 2 at a time; `expected` is newest first with the tie broken by higher id, so a wrong column or direction would fail. |
| A6 | Accepted by the orchestrator | Noted in Build notes. |
| A7 | Deferred | Still a follow-up (shared datetime-cursor helper in `core/pagination.py`). The new docstring tells later keyset lists to reuse the pattern. |

**`e2e/tests/sprint1-shell.spec.ts`: not weakened.** The removed entries checked the S1-001 "Coming soon" placeholder on `/projects`, on a made-up project id and on its Files tab. This ticket replaces those screens: the fake id is now a real "not found", so the old assertions could no longer hold. The spec still checks `/projects` (heading, the Owner's "Create your first project" empty state, no sideways scroll), keeps the Leads and Contacts placeholders and the 44 px mobile menu checks for all five areas (Projects included), and `projects.spec.ts` covers a real project page at 375 px. The only coverage lost is the Files tab placeholder at 375 px, which S1-011 replaces anyway (see A9).

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A8 | `backend/app/modules/projects/service.py:660-662` (`add_team_member_rows`) | The filter loads the whole team directory, including a `get_user_names` lookup for every member, just to build a set of ids. It's bounded by team size so it isn't a problem now, but a single `SELECT user_id FROM memberships WHERE organization_id = … AND role IN TEAM_ROLES AND user_id = ANY(:ids)` (through an orgs-service helper such as `filter_team_user_ids`) would avoid the name lookup. That can wait for S1-009, which owns the callers. |
| A9 | `e2e/tests/sprint1-shell.spec.ts:44-55` | The 375 px no-sideways-scroll check for `/projects/:id/files` went away with the placeholder. S1-011 should add the Files tab to a phone-width Playwright check when it builds the real screen. |
| A10 | `docs/tickets/S1-008-projects-core.md:159`, `:174`, `:193` | The Build notes still say "Not committed" for the backend, frontend and round-1 fixes, which are now commits `b821ffd`, `c2f1d82` and `04b3fa3`. Update them when the ticket closes. |
| A11 | `backend/app/modules/projects/service.py` `_cursor_datetime` (observation, no action) | `datetime.fromisoformat` on Python 3.12 accepts a few odd but valid forms (ISO week dates, a space separator, a trailing NUL in the probe), which give 200 with a harmless keyset bound. That's fine: the cursor is opaque, and the only requirement is "never 500". |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | unchanged from round 1 |
| AC2 | yes | unchanged |
| AC3 | yes | plus bidi rejection (A4) and cursor 422s (B1) |
| AC4 | yes | unchanged |
| AC5 | yes | keyset now exercised with distinct `created_at` (A5) |
| AC6 | yes | unchanged |
| AC7 | yes | unchanged |
| AC8 | yes | unchanged |
| AC9 | yes | `contract_value` gating re-verified after the A1 change (API omission, form field and body, Overview) |
| AC10 | yes | unchanged |
| AC11 | yes | plus `test_team_rows_only_take_org_teammates` (A3) |
| AC12 | yes | now browser-verified at 375×812 by `e2e/tests/projects.spec.ts` (run here: passed) |
| AC13 | yes | Office wording accepted (A6) |
