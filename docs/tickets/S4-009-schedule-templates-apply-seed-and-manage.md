# S4-009: Schedule templates: apply to a project, starter templates, save and manage

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling (templates), M1 (seed templates) |
| Size | L |
| Dependencies | S4-003, S4-004, S4-005 |
| Branch | `ticket/S4-009-schedule-templates-apply-seed-and-manage` |

---

## User story
As a **project manager**, I want **to pick a schedule template and a start date and get a complete schedule, and to save my own schedules as templates**, so that **every job starts from a proven sequence instead of a blank page**.

## Context
M6: "Apply a schedule template to a project with a start date, which generates all items"; mission promise 1 ("run a real job on day one using ready-made templates"); M1 seeds "a sample schedule template" per business type. A template is a reusable list of items with durations, phases, colors, notes and links (with lags) but **no dates, assignees or sharing flags**. Sprint 2 owns cost-code seed packs; this ticket adds its **own seed file** and plugs into Sprint 2's per-organization seeding hook if it exists. The business-type picker is the Sprint 6 wizard, so until then **all three starter templates are seeded for every organization** as ordinary editable templates. If time runs short, "save and manage" (AC12 to AC15) can split into a follow-up ticket.

## Acceptance criteria
**Apply**
- [ ] AC1: Given a project and at least one template, when a `schedule.edit` user chooses "Apply template" (button in the Schedule tab and empty state), then a dialog lets them pick a template and a start date (default: the project's start date, else the next workday) and shows a **summary before anything is created**: item count, phase count and the **finish date**.
- [ ] AC2: Confirm creates all items and links **in one step, all or nothing**: title, phase, color, notes, duration and lags from the template, start dates from the sequence starting on the chosen date (moved to the next workday if needed), percent complete 0, **no assignees, not shared**. A test with a known template, a known Monday start and a holiday gives exact start and end dates for every item; two different start dates shift every item consistently.
- [ ] AC3: In a project that already has items the dialog warns "This adds N items to the existing M" and needs a second confirmation; existing items are never changed or deleted; applying twice adds a second copy. A result over 1,000 items is rejected before anything is created, naming the limit.
- [ ] AC4: The template list shows name, description, item count and length in workdays, sorted by name; with none: "No templates yet". No template chosen, an invalid date, a template with no items, or a template changed or deleted while the dialog is open produces a clear error and creates nothing. Applying a 300-item template takes under 2 seconds.
- [ ] AC5: Applying writes one audit-log entry (template, project, item count) and sends no notifications (no assignees).

**Starter templates**
- [ ] AC6: Every **new** organization receives three templates: "Starter: New home build" (about 35 to 45 items across phases from Pre-construction and permits through Site work, Foundation, Framing, Roof and exterior, Mechanical rough-ins, Insulation and drywall, Interior finishes to Final inspections and punch list), "Starter: Kitchen or bath remodel" (15 to 25 items: Demo, Rough-ins, Drywall, Cabinets, Countertops, Flooring, Paint, Fixtures, Punch list) and "Starter: Specialty trade job" (8 to 12 items: Site visit, Order materials, Mobilize, Install, Inspection, Cleanup, Punch list). **Existing** organizations get them through a backfill; re-running creates no duplicates and never overwrites a template the builder edited (stable seed key, not name).
- [ ] AC7: Automated content checks: links acyclic and connected from the first item, every duration at least 1 workday, every item has a phase and color, titles 1 to 120 characters, no money fields. Applied to a Monday start under Monday to Friday with no holidays, they finish within 100 to 160 workdays (home build), 25 to 50 (remodel), 5 to 15 (specialty); the exact finish date of each is a regression guard.
- [ ] AC8: A seeded template applied to a fresh project passes the S4-005 rules (no violated links), seeds are per-organization rows so editing one organization's copy never affects another (two-organization test), and a brand-new organization sees the three templates in the Apply dialog with no setup.
- [ ] AC9: If Sprint 2's business-type seeding exists, the seed file registers with it; if not, this ticket documents the single org-level seed function the Sprint 6 wizard will call with the business type, and seeds all three by default.

**Permissions and tenancy**
- [ ] AC10: Only `schedule.edit` holders (Owner, PM) can apply, save, rename, duplicate or delete templates and see the Templates screen; Field and Office get 403 and see no buttons; Client and Sub get 403; a non-member or other-organization user gets 404.
- [ ] AC11: Tenancy: another organization's templates cannot be listed, applied, renamed, duplicated or deleted (404), and applying to another organization's project creates nothing; new tables and routes are in the tenant-isolation registry with get, list, update and delete isolation tests.

**Save and manage**
- [ ] AC12: "Save as template" with a name (1 to 80 characters, unique per organization, case-insensitive) and optional description (up to 500) creates a template from **all the project's items**: title, phase, color, notes, duration and links kept; dates, percent complete, assignees and flags not copied; items started later than their links required keep the extra gap as a start offset in workdays. A project with no items, or over 300 items, is rejected with the limit named.
- [ ] AC13: Round trip: saving a project's schedule and applying it at the same first start date to an empty project (same calendar) reproduces every item's dates; a test covers a chain with parallel branches.
- [ ] AC14: The Templates screen (from the Apply dialog and Schedule settings) lists templates with item count, length and last updated and lets the user rename, edit the description, duplicate or delete (confirmation; deleting never affects projects already created). Starter templates are editable and deletable like any other. Changes are audit-logged.
- [ ] AC15: Mobile: dialogs and the Templates screen are full-screen sheets at 375 px with native date picker, 44 px template cards and a sticky Apply button. Empty state: "No templates yet. Save a project's schedule as a template to reuse it."

## Out of scope
- The business-type picker and onboarding wizard (Sprint 6), cost-code and proposal seed data (Sprint 2).
- Editing individual template items, importing, sharing templates between organizations, assigning people by role placeholder, partial apply or replacing an existing schedule.
- Regional or single-trade variants; permit and inspection durations are typical values the builder edits.

## Dependencies
- **Depends on:** S4-003 (calendar), S4-004 (items), S4-005 (links, rules); Sprint 2 seed-pack hook if it exists (interface assumed: per-organization seeding callable at organization creation and from a backfill).
- **Blocks:** S4-016.
- **Can be built in parallel with:** S4-006, S4-007, S4-008, S4-010 to S4-015 (it only creates items and links; it never moves them).

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/templates/**` (including `starter/*.json` content and `layout.py`), `tests/tenancy/sections/schedule_templates.py`; frontend `features/schedule/templates/**` and the S4-001 slot `features/schedule/slots/ApplyTemplateAction.tsx`. Calls S4-004 `items.service.create_items_bulk`, S4-005 `dependencies.service.create_links_bulk` and engine `find_cycle`/`violations`, S4-003 `get_work_calendar`. **Internal split (size L):** part 1 = tables, apply, starter seeds (AC1–AC11); part 2 = save and manage (AC12–AC15), which can become follow-up "S4-009b" if time runs short (its endpoints and screens are separate files: `service_manage.py`, `router_manage.py`, `TemplatesPage.tsx`).

**Data / migrations:** one add-only migration `…_schedule_templates`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `schedule_templates` | `id`, `organization_id UUID NOT NULL FK`, `name varchar(80) NOT NULL`, `description varchar(500) NULL`, `seed_key varchar(60) NULL`, `item_count smallint NOT NULL`, `length_workdays smallint NOT NULL` (finish of a Monday-start application under Monday to Friday, recomputed on every save), `version int NOT NULL default 1`, `created_by_user_id UUID NULL`, `updated_by_user_id UUID NULL`, timestamps, `deleted_at` | unique `(organization_id, lower(name)) WHERE deleted_at IS NULL`; unique `(organization_id, seed_key)` (all rows: a deleted starter is never recreated); `ix (organization_id, deleted_at)` |
| `schedule_template_items` | `id`, `organization_id`, `template_id UUID NOT NULL FK ON DELETE CASCADE`, `position smallint NOT NULL`, `title varchar(120) NOT NULL`, `phase varchar(60) NULL`, `color varchar(10) NOT NULL`, `duration_workdays smallint NOT NULL` (1..365), `notes varchar(2000) NULL`, `start_offset_workdays smallint NOT NULL default 0` (0..365) | unique `(template_id, position)` |
| `schedule_template_links` | `id`, `organization_id`, `template_id UUID NOT NULL FK ON DELETE CASCADE`, `predecessor_item_id UUID NOT NULL FK schedule_template_items ON DELETE CASCADE`, `successor_item_id UUID NOT NULL FK … ON DELETE CASCADE`, `lag_workdays smallint NOT NULL` (0..365) | unique `(predecessor_item_id, successor_item_id)`; CHECK distinct |
Templates hold no dates, assignees, flags or money (AC7). Soft delete for templates; items and links are replaced as a whole only by duplicate (no item editing in this ticket).

**Backend (module, services, endpoints, permissions, jobs):**

*Layout (`templates/layout.py`, pure):*
```python
@dataclass(frozen=True) class TItem: key: UUID; title: str; phase: str | None; color: str; duration: int; offset: int
@dataclass(frozen=True) class TLink: pred: UUID; succ: UUID; lag: int
def lay_out(items: Sequence[TItem], links: Sequence[TLink], cal: WorkCalendar, start: date) -> dict[UUID, tuple[date, date]]
    # topological order (find_cycle -> CycleError); root: s = cal.add_workdays(cal.next_workday(start), offset);
    # linked: s = cal.add_workdays(max(earliest_start(pred_end, lag)), offset); end = cal.end_date(s, duration)
def offsets_from_schedule(items, links, cal) -> dict[UUID, int]
    # save-as (AC12): first = min start; root offset = cal.workdays_between(next_workday(first), start);
    # linked offset = max(0, cal.workdays_between(need, start)) where need = max(earliest_start) (extra gap kept)
```
Round trip (AC13) holds by construction: `lay_out(offsets_from_schedule(x), first_start) == x` for any schedule that satisfies its links.

*Service (`templates/service.py`; manage functions in `service_manage.py`):*
```python
async def list_templates(db, ctx) -> list[TemplateSummaryOut]                     # SCHEDULE_EDIT; calls ensure_starter_templates first
async def preview_apply(db, ctx, project_id: UUID, template_id: UUID, start_date: date) -> ApplyPreviewOut   # SCHEDULE_EDIT
async def apply_template(db, ctx, project_id: UUID, data: ApplyTemplateIn) -> ApplyResultOut             # SCHEDULE_EDIT
async def ensure_starter_templates(db, ctx) -> None                                # internal: inserts missing seed keys only
async def seed_starter_templates(db, ctx, *, keys=None, commit=True) -> StarterSeedResult       # ctx.has_any(ORG_MANAGE, SCHEDULE_EDIT) (S6 wizard)
async def system_seed_starter_templates(db, *, organization_id, keys=None, commit=True) -> StarterSeedResult
# service_manage.py (part 2)
async def save_as_template(db, ctx, project_id: UUID, data: SaveAsTemplateIn) -> TemplateSummaryOut
async def update_template(db, ctx, template_id: UUID, data: TemplateUpdate) -> TemplateSummaryOut   # name, description
async def duplicate_template(db, ctx, template_id: UUID) -> TemplateSummaryOut                     # "Copy of X" (+ " (2)" … until unique)
async def delete_template(db, ctx, template_id: UUID) -> None                                      # soft
```
- `TemplateSummaryOut{id, name, description, item_count, length_workdays, is_starter: bool, version, updated_at}`, sorted by `lower(name)` (AC4). `ApplyPreviewOut{template_id, template_version, start_date (snapped), finish_date, item_count, phase_count, existing_item_count}`. `ApplyTemplateIn{template_id, start_date, template_version: int, confirm_add_to_existing: bool = False}`. `ApplyResultOut{created_count, finish_date}`.
- **Apply (AC2–AC5):** `lock_project_schedule`; load template (`deleted_at IS NULL`, same org) else 404 "This template was deleted."; `template_version` mismatch → 409 `template_changed` (AC4); zero items → 422 `template_empty`; `existing + item_count > 1000` → 422 `too_many_items` naming the limit (before anything is written); existing items and not `confirm_add_to_existing` → 409 `confirm_required` ("This adds N items to the existing M."); `lay_out` with the org calendar; `create_items_bulk(..., source_template_id=…, commit=False)` (percent 0, no assignees, unshared) then `create_links_bulk(..., commit=False)` with the new ids; one audit entry `schedule.template_applied {template_id, template_name, project_id, item_count}`; one commit. Bulk inserts use `insert().values([...])` in one statement each, so 300 items finish well under 2 s. No hook, no notification (AC5).
- **Starter seeds (AC6–AC9):** three JSON files in `templates/starter/` (`home_build.json`, `kitchen_bath_remodel.json`, `specialty_trade.json`) validated by a Pydantic `StarterTemplateFile{seed_key, name, description, items: [{key, title, phase, color, duration, notes?, offset?}], links: [{pred, succ, lag}]}`. Names exactly "Starter: New home build", "Starter: Kitchen or bath remodel", "Starter: Specialty trade job"; phases and item ranges as AC6. Content is written by backend-dev with typical durations (product-manager reviews the lists in the PR). `ensure_starter_templates` selects existing `seed_key`s for the org (including deleted) and inserts only missing ones (`ON CONFLICT (organization_id, seed_key) DO NOTHING` for concurrent first opens); it runs on `list_templates`, so **existing and new organizations both get the starters the first time anyone opens the Apply dialog or the Templates screen** (this is the backfill; no data migration, no edit to organization creation). Edited starters keep their `seed_key` and are never overwritten (AC6, AC8).
- **S2 hook (AC9):** Sprint 2 exposes only `seeding.service.apply_pack_for_new_organization` for its own content and no cross-module registry, so nothing to register with. The single org-level function for the Sprint 6 wizard is `seed_starter_templates(db, ctx, keys=[STARTER_KEY_BY_PACK[business_type]])` (`STARTER_KEY_BY_PACK`: `home_builder → starter.home_build`, `remodeler → starter.kitchen_bath_remodel`, `specialty → starter.specialty_trade`). Until the wizard exists all three are ensured for every organization (AC9); a later wizard call simply reports them as skipped.
- **Save as template (AC12, AC13):** project items (1..300, else 422 naming the limit) and links → offsets; name unique per org case-insensitive (422 `template_name_taken` on `body.name`); audit `schedule.template_saved`. Update/duplicate/delete audited (`schedule.template_updated|duplicated|deleted`) and bump `version` (AC14). Deleting never touches projects.

*Endpoints (tag `schedule`, handlers prefixed `templates_`; all `SCHEDULE_EDIT`, AC10):*
| Method, path | Body | Response |
|---|---|---|
| `GET /api/v1/schedule-templates` | | `list[TemplateSummaryOut]` |
| `POST /api/v1/projects/{project_id}/schedule-templates/preview` | `{template_id, start_date}` | `ApplyPreviewOut` |
| `POST /api/v1/projects/{project_id}/schedule-templates/apply` | `ApplyTemplateIn` | 201 `ApplyResultOut` |
| `POST /api/v1/projects/{project_id}/schedule-templates` (save as) | `SaveAsTemplateIn{name, description?}` | 201 `TemplateSummaryOut` |
| `GET /api/v1/schedule-templates/{id}` | | `TemplateSummaryOut` |
| `PATCH /api/v1/schedule-templates/{id}` | `TemplateUpdate` | `TemplateSummaryOut` |
| `POST /api/v1/schedule-templates/{id}/duplicate` | | 201 `TemplateSummaryOut` |
| `DELETE /api/v1/schedule-templates/{id}` | | 204 |

**Frontend (routes, screens, components, API calls):**
- `templates/api.ts` (keys `["org", orgId, "schedule-templates", …]`).
- `slots/ApplyTemplateAction.tsx` (`{projectId, variant: "toolbar" | "empty"}`; renders only for `schedule.edit`): opens `templates/ApplyTemplateDialog.tsx`: template cards (name, description, item count, length in workdays; 44 px; "No templates yet"), start date (`<input type="date">`, default project `start_date` else the next workday via `lib/workdays.ts`), summary from `preview` ("24 items in 9 phases, finishing Fri, Jun 12"), warning "This adds N items to the existing M" with a second confirm step, sticky Apply; errors shown inline (409 `template_changed` reloads the list). Full-screen sheet below 768 px (AC15). Links "Manage templates" to `/settings/schedule-templates`.
- "Save as template" action in the Schedule tab toolbar menu is rendered by the same slot file (toolbar variant, `schedule.edit`, items present) → `SaveAsTemplateDialog.tsx`.
- `TemplatesPage.tsx` (`/settings/schedule-templates`): cards/table with item count, length, last updated; rename/description inline dialog, Duplicate, Delete (`alert-dialog`); empty state "No templates yet. Save a project's schedule as a template to reuse it."

**Security and tenancy:**
- Templates and seeds are per-organization rows; every query filters `organization_id = ctx.org`; another org's template id gives 404 on every route, and applying to another org's project 404s at `require_visible_project` with nothing created (AC11).
- `system_seed_starter_templates` takes an explicit `organization_id` from trusted server code only (wizard/backfill), never from request input.

**Tests to write (mapped to ACs):** `backend/tests/schedule/test_templates*.py`.
| AC | Tests |
|---|---|
| AC1 | `::test_preview_summary_count_phases_finish_writes_nothing`; FE dialog default start date and summary |
| AC2 | `test_template_layout.py::test_known_template_monday_with_holiday_exact_dates`, `::test_two_start_dates_shift_consistently`; `::test_apply_all_or_nothing` (fail inside `create_links_bulk` → zero items) and created items 0%, unassigned, unshared |
| AC3 | `::test_existing_items_needs_confirm_and_never_changes_them`, `::test_apply_twice_adds_second_copy`, `::test_over_1000_rejected_before_write` |
| AC4 | `::test_list_sorted_with_counts_and_length`, `::test_empty_template_422`, `::test_deleted_or_changed_while_open_404_409`, `::test_apply_300_items_under_2s` |
| AC5 | `::test_one_audit_entry`, `::test_no_notification_jobs` |
| AC6 | `test_starter_seeds.py::test_new_org_sees_three_on_first_list`, `::test_existing_org_backfilled_on_first_list`, `::test_rerun_no_duplicates`, `::test_edited_starter_not_overwritten`, `::test_deleted_starter_not_recreated` |
| AC7 | `test_starter_content.py` (each file: acyclic, connected from the first item, durations ≥ 1, phase and color set, titles 1..120, no money keys; Monday start under Mon–Fri finishes within 100–160 / 25–50 / 5–15 workdays; exact finish dates pinned as regression values) |
| AC8 | `::test_seeded_applied_has_no_violations` (`engine.violations == []`), `::test_two_orgs_edit_independent` |
| AC9 | `::test_seed_starter_templates_by_pack_key` (wizard-style call), `STARTER_KEY_BY_PACK` covers every `PackId` |
| AC10 | role matrix: Owner/PM OK; Field/Office 403 on every route and no buttons (FE); Client/Sub 403 |
| AC11 | `sections/schedule_templates.py`: resource `schedule_template` (get, list, update PATCH `{"description": "x"}`, delete, `actions=(ApiAction("POST /api/v1/schedule-templates/{id}/duplicate"),)`), `ScopedRoute`s for preview, apply and save-as with proofs in `test_templates_isolation.py` (`::test_apply_foreign_template_or_project_creates_nothing`) |
| AC12 | `::test_save_as_copies_fields_not_dates_people_flags`, `::test_extra_gap_kept_as_offset`, `::test_name_unique_case_insensitive`, `::test_no_items_or_over_300_rejected` |
| AC13 | `test_template_layout.py::test_round_trip_chain_with_parallel_branches` (pure) and an API round trip |
| AC14 | rename, description, duplicate naming, delete keeps projects' items; audit entries |
| AC15 | FE mobile sheet, sticky Apply, empty state; manual 375 px check |

**Risks / open questions:**
1. **Lazy seeding instead of a hook at organization creation:** new organizations get the starters on first open of the Apply dialog or Templates screen, not at sign-up. Functionally identical for the user; it avoids editing organization creation (S0-007) and works as the backfill. Flag if the human wants an eager call when Sprint 6's wizard ships (the wizard calls `seed_starter_templates`).
2. Starter durations are typical values and need product review (ticket Out of scope already says builders edit them).
3. **AC10 wording (for product-manager):** "a Field user not on the project gets 404" cannot happen on these routes, because Field lacks `schedule.edit` and gets 403 first (same note as S4-006).

**Work split and order:** 1) backend-dev: migration, layout, starter JSON + validation, apply/seed service, manage service, routers, section, tests. 2) frontend-dev: `make gen-api`; apply action and dialog, save-as dialog, templates page, tests. **Parallel with** S4-006, S4-007, S4-008, S4-010 to S4-015 (needs S4-005 merged for `create_links_bulk`).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
