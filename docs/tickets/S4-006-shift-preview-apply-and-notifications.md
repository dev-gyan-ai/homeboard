# S4-006: Move an item with a shift preview, confirmation dialog and assignee notifications

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling, M15 notifications |
| Size | M |
| Dependencies | S4-004, S4-005, Sprint 3 notification service |
| Branch | `ticket/S4-006-shift-preview-apply-and-notifications` |

---

## User story
As a **project manager**, I want **to change an item's dates and see exactly which other items will move before I confirm**, so that **a slipped inspection moves the whole chain in one step**. As an **assignee**, I want **to be told when I'm assigned or my dates move**, so that **I show up on the right day**.

## Context
M6: "Moving an item auto-shifts its dependents, and a confirmation dialog shows what will move" and "assignees are notified on assignment and when dates shift". This is the **demo moment** of the sprint. It exposes the S4-005 engine as a **preview** (changes nothing) and an **apply** (all or nothing), shows the dialog in the item sheet and List view (the Gantt reuses it in S4-007), and replaces the temporary rejections of S4-004 and S4-005. Sprint 3's notification service (`notify(...)`: in-app and email, per-user preferences by event type, queued) delivers the messages, sent by a background job after the change commits. Subs are **not** notified until Sprint 6; their assignment is stored for it.

## Acceptance criteria
**Preview and apply**
- [ ] AC1: Given an item with dependents, when a `schedule.edit` user changes its start or duration and saves, then **nothing is saved yet** and a dialog lists the item's new dates and every item that will move with old dates, new dates and workdays moved ("Roofing: Mar 10 to Mar 14 (+4 workdays)"), with Confirm and Cancel.
- [ ] AC2: Confirm saves the item and all listed dependents **together, all or nothing**, and the List view updates; Cancel saves nothing. A change that moves no other item saves without a dialog and says so briefly; the same start date does nothing.
- [ ] AC3: Engine warnings show in the dialog ("Not moved (already complete)") and Confirm stays allowed; a change earlier than predecessors allow is rejected naming the blocking predecessor and earliest date, with "Use earliest date". A new link or lag change that violates the rule uses the same dialog and saves link and shifts together on Confirm.
- [ ] AC4: Concurrency: if any affected item changed between preview and confirm, Confirm fails with "The schedule changed while you were looking. Review the new preview.", nothing is saved and the dialog refreshes.
- [ ] AC5: A long list (for example 120 moved items) scrolls inside the dialog, shows the count in its title and keeps Confirm visible; a preview for a 500-item chain returns in under 1 second. Project dates (S1-008) are never changed by a shift; a weekend start snaps to the next workday and the preview shows it.
- [ ] AC6: Every applied shift writes **one** audit-log entry (actor, triggering item, count moved, old and new dates); a preview writes nothing. The apply response lists every changed item for views and notifications.
- [ ] AC7: Permissions: only `schedule.edit` holders can preview and apply; Field and Office get 403 on both; Client and Sub get 403; a non-member or other-organization user gets 404. Tenancy: preview and apply on another organization's item return 404 and change nothing; routes registered in the tenant-isolation registry.
- [ ] AC8: Mobile: the dialog is a full-screen sheet at 375 px with a scrollable list and a sticky Confirm and Cancel in thumb reach (44 px).

**Notifications**
- [ ] AC9: Two event types, "Assigned to a schedule item" and "Schedule dates changed", appear in each user's notification preferences (in-app and email on by default); a user who turns one off receives nothing of that type.
- [ ] AC10: A team member added as assignee (on create or edit) gets one in-app and one email notification naming project, item, dates and a link; re-saving without adding them, or removing someone, sends nothing.
- [ ] AC11: After an applied shift or direct date change, each team-member assignee of every moved item gets **one grouped notification per apply** listing up to 10 of their items with old and new dates ("and 3 more"); someone assigned to 4 moved items gets one notification, not four.
- [ ] AC12: The person who made the change is never notified of their own action, and someone no longer on the project is not notified. Percent-complete, note, phase and color changes, template application and changes that leave dates the same send nothing.
- [ ] AC13: Sub assignees: the assignment is stored and nothing is sent (a test proves no email goes to a sub contact's address).
- [ ] AC14: Delivery is queued after commit: a delivery failure never rolls back or blocks the change and is retried; a duplicate job does not send twice (idempotent per apply or assignment event). Messages contain only project name, item title, dates and a link, with no budget, cost, notes or other people's items, and use the organization's time zone.
- [ ] AC15: Tenancy: notifications are only created for members of the item's organization (a test with crafted user ids from another organization); new event types are registered. The email renders at 375 px with a 44 px "Open item" button; the in-app notification opens the item sheet.

## Out of scope
- Dragging in the Gantt (S4-007), undo of a shift, SMS and push, digests, notifying clients and subs, task notifications (S4-010).

## Dependencies
- **Depends on:** S4-004 (items, assignees), S4-005 (engine, links), Sprint 3 notification service (assumed: `notify(...)` with event type, recipient, payload and link, preference-aware, queued).
- **Blocks:** S4-007, S4-016.
- **Can be built in parallel with:** S4-008, S4-009, S4-010 to S4-015 (different files).

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/shift/**` including `hooks.py` (from S4-004's stub), `schedule/jobs.py`, `tests/tenancy/sections/schedule_shift.py` and `schedule_notifications.py`; frontend `features/schedule/shift/**` (takes over `useScheduleChange.tsx` from S4-005). Uses S4-005's engine and graph loader, S4-004's `apply_date_changes`, S3's `notifications.service.notify` and `core.after_commit` (event keys added by S4-001). **Depends on S3-004 merged.**

**Data / migrations:** one add-only migration `…_schedule_change_batches`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `schedule_change_batches` | `id`, `organization_id UUID NOT NULL`, `project_id UUID NOT NULL FK projects`, `kind varchar(10) NOT NULL` (`shift`, `direct`, `link`, `extend`), `trigger_item_id UUID NOT NULL`, `actor_user_id UUID NULL`, `actor_label varchar(120) NULL` (for system actors, e.g. a client approving a change order), `idempotency_key varchar(100) NULL`, `changes jsonb NOT NULL` (list of `{item_id, title, old_start, old_end, new_start, new_end}`, dates as ISO strings), `notified_at timestamptz NULL`, `created_at` | CHECK on `kind`; unique `(organization_id, idempotency_key)` WHERE `idempotency_key IS NOT NULL`; `ix (organization_id, project_id, created_at DESC)` |
It is the hand-off from a committed change to its notification job, and the idempotency record for `system_extend_item`. Never exposed by an API.

**Backend (module, services, endpoints, permissions, jobs):**

*Schemas (`shift/schemas.py`):* `DateChangeIn{start_date: date | None, duration_workdays: int (1..365) | None}` (at least one); `MoveOut{item_id, title, old_start, old_end, new_start, new_end, workdays_moved}`; `WarningOut{kind, item_id, title, message}` ("Not moved (already complete)"); `RejectionOut{earliest_start, blocking_item_id, blocking_title, message}`; `ShiftPreviewOut{changed: MoveOut | None, moves: list[MoveOut], moved_count: int, warnings: list[WarningOut], rejection: RejectionOut | None, plan_signature: str}`; `ShiftApplyIn{change: DateChangeIn, plan_signature: str}`; `LinkPlanIn{link_id: UUID | None, predecessor_id, successor_id, lag_workdays}`; `LinkApplyIn(LinkPlanIn){plan_signature}`; `ShiftApplyOut{batch_id, changed_items: list[ItemOut], link: LinkOut | None}`.

*Service (`shift/service.py`):*
```python
async def preview_item_change(db, ctx, item_id: UUID, change: DateChangeIn) -> ShiftPreviewOut      # SCHEDULE_EDIT; writes nothing
async def apply_item_change(db, ctx, item_id: UUID, data: ShiftApplyIn) -> ShiftApplyOut           # SCHEDULE_EDIT; all or nothing
async def preview_link_change(db, ctx, project_id: UUID, data: LinkPlanIn) -> ShiftPreviewOut
async def apply_link_change(db, ctx, project_id: UUID, data: LinkApplyIn) -> ShiftApplyOut
async def extend_item(db, ctx, item_id: UUID, *, workdays: int, reason: str, source: tuple[str, UUID], commit: bool = True) -> ExtendResult
async def system_extend_item(db, *, organization_id: UUID, project_id: UUID, item_id: UUID, workdays: int, reason: str,
                             source: tuple[str, UUID], actor_user_id: UUID | None = None, commit: bool = False) -> ExtendResult   # S5-012
# ExtendResult{status: "extended" | "skipped_completed" | "skipped_zero" | "already_applied", batch_id: UUID | None,
#              moved: list[ItemDateChange{id, title, old_start, old_end, new_start, new_end}] (the extended item first),
#              beyond_projected_completion: bool}
```
- **Preview (AC1, AC3, AC5):** load graph (`dependencies.service.load_project_graph`, no lock), `plan_date_change`, map to `ShiftPreviewOut`. `plan_signature = sha256(canonical JSON of {trigger, changed, moves, warning item ids, and [(id, version)] of the changed and moved items})`, hex. Same start and duration → `changed = None`, empty plan (UI does nothing).
- **Apply (AC2, AC4, AC6):** `lock_project_schedule`, reload graph, re-plan, recompute signature; different → 409 `schedule_changed` ("The schedule changed while you were looking. Review the new preview."), nothing saved. Rejection → 422 `dependency_violated`. Otherwise `items.service.apply_date_changes` for the changed item plus every move, insert one `schedule_change_batches` row (kind `shift`), one `audit_log` entry `schedule.shift_applied` (entity `schedule_item` = trigger; metadata `{project_id, batch_id, moved_count, changes}` with ISO date strings), commit once, then `enqueue("schedule.notify_batch", {organization_id, batch_id})` (enqueue failure is logged to Sentry and never undoes the change). Project dates are never touched. Response lists every changed item (`ItemOut`).
- **Links (AC3):** same flow with `plan_new_link`; apply inserts or updates the link row and the moves together, batch kind `link`, audit `schedule.link_shift_applied`. S4-005's direct link endpoints keep rejecting violations (used only when nothing moves; the UI always previews).
- **Extend (S5-012 interface):** the idempotency key is `f"{source[0]}:{source[1]}"` (for example `change_order:<id>`). `workdays == 0` → `skipped_zero`; item 100% → `skipped_completed`; an existing batch with that key → `already_applied` (returns its changes); else `lock_project_schedule`, plan `DateChange(duration = duration + workdays)` and apply as above without a signature (batch kind `extend`, `actor_label = reason`; audit `schedule.item_extended {reason, source, moved}`). `beyond_projected_completion` = any new end after the project's `end_date` (from `system_get_project_brief`); project dates never change. Missing, deleted, foreign or other-`project_id` item → `NotFoundError`, nothing moved. The `system_` variant filters by the given `organization_id` and loads the graph with system loaders. With `commit=False` nothing is committed and the notification enqueue is registered with S3's `core.after_commit.defer`, so the caller finishes with `commit_and_run_deferred(db)` (S3 rule); a rollback sends nothing.
- **Hooks (`shift/hooks.py`, replacing S4-004's stub):** `after_item_committed(db, ctx, event)`: if `kind == "updated"` and dates changed → insert a `direct` batch (own small transaction) and enqueue `schedule.notify_batch`; if `added_team_user_ids` → enqueue `schedule.notify_assigned` with `{organization_id, item_id, user_ids, actor_user_id, event_id: uuid7()}`. Anything else (percent, notes, phase, color) sends nothing (AC12).

*Jobs (`schedule/jobs.py`, AC9 to AC15):* `JOBS = {"schedule.notify_batch": JobSpec(NotifyBatchPayload, handle_notify_batch), "schedule.notify_assigned": JobSpec(NotifyAssignedPayload, handle_notify_assigned)}`, implemented in `shift/notifications.py` as system functions filtering every query by the payload's `organization_id` (a batch or item of another organization is simply not found; the job returns).
- `notify_batch`: load the batch; for each change load the item's **team** assignees (subs skipped, AC13); group by user; drop the actor; keep only `projects.service.system_users_who_can_see_project` (AC12); for each user call S3's `notifications.service.notify(db, organization_id=payload.organization_id, event_key="schedule.dates_changed", recipient_user_ids=[u], title=f"Schedule changed on {project.name}", body=<up to 10 lines "Roofing: Mon, Mar 10 → Fri, Mar 14"> + "and N more", link_path=f"/projects/{p}/schedule?item={id}" when one item else f"/projects/{p}/schedule?view=list&assignee=me", dedupe_key=f"schedule.dates_changed:{batch_id}:{u}")` (it never commits); then set `notified_at` and commit once. One notification per user per apply (AC11). Retries are safe because of the dedupe key (AC14).
- `notify_assigned`: same filters; title "You were assigned: {item.title}", body "{project.name} · Mon, Mar 3 – Fri, Mar 7", link `?item={id}`, dedupe `schedule.item_assigned:{event_id}`.
- Messages contain only project name, item titles and dates (AC14). Dates are calendar dates formatted in English (no time component), so the organization's time zone only affects "today" (not used here).

*Endpoints (`shift/router.py`, tag `schedule`, handlers prefixed `shift_`), all `SCHEDULE_EDIT` (AC7):*
| Method, path | Body | Response |
|---|---|---|
| `POST /api/v1/schedule-items/{id}/shift-preview` | `DateChangeIn` | `ShiftPreviewOut` |
| `POST /api/v1/schedule-items/{id}/shift-apply` | `ShiftApplyIn` | `ShiftApplyOut`; 409 `schedule_changed`; 422 `dependency_violated` |
| `POST /api/v1/projects/{project_id}/schedule-links/preview` | `LinkPlanIn` | `ShiftPreviewOut` |
| `POST /api/v1/projects/{project_id}/schedule-links/apply` | `LinkApplyIn` | `ShiftApplyOut` |

**Frontend (routes, screens, components, API calls):**
- `shift/useScheduleChange.tsx` (full implementation, same signature as S4-004):
  - `saveItem(itemId, patch)`: if the patch changes `start_date` or `duration_workdays` → `shift-preview` with only those; `rejection` → `{status: "rejected", message, earliestStart}`; no moves and no warnings → `shift-apply` at once and toast "Saved. No other items moved." (AC2); otherwise open the dialog and wait for Confirm (apply) or Cancel (`{status: "cancelled"}`, nothing sent). After a successful apply, the remaining non-date fields (if any) go in one PATCH; a PATCH failure keeps the sheet open with the error (the dates are already saved and shown as saved). Patches without date changes go straight to PATCH.
  - `moveItem` (Gantt): same as the date part of `saveItem`.
  - `addLink` / `changeLag`: `schedule-links/preview` → same dialog → `schedule-links/apply`; a 422 `dependency_cycle`/`self_link`/`link_exists` is returned as `rejected` with the server message.
  - On 409 `schedule_changed`: show the message in the dialog, re-run preview, keep the dialog open with the new list (AC4).
- `shift/ShiftPreviewDialog.tsx` (AC1, AC3, AC5, AC8): `alert-dialog` on desktop, full-screen `Sheet` below 768 px; title "Move N items?" (count includes the changed item); the changed item first, then a `scroll-area` list of moves ("Roofing: Mar 10 → Mar 14 (+4 workdays)"), warnings with a neutral badge ("Not moved (already complete)"), rejection state ("Can't start before Framing finishes. Earliest: Thu, Mar 6" with "Use earliest date", which re-previews with that date); sticky footer with Cancel and Confirm (44 px, Confirm disabled while applying); Escape = Cancel.
- After apply, invalidate `["org", orgId, "projects", projectId, "schedule"]` and `["org", orgId, "schedule", "all-jobs"]`.
- Notification links reuse S4-004's `?item=<id>` sheet opener (AC15).

**Security and tenancy:**
- Preview/apply load the trigger item with `organization_id = ctx.org` and a visible project; a Field user (no `schedule.edit`) gets 403 before any lookup; foreign ids 404 and nothing changes.
- The signature binds the confirmed plan to exact item versions; the server always recomputes, never trusts client dates for dependents.
- Jobs receive only ids; recipients are filtered to members of the payload's organization who can see the project; S3's `notify` again filters to members holding the event's `required_any` permission (defense in depth). Sub contacts are never recipients in Sprint 4.

**Tests to write (mapped to ACs):** `backend/tests/schedule/test_shift*.py`, `test_schedule_notifications.py` (jobs run inline, `JOBS_BACKEND=inline`, Mailpit or a fake `EmailSender`).
| AC | Tests |
|---|---|
| AC1 | `::test_preview_lists_changed_and_moves_writes_nothing` (row snapshots unchanged, no audit, no batch) |
| AC2 | `::test_apply_all_or_nothing` (force a failure in `apply_date_changes` on the 3rd item → no item changed); `::test_no_moves_applies_without_dialog` (FE); `::test_same_dates_noop` |
| AC3 | `::test_completed_warning_confirm_allowed`, `::test_earlier_than_allowed_rejected_names_blocking`; link preview/apply saves link and moves together |
| AC4 | `::test_apply_after_concurrent_change_409_nothing_saved` (bump a moved item's version between preview and apply); FE dialog refresh test |
| AC5 | `::test_preview_500_chain_under_1s`; `::test_project_dates_unchanged`; `::test_weekend_start_snaps_in_preview`; FE dialog with 120 moves: scrolls inside, title count, Confirm visible |
| AC6 | `::test_one_audit_entry_per_apply` (metadata strings), preview writes none |
| AC7 | role matrix on all four routes (Field/Office 403, Client/Sub 403, non-member 404, foreign item 404 for an Owner of another org); `sections/schedule_shift.py`: resource `schedule_item_shift` on `schedule_items` with `ApiAction("POST /api/v1/schedule-items/{id}/shift-preview", lambda: {"start_date": "2031-01-06"})`; `ScopedRoute`s for shift-apply and the two link routes with proofs in `test_shift_isolation.py` (`::test_apply_foreign_item_404_nothing_changes`, `::test_link_preview_foreign_items_404`); `schedule_change_batches` registered with `no_access_path_reason="internal change log; read only by jobs filtered by payload organization_id"` |
| AC8 | FE `ShiftPreviewDialog.test.tsx` at 375 px (full-screen, sticky footer, 44 px) |
| AC9 | `::test_event_types_registered_with_defaults`; preference off → nothing (S3 preference API used in setup) |
| AC10 | `::test_assignee_added_gets_one_inapp_one_email`, `::test_resave_or_remove_sends_nothing` |
| AC11 | `::test_grouped_one_notification_for_four_items`, `::test_lists_10_and_n_more` |
| AC12 | `::test_actor_not_notified`, `::test_user_removed_from_project_not_notified`, `::test_percent_notes_phase_color_send_nothing`, `::test_template_apply_sends_nothing` (with S4-009 or a bulk create) |
| AC13 | `::test_sub_assignee_no_email_to_contact_address` (Mailpit search by the sub's email returns nothing) |
| AC14 | `::test_enqueue_failure_does_not_roll_back` (patch `enqueue` to raise), `::test_job_retry_no_duplicate` (run the job twice), `::test_message_contains_no_notes_or_money` |
| AC15 | `::test_crafted_user_from_other_org_not_notified` (in `schedule_notifications.py` section as the proof for `schedule_change_batches`); `::test_job_with_other_org_batch_id_does_nothing`; email 375 px rendering is S3-004's `notification` template (snapshot); FE: notification link opens the item sheet |
| extend | `test_extend.py`: extends by N workdays and shifts dependents; 0 → skipped_zero; 100% → skipped_completed; same source twice → already_applied with one batch; foreign item or other `project_id` → NotFoundError, nothing moved; `beyond_projected_completion` true/false and project dates unchanged; `commit=False` + rollback sends no notification, `commit_and_run_deferred` sends one |

**Risks / open questions:**
1. **S3 alignment:** uses `notify(db, *, organization_id, event_key, …)` (no `TenantContext`, never commits) and `NotificationEvent.required_any` as designed in `sprint3-win-layout.md`. The email button label is S3's generic one (no per-event label); acceptable.
2. A save that changes dates and other fields is two requests after Confirm (apply, then PATCH); dates and dependents are atomic as the AC requires, the other fields follow. Accepted to keep the shift endpoint narrow.
3. Assignment notifications on S4-004 create/edit start only when this ticket merges (hook stub until then), which matches the ticket split.
4. **AC7 wording (for product-manager):** a Field user never holds `schedule.edit`, so the permission check (403) runs before the project lookup and "a Field user not on the project gets 404" cannot occur on these routes. Suggest: "a user of another organization, or a non-member, gets 404".

**Work split and order:** 1) backend-dev: migration, schemas, service (preview, apply, links, extend), hooks, jobs, router, sections, tests. 2) frontend-dev: `make gen-api`; `useScheduleChange` implementation, `ShiftPreviewDialog`, tests. **Parallel with** S4-008, S4-009, S4-010 to S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
