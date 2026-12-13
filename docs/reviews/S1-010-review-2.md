# Review: S1-010, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-010-project-job-dashboard-basic` @ `aa146a3` (rebased onto `main` `325a4bf`, which includes the S1-015 sole-manager guard) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q tests/projects tests/tenancy` → 372 passed; `ruff check .`, `ruff format --check .`, `mypy app` clean. `web npx vitest run src/features/projects` → 116 passed (9 files); `npm run lint` and `npm run typecheck` clean. Full suite and Playwright not re-run this round; the fix is limited to `_manager`, one schema description and the overview components. |

## Round 1 findings
| # | Status | Evidence |
|---|---|---|
| B1 | **Closed** | `service_overview.py:69-76`: `_manager` is now synchronous. It returns the first non-former team member with role PM, else Owner, else `None`. `orgs.list_team_members` is no longer called from the overview service; `orgs` is used only for `org_today`. Schema description (`schemas_overview.py:37-42`) and `schema.d.ts` both say "null when the team has neither". `OverviewHeader.tsx:62-67` renders "No manager assigned". The replacement test `test_no_manager_when_team_has_no_owner_or_pm` deletes the team rows and inserts a single Field row directly, so it bypasses the S1-015 guard rather than tripping it. It asserts both the team shape (`["field"]`) and `manager is None`, and it would fail if the org-Owner fallback came back, because the org has Olive Owner. It passes on top of `main`. FE: `Dashboard.test.tsx` "no current manager reads No manager assigned". |
| A1 | Closed | `ProjectOverview.tsx:53-62` derives a closed timeline from the fresh detail `project.status`. Test: "closing drops the overdue badge at once, before the overview refetch lands". |
| A2 | Partially addressed (accepted) | The Files link `min-h-11` is now asserted at unit level. There is still no Playwright bounding-box or first-screen check. This is acceptable for AC9 as written. |
| A3 | Closed | `timelineText.ts:16-20` returns `null` for `not_started` with no `days_until_start`. Covered in the `timelineText` table. |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/projects/overview/ProjectOverview.tsx:53-62` | The A1 fix only covers the move into Closed. Reopening (closed → active) still shows no badge until the overview refetch lands, usually within a fraction of a second. That is harmless because nothing wrong is shown, only nothing. Leave it as is unless it becomes noticeable. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1–AC8, AC10 | yes | Unchanged from round 1 (see `S1-010-review-1.md`); suites pass on top of `main` |
| AC9 | partial | Layout classes, `h-11` / `min-h-11` unit assertions and e2e on mobile-chromium; no bounding-box assertion (accepted) |
| Manager (S1-015 note) | yes | `test_no_manager_when_team_has_no_owner_or_pm` (BE); "No manager assigned" (FE) |
