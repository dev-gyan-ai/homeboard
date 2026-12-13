# Review: S1-009, round 1

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-009-project-team-and-clients` @ `deda729` (base `main` @ `c67ba32`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest` → 1398 passed; `ruff check .`, `ruff format --check .`, `mypy app` (96 files) clean; `web npm test` → 539 passed (54 files); `npm run lint`, `npm run typecheck` clean; Playwright `--workers=1` after clearing `rl:local:*` → 12 passed (desktop + mobile, incl. `project-people.spec.ts`); 3 read-only probes (scratch dir mounted `:ro`) confirming A1 and A2 |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/projects/service_people.py:307-308`; `backend/app/modules/orgs/service.py:432`, `:462` | **Known limit, confirmed by probe; judged non-blocking.** The last-manager rule (AC4) is enforced only on project-team removal. Probe: Owner creates project, adds PM, removes self (allowed), then demotes the PM to Field via `orgs.change_member_role` → the team's roles are `[field, field]`, no Owner/PM. Same with `orgs.remove_member` → team is one former member. The roles read at :307 also take no lock on `memberships`, so a concurrent demotion can interleave with a team removal (same outcome). Not blocking because: the rule holds on every write surface this ticket owns (and the concurrent remove/remove race is correctly serialized by the project `FOR UPDATE` and proven by `test_people_concurrency.py`); closing the gap requires editing S1-001's member service and a product decision (block demoting/removing a sole project manager on N projects vs. fall back to an org Owner); Owners always see every project, so nothing becomes unreachable. **Required follow-up:** the orchestrator files a ticket (or adds to S1-010's design) so the "always shows at least one Owner or PM as its manager on the dashboard" half of AC4 is met there, e.g. S1-010 falls back to an org Owner when a project has no current Owner/PM on its team, and the human decides whether member demotion/removal should be guarded. |
| A2 | `backend/app/modules/orgs/service.py:462` (S1-008/S1-001 behaviour, surfaced here) | Removing a Field user from the organization leaves their `project_team_members` rows. Probe: Field on project → `remove_member` → re-added to the org as Field → they immediately see the project again (`get_people` 200). Re-adding is an explicit Owner action, so not a leak, but an Owner may not expect old project access to come back. Consider deleting team rows (audited) on member removal, or documenting this; follow-up ticket, not this one. |
| A3 | `frontend/src/features/projects/people/ClientPickerSheet.tsx:95` | "Create new client" renders the unmodified `ContactForm`, which lets the user pick Sub or Vendor. The contact is then created and the link fails with 422 `contact_not_client` (toast shown, sheet returns to the list), leaving an unwanted contact. Suggest a `defaultType`/`lockedType` prop on `ContactForm` in a later contacts ticket. |
| A4 | `frontend/src/features/projects/people/ProjectPeopleSection.tsx` (Remove buttons) | Removing a teammate or client is one tap with no confirm/undo, and removal revokes a Field user's access immediately. Consider a confirm or an "Undo" toast action. |
| A5 | Deviations 1-3 (ticket Build notes) | Reviewed and accepted. (1) 404 on removing a non-member/non-linked client is the right call for the nested-IDOR rule (A's project + B's id must not be distinguishable) and AC1 only requires idempotent *add*; the UI refetches on failure. (2) `get_contact_summaries` with `app.access`: only Owner/PM hold `projects.manage` and both hold `contacts.manage`, so the 404/422 `contact_archived`/`contact_not_client` distinction is no oracle beyond what they can already see; reads are org-scoped and only for contact ids already linked to a project the caller can see. (3) Field also loses `company`: stricter than AC7, fine. |

## Security / tenancy notes (verified, no finding)
- Every write: `require_permission(PROJECTS_MANAGE)` in the router and `ctx.require(PROJECTS_MANAGE)` in the service before any DB access; reads `require_any_permission(VIEW_ALL, VIEW_ASSIGNED)` + `require_visible_project`. Client/Sub hold no project permission → 403 (tested on all 5 routes). Office/Field 403 on writes (tested).
- Field visibility derives from team rows via `visible_projects_clause`; removal takes effect in the same transaction (list, detail and people 404 afterwards; tested).
- Mixed-parent IDOR: all queries filter `organization_id == ctx.organization_id` and `project_id`; foreign user → 422 `not_a_team_member`, foreign contact → 404, foreign project → 404, mixed-path deletes → 404 with no B ids echoed (isolation tests + registry). Client/Sub/removed members rejected by `get_team_member` (`TEAM_ROLES` only).
- Audit: all four mutations write `audit_log` with actor, org, entity `project`, person id, ip, UA; no audit on no-op re-adds.
- AC7: `response_model_exclude_unset` drops `email`/`company` for callers without `contacts.manage`; test asserts address, notes and `contract_value` are absent.
- Inputs are UUIDs only (no free text, no cursors); malformed path/body ids → 422 (tested). Migration `315e1a773b1c` (revises `bf61fe995742`) is add-only with a clean downgrade.
- Frontend uses only the generated client (`api.GET/POST/DELETE`), no `any`; 422 codes mapped to plain toasts; pickers full width below `md`, 44 px rows, sticky Done (unit + e2e at 375 px).

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_add_team_members_*`, `test_remove_team_member`, non-teammate 422s; FE picker tests |
| AC2 | yes | `test_add_client`, two projects / two clients, sub/vendor 422, archived/unknown; FE inline create; e2e |
| AC3 | yes | `test_field_gains_and_loses_visibility` |
| AC4 | yes (team removal) | last-manager, other PM remains, former/Field don't count, concurrency test. Dashboard half: see A1 |
| AC5 | yes | `test_team_changes_audited` (all four actions) |
| AC6 | yes | Office/Field 403, Client/Sub 403 everywhere, service re-check |
| AC7 | yes | `test_field_sees_only_name_and_phone_of_clients`, full details for Owner/PM/Office, route scan |
| AC8 | yes | `test_people_isolation.py` (4) + registry `project_team_member`/`project_client` |
| AC9 | yes | archived name on people/detail/list, list summary, chunked reads; FE cell test |
| AC10 | yes | FE sheet/row/Done tests; e2e width at 375 px |
| AC11 | yes | FE empty-state test; e2e |
