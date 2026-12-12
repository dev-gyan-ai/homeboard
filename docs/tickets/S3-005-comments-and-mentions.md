# S3-005: Comments with @mentions, on projects and leads

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M15 Messaging and notifications |
| Size | M |
| Dependencies | S3-001, S3-004 |
| Branch | `ticket/S3-005-comments-and-mentions` |

---

## User story
As a **builder team member**, I want **a comment thread on each project and lead where I can @mention a teammate**, so that **decisions stay with the job and the right person sees my question without a text message**.

## Context
MVP spec M15: "Comments thread on every major record, with @mentions and per-comment visibility (internal / client / sub)", and `Comment(commentable_type, commentable_id, author, body, visibility)` in section 6. This builds the **reusable, polymorphic comments module**: thread, composer, visibility, @mentions and a target registry in which each module declares who can open its records. This ticket registers **projects and leads**; proposals are registered in S3-007 when the proposal detail exists; later sprints add change orders, tasks, daily logs and invoices by adding one file. Mission principle 5: internal by default. Clients and subs have no login this sprint, so none can read comments yet, but the visibility rules are enforced and tested now. Only mentions notify (to keep noise low).

## Acceptance criteria
- [ ] AC1: Post. Given a registered target the user can open, posting a comment saves it with author, time and visibility (default internal) at the end of the thread. A body empty after trimming, or over 5,000 characters, returns 422.
- [ ] AC2: Thread. Comments load oldest first, 50 at a time with a "Load earlier comments" button, showing author name ("Former teammate" for a removed member), time in the organization's time zone, an "edited" marker, and the visibility label where more than one is allowed.
- [ ] AC3: Edit and delete. The author can edit (marked "edited") and delete their own comment; an Owner can delete any; others get 403. Delete is soft: it disappears from the thread and counts, the row is kept.
- [ ] AC4: Plain text. Bodies are stored and shown as escaped plain text with line breaks kept (`<img src=x onerror=alert(1)>` appears literally); no auto-linking.
- [ ] AC5: Visibility. A target that allows only internal rejects other values with 422 `visibility_not_allowed`; projects accept internal, client and sub. A service function listing comments takes an audience (team, client, sub): `client` returns only client-visible comments, `sub` only sub-visible, internal never to either (unit tests). No HTTP route exposes the client or sub audience (OpenAPI test).
- [ ] AC6: Registry. An unregistered target type, or a record the user cannot open, returns 404 (not 403). Registrations use each module's own service: **project** (any user who can see the project; a Field user only on projects they are on) and **lead** (Owner and Project Manager). Office gets 404 on lead comments but can read and post on every project.
- [ ] AC7: Panels. The shared `CommentsPanel` (target type and id) shows the thread, an auto-growing composer, "Post" (disabled when empty or posting; also Ctrl or Cmd plus Enter), an empty state "No comments yet. Start the conversation.", a loading skeleton, and an error state with "Try again". The project **Discussion** tab shows the panel with the visibility selector (Internal default, Client, Sub, with helper text such as "Visible in the client portal when it opens") and a count in the tab label; the lead detail shows the panel with no selector.
- [ ] AC8: Mention picker. Typing `@` lists teammates who can open this record, filtered as the user types; choosing inserts `@Name`. The list never shows the author or people without access (for a lead only Owner and Project Manager; for a project the project team plus roles that see all projects), supports Arrow keys, Enter and Escape with the listbox pattern, announces the match count, shows "No teammates found", and ignores email-like text such as `a@b.com`. Same-name teammates are distinguished by role.
- [ ] AC9: Mention API and notification. Mentioned user ids must be team members who can open the record, otherwise 422 `mention_not_allowed` and nothing saved (including users of another organization). Each mentioned user other than the author (once, even if mentioned twice) gets a `comment.mention` notification "<Author> mentioned you on <record name>" with an excerpt and a link, honoring their preferences (S3-004). Editing notifies only newly added mentions; removed or unchanged mentions do not notify; a job retry sends no duplicates; a deleted comment's notification still opens the record.
- [ ] AC10: Permissions: any builder user with app access and access to the target can read and post; Client and Sub get 403 on every comments endpoint; anonymous 401.
- [ ] AC11: Tenancy: comments are scoped by organization; a target id from another organization returns 404; the table is registered in the isolation registry (`comments` section) with get, list, update and delete tests, plus a scoped-route entry per registered target.
- [ ] AC12: Archived records: comments stay readable; posting on an archived project or lead is rejected with a clear message.
- [ ] AC13: Mobile and accessibility (375 px): thread and composer are one column with 44 px controls and wrapping long words; the mention list opens above the soft keyboard and works by tap; the thread is a labeled list, new comments are announced politely, and the edit and delete menu is keyboard operable.

## Out of scope
- Proposal comments (S3-007), change orders, tasks, daily logs, invoices (later sprints).
- Attachments, reactions, nested threads, mentioning clients or groups, thread subscriptions.
- The project message channel for clients and any client or sub reader (Sprint 5, 6).

## Dependencies
- **Depends on:** S3-001 (module, registry stubs, slots), S3-004 (notification service), S1-001 (team directory), S1-003, S1-008 (access rules through their services).
- **Blocks:** S3-007 (proposal comment target).
- **Can be built in parallel with:** S3-002, S3-003, S3-006, S3-012.

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/comments/{models,schemas,service,router}.py`, `comments/targets/project.py`, `comments/targets/lead.py`, one small edit to `projects/service.py` (below), `tests/tenancy/sections/comments.py`, `frontend/src/features/comments/**` (including `ProjectDiscussionTab.tsx`, `DiscussionTabBadge.tsx`, `slots/LeadDiscussionSlot.tsx`). Uses the S3-001 target registry and the S3-004 `notify`.

### Data (one add-only migration `…_comments`)
`comments`
| Column | Type / rule |
|---|---|
| `id` | UUID PK |
| `organization_id` | UUID NOT NULL FK |
| `target_type` | `varchar(40) NOT NULL` |
| `target_id` | UUID NOT NULL (polymorphic, no FK) |
| `author_kind` | `varchar(10) NOT NULL default 'team'`, CHECK in (`team`,`client`,`sub`) |
| `author_user_id` | UUID NULL FK `users.id` (always set for `team`; set for `client` under DR-0021, where a portal client is a user) |
| `author_contact_id` | UUID NULL FK `contacts.id` (client or sub contact; S6 subs have no user, DR-0026) |
| `author_name` | `varchar(120) NULL` (name snapshot for `client`/`sub` authors, shown to the team) |
| `body` | `text NOT NULL`, CHECK `char_length(body) BETWEEN 1 AND 5000` |
| `visibility` | `varchar(10) NOT NULL default 'internal'`, CHECK in (`internal`,`client`,`sub`) |
| `mentioned_user_ids` | `uuid[] NOT NULL default '{}'` |
| `edited_at`, `deleted_at` | `timestamptz NULL` |
| `deleted_by_user_id` | UUID NULL |
| `created_at`, `updated_at` | timestamps |

CHECK `(author_kind = 'team' AND author_user_id IS NOT NULL) OR (author_kind <> 'team' AND author_contact_id IS NOT NULL AND author_name IS NOT NULL)`. S3 writes only `team` rows; the columns exist now so S5/S6 add no migration to this table. Index `ix_comments_thread (organization_id, target_type, target_id, created_at DESC, id DESC) WHERE deleted_at IS NULL`. Comments are not financial records; deletion is soft (AC3), no audit rows.

### Backend
**Targets (fill the S3-001 stubs).**
| File | `type` | `allowed_visibilities` | `resolve` | `mentionable_user_ids` | `link_path` |
|---|---|---|---|---|---|
| `targets/project.py` | `project` | internal, client, sub | `projects.service.require_visible_project(db, ctx, id, include_archived=True)` (Field only on team projects; label = project name; `archived` from the ref) | project team (`projects.service.list_team_user_ids`) ∪ members with `projects.view_all` (`orgs.service.system_get_member_access`) | `/projects/{id}/discussion` |
| `targets/lead.py` | `lead` | internal | if not `ctx.has(LEADS_MANAGE)` → `NotFoundError` (Office gets 404, AC6); else `leads.service.get_lead_target` (S3-001, includes archived; label = lead title) | members with `leads.manage` | `/leads/{id}` |

Edit to `projects/service.py` (S1-008 file, only this ticket edits it in S3): `require_visible_project(db, ctx, project_id, *, include_archived: bool = False)`, and `ProjectRef` gains `archived: bool`. Default behavior is unchanged.

**Service (`service.py`).**
```python
async def list_comments(db, ctx, *, target_type: str, target_id: UUID, cursor: str | None, limit: int = 50) -> CommentPage
async def count_comments(db, ctx, *, target_type: str, target_id: UUID) -> int
async def create_comment(db, ctx, data: CommentCreate) -> CommentOut
async def update_comment(db, ctx, comment_id: UUID, data: CommentUpdate) -> CommentOut
async def delete_comment(db, ctx, comment_id: UUID) -> None
async def list_mention_candidates(db, ctx, *, target_type: str, target_id: UUID) -> list[MentionCandidate]
# portal interface (no HTTP route in S3; used by S5 client portal and S6 sub portal):
async def system_list_comments_for_audience(db, *, organization_id: UUID, target_type: str, target_id: UUID,
                                            audience: Audience, cursor: str | None, limit: int = 50) -> CommentPage
```
- **Portal writes are built by Sprint 5, not S3:** S5-008 adds `comments/service_portal.py` (new file) with `system_create_comment(db, *, organization_id, target_type, target_id, author_kind, author_user_id: UUID | None, author_contact_id: UUID, author_name: str, body: str, visibility: Visibility) -> CommentOut` and its client-audience thread functions, reusing this ticket's table, target registry and `system_list_comments_for_audience`. S3 builds no portal write path.
- **Client-audience thread on projects:** the `project` target already allows `client`; a builder reply "visible to client" is a normal `create_comment` with `visibility="client"` (the composer's "Client" option, labelled "Visible to client"). Those rows are what `system_list_comments_for_audience(audience="client")` returns to the S5 portal. In builder lists, `CommentAuthor` gains `kind` (`team`/`client`/`sub`); for non-team authors `name = author_name` and `is_former_member = False`.
- Every ctx function: `ctx.require(Perm.APP_ACCESS)`, then `target = get_target(target_type)` (unknown → 404) and `info = await target.resolve(db, ctx, target_id)` (404 if not openable), so 404 is returned before any data (AC6, AC11).
- **List (AC2):** keyset on `(created_at, id)` **descending** (newest page first), then the page is reversed so items are oldest-first; `next_cursor` loads earlier comments. `CommentPage(CursorPage[CommentOut])` adds `total_count`. `CommentOut{id, author: CommentAuthor{user_id, name, is_former_member}, body, visibility, created_at, edited: bool, can_edit: bool, can_delete: bool, mentions: list[CommentAuthor]}`. Names: `orgs.service.get_display_names`; `is_former_member` when the author has no current membership (`system_get_member_access`), and then `name = "Former teammate"`.
- **Create (AC1, AC5, AC9, AC12):** `CommentCreate{target_type: str (≤40), target_id: UUID, body: str (strip, 1..5000), visibility: Visibility = internal, mentioned_user_ids: list[UUID] (≤20, unique)}`. `info.archived` → `ConflictError` code `target_archived` ("This project is archived, so new comments are turned off."); visibility not in `allowed_visibilities` → 422 `visibility_not_allowed` (field `body.visibility`); mentions not ⊆ `mentionable_user_ids` → 422 `mention_not_allowed` (field `body.mentioned_user_ids`), nothing saved. Insert, then `notifications.service.notify(organization_id=ctx.organization_id, event_key="comment.mention", recipient_user_ids=mentions − {author}, title=f"{author_name} mentioned you on {info.label}", body=excerpt(body, 140), link_path=info.link_path, dedupe_key=f"comment:{id}:mention")`, then `commit_and_run_deferred(db)`. Bodies are stored as typed (plain text, no HTML processing, AC4).
- **Update:** author only (`PermissionDeniedError` otherwise, AC3); deleted → 404; archived target → 409; same mention validation; `edited_at = now()`; notify only `new_mentions − old_mentions − {author}` (same dedupe key, so a retry or re-adding never sends twice, AC9).
- **Delete:** author, or a user with `org.manage` (Owner); others 403. Sets `deleted_at`, `deleted_by_user_id`. Deleted comments are excluded from lists and counts; their notifications keep pointing at the record (AC9).
- **Mention candidates (AC8):** `mentionable_user_ids` minus the caller, joined with names and roles (`MentionCandidate{user_id, name, role}`), sorted by name.
- **Audience (AC5):** `team` → all visibilities; `client` → only `visibility='client'`; `sub` → only `'sub'`. No HTTP route takes an audience.

**Endpoints** (tag `comments`, all `require_permission(Perm.APP_ACCESS)`; `target_type` is a plain string query parameter so an unknown type is 404, not 422):
| Method, path | Body / query | Response |
|---|---|---|
| `GET /api/v1/comments` | `target_type`, `target_id`, `cursor`, `limit` (1..50) | `CommentPage` |
| `GET /api/v1/comments/count` | `target_type`, `target_id` | `CommentCountOut{count}` |
| `GET /api/v1/comments/mention-candidates` | `target_type`, `target_id` | `list[MentionCandidate]` |
| `POST /api/v1/comments` | `CommentCreate` | 201 `CommentOut` |
| `PATCH /api/v1/comments/{id}` | `CommentUpdate{body, mentioned_user_ids}` | `CommentOut` |
| `DELETE /api/v1/comments/{id}` | | 204 |

### Frontend (`features/comments/`)
- `api.ts`: keys `["org", orgId, "comments", targetType, targetId, ...]`; `useCommentsInfinite`, `useCommentCount`, `useMentionCandidates`, `useCreateComment`, `useUpdateComment`, `useDeleteComment` (all invalidate the target prefix).
- `CommentsPanel.tsx` (shared; reused by S3-007 and later sprints): props `{ targetType: string; targetId: string; showVisibility?: boolean; heading?: string }`. States: skeleton, error with "Try again", empty "No comments yet. Start the conversation." (AC7).
- `CommentThread.tsx`: `<ol aria-label="Comments">`, "Load earlier comments" button at the top, each `<li>`: author name, time via `formatDateTime(iso, orgTimeZone)`, "edited", a visibility `Badge` when `showVisibility`, a `DropdownMenu` (Edit, Delete with confirmation) when `can_edit`/`can_delete`; body in `whitespace-pre-wrap break-words` as a React text node (no linkify, AC4). A visually hidden `aria-live="polite"` region announces "Comment posted".
- `CommentComposer.tsx`: auto-growing `Textarea` (`aria-label="Write a comment"`), "Post" disabled when empty or pending, Ctrl/Cmd+Enter posts; when `showVisibility`, a `RadioGroup` Internal (default) / Client / Sub with helper text ("Only your team sees this", "Visible in the client portal when it opens", "Visible in the sub portal when it opens").
- `MentionPicker.tsx` + `mentions.ts`: a mention starts at `@` that is at the start or after whitespace (so `a@b.com` is ignored); filters candidates by the typed prefix; WAI-ARIA combobox/listbox (`aria-expanded`, `aria-controls`, `aria-activedescendant`, Arrow keys, Enter, Escape), opens **above** the composer (`side="top"`), tap selects, sr-only live text "3 teammates found" / "No teammates found"; same names show the role ("Alex Kim, Project manager"). Choosing inserts `@Name ` and remembers `name → user_id`; on submit, `mentioned_user_ids` are the remembered ids whose `@Name` still appears in the text.
- `ProjectDiscussionTab.tsx` (replaces S3-001 placeholder): `CommentsPanel targetType="project" showVisibility heading="Discussion"`. `DiscussionTabBadge.tsx`: `useCommentCount("project", projectId)` → " (3)" with sr-only "3 comments".
- `slots/LeadDiscussionSlot.tsx`: a "Discussion" section with `CommentsPanel targetType="lead"` (no selector).

### Security and tenancy
- Target access is decided only by each module's own service (registry), and failure is always 404. Every query also filters `organization_id = ctx.organization_id`.
- No route exposes the client or sub audience; Client and Sub roles get 403 on every route.
- Bodies are plain text rendered by React (escaped); mention ids are validated server-side against who can open the record.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/comments/test_comments_api.py::test_post_defaults_internal_appends`, `::test_empty_and_5001_rejected` |
| AC2 | `::test_list_oldest_first_paged_50_load_earlier`, `::test_former_teammate_name`; FE `CommentThread.test.tsx` (org time zone, "edited", label shown only with selector) |
| AC3 | `::test_author_edits_marks_edited`, `::test_owner_deletes_any`, `::test_other_user_403`, `::test_soft_delete_hidden_from_list_and_count_row_kept` |
| AC4 | `::test_body_stored_verbatim`; FE renders `<img src=x onerror=alert(1)>` as literal text, line breaks kept |
| AC5 | `test_visibility.py::test_lead_rejects_client_422`, `::test_project_accepts_all`, `::test_audience_filters` (unit: client/sub/team), `test_openapi.py::test_no_audience_param_on_comment_routes` |
| AC6 | `test_targets.py::test_unknown_type_404`, `::test_field_only_team_projects`, `::test_office_404_on_lead_200_on_project` |
| AC7 | FE `CommentsPanel.test.tsx` (empty, skeleton, error + retry, Post disabled, Ctrl+Enter), `ProjectDiscussionTab.test.tsx` (selector + helper text), badge count |
| AC8 | FE `MentionPicker.test.tsx` (filters, keyboard, Escape, count announcement, "No teammates found", email-like ignored, role disambiguation); `test_mentions.py::test_candidates_lead_owner_pm_only`, `::test_candidates_project_team_plus_view_all`, `::test_author_not_in_candidates` |
| AC9 | `test_mentions.py::test_mention_outside_access_422_nothing_saved`, `::test_other_org_user_422`, `::test_notifies_once_excluding_author`, `::test_edit_notifies_only_new`, `::test_retry_no_duplicate`, `::test_deleted_comment_notification_link` |
| AC10 | `test_comments_permissions.py` (Client/Sub 403 on every route, anonymous 401) |
| AC11 | `sections/comments.py`: resource `comment` (`create` returns `RecordRef(id, {"project_id": p})`; api `list` "GET /api/v1/comments?target_type=project&target_id={project_id}", `update` PATCH, `delete`; service get/list); `SCOPED_ROUTES`: `POST /api/v1/comments` with proofs `test_isolation.py::test_post_on_foreign_project_404` and `::test_post_on_foreign_lead_404`, `GET …/count` and `GET …/mention-candidates` (proof `::test_count_and_candidates_foreign_target_404`) |
| AC12 | `::test_archived_project_readable_post_409`, `::test_archived_lead_readable_post_409` |
| AC13 | FE at 375 px (one column, 44 px controls, `break-words`); manual phone check with the soft keyboard |

### Risks and open questions
1. `@Name` text plus a separate id list is simple and keeps bodies plain; a renamed teammate's old mentions still show the old name (acceptable).
2. If S2-001's `get_project_refs` already returns archived projects with a flag, use it instead of the `include_archived` edit; the developer records which in Build notes.

### Work split and order
1. backend-dev: migration, targets, service, router, projects edit, section, tests; `make gen-api`.
2. frontend-dev: panel, thread, composer, mention picker, project tab and badge, lead slot, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
