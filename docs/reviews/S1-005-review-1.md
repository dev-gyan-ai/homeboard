# Review: S1-005, round 1

| Field | Value |
|---|---|
| Verdict | **APPROVE** (no blocking findings; see the merge precondition below) |
| Branch / commit | `ticket/S1-005-lead-activity-log-and-follow-ups` @ 03c7963 (base c67ba32) |
| Reviewed | 2026-12-12 |
| Checks run | Docker, project `hb-s1005`: `pytest` (full) → 1411 passed, 1 failed (`tests/auth/test_hardening.py::test_parallel_attempts_from_one_ip_are_capped_at_thirty`, a timing-sensitive test this ticket does not touch; it failed while the reviewer ran other containers in parallel, and the file reruns 13/13 green alone); `ruff check .` + `mypy app` → clean; web `npm test` → 543 passed (57 files); web `lint` + `typecheck` → clean; `check:api` → "API client is up to date"; Playwright `--workers=1` (after clearing `rl:local:*`) → 12 passed (desktop + mobile, incl. `leads-activity.spec.ts`); reviewer probes (scratch, mounted read-only, not committed) → 3 passed, no 5xx |

Scope reviewed: `git diff main...HEAD` (merge-base). The two-dot diff also shows `docs/constitution/roadmap.md` and `docs/reviews/phase-gate-0.md` as changed/deleted; that is only because main moved on (a5a2de6, c4ea19a) after this branch was cut. The branch does not touch those files.

## Merge precondition (not a code finding)
The branch is two commits behind main. main now has `d4c8e2f6a1b3_project_files` (S1-011) with `down_revision = "bf61fe995742"`, and this branch's `20261212_8736c4be61d8_lead_activity.py:14` also revises `bf61fe995742`. Merged as-is that is **two Alembic heads** (`alembic upgrade head` fails; `tests/test_migrations.py` catches it). On rebase: set `down_revision = "d4c8e2f6a1b3"`, regenerate `frontend/src/api/schema.d.ts` (S1-011 added endpoints too), rerun the suites. Per the orchestrator's merge rules for heads and generated files.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/leads/activity/LeadTimeline.tsx:109,127` | The edit dialog always re-sends `occurred_at`, rebuilt from the minute-precision `datetime-local` value. Editing only the text silently drops the seconds (an entry logged "now" at 10:15:42 becomes 10:15:00 and can reorder against a status change in the same minute), and inside the DST fall-back hour (01:00–02:00 New York) an untouched time can move by an hour because the reverse conversion may pick the other instant. Send `occurred_at` only when the field was changed. |
| A2 | `frontend/src/features/leads/activity/time.ts:62` | The doc comment says times skipped by a spring-forward jump "land just after the jump"; verified in the web container, `localInputToIso("2026-03-08T02:30", "America/New_York")` returns 06:30Z = 01:30 EST, i.e. one hour *before* the jump. Harmless (the time doesn't exist), but fix the comment or the algorithm and add the 02:30 case to `time.test.ts`. Also `Date.UTC` maps years 0–99 to 1900–1999 (`0050-01-01T09:00` → 1950); a typed two-digit year passes the server's 1900–2100 range check as a 1950 entry. Reject `y < 1000` client-side. |
| A3 | `frontend/src/features/leads/activity/FollowUpControl.tsx:86` | The dialog pre-fills the assignee with `lead.salesperson.id` (or the current follow-up's assignee) even when that person has left the team; `TeamMemberSelect` then shows "Former teammate" selected and Save returns 422 `invalid_assignee`. The server already has the right fallback (null → salesperson if still on the team, else the caller); pre-fill only with a current member (or send `null` when the pre-filled id isn't in the team list). |
| A4 | `backend/app/modules/leads/activity/service.py:415` | The Won/Lost check reads the lead status before the advisory lock and without locking the lead, so a status change to Won committed between the check and the insert still lets a follow-up land on a closed lead. Very narrow window and the follow-up can still be closed; acceptable for MVP, or re-read the brief after taking the lock. |
| A5 | `backend/app/modules/leads/activity/service.py:420-423` + `orgs.TEAM_ROLES` | Follow-ups can be assigned to Field and Office members, who lack `leads.manage` and so can never see "Follow-ups due" (403). Either restrict assignees to members holding `leads.manage` or record this as intended for S1-014/M15 (notifications) in the ticket. Product decision, not a defect against the AC wording. |
| A6 | `backend/app/modules/leads/activity/service.py:561` | `count_follow_ups_due` (the S1-014 interface) raises `PermissionDeniedError` for callers without `leads.manage`. S1-014's dashboard must check the permission before calling it (or this should return zeros for such callers). Note it in S1-014's Technical approach. |
| A7 | `backend/app/modules/leads/activity/schemas.py:37-38` | `occurred_at` accepts any instant up to 2100, so a typo (2062 instead of 2026) pins an entry to the top of the timeline for decades. Consider rejecting times more than a day in the future. |
| A8 | `backend/app/modules/leads/activity/service.py:297` | `PATCH {}` (no fields) sets `edited_at`, so the entry shows "(edited)" with nothing changed. Skip the write when no field was sent. |
| A9 | `frontend/src/features/leads/activity/activityText.ts:23` | The client counts UTF-16 code units (`.length`), the server code points: a body of 1,500 emoji is rejected client-side ("Use at most 2000 characters") although the server would accept it. Use `[...s].length` for the counter and the check. |

## Focus checks (verified)
- **Tenancy:** both tables have `organization_id` and are registered in `tests/tenancy/sections/leads_activity.py` (service and API get/list/update/delete plus actions, two scoped routes with proofs). Every query filters `organization_id = ctx.organization_id`; lead access goes only through S1-003's `get_lead_brief`/`get_lead_briefs`/`list_status_history` (no leads models imported). Sub-resource routes carry no parent id, so there is no mixed-parent path; the one parent-addressed route (`GET/PUT /leads/{lead_id}/follow-up`) is org-scoped. Reviewer probe: org A against B's activity/follow-up ids (get, patch, delete, complete, clear, lead state, timeline) → all 404, B's rows unchanged, A's lists don't contain B's data.
- **Permissions:** `require_permission(Perm.LEADS_MANAGE)` on all 11 routes and `ctx.require(Perm.LEADS_MANAGE)` first in all 12 service functions; tests cover Office/Field/Client/Sub 403 on every route and an Office ctx on every service function. Author-or-Owner rule in the service; 404 before 403.
- **Races:** `pg_advisory_xact_lock(5100501, hashtext(lead_id))` is transaction-scoped, so it is released on commit *and* rollback (every write path is wrapped in `try/except: rollback`). A `hashtext` collision (including across orgs) only serialises two unrelated sets briefly; it can't cross data. The default READ COMMITTED isolation means the `FOR UPDATE` read after the lock sees the other writer's committed row. The partial unique index stays as a backstop. Complete/clear lock the row `FOR UPDATE`; a concurrent set re-evaluates `status='open'` after the lock and correctly skips a just-completed row. Concurrency tests (4 parallel sets; 2 parallel completes) pass.
- **Time zones / DST:** "today" is always `orgs.org_today` on the server; no endpoint accepts a date to compare against. Tests cover LA vs Auckland vs the default zone at the same instant and one minute either side of LA midnight. DST only affects the client-side `datetime-local` conversion (A1, A2).
- **Crafted input → 422, not 500:** probes for `scope=ALL`/empty, non-UUID ids, `+25:00` offset, hour 24, 400-digit fractions, huge epoch ints, 2099-12-31T23:59:59-14:00, list bodies, bidi in notes, Feb 30, Client assignee, and `due_on=9999-12-31` (then state/list/timeline reads) → none returned 5xx. (There are no cursors in this ticket.)
- **Removed text:** tombstones return `body: null`, `removed_kind` and the remover; `GET /lead-activities/{id}` on a removed entry is 404; test asserts the text is absent from the whole timeline payload.
- **Frontend:** only the generated `api` client (`queries.ts`); no `any`, no hand-written fetch; keys under `["org", orgId, "leads", …]`; 44 px targets (`min-h-11`/`h-11`); composer `sticky bottom-0` with safe-area padding below `md`; e2e checks no horizontal scroll at 375 px on lead detail and the follow-ups page.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_activities.py::test_add_each_kind[*]`, `::test_add_with_explicit_time_and_bad_input`; FE `LeadActivity.test.tsx`; e2e |
| AC2 | yes | `test_timeline.py::test_mixes_system_and_manual_in_order`, `::test_public_form_creation_has_no_author`; `test_activities.py::test_system_entry_not_editable` |
| AC3 | yes | `test_activities.py::test_author_can_edit_and_remove`, `::test_owner_can_edit_others`, `::test_other_pm_403`, `::test_removed_is_soft_and_tombstoned`; FE edit/remove tests |
| AC4 | yes | `test_follow_ups.py` set/replace/default assignee/done/clear/concurrency; FE `FollowUpControl.test.tsx`; e2e |
| AC5 | yes | `::test_due_list_buckets_and_scope`, `::test_due_list_api`, `::test_buckets_use_org_local_day` (Auckland vs LA vs default); FE `FollowUpsDuePage.test.tsx`; e2e |
| AC6 | yes | FE `OverdueBadge.test.tsx` |
| AC7 | yes | `::test_closed_lead_no_follow_up_but_notes_ok[won/lost]`, `test_activities.py::test_notes_allowed_on_closed_leads`; FE |
| AC8 | yes | `test_activity_permissions.py` (routes × roles, 12 service functions) |
| AC9 | yes | registry section run by `tests/tenancy/test_isolation.py`; scoped-route proofs; `::test_assignee_from_other_org_rejected`; reviewer cross-org probe |
| AC10 | yes | `test_follow_up_counts.py` (3 tests) |
| AC11 | yes | FE "is pinned to the bottom below md…"; e2e mobile project (375 px, no sideways scroll) |
| AC12 | yes | `test_timeline.py::test_new_lead_has_only_system_entries`; FE "No notes yet", "Nothing due"; e2e |

## Probe notes (informational)
- `due_on` accepts `"2027-01-01T00:00:00"` and a Unix integer (Pydantic lax date coercion) → 200. Harmless (the value is a valid date), mention only for consistency with other date inputs; `strict` on the field would tighten it.
- Activity bodies accept U+2028 (line separator) and U+200F (RLM). Not covered by the "bidi embedding/override/isolate" rule and low risk; listed for completeness.
