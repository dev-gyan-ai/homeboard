# Review: S1-015, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-015-manager-and-membership-guards` @ `9482adc` (base `2377b4d`; round-1 fix commit `9482adc`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q tests/projects tests/orgs tests/tenancy` → **437 passed**; `ruff check .`, `ruff format --check .`, `mypy app` → clean; `test_manager_guards_concurrency.py` + `test_people_concurrency.py` ×3 → 5 passed each run; web `vitest run src/features/contacts src/features/orgs src/features/projects` → 199 passed (21 files); web `npm run lint`, `npm run typecheck` → clean; reviewer probes (read-only mount) → B1 closed, one deadlock found (A1 below); mutation of the new two-session test → it fails (`assert 1 == 0`) |

## Round-1 blocking finding

**B1 (add-vs-remove race): closed.**
- `add_team_members` now calls `orgs.lock_team_members` (`FOR SHARE` on the picked users' membership rows, id order) **before** `_lock_visible_project`, and validates against the locked result instead of an unlocked read. `create_project` locks the creator's membership first.
- The round-1 probe can't be re-run unchanged, by design: it releases the paused add only *after* the removal finishes, and the removal now waits for the add, so it would just time out. I ran an adapted probe (`scratchpad/s1015r2/test_probe_r2.py::test_probe1`) that releases the add after 2 s. Result: the removal finished **after** the release (so it waited on the add's `FOR SHARE`). **0 leftover rows.** The audit row records `project_teams_left: 1`, so the row added during the race was counted and deleted.
- The new test `test_add_to_team_racing_member_removal_leaves_no_team_row` is real. With `lock_team_members` swapped for an unlocked `list_team_members` read (mutated `service_people.py` mounted read-only), it fails with `assert 1 == 0`.
- Reverse order (the removal commits first): the add's locking `SELECT` re-checks the deleted row, gets no row back and returns 422 `not_a_team_member`. That is correct under READ COMMITTED.
- Safeguard: `system_add_member` now deletes stale team rows for (org, user). `test_creating_a_membership_deletes_stale_team_rows` covers it.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/orgs/service.py:368-390` (`lock_team_members`), used by `projects/service_people.py:336` | **Verified deadlock (no data damage).** `lock_team_members` locks the picked rows in plain `Membership.id` order. `remove_member` / `change_member_role` lock **all owner rows first**, then the target member. If an add picks a member M **and an Owner O with id(O) > id(M)** while M is being removed (or demoted), the two lock orders cross: removal holds O and waits for M, and the add holds M `FOR SHARE` and waits for O. Probe `test_probe2` (removal paused after `_lock_owners`, add of `[M, O2]`): Postgres reported `deadlock detected`, the **removal** was aborted (`OperationalError`, which is unmapped and so becomes a 500 once S6-013 adds the endpoint), and the add succeeded. Everything rolled back cleanly, so the result is consistent: M is still a member and keeps the new row. It's rare (it needs an Owner and the member being removed in the same add, at the same moment), there's no member endpoint yet, and the retry works, so it's not blocking. The Build notes' "No deadlock" claim is not accurate, though. Fix: in `lock_team_members`, order owners first, then the rest (`.order_by(Membership.role != Role.OWNER.value, Membership.id)`), which matches `_lock_owners` → member. Or take `_lock_owners` first whenever the picked set includes an Owner. Add the two-session test above. |
| A2 | `backend/app/modules/orgs/service.py:574-583` | The stale-row safeguard only runs in `system_add_member` (seed and tests). No request path creates a membership yet. When S6-013 builds invite acceptance, it must call `projects.system_delete_team_rows` (or a ctx-scoped equivalent) in the same transaction. Otherwise rows left by removals made before S1-015 come back. Carry this into S6-013's ticket. Tenancy is fine: the function filters by both `organization_id` and `user_id`, and its only caller passes the org that the membership is being created in. Nothing request-controlled reaches it. |
| A3 | `backend/tests/projects/test_manager_guards_concurrency.py:214-225` | The final "re-invited Field user gets 404" check now passes regardless of the race, because `add_member` → `system_add_member` deletes stale rows first. The `left == 0` assertion before it is what proves the fix (confirmed by mutation). Consider asserting `left == 0` right after the count (before the re-add), or noting that the re-add check is covered by the safeguard. |
| A4 | `backend/app/modules/projects/service.py:308-309` | `create_project` raises `NotFoundError(PROJECT_NOT_FOUND)` when the creator's membership is gone, which only happens if they're removed mid-request. A 404 "project not found" on a create is a slightly odd message. Something like `not_a_team_member` or a generic 403 would read better. Cosmetic. |
| A5 | (round-1 A1, A3) | The S1-010 note is now written as an orchestrator note and asks for a "No manager assigned" empty state. Accepted. Round-1 A3 (a real HTTP test of the 409 body) is deferred to S6-013, as noted in the Build notes. |

## What I verified (no finding)
- **Lock order across paths:**
  - `remove_member` / `change_member_role`: owner rows `FOR UPDATE` (id order) → member `FOR UPDATE` → projects `FOR UPDATE` (id order) → team rows.
  - `add_team_members`: memberships `FOR SHARE` (id order) → project `FOR UPDATE`.
  - `create_project`: creator membership `FOR SHARE` → number sequence → insert.
  - S1-009 `remove_team_member`, `add_client`, `remove_client`: project only, with unlocked membership reads.
  - The only cycle is A1. An add never waits on a membership while holding a project lock. A single-membership add or create can't form a cycle with org-side operations. Two adds share `FOR SHARE` and serialize on the project row.
- **Layering:** `orgs.lock_team_members` lives in orgs and reads only orgs models. Projects calls it as a service. `orgs.system_add_member` reaches projects through a lazy service import (the existing pattern). `system_delete_team_rows` lives in `projects.service` and touches only projects models.
- **Tenancy:** `lock_team_members` filters `Membership.organization_id == ctx.organization_id` and team roles only, so another organization's user or a Client/Sub isn't returned and gets 422. `system_delete_team_rows` is scoped by the passed `organization_id` and `user_id` (see A2).
- **Round-1 A2:** the `_ProjectLike` Protocol replaces `Any`, and mypy is clean.
- **Round-1 A4:** `ContactForm` with `clientOnly` defaults to and forces `type: "client"`, including in edit mode. The new unit test covers it.
- **Round-1 A5:** `PROJECT_TEAM_HASH` lives in `soleManager.ts` and both components use it.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_manager_guards.py` (unchanged from round 1) |
| AC2 | yes | `test_removing_sole_manager_is_409_and_nothing_changes` |
| AC3 | yes | Two-session tests, ×3 stable; shown in round 1 by mutation to fail without the locks |
| AC4 | yes | Single-session tests, plus `test_add_to_team_racing_member_removal_leaves_no_team_row` (fails when mutated) and `test_creating_a_membership_deletes_stale_team_rows` |
| AC5 | yes | `ProjectPeopleSection.test.tsx`, `ContactForm.test.tsx` (clientOnly), e2e, S1-009 server guard |
| AC6 | yes (deviation accepted) | `SoleManagerNotice.test.tsx`; wiring in S6-013 |
| AC7 | yes | `test_409_lists_only_this_organizations_projects` |
