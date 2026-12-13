# S1-009: Project team and clients

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M3 Projects |
| Size | S |
| Dependencies | S1-008, S1-002 |
| Branch | `ticket/S1-009-project-team-and-clients` |

---

## User story
As a **project manager**, I want **to choose which teammates work on a project and which contacts are its clients**, so that **the right people see the job and the homeowner is linked to it for the portal later**.

## Context
MVP spec M3 ("clients, team members") and the `ProjectMember(project_id, user_id | contact_id, role[team|client|sub])` model in spec §6. Team membership decides which projects a Field user can see (S1-008 AC8). Clients linked here become portal users in Sprint 5 (M13), but no client login or invitation exists in this sprint: linking a client does not send any email and gives the contact no access. Subs on projects arrive with M14.

## Acceptance criteria
- [ ] AC1: Given a project, when a user with `projects.manage` opens its Team section, then they can add teammates from the organization's team directory (S1-001) and remove them. The list shows name and role. Adding someone who is already on the project does nothing and shows no error.
- [ ] AC2: Given a project, when the user adds a client by choosing an existing contact of type client (or creating one inline), then it appears under Clients; a contact can be client on several projects, and a project can have several clients. Contacts of type sub or vendor cannot be added as clients (422).
- [ ] AC3: Given a Field user added to a project, then that project now appears in their project list; when they are removed, then it disappears and opening it returns 404.
- [ ] AC4: "Project manager of record": at least one team member with the Owner or Project Manager role must stay on every project's team. Removing the last such member is rejected with a clear message, and the project always shows at least one Owner or Project Manager as its manager on the dashboard.
- [ ] AC5: Every team add or remove writes an audit-log entry (permission-relevant change) with the actor, project and person.
- [ ] AC6: Permissions: Owner and Project Manager can change team and clients; Office, Field can view the team and client names on projects they can see but cannot change them (403 on change). Client and Sub roles get 403.
- [ ] AC7: Visibility: a Field user, who has no access to Contacts, sees only the name and phone of the clients on projects they are assigned to (no email, address or notes), and nothing for projects they are not on (404). Owner, Project Manager and Office see full client details. No endpoint in this ticket is reachable by a client or sub.
- [ ] AC8: Tenancy: a teammate or contact from another organization cannot be added (404 or 422, never saved); another organization cannot read or change this project's team (404). Any new table or route is registered in the tenant-isolation registry. (Project team storage is created in S1-008; this ticket adds the management routes.)
- [ ] AC9: The project list and detail show the client name(s) and the team avatars or names; a contact archived later (S1-002) still shows its name on the project.
- [ ] AC10: Mobile: team and client pickers open as full-screen sheets at 375 px with search, 44 px rows and a clear "Done" action.
- [ ] AC11: Empty states: "No clients yet" and "Only you are on this project" with a prompt to add people.

## Out of scope
- Inviting clients or giving them logins, portal access (M13, Sprint 5).
- Adding subs and vendors to projects and their magic links (M14).
- Per-project roles beyond team or client, custom roles.
- Notifications to people added to a project (M15).

## Dependencies
- **Depends on:** S1-008 (projects, project team storage), S1-002 (contacts service).
- **Blocks:** S1-010 (dashboard shows team and clients).
- **Can be built in parallel with:** S1-003 to S1-007 (leads track) and S1-011 to S1-013 (files track). It edits only the Team and Clients section of the project Overview, which S1-008 leaves as a separate component.

---

## Technical approach
*(cto-architect)*

Builds on S1-008 (`project_team_members`, the `service_people.py` stub and the people UI slots) and S1-002 (contacts service). Owns: `projects/models.py` addition, `service_people.py`, `schemas_people.py`, `router_people.py`, `tests/tenancy/sections/projects_people.py`, `frontend/src/features/projects/people/**`.

### Data (one add-only migration `…_project_clients`)
| Table | Columns | Indexes / constraints |
|---|---|---|
| `project_clients` | `id`, `organization_id UUID NOT NULL FK organizations`, `project_id UUID NOT NULL FK projects`, `contact_id UUID NOT NULL FK contacts`, `added_by_user_id UUID NULL`, `created_at` | unique `(organization_id, project_id, contact_id)`; `ix (organization_id, contact_id)` |

Rows are hard-deleted on removal (a link, not a user-facing record), with an audit row. Archived contacts keep their links, so names still show (AC9).

### Backend
**Required contacts interface (from S1-002; flag to that design if named differently):**
```python
async def get_contact(db, ctx, contact_id) -> ContactOut                  # NotFoundError if other org / missing / archived
async def get_contact_summaries(db, ctx, contact_ids, *, include_archived: bool) -> dict[UUID, ContactSummary]
# ContactSummary{id, type, name, company, email, phone, is_archived}; must require only APP_ACCESS (Field reads client names/phone on its projects)
```
**Schemas (`schemas_people.py`).** `TeamMemberOnProject{user_id, name, role: Role | None, is_former_member: bool}`; `ProjectClientOut{contact_id, display_name, company, email, phone, is_archived}`; `ProjectPeopleOut{team: list[TeamMemberOnProject], clients: list[ProjectClientOut]}`; `AddTeamMembers{user_ids: list[UUID] (1..50, unique)}`; `AddClient{contact_id: UUID}`.

**Service (`service_people.py`):**
```python
async def get_people(db, ctx, project_id) -> ProjectPeopleOut                         # require_visible_project
async def add_team_members(db, ctx, project_id, user_ids) -> ProjectPeopleOut         # PROJECTS_MANAGE
async def remove_team_member(db, ctx, project_id, user_id) -> ProjectPeopleOut        # PROJECTS_MANAGE
async def add_client(db, ctx, project_id, contact_id) -> ProjectPeopleOut             # PROJECTS_MANAGE
async def remove_client(db, ctx, project_id, contact_id) -> ProjectPeopleOut          # PROJECTS_MANAGE
async def summaries_for(db, ctx, project_ids) -> dict[UUID, ProjectPeopleSummary]    # replaces S1-008's stub body; same signature
```
- **Add team (AC1, AC8):** for each user id, `orgs.service.get_team_member(db, ctx, user_id)`; any `None` gives 422 `BusinessRuleError` (`details: body.user_ids.N`, code `not_a_team_member`) and nothing is saved. Then `projects.service.add_team_member_rows` (insert-if-absent; already-present ids are silently skipped). Audit `project.team_member_added {user_id}` for each newly inserted row only.
- **Remove team (AC4):** `list_team_user_ids(..., lock=True)` (row locks on the project's team rows), roles from `orgs.service.list_team_members`; if the target is on the team and is the only remaining member whose current role is owner or project_manager, raise `BusinessRuleError` code `last_project_manager`, message "Add another Owner or Project Manager to this project before removing this person." Removing someone not on the team returns the unchanged people (idempotent). Audit `project.team_member_removed`.
- **Add client (AC2):** `contacts.service.get_contact` (other org or archived gives 404); `type != "client"` gives 422 code `contact_not_client`. Insert with `ON CONFLICT DO NOTHING`. Audit `project.client_added`. Remove: delete link, audit `project.client_removed`.
- **Get people (AC9):** team names from `orgs.service.get_display_names`; `role` from the current membership, `is_former_member` when there is none. Clients through `get_contact_summaries(include_archived=True)`, sorted by name.
- Field visibility (AC3) needs no extra code: S1-008's `visible_projects_clause` reads team rows.

**Endpoints (`router_people.py`, included by `projects/router.py` with tag `projects`):**
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/people` | | `ProjectPeopleOut` | `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)` |
| `POST /api/v1/projects/{project_id}/team` | `AddTeamMembers` | `ProjectPeopleOut` | `PROJECTS_MANAGE` |
| `DELETE /api/v1/projects/{project_id}/team/{user_id}` | | `ProjectPeopleOut` | `PROJECTS_MANAGE` |
| `POST /api/v1/projects/{project_id}/clients` | `AddClient` | `ProjectPeopleOut` | `PROJECTS_MANAGE` |
| `DELETE /api/v1/projects/{project_id}/clients/{contact_id}` | | `ProjectPeopleOut` | `PROJECTS_MANAGE` |

**Tenancy registry** (`sections/projects_people.py`, taking over the S1-008 entry): `project_team_members` with `create` returning `RecordRef(id=row_id, path_params={"project_id": p, "user_id": u})` and api delete `DELETE /api/v1/projects/{project_id}/team/{user_id}`; `project_clients` likewise with the clients delete route. `GET …/people` returns an object with two lists (not an `items` page), so it is a `ScopedRoute`, as are the two POSTs, with proofs in `tests/projects/test_people_isolation.py` (A adding to B's project 404; A adding B's user or B's contact to A's project 422/404 and nothing saved).

### Frontend (`features/projects/people/`)
- `api.ts`: `useProjectPeople(projectId)` (key `["org", orgId, "projects", projectId, "people"]`), mutations invalidating that key and `["org", orgId, "projects"]` (list summaries).
- `ProjectPeopleSection.tsx` (fills the S1-008 slot): two lists, Team (name + role label, "Former member" tag) and Clients (name, company, tap-to-call/email links). Add/Remove buttons only with `projects.manage`. Empty states (AC11): "No clients yet", and "Only you are on this project" when the team is just the current user, each with an Add button.
- `TeamPickerSheet.tsx` and `ClientPickerSheet.tsx`: shadcn `Sheet` (`side="bottom"`, full height below `md`, dialog-sized above) with a search `Input` filtering locally (`useTeamMembers` from S1-001; clients from S1-002's contact search hook with `type=client`), 44 px rows with checkmarks, sticky "Done" button. Team picker does multi-select and sends one POST. The client picker has "Create new client" which renders S1-002's contact form component (imported, not modified) and then POSTs the new id. The 422 `last_project_manager` message is shown in a toast.
- `ProjectPeopleCell.tsx` (fills the S1-008 slot): client names, then team names (max 3 + "+N").

### Security and tenancy
- All lookups go through `require_visible_project`, `orgs.service.get_team_member` and `contacts.service.get_contact`, each scoped to `ctx.organization_id`; cross-org ids never get saved.
- No client- or sub-reachable route; contact email/phone only in builder responses (all routes need builder permissions).
- Team changes are audited (permission-relevant); client links too.

### Tests to write (`backend/tests/projects/test_people*.py`, FE `people/*.test.tsx`)
| AC | Tests |
|---|---|
| AC1 | `::test_add_team_members_idempotent` (second add: no error, no extra row, no extra audit); `::test_remove_team_member` |
| AC2 | `::test_add_client`, `::test_contact_on_two_projects`, `::test_two_clients_on_project`, `::test_sub_or_vendor_contact_422`; FE inline create flow |
| AC3 | `::test_field_gains_and_loses_visibility` (list contains it, then 404 after removal) |
| AC4 | `::test_cannot_remove_last_manager`, `::test_can_remove_when_another_pm_remains`, `::test_former_member_does_not_count` |
| AC5 | `::test_team_changes_audited` |
| AC6 | `::test_office_field_read_only_403_on_change`, `::test_field_can_read_people_of_assigned_project`; client/sub 403 |
| AC7 | registry route scan proves no public/portal route; response schema check |
| AC8 | `test_people_isolation.py` (foreign user, foreign contact, foreign project) + registry isolation |
| AC9 | `::test_archived_contact_name_still_shown`; list `people` summary includes client names |
| AC10, AC11 | FE `TeamPickerSheet.test.tsx` (search, Done, 44 px rows), `ProjectPeopleSection.test.tsx` (empty states, buttons hidden without permission); manual 375 px check |

### Risks and open questions
- Depends on S1-002 exposing `get_contact_summaries` readable with `app.access` only (not `contacts.manage`), because Field users see client names and phone numbers on their projects. Coordinate with the S1-002 design.
- AC4 interprets "project manager of record" as "at least one Owner or PM on the team". Owners still see every project.

### Work split and order
1. backend-dev: migration, service, router, registry section, tests. 2. frontend-dev: `make gen-api`, people components, tests.

**Parallel with:** S1-010 (separate files; S1-010 codes against `get_people`/`ProjectPeopleOut` above and merges after this ticket), S1-011, S1-012, S1-013, S1-014, and S1-003..S1-007. Starts after S1-008 and S1-002 are merged.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend**
- `projects/models.py`: `ProjectClient` (`project_clients`), migration `20261212_315e1a773b1c_project_clients.py` (add-only, revises `bf61fe995742`; downgrade/upgrade checked).
- `schemas_people.py`, `service_people.py` (`get_people`, `add_team_members`, `remove_team_member`, `add_client`, `remove_client`, `summaries_for` now with client names), `router_people.py` (the five routes in the design, `response_model_exclude_unset=True`).
- Writes check `projects.manage` first (403), then lock the visible project row `FOR UPDATE` (404 if not visible), so all people changes on one project are serialized; the last-manager check also locks the team rows. Every add/remove writes `audit_log` (`project.team_member_added/removed {user_id}`, `project.client_added/removed {contact_id}`, entity `project`, actor = caller); re-adding someone already there writes nothing.
- Error codes are top-level `error.code` (BusinessRuleError subclasses): `last_project_manager`, `not_a_team_member` (detail `body.user_ids.N`), `contact_not_client` (detail `body.contact_id`), `contact_archived` (from contacts).
- Tenancy section `tests/tenancy/sections/projects_people.py`: `project_team_members` and `project_clients` with service get/delete/action and API delete (harness also runs every A/B mix of project and user/contact ids); `GET …/people`, `POST …/team`, `POST …/clients` as scoped routes with proofs in `tests/projects/test_people_isolation.py`.

**Frontend** (`features/projects/people/`)
- `api.ts` (query key `["org", orgId, "projects", projectId, "people"]`; mutations set it and invalidate `["org", orgId, "projects"]`; `peopleErrorMessage` maps codes to plain wording), `ProjectPeopleSection.tsx` (Team + Clients, role labels, "Former member" and "Archived" tags, tap-to-call/email, Add/Remove only with `projects.manage`, empty states "Only you are on this project" / "No clients yet"), `PickerSheet.tsx` (shared full-screen sheet shell, 44 px checkbox rows, sticky Done), `TeamPickerSheet.tsx` (local search, multi-select, one POST), `ClientPickerSheet.tsx` (server search `type=client`, multi-select, "Create new client" renders S1-002's `ContactForm` unmodified, then links it), `ProjectPeopleCell.tsx` + `teamNames.ts` (client names, then up to 3 team names + "+N").
- `schema.d.ts` regenerated. `overview/ProjectOverview.test.tsx` (S1-008) gained a stub for `GET …/people`, since the Overview now renders the section.
- E2E: `e2e/tests/project-people.spec.ts` (desktop and 375 px).

**Deviations**
1. Removing a teammate or client who is not on the project is a **404**, not an idempotent 200 as the design said for teammates. Needed for the nested-IDOR rule (A's project + B's user id must be 404) and the tenancy harness's mixed-path checks. The UI refreshes on any failed write.
2. `add_client` uses `contacts.get_contact_summaries` (needs only `app.access`) instead of `contacts.get_contact`, which requires `contacts.manage` in S1-002. Missing/foreign contact → 404; an **archived** contact → 422 `contact_archived` (design said 404), matching the contacts module's `assert_contacts_linkable` semantics.
3. AC7: Field (no `contacts.manage`) gets `contact_id`, `display_name`, `phone`, `is_archived` only; `email` **and `company`** are absent. Owner/PM/Office get all fields.
4. `components/ui/sheet.tsx` has no `bottom` side; to avoid editing the shared component, the pickers use `side="right"` with class overrides: full width and height below `md`, a 28rem panel above.
5. Team list order: current members by name, former members last.
- Known limit (outside this ticket): removing or demoting an organization member elsewhere (S1-001 member management) can still leave a project with no current Owner/PM on its team; the AC4 rule is enforced on team removal only. Owners always see every project.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

Commands (Docker, worktree `hb-s1009`): `ruff check .`, `ruff format --check .`, `mypy app` (96 files clean), `mypy --explicit-package-bases -p tests.tenancy` (clean), `pytest` → **1398 passed**; `alembic downgrade -1 && alembic upgrade head` ok. Web: `npm test` → **539 passed (54 files)**, `lint`, `typecheck`, `format:check`, `gen:api` + `check:api` ("up to date") all clean. E2E `npm run typecheck` clean. Playwright full suite (`--workers=1`, rate-limit keys cleared): 11 passed, 1 failed on the first run (`contacts.spec.ts` desktop timed out waiting for the "New contact" page, first dev-server compile; untouched by this ticket); re-run of `contacts.spec.ts` + `project-people.spec.ts`: **4 passed** (desktop and mobile).

| AC | Tests |
|---|---|
| AC1 | `tests/projects/test_people.py::test_add_team_members_shows_name_and_role`, `::test_add_team_members_idempotent`, `::test_remove_team_member`, `::test_non_teammate_ids_422_and_nothing_saved[client,sub,unknown]`, `::test_removed_org_member_cannot_be_added`, `::test_add_team_bad_bodies_422[...]`, `::test_crafted_path_ids_422[...]`; FE `ProjectPeopleSection.test.tsx` team picker tests |
| AC2 | `::test_add_client`, `::test_contact_on_two_projects`, `::test_two_clients_on_project`, `::test_sub_or_vendor_contact_422[sub,vendor]`, `::test_archived_or_unknown_contact_cannot_be_added`, `::test_remove_client`; FE "searches client contacts and links the picked one", "creates a new client inline and links it", "shows a plain message when the contact is not a client"; e2e `project-people.spec.ts` |
| AC3 | `::test_field_gains_and_loses_visibility` (list, detail and people 200 → 404 after removal) |
| AC4 | `::test_cannot_remove_last_manager`, `::test_can_remove_when_another_pm_remains`, `::test_former_member_does_not_count`, `::test_field_member_does_not_count_as_manager`, `tests/projects/test_people_concurrency.py::test_concurrent_removals_keep_one_manager`; FE toast test; e2e |
| AC5 | `::test_team_changes_audited` (actor, org, entity project, metadata person, for all four actions); no audit on no-op re-add (`::test_add_team_members_idempotent`, `::test_add_client`) |
| AC6 | `::test_office_field_read_only_403_on_change[office,field]`, `::test_field_can_read_people_of_assigned_project`, `::test_client_and_sub_get_403_everywhere[client,sub]`, `::test_service_rechecks_permissions`; FE "%s users see the people but no add or remove buttons" |
| AC7 | `::test_field_sees_only_name_and_phone_of_clients` (no email/company/address/notes/contract value), `::test_builder_roles_see_full_client_details[...]`, `::test_field_not_on_project_gets_404`, `::test_people_routes_need_builder_permissions` |
| AC8 | `tests/projects/test_people_isolation.py` (4 tests: foreign project 404 for all 7 routes with no B ids echoed and nothing changed; foreign user 422; foreign contact 404; service layer), tenancy registry `project_team_member-*` / `project_client-*` cases in `tests/tenancy/test_isolation.py` incl. mixed-path deletes |
| AC9 | `::test_archived_contact_name_still_shown` (people, detail and list), `::test_list_summary_includes_clients_and_team`, `::test_summary_reads_many_clients_in_chunks`; FE `ProjectPeopleCell.test.tsx`, "lists team names … Archived"; e2e list check |
| AC10 | FE team picker test (sheet `w-full`, sticky Done, `min-h-11` rows, search, Done); e2e sheet width ≥ viewport at 375 px |
| AC11 | FE "shows the empty states with prompts to add people (AC11)"; e2e |

---

## Review
*(code-reviewer)*

**Round 1 (2026-12-12): APPROVE.** 0 blocking, 5 advisory. See [`docs/reviews/S1-009-review-1.md`](../reviews/S1-009-review-1.md). Verified in Docker: pytest 1398 passed, ruff/format/mypy clean, web 539 passed + lint/typecheck clean, Playwright 12 passed. Deviations 1-3 accepted. The "known limit" (A1: demoting or removing a sole project manager through S1-001 member management leaves a project with no current Owner/PM; confirmed by probe) is non-blocking for this ticket but needs a follow-up: S1-010 should fall back to an org Owner on the dashboard, and the human decides whether member demotion/removal should be guarded. A2: a Field user removed from the org and re-added regains old project access (team rows persist).

- **Human decisions on review A1–A3 (2026-12-12):** A1 "Block it" (sole project manager can't be demoted or removed: 409); A2 "Start with none" (removal deletes project-team rows); A3 "Clients only" (picker creates only clients). Built in S1-015.
