# S5-008: Client portal Overview and Messages tabs

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M13 Client portal (reads M6, uses M15 comments) |
| Size | M |
| Dependencies | S5-001, S5-002, S1-009, S4 schedule, S3 comments and notifications |
| Branch | `ticket/S5-008-portal-overview-and-messages-tabs` |

---

## User story
As a **homeowner**, I want **one screen that tells me how my project is going, what is coming next and who to call, and a place to message my builder**, so that **I stop phoning for updates and my questions and answers stay with the job**.

## Context
M13 Overview tab ("progress, next milestones, builder contact") and Messages tab; M15 "Project message channel between the builder team and the clients"; comments have per-comment visibility (internal / client / sub). Everything shown is limited to what the builder chose to share (mission principle 5). **Interfaces assumed from S4:** `schedule.service.progress_summary(ctx, project_id, audience="client")` computed from client-visible items only and `schedule.service.list_visible_items(ctx, project_id, audience="client", from_date=..., limit=...)`. **From S3:** `comments.service.list_comments(ctx, target=("project", project_id), audience="client")` (client-visibility comments only), `comments.service.add_comment(ctx, target, body, visibility="client")`, `notifications.service.notify(...)`. **Never shown:** contract value, budget, costs, internal notes, team members' emails or phones other than the builder contact. The "builder contact" is the project's manager of record (S1-009 AC4) plus the company name, with their work contact details if set, else the organization's; if none exist the card says "Contact your builder directly". Dates use the organization's time zone (S1-001). Each tab is its own route and component folder.

## Acceptance criteria
**Overview**
- [ ] AC1: Given a client linked to a project, when they open its Overview, then they see the project name, address (with an "Open in maps" link), status in plain words ("Planning", "Under construction", "Warranty period", "Complete"), start and projected completion dates, and the builder's branding.
- [ ] AC2: Given schedule items, then the progress bar and percentage are computed only from items marked visible to the client; unshared items do not change the number. With no shared items the card shows "Your builder hasn't shared a schedule yet" and no percentage.
- [ ] AC3: Given shared schedule items, then "Coming up" lists the next up to 3 shared items starting today or later (title, dates, in organization-local dates), with a friendly empty state. An unshared item never appears, including its title.
- [ ] AC4: Given the project, then a "Your builder" card shows the company name and the manager of record's name, with tap-to-call and tap-to-email links when those details exist; with none, the "Contact your builder directly" text appears.
- [ ] AC5: Given pending change orders awaiting this client, then a banner "N change orders need your approval" links to the Change orders tab (count only, no amounts on the Overview).
- [ ] AC6: Overview visibility: the endpoint's response passes the S5-001 client-visibility helper (no contract value, budget, cost, margin, internal notes, other clients' details, team emails); a test seeds an unshared schedule item with a sentinel title and proves it is absent.
- [ ] AC7: Edge cases: a project with no dates shows "Dates to be confirmed"; a closed project shows "Complete" with no "Coming up" list; a project without a manager of record shows the company name only.

**Messages**
- [ ] AC8: Given a client linked to the project, when they open Messages, then they see the client-visible project comments in order (oldest first, newest at the bottom) with author name, time and body; the builder's internal comments do not appear.
- [ ] AC9: Given the composer, when the client sends a message (1 to 4000 characters, not blank), then it is saved with `client` visibility, appears at once, and the project manager of record and Owner are notified in-app and by email according to their preferences (S3).
- [ ] AC10: Given a builder reply marked visible to the client, then it appears in the client's thread on next load; a reply marked internal never does (sentinel test through the portal endpoint, S5-001 helper).
- [ ] AC11: Given a client tries to post with another visibility, edit someone else's message or delete a builder message, then the server ignores or rejects it (403/422); a client can edit or delete only their own messages within 10 minutes of sending (soft delete shown as "Message removed"; the original text stays in audit).
- [ ] AC12: Given long threads, then older messages load in pages ("Load earlier"); message times show in the organization's time zone.
- [ ] AC13: Messages edge cases: empty state "No messages yet. Ask your builder a question here."; whitespace-only body rejected with a field error; HTML in a message is shown as text (no script execution); rate limit of 30 messages per client per hour (429).

**Both tabs**
- [ ] AC14: Permissions and tenancy: a client sees only a project they are linked to (404 otherwise); builder roles get 403 on portal endpoints; another organization's project returns 404. Routes are in the portal route registry (S5-001 AC9) and the `portal_overview.py` and `portal_messages.py` tenancy sections.
- [ ] AC15: Mobile and accessibility: single column at 375 px, important facts (status, progress, next item) visible without scrolling, composer above the on-screen keyboard, 44 px targets; the progress bar has an accessible name and value, headings in order, color never the only cue, new messages announced through a live region, and an automated accessibility check reports no serious violations (WCAG 2.1 AA).

**Comments on tasks and daily logs** *(added by cto-architect, 2026-12-12, at the orchestrator's request; S4 deferred these to Sprint 5)*
- [ ] AC16: Given a team member who can view a task or a daily log, when they open it, then a comments panel (the S3 `CommentsPanel`, internal visibility only, @mentions as in S3) lets them read and post comments on that task or log; another organization's task or log id returns 404, and clients and subs never see these comments.

## Out of scope
- Weather, maps embed, photo highlights (Updates tab, S5-010), AI weekly summaries (v2); editing anything except messages.
- Message attachments, @mentions of internal staff, per-record threads on change orders, SMS.
- The builder-side messages screen: it belongs to the S3 comments ticket.

## Dependencies
- **Depends on:** S5-001, S5-002 (client sign-in and project linkage), S1-008, S1-009, S4 (schedule visibility and progress), S3 (comments, notifications).
- **Blocks:** S5-015, S5-016.
- **Can be built in parallel with:** S5-009, S5-010 (separate tab folders and route files) and the budget and change-order tracks.

---

## Technical approach
*(cto-architect)*

Owns: `portal/tabs/overview/**`, `portal/tabs/messages/**`, `portal/sections/{overview,messages}.py`, `comments/service_portal.py` (new file in the comments module), `comments/targets/{task,daily_log}.py` (new files in the S3-001 comment-target collector), sections `portal_overview.py`, `portal_messages.py` and `comments_work_targets.py`, `features/portal/overview/**`, `features/portal/messages/**`, and the S5-001 stubs `features/tasks/slots/TaskCommentsSlot.tsx`, `features/daily-logs/slots/DailyLogCommentsSlot.tsx`. No migration. Every route uses `CurrentPortalProject` (S5-001), so org, client membership, access and project link are checked before any handler code runs. Builds in wave 1 with the S5-001 `make_portal_client` factory (S5-002 not required).

### Backend
**Overview (`portal/tabs/overview/`):**
```python
async def get_overview(db, pctx: PortalContext) -> PortalOverviewOut
class PortalOverviewOut(BaseModel):
    project: PortalProjectOut                # S5-001 projects.service_portal.get_portal_project (no contract fields)
    status_label: Literal["Planning", "Under construction", "Warranty period", "Complete"]
    maps_url: str | None                     # "https://www.google.com/maps/search/?api=1&query=<urlencoded one-line address>", None without an address
    progress: PortalProgressOut              # {has_shared_items: bool, percent: int | None, shared_item_count: int}
    coming_up: list[PortalUpcomingItemOut]   # ≤3 {title, start_date, end_date | None}; [] when the project is closed
    builder: PortalBuilderCardOut            # {company_name, manager_name | None, phone | None, email | None}
    pending_change_orders: int               # count only
```
- Status mapping (`status_label_for`): S1-008 statuses `planning`→"Planning", `in_progress`→"Under construction", `warranty`→"Warranty period", `closed`→"Complete" (exact enum names reconciled with S1-008 at build).
- **Schedule reads (S4-014):** `schedule.service.progress_summary(db, pctx.tenant, project_id, audience=Audience.CLIENT) -> ScheduleProgressOut{percent_complete, item_count, completed_count, late_count, next_items (≤3)}`; S4 counts only client-visible items. `item_count == 0` → `percent=None`, "hasn't shared a schedule yet". Coming up = `next_items` mapped to `{title, start_date, end_date}` (explicit projection; S4 returns them without assignees), `[]` when the project is closed. No progress math in S5.
- **Builder card** (exported by the portal facade for reuse; S6 does not need it today):
  ```python
  # portal/tabs/overview/service.py, exported by the portal facade
  async def get_builder_contact(db, *, organization_id: UUID, project_id: UUID) -> BuilderContactOut   # {company_name, manager_name | None, phone | None, email | None}
  ```
  Company name from `orgs.service.system_get_org_names`; manager of record = first of `projects.service_portal.system_manager_user_ids` → name via `get_display_names`; phone and email = the S5-002 portal settings `contact_phone`/`contact_email` (organization-level client contact; no personal team emails or phones). None of them → the UI shows "Contact your builder directly". Callers must have checked the client's project access.
- Pending count: `change_orders.service.count_pending_for_project(db, organization_id=…, project_id=…)` (S5-001 facade over `core.queries.count_pending`; S5-005 implements, returns 0 before). Any linked client sees every sent change order of the project (S5-011 AC18), so the project count is the client's count.

**Messages (`comments/service_portal.py`, used by `portal/tabs/messages/`):**
```python
# comments/service_portal.py (S3 named it; built here). The comments table already has author_kind, author_user_id, author_contact_id, author_name (S3-005): no migration.
async def system_create_comment(db, *, organization_id, target_type: str, target_id: UUID, author_kind: Literal["team", "client", "sub"],
                                author_user_id: UUID | None, author_contact_id: UUID | None, author_name: str, body: str,
                                visibility: Literal["internal", "client", "sub"]) -> CommentOut      # no commit; validates the target through the S3 target collector
async def system_edit_own_comment(db, *, organization_id, comment_id, author_user_id, body, window: timedelta) -> CommentOut
async def system_remove_own_comment(db, *, organization_id, comment_id, author_user_id, window: timedelta) -> CommentOut   # soft delete
# portal/tabs/messages/service.py
async def list_messages(db, pctx, *, before: str | None, limit: int = 30) -> PortalMessagePage
    # comments.service.system_list_comments_for_audience(db, organization_id=…, target_type="project", target_id=pctx.project_id, audience=Audience.CLIENT, cursor=before, limit=limit), returned oldest-first per page
async def post_message(db, pctx, *, body: str) -> PortalMessageOut     # system_create_comment(target ("project", project_id), author_kind="client", author_user_id=pctx.user_id, author_contact_id=<caller's contact on the project>, author_name=<contact name>, visibility="client")
async def edit_message(db, pctx, message_id, *, body) -> PortalMessageOut
async def delete_message(db, pctx, message_id) -> PortalMessageOut
class PortalMessageOut(BaseModel): id; author_name: str; author_is_you: bool; author_side: Literal["builder", "client"]; body: str | None; created_at; edited_at | None; removed: bool; can_edit: bool
```
- Visibility is forced to `client` server-side; the HTTP schemas never carry it, so a client cannot choose it (an extra `visibility` key → 422 via `extra="forbid"`, AC11). Internal and sub comments are excluded by S3's audience read. Builder replies are S3's `create_comment(visibility="client")` on the project Discussion tab (AC10).
- Body: trimmed, 1..4000 chars, whitespace-only → 422 on `body`; stored as plain text (no HTML processing; the UI renders text, AC13).
- Edit/delete: only `author_user_id == ctx.user_id` and `created_at > now() - 10 min`, else 403 `message_edit_window` / 403 `not_your_message`; builder messages 403. Delete sets `deleted_at` and returns `removed=True, body=None` ("Message removed"); audit `comment.client_edited {from, to}` / `comment.client_removed {body}` keeps the original text (AC11).
- Rate limit: `RateLimiter` key `portal-msg:{org}:{user}`, 30 per hour → 429 `rate_limited` (AC13).
- Notification (AC9): in the same transaction `notifications.service.notify(db, organization_id=…, event_key="portal.client_message", recipient_user_ids=[manager of record] ∪ orgs.service.system_member_user_ids(roles=[owner]), title=f"{client name} sent a message", body=<first 140 chars>, link_path=f"/projects/{project_id}/discussion", dedupe_key=None)`, then `commit_and_run_deferred(db)`; S3 preferences decide in-app/email.
- Author names: team authors show `first name + company` ("Mike at Acme Builders"); clients show `author_name`; no emails.

**Comments on tasks and daily logs (AC16):** two new files in the S3-001 comment-target collector, nothing else in S3 touched:
- `comments/targets/task.py`: `TARGET` with `type="task"`, `allowed_visibilities=("internal",)`, `resolve` via `tasks.service.get_task_refs(db, ctx, [id])` (S4-010; missing or foreign → 404; requires `tasks.view`), `mentionable_user_ids` = `projects.service.users_who_can_see_project` for the task's project.
- `comments/targets/daily_log.py`: same with `type="daily_log"`, `daily_logs.service.get_log_refs` (S4-012; requires `daily_logs.view`).
- Frontend: fill `TaskCommentsSlot` / `DailyLogCommentsSlot` with `<CommentsPanel targetType="task" | "daily_log" targetId allowedVisibilities={["internal"]} />` (S3-005). Tenancy section `comments_work_targets.py` proves a foreign task/log id 404s through the S3 comment routes.

**Endpoints** (tag `portal`; all `CurrentPortalProject`; registered via `portal/sections/{overview,messages}.py`; prefix `/api/v1/portal/orgs/{organization_id}/projects/{project_id}`):
| Method, path | Body | Response |
|---|---|---|
| `GET …/overview` | | `PortalOverviewOut` |
| `GET …/messages` | `before`, `limit ≤ 50` | `PortalMessagePage{items, next_cursor}` |
| `POST …/messages` | `{body}` | 201 `PortalMessageOut` |
| `PATCH …/messages/{message_id}` | `{body}` | `PortalMessageOut` |
| `DELETE …/messages/{message_id}` | | `PortalMessageOut` |
A message id that is not a client-audience comment of this project → 404.

### Frontend
- `features/portal/overview/OverviewTab.tsx`: `usePortalOverview` (key `["portal", orgId, "projects", projectId, "overview"]`). Top card (visible without scrolling at 375 px): status as a text badge with icon, progress bar (`role="progressbar"`, `aria-label="Project progress"`, `aria-valuenow`), dates ("Dates to be confirmed" without dates). "Coming up" list (hidden when Complete; empty "Nothing scheduled in the next few weeks"), address with "Open in maps" (`target="_blank"`, `rel="noopener noreferrer"`), `PendingChangeOrdersBanner` ("2 change orders need your approval", link to the Change orders tab), `BuilderCard` (`tel:`/`mailto:` 44 px buttons).
- `features/portal/messages/MessagesTab.tsx`: `useInfiniteQuery` ("Load earlier" at the top), message list (`ol`) with author, time (`formatDateTime` in org zone) and body as text (`whitespace-pre-wrap break-words`), own messages with Edit/Delete within 10 minutes, a polite `aria-live` region announcing new messages, sticky composer at the bottom (`textarea` with label, character count at 3,800+, Send 44 px, `env(safe-area-inset-bottom)` padding, uses `visualViewport` resize so it stays above the keyboard), empty state text from AC13; 429 shows "You've sent a lot of messages. Try again later."

### Security and tenancy
Org and project from the path, verified by `get_portal_project_context`; every query filters by org and project; client audience forced server-side; no team emails or phones except the builder-chosen client contact; HTML never rendered. `tests/client_visibility/seeders` already seed unshared items and internal comments (S5-001).

### Tests to write (`backend/tests/portal/tabs/`)
| AC | Tests |
|---|---|
| AC1, AC7 | `test_overview.py::test_project_facts_and_status_labels`, `::test_no_dates`, `::test_closed_no_coming_up`, `::test_no_manager_company_only` |
| AC2 | `::test_percent_from_progress_summary_client_audience`, `::test_no_shared_items_no_percent`, `::test_unshared_item_does_not_change_percent` |
| AC3 | `::test_coming_up_next_three_org_today`, `::test_unshared_title_absent` (sentinel) |
| AC4 | `::test_builder_card_contact_fields` |
| AC5 | `::test_pending_count_only` (with S5-005 merged; before, 0) |
| AC6 | `test_overview_client_safe.py` (`assert_client_safe` with the full `client_world`) |
| AC8, AC10 | `test_messages.py::test_client_thread_oldest_first`, `::test_internal_reply_never_shown` (`assert_client_safe` with sentinel internal comment) |
| AC9 | `::test_post_client_audience_and_notifies_manager_and_owner` |
| AC11 | `::test_visibility_field_422`, `::test_edit_others_403`, `::test_edit_after_10_minutes_403` (frozen time), `::test_delete_soft_and_audited` |
| AC12 | `::test_load_earlier_pages`; FE time zone formatting |
| AC13 | `::test_whitespace_422`, `::test_rate_limit_31st_429`; FE `MessagesTab.test.tsx` renders `<script>` as text, empty state |
| AC14 | sections `portal_overview.py`, `portal_messages.py`: `PORTAL_ROUTES` entries with proofs in the client-safe tests; `test_portal_tabs_access.py` (unlinked project 404, builder role 403, other org 404) |
| AC15 | FE `OverviewTab.test.tsx`, `MessagesTab.test.tsx` with `vitest-axe` (DR-0010); progressbar name and value; live region; S5-015 Playwright at 375 px |
| AC16 | `tests/comments/test_work_targets.py` (post and list on a task and a log; client/sub visibility rejected 422; foreign id 404; Field without `tasks.view` n/a, Office read); section `comments_work_targets.py`; FE `TaskCommentsSlot.test.tsx`, `DailyLogCommentsSlot.test.tsx` |
| helper | `::test_get_builder_contact` |

### Risks / open questions
1. AC16 was added at the orchestrator's request; the PM should confirm its wording.
2. `progress_summary.next_items` ordering (by start date, from today) is S4-014's; if it differs from AC3's "starting today or later", filter in the portal service.
3. Size grows from M toward L with AC16; the two target files are small and could move to a separate ticket if the build runs long.

### Work split and order
1. backend-dev: overview service, `get_builder_contact`, `comments/service_portal.py`, messages router, the two comment targets, sections, tests. 2. frontend-dev: `make gen-api`, both tabs, the two comment slots, tests.
**Parallel with:** S5-002, S5-003, S5-005, S5-009, S5-010.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
