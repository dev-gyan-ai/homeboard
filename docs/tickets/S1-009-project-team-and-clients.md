# S1-009: Project team and clients

| Field | Value |
|---|---|
| Status | approved |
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

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
