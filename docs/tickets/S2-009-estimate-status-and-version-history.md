# S2-009: Estimate status workflow and version history (v1, v2...)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S2 / Phase 1 MVP build ("Estimate") |
| MVP module | M4 Cost catalog and estimates |
| Size | M |
| Dependencies | S2-001, S2-005, S2-006 |
| Branch | `ticket/S2-009-estimate-status-and-version-history` |

---

## User story
As a **project manager**, I want **to mark an estimate as sent or accepted and to revise it as a new version without losing the old one**, so that **I can always show what was quoted and the accepted numbers never change underneath me**.

## Context
MVP spec M4: version history (v1, v2...) and "the approved estimate becomes the project's original budget" (M11, Sprint 5). Statuses are Draft, Sent, Accepted and Superseded (record field from S2-005). In Sprint 3 the proposal flow will move estimates to Sent and Accepted through the service functions delivered here; in Sprint 2 the same transitions are available manually so the flow can be demonstrated and tested. Accepted estimates are financial records: never hard-deleted and never editable.

## Acceptance criteria
- [ ] AC1: Allowed transitions, enforced by one service: Draft to Sent ("Mark as sent"); Sent to Accepted ("Mark as accepted"); Sent back to Draft ("Reopen as draft", only if no newer version exists); any Sent version to Superseded when a newer version is created or accepted. No other transition is allowed (409 with a clear message). Each transition records who and when and writes an audit-log entry.
- [ ] AC2: Locking: a Sent, Accepted or Superseded estimate cannot be edited (header, groups, lines); the editor shows a status banner and read-only fields (relies on the 409 rules in S2-006 and S2-008). An Accepted estimate cannot be reopened, archived or revised: further price changes belong to change orders (Sprint 5).
- [ ] AC3: New version: from a Sent estimate (or from a Superseded one's latest sibling), "Create new version" copies the estimate into a **new Draft with the next version number (v2, v3...)** including header (markup, tax rate), groups, line order and **every line field**, and marks the source Superseded in the same transaction. A new version cannot be created from a Draft (edit it directly) or from an Accepted estimate. A test enumerates all fields of the line schema and fails if any is not copied (so fields added by other tickets are never lost).
- [ ] AC4: Accepting: accepting a version marks it Accepted and any other Sent or Draft version of the same estimate Superseded; an owner (lead or project) can have only one Accepted estimate per estimate name chain; accepting a second **separate** estimate (for example "Bath") on the same lead or project is allowed. The "accepted estimate of a lead or project" service answer from S2-005 returns the accepted versions, and a test shows it.
- [ ] AC5: Version history: the editor shows a version bar (for example "v2 of 3, Draft") and a history list per estimate with version, status, grand total (2 decimals), who created it and when; opening a past version shows it read-only. Totals shown for past versions are exactly what they were when sent (recomputed with the same rules, never different because the catalog changed; lines are snapshots).
- [ ] AC6: Compare: the history list shows the difference between consecutive versions' grand totals as a signed 2-decimal amount (for example `+4,250.00`); no line-by-line compare in this sprint.
- [ ] AC7: Service interface for later sprints: other modules can mark an estimate Sent or Accepted (system actor allowed with an explicit organization), read an estimate's status and status history, and find the accepted estimate of a lead or project, through the estimates service only. A test shows the proposal-style call path (`Sent` then `Accepted`) works and rejects invalid jumps.
- [ ] AC8: Permissions: Owner and Project Manager (`estimates.manage`) can change status and create versions. Office can see status, banner and history read-only. Field, Client and Sub get 403 and never see status or history. Project managers need visibility of the lead or project (404 otherwise).
- [ ] AC9: Tenancy: another organization cannot read or transition these estimates or versions (404); the new fields and any new table are covered by registry isolation tests, and every status and version route has an action-isolation test that leaves the other organization's rows unchanged.
- [ ] AC10: Concurrency: two simultaneous "Create new version" requests produce one new version and one clear 409, never two v2 estimates; a stale status change gets a 409.
- [ ] AC11: Mobile: at 375 px the version bar and the status actions are reachable in one tap from the editor header, buttons are 44 px, destructive or irreversible steps (Accept) ask for confirmation, and the history is a card list.
- [ ] AC12: Edge cases: an estimate with one version shows "v1"; a version created from an empty estimate is allowed; transitions on archived estimates are rejected; history of 50 versions is paginated or scrollable without error.

## Out of scope
- Client-facing sending, proposal documents, e-signature (Sprint 3); automatic "Accepted" on signature (Sprint 3 calls the service delivered here).
- Converting an accepted estimate into the project budget (Sprint 5); line-level version comparison; restoring an old version as the draft (create a new version from it is a Sprint 3+ question).

## Dependencies
- **Depends on:** S2-001, S2-005 (header, status field, owner), S2-006 (lines to copy).
- **Blocks:** S2-014; Sprint 3 (proposals), Sprint 5 (budget).
- **Can be built in parallel with:** S2-004, S2-007, S2-008, S2-010, S2-011, S2-012, S2-013 (it owns the versions sub-package, its section file and the version bar slot; the version columns on `estimates` already exist from S2-005, and line copying uses S2-006's `copy_estimate_contents`).

---

## Technical approach
*(cto-architect)*

Ownership: `backend/app/modules/estimates/versions/*`, `tests/tenancy/sections/estimates_versions.py`, `backend/tests/estimates/versions/`, `frontend/src/features/estimates/versions/*`, `editor/slots/VersionBarSlot.tsx`.

**Model recap (from S2-005):** each version is its own `estimates` row; versions of one estimate share `chain_id`; `version` 1..999; exactly one row per chain has `is_latest` (partial unique index) and at most one is `accepted` (partial unique index). Only the latest row can be Draft or Sent; older rows are Superseded.

**Data / migrations:** one add-only migration `…_estimate_status_changes`.

`estimate_status_changes` (append-only): `id`; `organization_id` NOT NULL FK; `estimate_id` NOT NULL FK `estimates.id`; `from_status varchar(20) NULL` (NULL = created as a new version); `to_status varchar(20) NOT NULL`; `actor_kind varchar(10) NOT NULL` CHECK in (`user`,`system`); `changed_by_user_id` UUID NULL FK `users.id`; `changed_at timestamptz NOT NULL default now()`. Index `(organization_id, estimate_id, changed_at)`.

**Backend** (`estimates/versions/`, tag `estimates`, function names prefixed `versions_`).

*Transition table (AC1), one function `_transition(...)` used by all entry points:*
| Action | From (row must be `is_latest`, not archived) | Effect |
|---|---|---|
| `mark_sent` | `draft` | → `sent`, `sent_at = now()` |
| `mark_accepted` | `sent` | → `accepted`, `accepted_at`; any other row of the chain in `draft`/`sent` → `superseded` (defensive; normally none) |
| `reopen_as_draft` | `sent` | → `draft` (only the latest, so "no newer version" holds by construction) |
| `create_new_version` | `sent` | source → `superseded`, `superseded_at`, `is_latest=false`; new row: same `chain_id`, owner, name, percents, `source_template_id`; `version = source.version + 1`, `status=draft`, `is_latest=true`; contents copied with `lines.service.copy_estimate_contents`; `totals.refresh_totals` on the new row |
Anything else → 409 `invalid_transition` "A <status> estimate can't be <action>" (e.g. accept a Draft, revise an Accepted, reopen an Accepted, new version from a Draft), **except these tolerant cases needed by Sprint 3's proposal flow**:
- `mark_sent` / `system_mark_sent` on an estimate that is **already Sent** is a no-op (no status row, no audit, `lock_version` unchanged) and returns normally.
- `reopen_as_draft` (ctx) and `system_reopen_as_draft` never raise for "not Sent" or "a newer version exists": they return a `TransitionOutcome` (`reopened`, `already_draft`, `not_sent` (accepted/superseded, nothing changed), `newer_version_exists`). The HTTP route maps `reopened`/`already_draft` → 200 with the estimate and the other two → 409 `invalid_transition`, so the UI still gets a clear message.
- `system_mark_accepted` on a **Superseded** row returns the outcome `superseded` (nothing changed) instead of raising; already Accepted → `already_accepted` (no-op); Draft → still raises 409 (a proposal can only be accepted after it was sent).
Accepted is final (AC2). Archived rows → 404 (they are not found).
Each transition: `header.lock_estimate_for_update(require_draft=False, base_version=…)` (`SELECT … FOR UPDATE` on the source row), check, update `status`, `status_changed_at/by`, `lock_version += 1`, insert `estimate_status_changes` rows (one per changed row; the new version gets `from_status NULL → draft`), audit `estimate.status_changed {from, to, version}` or `estimate.version_created {from_estimate_id, version, grand_total}`, one commit.

*Concurrency (AC10):* the row lock serialises two "Create new version" calls; the second sees `superseded` and gets 409 `invalid_transition`. The `uq_estimates_chain_version` and `uq_estimates_chain_latest` indexes are the backstop (an `IntegrityError` is turned into the same 409). A stale `base_version` → 409 `estimate_stale`.

*Schemas*
- `TransitionIn{base_version: int | None}`.
- `EstimateVersionOut{id, version, status, is_latest, grand_total: Money, delta_from_previous: Money | None` (signed, `grand_total - previous.grand_total`, computed in SQL/Decimal on the server; `None` for v1)`, created_at, created_by: PersonRef | None, sent_at, accepted_at}`.
- `EstimateStatusChangeOut{id, estimate_id, version, from_status, to_status, actor_kind, changed_by: PersonRef | None, changed_at}`.

*Service*
```python
class TransitionOutcome(StrEnum): DONE="done"; ALREADY_IN_STATE="already_in_state"; REOPENED="reopened"; ALREADY_DRAFT="already_draft"
                                   NOT_SENT="not_sent"; NEWER_VERSION_EXISTS="newer_version_exists"; SUPERSEDED="superseded"; ALREADY_ACCEPTED="already_accepted"
@dataclass(frozen=True) class TransitionResult: outcome: TransitionOutcome; estimate_id: UUID; status: EstimateStatus
async def mark_sent(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut   # already Sent → no-op
async def mark_accepted(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut
async def reopen_as_draft(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> TransitionResult   # never raises for not-sent / newer version
async def create_new_version(db, ctx, estimate_id: UUID, *, base_version: int | None = None, commit: bool = True) -> EstimateOut   # returns the new draft
async def list_versions(db, ctx, estimate_id: UUID) -> list[EstimateVersionOut]          # whole chain, ascending; FINANCIALS_VIEW
async def list_status_history(db, ctx, estimate_id: UUID) -> list[EstimateStatusChangeOut]  # whole chain, newest first
# system variants (Sprint 3 proposal signing; documented no-ctx functions; organization_id comes from the server-side proposal row)
async def system_mark_sent(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = True) -> TransitionResult   # already Sent → ALREADY_IN_STATE
async def system_mark_accepted(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = True) -> TransitionResult   # Superseded → SUPERSEDED, Accepted → ALREADY_ACCEPTED (no raise)
async def system_reopen_as_draft(db, *, organization_id: UUID, estimate_id: UUID, actor_user_id: UUID | None = None, commit: bool = False) -> TransitionResult
    # public decline (S3): tolerant like reopen_as_draft; commit=False by default so S3 commits with its decline record
```
The `POST …/reopen` route returns `EstimateOut` for `reopened`/`already_draft` and 409 `invalid_transition` for `not_sent`/`newer_version_exists`.
User functions require `ESTIMATES_MANAGE` + `FINANCIALS_VIEW` (reads `FINANCIALS_VIEW`). System functions load the row `WHERE organization_id = :org AND id = :id FOR UPDATE` (no project-visibility filter), record `actor_kind='system'`, and run the same `_transition`.
Totals of past versions (AC5): stored `grand_total` per row plus immutable lines (locked statuses can't change, lines are snapshots), so reopening an old version always shows what was sent.

*Endpoints*
| Method and path | Request | Response | Permission |
|---|---|---|---|
| `POST /api/v1/estimates/{id}/mark-sent` | `TransitionIn` | 200 `EstimateOut`; 409 | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimates/{id}/mark-accepted` | `TransitionIn` | 200; 409 | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimates/{id}/reopen` | `TransitionIn` | 200; 409 | `ESTIMATES_MANAGE` |
| `POST /api/v1/estimates/{id}/new-version` | `TransitionIn` | 201 `EstimateOut` (the new draft); 409 | `ESTIMATES_MANAGE` |
| `GET /api/v1/estimates/{id}/versions` | | 200 `list[EstimateVersionOut]` | `FINANCIALS_VIEW` |
| `GET /api/v1/estimates/{id}/status-history` | | 200 `list[EstimateStatusChangeOut]` | `FINANCIALS_VIEW` |

No pagination on versions (≤ 999 per chain, ~100 bytes each); AC12's 50 versions is one small response.

**Frontend** (`features/estimates/versions/`):
- `queries.ts`: `versionsQuery(estimateId)` key `["org", orgId, "estimates", estimateId, "versions"]`; mutations send `base_version` from the cached sheet's `lock_version`, are disabled while any sheet mutation is pending, and on success invalidate `["org", orgId, "estimates"]` (sheet, header, lists); "new version" navigates to the new estimate id.
- `VersionBarSlot.tsx` (`{estimate}`) in the editor header: "v2 of 3 · Draft" (count from `versionsQuery`), a "History" button (opens `VersionHistorySheet`) and status actions for `estimates.manage` on the latest row: Draft → "Mark as sent"; Sent → "Mark as accepted" (confirmation `alert-dialog`: "Accepting locks this estimate. Later changes go through change orders."), "Reopen as draft", "Create new version". Non-latest rows show "Viewing v1 (Superseded). Go to latest". Buttons `min-h-11`; on mobile they collapse into one "Status" menu button reachable in one tap (AC11).
- `VersionHistorySheet.tsx`: card list (version, status chip, `formatMoney(grand_total)`, `formatMoneyDelta(delta_from_previous)` e.g. "+$4,250.00", created by/when); tapping opens that version (read-only via S2-006's banner). Scrolls; 50+ rows fine.

**Security and tenancy:** org and project visibility via `lock_estimate_for_update`/`visible_estimates_clause` (foreign → 404, nothing changed); writes need `estimates.manage` + `financials.view` (Office read-only; Field/Client/Sub 403). Accepted and Superseded rows are immutable and never deleted; every transition writes `audit_log` and a status-change row. System functions take `organization_id` only from server-side records.

**Tests to write (mapped to ACs)** (`backend/tests/estimates/versions/`):
| AC | Tests |
|---|---|
| AC1 | `test_transitions.py`: parametrised matrix of every (status, action) pair: allowed ones succeed, all others 409 with message; each success writes a status-change row and an audit row with actor |
| AC2 | `::test_sent_accepted_superseded_reject_sheet_and_header_edits` (calls S2-006/S2-005 routes → 409); `::test_accepted_cannot_reopen_archive_or_revise` |
| AC3 | `test_new_version.py::test_copies_header_groups_order_and_every_line_field` (iterates `LINE_VALUE_FIELDS` and `GROUP_VALUE_FIELDS`; fails if any differs), `::test_source_superseded_same_transaction`, `::test_not_from_draft_or_accepted` |
| AC4 | `::test_accept_supersedes_others_in_chain`; `::test_second_separate_estimate_can_be_accepted`; `::test_get_accepted_estimates_returns_both` |
| AC5 | `::test_past_version_totals_unchanged_after_catalog_price_change` (with S2-007 merged; else by editing the new draft only) |
| AC6 | `::test_versions_delta_signed` (`"4250.00"`, `"-120.00"`, v1 `null`) |
| AC7 | `test_interface.py::test_proposal_path_sent_then_accepted` (ctx and `system_` variants; system rows have `actor_kind=system`), `::test_invalid_jump_rejected` (draft → accepted), `::test_system_wrong_org_404`, `::test_mark_sent_twice_is_noop` (no second status row or audit), `::test_reopen_outcomes` (reopened, already_draft, not_sent on accepted, newer_version_exists; nothing changed for the last two; route maps them to 409), `::test_system_reopen_tolerant_commit_false`, `::test_system_accept_superseded_returns_outcome` |
| AC8 | `test_permissions.py`: Owner/PM transitions; Office reads 200, transitions 403; Field/Client/Sub 403 on all six routes |
| AC9 | section `estimates_versions.py`: resource `estimate_status_change` (table `estimate_status_changes`; service list via `list_status_history` on the parent `RecordRef`; api list `GET /api/v1/estimates/{estimate_id}/status-history`); on an `estimate_versioned` resource (table `estimates`) `actions=(ApiAction("POST /api/v1/estimates/{id}/mark-sent", lambda: {}), ApiAction(".../mark-accepted"…), ApiAction(".../reopen"…), ApiAction(".../new-version"…), ApiAction("GET /api/v1/estimates/{id}/versions"))` with the positive control prepared in the right status by the resource's `create` |
| AC10 | `test_concurrency.py::test_two_new_version_requests_one_wins` (two sessions, `asyncio.gather`: one 201, one 409, one v2 row), `::test_stale_status_change_409` |
| AC11 | FE `VersionBarSlot.test.tsx` (labels, actions per status, accept confirmation, mobile menu), `VersionHistorySheet.test.tsx` (cards, delta formatting) |
| AC12 | `::test_single_version_label_v1`, `::test_new_version_from_empty_estimate`, `::test_transition_on_archived_404`, `::test_50_versions_listed` |

**Risks / open questions:**
- "Create new version from a Superseded one's latest sibling" (AC3) is implemented as: the action is only offered on the latest row; from a superseded row the UI links to the latest. No "restore old version" (out of scope).
- Sprint 3 should call `create_new_version` when a sent proposal is revised and `reopen_as_draft` when it is withdrawn before the client acts.

**Work split and order:** 1) backend-dev (opus: money records and status integrity): migration, model, service, router, section, tests. 2) frontend-dev: `make gen-api`; queries, version bar slot, history sheet, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

### Backend (backend-dev)

**What changed**
- New table `estimate_status_changes` (append-only; org, estimate, from/to status, actor_kind user|system, changed_by, changed_at; index `(organization_id, estimate_id, changed_at)`), migration `20261217_3c372d941b91_estimate_status_changes.py` (down_revision `e1c508a9d9f3`; the orchestrator re-points it; downgrade checked).
- `estimates/versions/service.py`: one `_transition` function used by `mark_sent`, `mark_accepted`, `reopen_as_draft`, `create_new_version` and the `system_*` variants (tolerant outcomes as designed: `TransitionOutcome`, `TransitionResult`), `list_versions` (whole chain, oldest first, signed `delta_from_previous` computed in Decimal), `list_status_history` (whole chain, newest first). Writes follow the estimate write protocol (`lock_estimate_for_update`, `lock_version += 1`, status-change row, audit row, one commit). New version: source row superseded and `is_latest=false` flushed first, new row inserted, contents copied with `lines.service.copy_estimate_contents` (which refreshes totals).
- Routes (`versions/router.py`, tag `estimates`): `POST /api/v1/estimates/{id}/mark-sent|mark-accepted|reopen` (200 `EstimateOut`), `POST .../new-version` (201, the new Draft), all with body `TransitionIn{base_version}` and `ESTIMATES_MANAGE`; `GET .../versions` (`list[EstimateVersionOut]`) and `GET .../status-history` (`list[EstimateStatusChangeOut]`) with `FINANCIALS_VIEW`. Reopen of an Accepted/Superseded estimate maps the `not_sent` / `newer_version_exists` outcomes to 409 `invalid_transition`.
- Tenancy section `tests/tenancy/sections/estimates_versions.py` (resources per action so each sample starts in the status it needs).
- API client regenerated (`frontend/src/api/schema.d.ts`).

**Deviations / choices**
- Audit: a new version writes `estimate.version_created` on the new row plus an `estimate.status_changed` row for the superseded source; accepting writes one `estimate.status_changed` (stray draft/sent rows of the chain, normally none, get their own rows).
- Reopen clears `sent_at` (the estimate is a Draft again); `status_changed_at/by` always holds the last change.
- `IntegrityError` from the unique indexes (backstop) and the 999-version limit are 409 `invalid_transition`.
- `changed_at` is set in Python (`now(UTC)`) per row so rows of one transaction sort deterministically; the DB default stays as a fallback.
- `header._load` (same-module private helper) is used for the visible/non-archived lookup in the two history reads.

### Frontend (frontend-dev)

**What changed** (under `frontend/src/features/estimates/`)
- `versions/queries.ts`: `versionsQuery`/`useVersions` (fetched only with `financials.view`), `useStatusAction` (runs the POST through `useEnqueueSheetMutation`, so it waits for pending sheet edits, sends the newest `lock_version` as `base_version`, then refetches the sheet so the sheet, header, lists and versions refresh; "new-version" navigates to the new Draft; one action at a time), `statusErrorMessage` (409 `invalid_transition` becomes plain wording).
- `editor/slots/VersionBarSlot.tsx`: "v2 of 3 · Draft", a History button (needs `financials.view`) and one "Status" menu (same on mobile and desktop, one tap) for `estimates.manage` on the latest row only. Draft: Mark as sent. Sent: Mark as accepted (confirm), Reopen as draft, Create new version (confirm, says the source becomes Superseded). Older rows: "Viewing vN (Superseded). Go to latest".
- `versions/VersionHistorySheet.tsx`: card list, newest first, 44 px link cards (version, status chip, `formatMoney(grand_total)`, `formatMoneyDelta(delta_from_previous)` from the server string, creator, date). `versions/StatusConfirmDialog.tsx`: shared alert dialog. The S2-006 read-only banner is reused unchanged.
- No float math; no hand-written fetches.
- Review round 1 fixes: A3 a failed sheet refetch after a saved status change is treated as done (caches refreshed, no error shown); A4 test for a viewer without `financials.view` (no History, no versions request).

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

### Frontend (frontend-dev)
Docker: lint, typecheck, format:check clean; `npm test` 982 tests, 2 unrelated `files` tests flaked under load and passed alone. New: `versions/VersionBarSlot.test.tsx` (12) and `versions/VersionHistorySheet.test.tsx` (3).
- AC5: "v2 of 3 · Draft", "v1 of 1", old version shows "Go to latest", history cards with totals.
- AC6: `+$4,250.00`, `-$120.00`, no delta on v1.
- AC8: Office sees status and History but no Status menu; Accepted offers no actions.
- AC10 (UI): `invalid_transition` shows plain wording; `base_version` is sent.
- AC11: Status menu per status, 44 px items, Accept and New version confirmations, Cancel sends nothing, new version opens the new Draft.
- AC12: 50 versions listed, error state with Try again.
- Mobile 375 px not checked in a browser.

### Backend (backend-dev)
Commands run in Docker (`docker compose -p hb-s2009 ...`):
- `alembic upgrade head`, `downgrade -1`, `upgrade head`: clean.
- `ruff check .` (and `--extend-select RUF100`), `ruff format --check .`, `mypy app` (179 files), `mypy --explicit-package-bases -p tests.tenancy`: clean. Frontend `npm run format:check` and `typecheck` after `gen:api`: clean.
- `pytest tests/estimates/versions`: 60 passed. Full suite: 2406 passed; the one failure (route registry used `{id}` instead of `{estimate_id}`) was fixed and `pytest tests/tenancy -k "estimate_ or registry"` then gave 95 passed.

AC to test: AC1 `test_transitions.py::test_every_status_action_pair` (16 pairs), `::test_transition_records_who_when_and_audit`, `::test_reopen_returns_to_draft_and_is_editable`; AC2 `::test_sent_accepted_superseded_reject_sheet_and_header_edits`, `::test_accepted_cannot_reopen_archive_or_revise`; AC3 `test_new_version.py::test_copies_header_groups_order_and_every_line_field` (iterates `LINE_VALUE_FIELDS`/`GROUP_VALUE_FIELDS`, fails if a field has no sample value), `::test_snapshot_totals_equal_live_totals`, `::test_source_superseded_same_transaction`, `::test_not_from_draft_or_accepted`; AC4 `::test_accept_supersedes_others_in_chain`, `::test_accept_supersedes_stray_draft_and_sent_rows`, `::test_second_separate_estimate_can_be_accepted`, `::test_get_accepted_estimates_returns_both`; AC5 `test_history.py::test_past_version_totals_unchanged_after_editing_the_new_draft` (plus `::test_past_version_totals_unchanged_after_catalog_price_change`: catalog price change leaves both versions unchanged; apply-catalog-price changes only the Draft, 409 on the locked version); AC6 `::test_versions_delta_signed`; AC7 `test_interface.py` (proposal path ctx and system, invalid jump, wrong org 404, mark-sent twice, reopen outcomes, system reopen commit=False, system accept superseded); AC8 `test_permissions.py`; AC9 `tests/tenancy/sections/estimates_versions.py` (status-change list, four action resources, versions read); AC10 `test_concurrency.py` (two new-version requests: one 201, one 409, one v2 row; stale status change; accept/new-version race); AC12 `test_history.py::test_single_version_label_v1`, `test_new_version.py::test_new_version_from_empty_estimate`, `::test_transition_on_archived_404`, `test_history.py::test_50_versions_listed`. AC11 and the UI parts of AC5/AC6 are frontend.

---

## Review
*(code-reviewer)*

### Round 1 (2026-12-13): APPROVE
Full review: [docs/reviews/S2-009-review-1.md](../reviews/S2-009-review-1.md). 0 blocking, 5 advisory (A1 narrow the `IntegrityError` → 409 mapping to the chain unique indexes; A2 narrow lead-to-project attach vs new-version race; A3 FE shows an error if the post-transition sheet refetch fails; A4 FE test for a viewer without `financials.view`; A5 AC2 test could call the remaining line routes). Deviations (reopen clears `sent_at`, `changed_at` in Python, two audit rows on new version) accepted. AC5 catalog-price variant deferred until S2-007 is on the base (not blocking).

### Review round 1 fixes (backend-dev)
- A1: `_run` maps only `IntegrityError`s naming `uq_estimates_chain_version/latest/accepted` to 409; others re-raise (with `commit=False` the caller rolls back).
- A2: the new version copies the owner re-read under the source row lock (test: new version after lead-to-project conversion lands on the project). The reverse ordering (attach waiting while v2 commits) needs a fix in S2-005's `_attach` (re-point by `chain_id`); not in this ticket's files, left for the orchestrator.
- A5: AC2 test now also covers add-line, move-line and reorder-groups. Versions plus tenancy `estimate_`: 156 passed; ruff, format, mypy clean.
- A2 (reverse case): edit outside S2-009's files, `header/service.py::_attach` (S2-005): after re-pointing the locked rows it sweeps the same chains by `chain_id` (new statement, so it sees a version committed while attach waited) and re-points those too. Test: `test_new_version.py::test_attach_moves_a_version_committed_while_it_waited`. Versions + header + tenancy `estimate_`: 199 passed; ruff, format, mypy clean.
- A2 proof: with the chain_id sweep removed the test FAILED (1 failed); with it restored it passes (1 passed).
