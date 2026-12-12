# S3-004: Notifications: service, bell and preferences

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M15 Messaging and notifications |
| Size | M |
| Dependencies | S3-001, S0-006, S1-001 |
| Branch | `ticket/S3-004-notifications-bell-and-preferences` |

---

## User story
As a **builder team member**, I want **a bell that tells me when something needs my attention, an email for the important ones, and a screen to choose which I get**, so that **I learn a client signed or a lead arrived without refreshing screens or drowning in email**.

## Context
MVP spec M15: "Notifications: in-app bell and email. Each user sets preferences per event type." This builds the **reusable notification service** every later sprint calls (schedule shifts, change orders, invoices): `notify`, in-app storage, email through the `EmailSender` interface (Mailpit locally) from a background job, the bell, and per-user preferences. Event keys are declared in S3-001; producers (S3-005 mentions, S3-013 proposal and lead events) only emit them. Recipients are builder team users only. No websockets (serverless): the bell polls. The daily digest in the spec is **out of scope (P1)**.

## Acceptance criteria
- [ ] AC1: Given a module calls `notify` with an event key, recipient user ids, title, short body, an internal link path starting with `/` and an optional dedupe key, then one in-app notification per recipient is stored (organization, recipient, event, payload, unread). An unknown key or a link not starting with `/` raises.
- [ ] AC2: Recipient safety. Recipients who are not members of the organization (including users of another organization) or are Client or Sub roles are dropped; a recipient listed twice gets one notification.
- [ ] AC3: Idempotency and transactions. The same dedupe key and recipient (a job retry) yields one notification and at most one email; if the producing transaction rolls back, no notification and no email job exist.
- [ ] AC4: Email. When email applies, a job queued after commit sends one message per recipient through `EmailSender` (Mailpit): subject is the title, body is the body plus a button to the absolute app address of the link. A failing send is retried and never hides or rolls back the in-app notification; the sent time is recorded so it is sent once.
- [ ] AC5: API. A signed-in builder user can list their own notifications (newest first, cursor pagination), get the unread count, mark one read and mark all read. Marking another user's notification returns 404.
- [ ] AC6: Bell. The header bell shows an unread badge (capped "9+"), has the accessible name "Notifications, N unread" ("Notifications" when none), opens a popover of the latest 10 (title, snippet, relative time with the full time on hover, unread dot), "Mark all as read" and "See all". Clicking an item marks it read and navigates to its link. Empty: "You're all caught up". The `/notifications` page lists all with "Load more".
- [ ] AC7: Refresh. The unread count refreshes on window focus and every 60 seconds while the tab is visible, not while hidden (fake-timer test).
- [ ] AC8: Preferences screen `/settings/notifications`. It lists every declared event with two switches, "In the app" and "Email", showing the user's effective choice (saved choice else the event default). Changes save immediately (optimistic, rolled back with an error if it fails) and survive reload; "Reset to defaults" clears saved choices after confirmation; an event with both off shows "You won't be told about this"; the bell links here.
- [ ] AC9: Delivery honors preferences. For one event, a test covers all four combinations: both on (row and email), email off (row only), in-app off (email only), both off (neither). Roles that cannot receive an event (for example Field and `proposal.signed`, no `proposals.view`) do not see that row. An unknown event key sent to the preferences API returns 422.
- [ ] AC10: Permissions and scope. Every builder role with app access has a bell and sees only their own notifications and preferences (no user id in the API); Client and Sub get 403; anonymous gets 401.
- [ ] AC11: Tenancy. A user in two organizations sees notifications and preferences only for the organization they are working in; another organization cannot read or change them (404). Both tables are registered in the isolation registry (`notifications` section) with get, list and update tests.
- [ ] AC12: Mobile (375 px): the popover becomes a full-width sheet with 44 px rows; preference rows stack with two labeled switches; no horizontal scroll.
- [ ] AC13: Accessibility: bell and popover are keyboard operable (Escape closes and returns focus), focus is trapped in the mobile sheet, each switch is labeled (for example "Email me when a proposal is signed"), and the count is in the accessible name, not only the badge.

## Out of scope
- Daily digest email (P1), SMS, push, websockets, quiet hours, per-project muting, retention of old notifications.
- Notifications to clients and subs; the specific events (S3-005, S3-013).

## Dependencies
- **Depends on:** S3-001, S0-006 (`EmailSender`, `enqueue()`), S1-001 (team directory).
- **Blocks:** S3-005, S3-013.
- **Can be built in parallel with:** S3-002, S3-003, S3-012.

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/notifications/{models,schemas,service,router,jobs}.py`, `backend/app/templates/email/notification.*.j2`, one addition to `auth/service.py` (`get_user_email`), `tests/tenancy/sections/notifications.py`, `frontend/src/features/notifications/**`. Uses the S3-001 event registry (`notifications/events/`), `core/after_commit.py` and `orgs.service.system_get_member_access`. No websockets: the bell polls.

### Data (one add-only migration `…_notifications`)
`notifications`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `recipient_user_id` | UUID NOT NULL FK `users.id` |
| `event_key` | `varchar(60) NOT NULL` (validated against the registry in Python) |
| `title` | `varchar(200) NOT NULL` |
| `body` | `varchar(500) NOT NULL` |
| `link_path` | `varchar(500) NOT NULL`, CHECK `link_path LIKE '/%' AND link_path NOT LIKE '//%'` |
| `payload` | `jsonb NOT NULL default '{}'` (non-secret ids and labels only) |
| `dedupe_key` | `varchar(200) NULL` |
| `email_action_label` | `varchar(40) NULL` (email button text; null → "Open") |
| `show_in_app` | `bool NOT NULL` (false when the user turned in-app off but email on) |
| `read_at` | `timestamptz NULL` |
| `email_status` | `varchar(10) NOT NULL` CHECK in (`none`,`pending`,`sending`,`sent`,`failed`) |
| `email_attempts` | `smallint NOT NULL default 0` |
| `email_sent_at` | `timestamptz NULL` |
| `created_at` | timestamptz |

Indexes: `uq_notifications_dedupe` unique `(organization_id, recipient_user_id, event_key, dedupe_key) WHERE dedupe_key IS NOT NULL`; `ix_notifications_inbox (organization_id, recipient_user_id, created_at DESC, id DESC) WHERE show_in_app`; `ix_notifications_unread (organization_id, recipient_user_id) WHERE show_in_app AND read_at IS NULL`.

`notification_preferences`: `id`, `organization_id` NOT NULL FK, `user_id` NOT NULL FK `users.id`, `event_key varchar(60) NOT NULL`, `in_app bool NOT NULL`, `email bool NOT NULL`, `updated_at`; unique `(organization_id, user_id, event_key)`. A row exists only when the user changed something; no row = event defaults.

### Backend
**Service (public interface for every later sprint).**
```python
@dataclass(frozen=True) class NotifyResult: created: int; skipped_duplicates: int; emails_queued: int
async def notify(
    db, *, organization_id: UUID, event_key: str, recipient_user_ids: Collection[UUID],
    title: str, body: str, link_path: str, dedupe_key: str | None = None, payload: Mapping[str, str] | None = None,
    email_action_label: str | None = None,   # email button text (≤40 chars, stored on the row as `email_action_label varchar(40) NULL`); None -> generic "Open"
) -> NotifyResult
```
- **System-style by design (confirmed for later sprints, e.g. S5 portal and job events):** there is no ctx variant; producers include client-triggered and job code with no user, so `notify` takes an explicit `organization_id` (from the producer's server-resolved record) and no `ctx`. It adds rows to the caller's transaction and **never commits**. The caller must finish with `core.after_commit.commit_and_run_deferred(db)`; the email jobs are deferred until then (AC3: a rollback leaves no row and no job).
- Steps: (1) `get_event(event_key)` (unknown raises `UnknownNotificationEventError`); `link_path` must start with `/` and not `//` (else `ValueError`, a programming error). (2) Recipients de-duplicated; `orgs.service.system_get_member_access(db, organization_id=…, user_ids=…)` keeps only current team members of this org with at least one of `event.required_any` (drops other orgs' users, removed members, Client and Sub, AC2). (3) Load preferences for `(org, users, event_key)`; effective `in_app`/`email` = saved row else event defaults; both off → skip. (4) `INSERT … ON CONFLICT (uq_notifications_dedupe) DO NOTHING RETURNING id` per recipient (`title` trimmed to 200, `body` truncated to 500 with "…", `email_status = 'pending' if email else 'none'`, `show_in_app = in_app`). (5) For each **new** row with email, `defer(db, lambda: enqueue("notifications.send_email", SendEmailPayload(organization_id, notification_id)), name=…)`.
- **Email job** (`jobs.py`, `notifications.send_email`, payload ids only): (1) `UPDATE notifications SET email_status='sending', email_attempts = email_attempts + 1 WHERE id=:id AND organization_id=:org AND email_status IN ('pending','failed') RETURNING …`, commit; no row → return (already sent or in flight: at most one email, AC3/AC4). (2) Recipient address via `auth.service.get_user_email(db, user_id)` (new, returns `None` for deleted users → mark `failed`, return). (3) `render_email("notification", title=…, body=…, url=f"{APP_BASE_URL}{link_path}")` → subject = title, text and HTML body = body + a button labelled `email_action_label` or, when it is null, "Open" (and the plain URL in the text part) to the absolute URL; sent through `EmailSender`. (4) Success: `email_status='sent', email_sent_at=now()`, commit. Failure: `email_status='failed'`, commit, log `notification_email_failed` (ids only), re-raise so QStash retries. The in-app row is never touched by failures (AC4).
- Reader functions (`ctx.require(Perm.APP_ACCESS)`; always `organization_id = ctx.organization_id AND recipient_user_id = ctx.user_id`):
```python
async def list_notifications(db, ctx, *, cursor: str | None, limit: int = 20) -> NotificationPage    # show_in_app only; newest first; keyset (created_at, id)
async def unread_count(db, ctx) -> int
async def mark_read(db, ctx, notification_id: UUID) -> None      # not own / foreign -> NotFoundError
async def mark_all_read(db, ctx) -> int
async def list_preferences(db, ctx) -> list[NotificationPreferenceOut]      # only events whose required_any the user has (AC9)
async def set_preference(db, ctx, event_key: str, data: PreferenceIn) -> NotificationPreferenceOut   # upsert; unknown key or not available to role -> 422
# Required events (NotificationEvent.required, e.g. S6 billing and trial notices): set_preference -> 422 "event_required";
# notify() ignores saved preferences for them (in-app and email always on); NotificationPreferenceOut gains `required: bool`
# and the preferences screen shows those switches on and disabled with "Required". Unit tests: required event cannot be muted; notify sends both channels.
async def reset_preferences(db, ctx) -> None                     # deletes the user's rows in this org
```
- Schemas: `NotificationOut{id, event_key, title, body, link_path, created_at, read: bool}`, `NotificationPage(CursorPage[NotificationOut])`, `UnreadCountOut{count: int}`, `PreferenceIn{in_app: bool, email: bool}`, `NotificationPreferenceOut{event_key, label, description, in_app, email, default_in_app, default_email, customized: bool}`.

**Endpoints** (tag `notifications`, all `require_permission(Perm.APP_ACCESS)`, so Client/Sub 403 and anonymous 401):
| Method, path | Body | Response |
|---|---|---|
| `GET /api/v1/notifications` | `cursor`, `limit` (1..50, default 20) | `NotificationPage` |
| `GET /api/v1/notifications/unread-count` | | `UnreadCountOut` |
| `POST /api/v1/notifications/{id}/read` | | 204; 404 if not the caller's |
| `POST /api/v1/notifications/read-all` | | 204 |
| `GET /api/v1/notification-preferences` | | `list[NotificationPreferenceOut]` |
| `PUT /api/v1/notification-preferences/{event_key}` | `PreferenceIn` | `NotificationPreferenceOut`; 422 `unknown_event` / `event_not_available` (field `path.event_key`) |
| `DELETE /api/v1/notification-preferences` | | 204 |

No route accepts a user id (AC10).

### Frontend (`features/notifications/`)
- `api.ts`: `useUnreadCount()` (key `["org", orgId, "notifications", "unread"]`, `refetchInterval: 60_000`, `refetchIntervalInBackground: false`, `refetchOnWindowFocus: true`, AC7), `useNotificationsInfinite(limit)` (`cursorPageParams`), `useMarkRead`, `useMarkAllRead` (both invalidate `["org", orgId, "notifications"]`), `usePreferences`, `useSetPreference` (optimistic update with rollback and an error toast, AC8), `useResetPreferences`.
- `NotificationBell.tsx` (replaces the S3-001 placeholder): `Button size="icon"` with `aria-label` "Notifications, N unread" or "Notifications" (AC6, AC13); visual badge `aria-hidden` showing N or "9+". At `md+` a shadcn `Popover` (Escape closes, focus returns to the bell); below `md` a full-width top `Sheet` (focus trapped, AC12). Content: header with "Mark all as read", the latest 10 as `NotificationItem` rows (`min-h-11`; title, two-line snippet, relative time with the full org-time-zone time in `title`, an unread dot plus sr-only "Unread"), footer links "See all" (`/notifications`) and "Notification settings" (`/settings/notifications`). Clicking a row marks it read and navigates to `link_path`. Empty state "You're all caught up".
- `NotificationsPage.tsx`: the same rows, `useInfiniteQuery` + `LoadMoreButton`, "Mark all as read".
- `NotificationPreferencesPage.tsx`: one row per event (label as heading, description) with two labelled shadcn `Switch`es "In the app" and "Email" (`aria-label` "Show in the app {description}" / "Email me {description}"); stacked at 375 px; a row with both off shows "You won't be told about this"; "Reset to defaults" with an `AlertDialog` confirmation.
- `relativeTime.ts`: `formatRelative(iso, now)` with `Intl.RelativeTimeFormat` (no new dependency).

### Security and tenancy
- Every read and write is filtered by `organization_id = ctx.organization_id` **and** `recipient_user_id`/`user_id = ctx.user_id`; marking another user's or organization's notification returns 404 (AC5, AC11).
- `notify` only reaches current team members of the given organization with the event's permission; payloads and emails carry no tokens, costs or margins (producers are responsible for titles; reviewed per producer).
- Emails go through the `EmailSender` interface (Mailpit locally); links are absolute app URLs built from `APP_BASE_URL` plus a stored relative path.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/notifications/test_notify.py::test_creates_one_per_recipient`, `::test_unknown_key_raises`, `::test_link_must_start_with_slash` |
| AC2 | `::test_drops_non_members_other_org_client_sub`, `::test_duplicate_recipient_once` |
| AC3 | `::test_dedupe_key_retry_one_row_one_email`, `::test_rollback_no_row_no_job` (inline jobs + `MemoryEmailSender` outbox empty) |
| AC4 | `test_email_job.py::test_sends_subject_body_absolute_link`, `::test_failure_marks_failed_and_reraises_row_kept`, `::test_second_run_does_not_resend` |
| AC5 | `test_notifications_api.py` (list newest first with cursor, unread count, mark one, mark all, other user's id 404) |
| AC6 | FE `NotificationBell.test.tsx` (badge "9+", accessible name with count, latest 10, click marks read and navigates, empty state) |
| AC7 | FE `useUnreadCount.test.ts` with fake timers: refetch every 60 s while visible, none while `document.visibilityState = "hidden"`, refetch on focus |
| AC8 | FE `NotificationPreferencesPage.test.tsx` (effective values, optimistic toggle and rollback on error, reset confirmation, "You won't be told about this") |
| AC9 | `test_preferences.py::test_four_combinations` (row+email, row only, email only (`show_in_app=false`), neither), `::test_field_does_not_see_proposal_signed`, `::test_unknown_key_422` |
| AC10 | `test_notifications_permissions.py` (each builder role 200; Client/Sub 403; anonymous 401); OpenAPI test: no notifications route has a user id parameter |
| AC11 | `test_two_orgs.py::test_user_in_two_orgs_sees_only_active_org`; `sections/notifications.py`: resource `notification` (api `list` reads `items`, `actions=(ApiAction("POST /api/v1/notifications/{id}/read"),)`; service list), `notification_preference` (`ScopedRoute` for `GET`/`PUT`/`DELETE` preference routes, proof `test_two_orgs.py::test_preferences_scoped_to_org`) |
| AC12, AC13 | FE: below `md` the bell opens a Sheet with focus trap and 44 px rows; Escape returns focus; switches labelled; manual 375 px check |

### Risks and open questions
1. The deferred email enqueue runs only when producers call `commit_and_run_deferred`; a producer that calls plain `commit()` leaves rows `pending`. Each producer ticket has a test for its email; a sweeper cron is a cheap follow-up if needed.
2. Users in several organizations: the email link opens the app in the user's last active organization. If it is a different one, the target shows "not found". Recommendation (later, not this sprint): the email link carries `?org=<id>` and the shell switches organization when the user is a member.

### Work split and order
1. backend-dev: migration, service, job, email template, `auth.service.get_user_email`, router, section, tests; `make gen-api`.
2. frontend-dev: hooks, bell (replacing the placeholder), notifications page, preferences page, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
