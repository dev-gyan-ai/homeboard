# S1-015: Project manager and membership guards (S1-009 follow-up)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Team, M3 Projects |
| Size | S |
| Dependencies | S1-001, S1-009 |
| Branch | `ticket/S1-015-manager-and-membership-guards` |


Review round 1 fixes:

| Finding | Test |
|---|---|
| B1 | `test_manager_guards_concurrency.py::test_add_to_team_racing_member_removal_leaves_no_team_row` (two real sessions; fails with the `FOR SHARE` removed: leftover row, passes with it; this file plus `test_people_concurrency.py` run 3 times in a row: 5 passed each); `test_manager_guards.py::test_creating_a_membership_deletes_stale_team_rows` (safeguard) |
| A4 | `ContactForm.test.tsx` "ContactForm clientOnly": submits `type: "client"` while editing a sub |

---

## Why

S1-009's review (A1–A3) found three gaps. The human decided them on 2026-12-12 (relayed by the orchestrator session):

1. **Last manager: "Block it".**
2. **Re-invited field worker: "Start with none".**
3. **Client picker: "Clients only".**

## Acceptance criteria

1. **AC1:** Changing a member's role (`orgs.change_member_role`) so they are no longer Owner or PM is refused with **409 `sole_project_manager`** when they are the only current Owner/PM on the team of one or more projects. The error lists those projects (id and name) so the admin can assign a new manager first. Nothing changes.
2. **AC2:** Removing a member from the organization (`orgs.remove_member`) is refused with the same 409 and project list under the same condition.
3. **AC3:** The check is race-safe against concurrent S1-009 team removals and concurrent role changes: the same row locks S1-009 takes on the projects, or an equivalent. Tested with two sessions.
4. **AC4:** When a member is removed from the organization, their project-team rows are deleted in the same transaction. The audit log records it with the actor, the member and the number of projects. A member invited back starts with no project memberships, and a Field user sees no projects (404 on their old ones).
5. **AC5:** The project's "Create new client" picker creates only contacts of type Client; the type choice is not shown. Subs and vendors are still added from Contacts. A server-side guard rejects linking a non-client contact as a project client with 422 (this exists from S1-009; keep the test).
6. **AC6:** The member screens show the 409 as a clear message listing the projects, with links to each project's team section.
7. **AC7:** Tenant isolation: the projects listed in the 409 belong only to the caller's organization.

## Technical approach

- `orgs.service` calls a new projects service function, e.g. `projects.service_people.sole_manager_projects(db, ctx, user_id) -> list[ProjectRef]`, which locks and reads. It must not read projects models directly. Removal calls `projects.service_people.remove_member_from_all_teams(db, ctx, user_id) -> int`, in the same transaction, before the membership is removed.
- No migration expected.
- Frontend: S1-001 member screens (role change, remove) and the S1-009 `ClientPickerSheet`.

## Build notes

- `projects.service_people.sole_manager_projects(db, ctx, user_id)` locks (`FOR UPDATE`, id order) the org's live projects that have the user on the team and their team rows, then returns those where no *other* current Owner/PM is on the team. `remove_member_from_all_teams(db, ctx, user_id) -> int` takes the same project locks (archived projects included), deletes the user's team rows and returns the count; it does not commit. Both are scoped to `ctx.organization_id`.
- `orgs.service` imports them lazily (service_people imports orgs.service). `change_member_role` calls the check only when the member is an Owner/PM now and the new role is not; `remove_member` calls it for an Owner/PM, then clears the teams, then writes `membership.removed` with the new metadata key `project_teams_left` (count), then deletes the membership, all in one transaction. The owner-row lock (already taken first) serializes role changes and removals; the project-row locks serialize against S1-009 team changes.
- New `orgs.service.SoleProjectManagerError` (409 `sole_project_manager`): `details` has one entry per project, `field` = project id, `message` = project name, `code` = `sole_project_manager`.
- No migration, no endpoint change, so no `gen:api` diff. **There are no HTTP endpoints or screens for role change or removal yet** (S0-007 built only the services; S6-013 builds the team screens). AC6 is therefore delivered as a reusable `features/orgs/SoleManagerNotice.tsx` (+ `soleManager.ts` parser) with a unit test, for S6-013 to render when the mutation fails; the 409 envelope is covered at service level. No e2e for the 409 for the same reason.
- `tests/projects/test_people.py::test_former_member_does_not_count` now inserts the leftover team row directly (pre-S1-015 data), since removal no longer leaves one.
- AC5: `ContactForm` gets a `clientOnly` prop (type choice hidden, contact stays `client`); `ClientPickerSheet` passes it. The server guard (`contact_not_client` 422) and its test are from S1-009.


### Review round 1 fixes

- B1: `orgs.service.lock_team_members(db, ctx, user_ids)` takes `FOR SHARE` on the picked users' current-teammate membership rows (id order) and returns who is still a member. `add_team_members` calls it before `_lock_visible_project` (lock order is now owner rows, membership, projects, team rows, the same as `remove_member`), and validates against its result; `create_project` locks the creator's membership first. A concurrent removal waits for the add's commit and then deletes the new row, or finishes first and the add gets 422 `not_a_team_member`. No deadlock: add and create hold no project lock while waiting for a membership row, S1-009's `remove_team_member` takes no membership lock. Safeguard: `orgs.system_add_member` calls the new `projects.service.system_delete_team_rows(db, organization_id, user_id)`, so a re-created membership never inherits old team rows. Docstring of `remove_member_from_all_teams` rewritten.
- A2: `SoleProjectManagerError` takes `Sequence[_ProjectLike]` (a read-only-property `Protocol`), no `Any`.
- A4: `ContactForm` with `clientOnly` starts from type `client` and forces `type: "client"` in the submitted values (also in edit mode).
- A5: `PROJECT_TEAM_HASH` lives in `features/orgs/soleManager.ts`; `SoleManagerNotice` and `ProjectPeopleSection` both use it.
- A1: left to the orchestrator. A3: a real HTTP test of the 409 body belongs to S6-013 (the member endpoints), which must also render `SoleManagerNotice` and check that the router scrolls to the hash once the people block has loaded.

## Test evidence

| AC | Test |
|---|---|
| AC1 | `backend/tests/projects/test_manager_guards.py`: `test_demoting_sole_manager_is_409_with_project_list`, `..._over_http_shape`, `test_demotion_allowed_when_another_manager_is_on_the_team`, `test_other_member_who_is_not_a_manager_does_not_count`, `test_staying_a_manager_is_never_blocked`, `test_non_manager_role_change_is_not_checked`, `test_archived_projects_are_not_listed` |
| AC2 | `test_removing_sole_manager_is_409_and_nothing_changes` |
| AC3 | `test_manager_guards_concurrency.py`: `test_two_concurrent_demotions_leave_one_manager`, `test_demotion_racing_a_team_removal_leaves_one_manager[demote|remove]` (two real sessions) |
| AC4 | `test_removal_deletes_team_rows_and_audits_the_count`, `test_removal_leaves_other_people_on_the_team`, `test_reinvited_field_user_starts_with_no_projects` (API 404 and empty list); `tests/orgs/test_last_owner.py::test_removing_a_member_is_audited` updated for the new metadata |
| AC5 | `ProjectPeopleSection.test.tsx` (create new client: type choice hidden, `type: "client"` sent); `e2e/tests/project-people.spec.ts`; server guard: S1-009 `test_people.py` (`not_a_client` 422 cases) |
| AC6 | `frontend/src/features/orgs/SoleManagerNotice.test.tsx` (message, links to the project team section, ignores bad ids, silent for other errors) |
| AC7 | `test_409_lists_only_this_organizations_projects` (same user sole manager in two orgs; removal leaves the other org's rows) |

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-12): CHANGES REQUESTED.** 1 blocking, 5 advisory. See [`docs/reviews/S1-015-review-1.md`](../reviews/S1-015-review-1.md). Verified in Docker: pytest 1622 passed (full suite), ruff/format/mypy clean, web 637 passed + lint/typecheck clean, Playwright `contacts.spec.ts` + `project-people.spec.ts` 4 passed alone (the contacts timeout isn't caused by this ticket). Sole-manager guard, lock order, tenant scoping and the two-session race tests check out (a lock-removal mutation makes them fail). **B1:** `remove_member_from_all_teams` isn't race-safe against a concurrent S1-009 "add to team" on a project the person isn't on yet. A two-session probe left 1 team row after removal, and the re-added Field user could see that project again (AC4). Fix: take the membership lock (`FOR SHARE`) before the project lock in the add paths, and/or clear stale team rows when a membership is created; add a two-session test. AC6 deviation accepted.

**Round 2 (2026-12-12): APPROVE.** 0 blocking, 5 advisory. See [`docs/reviews/S1-015-review-2.md`](../reviews/S1-015-review-2.md). **B1 is closed:** an adapted two-session probe shows the removal now waits for the add (0 leftover rows; the audit counts the row), and the new test fails under a mutation that drops the lock. Verified in Docker: pytest `tests/projects tests/orgs tests/tenancy` 437 passed, the concurrency files ×3 stable (5 passed each run), ruff/format/mypy clean, web vitest (contacts/orgs/projects) 199 passed, lint/typecheck clean. Advisory A1: adding an Owner together with a member who is being removed at the same moment can deadlock. Postgres aborts the removal and no data is damaged. The fix is to lock owners first in `lock_team_members`. A2: S6-013's invite acceptance must call `system_delete_team_rows`.

- **After review round 2 (orchestrator):** A1 fixed: `orgs.lock_team_members` locks owner rows first, then by id, the same order as `remove_member`/`change_member_role`. The reviewer's deadlock probe now ends with the removal succeeding and the add getting 422, 0 rows left. `tests/projects tests/orgs` 265 passed; both concurrency files 3x 5 passed.
