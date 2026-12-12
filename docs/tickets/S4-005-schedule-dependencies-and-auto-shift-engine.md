# S4-005: Dependencies (finish-to-start with lag) and the auto-shift engine

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M6 Scheduling |
| Size | L |
| Dependencies | S4-003, S4-004 |
| Branch | `ticket/S4-005-schedule-dependencies-and-auto-shift-engine` |

---

## User story
As a **project manager**, I want **to say one item can start only after another finishes, and have the schedule work out exactly what must move when I slip one**, so that **I never rebuild the schedule by phone call**.

## Context
M6: "Dependencies: finish-to-start with lag" (`ScheduleDependency`) and auto-shift. This ticket stores and validates the links (managed from an item's sheet, usable on a phone) and delivers the **pure shift engine**: no database, no HTTP, proven by unit tests before any screen depends on it. This is where the roadmap risk "the Gantt scheduler takes longer than planned" lives, so it is kept separate from screens. **Rule:** a successor may start no earlier than the workday after its predecessor finishes plus the lag in workdays (lag 0 = next workday). **Decision (S4-001 Notes):** moving later pushes dependents later only as far as needed; moving earlier never pulls dependents earlier. The preview and confirm flow is S4-006. Until it lands, a link or date change that breaks the rule is rejected with the earliest allowed date.

## Acceptance criteria
**Links**
- [ ] AC1: Given a user with `schedule.edit`, when they add a predecessor (another item of the same project) with a lag of 0 to 365 whole workdays in the item sheet, then the link is saved and shown on both items ("Starts after: Framing, +2 workdays", "Followed by: Roofing"); a lag can be changed or the link removed (removal never moves any item).
- [ ] AC2: Cycles: with A then B then C, linking C before A (directly or through any longer loop) is rejected with a message naming the loop ("This would make Framing depend on itself through Roofing"), nothing saved; linking an item to itself is rejected.
- [ ] AC3: Other rejections: an item from another project or organization (never saved), a duplicate link, a negative, fractional or over-365 lag, and (until S4-006) a link or lag whose rule the current dates violate, with code `dependency_violated` naming the earliest allowed start.
- [ ] AC4: Deleting an item removes its links and moves nothing else. All links of a project can be fetched in one call, and each item carries its predecessor and successor ids with lags; 500 items with 600 links return in under 500 ms and cycle checking on a 500-item chain takes under 200 ms.
- [ ] AC5: Permissions: Owner and PM manage links; Field and Office read them (Field only on projects they are on); Client and Sub get 403. Tenancy: foreign ids are rejected, never saved; the new table is registered in the tenant-isolation registry with isolation tests.
- [ ] AC6: Mobile: the "Starts after" section is usable at 375 px (full-screen searchable item list, numeric stepper with 44 px targets, visible remove); empty state "No predecessors" with "Add predecessor" for `schedule.edit` holders.

**Engine (pure functions)**
- [ ] AC7: Given a requested change (new start and/or duration for one item), the project's items, links and the workday calendar, the engine returns a **plan**: the changed item's new dates, every other item that must move (old and new start and end, workdays moved) and warnings. It does not mutate its inputs.
- [ ] AC8: Chain: A then B then C (lag 0, no slack), moving A three workdays later moves B and C by three workdays, skipping weekends and holidays (a Thursday start moved three workdays lands the following Tuesday under Monday to Friday). Lag: with lag 2, B starts exactly two workdays after the first allowed day, before and after the move.
- [ ] AC9: Slack absorbs: with a gap of 5 workdays where 1 is needed, moving A later by 3 does not move B; by 6 moves B by exactly 1. Several predecessors: B is driven by whichever allows the later start; a diamond moves D once, by what the later branch needs, and lists it once.
- [ ] AC10: Resize: lengthening A pushes dependents as needed; shortening moves nothing else. Moving earlier changes only that item. Moving a successor earlier than its predecessors allow returns a **rejection** with the earliest allowed start and the blocking predecessor's name.
- [ ] AC11: Completed items (100%) are never moved; if a plan would push one, it stays and a warning names it. A function answers "if I add a link X to Y with lag L, what moves?" using the same plan structure.
- [ ] AC12: Every produced date is a workday under the supplied calendar (including Tuesday to Saturday weeks and several consecutive holidays); results do not depend on input order; ties order by new start, then title, then id; a cycle in input raises a clear error instead of looping.
- [ ] AC13: A property test over random acyclic schedules shows no non-completed item ever violates the rule after a plan is applied. Unit tests cover month ends, year ends, 29 February, a holiday inside a lag, an item spanning a holiday and an empty plan.
- [ ] AC14: Performance: a plan for a 500-item chain (moving the first item) in under 200 ms; 500 items with about 600 mixed links in under 100 ms.

## Out of scope
- Preview, confirm dialog, apply endpoint, notifications (S4-006), Gantt dragging (S4-007).
- Link types other than finish-to-start, negative lag, critical path, baselines, resource conflicts, "must start on" constraints, pulling dependents earlier, cross-project links.

## Dependencies
- **Depends on:** S4-003 (workday functions), S4-004 (items).
- **Blocks:** S4-006, S4-007, S4-009 (templates carry links).
- **Can be built in parallel with:** S4-002, S4-011, S4-012, S4-013, S4-015. The pure engine can start before S4-004 merges against agreed types, but the link endpoints wait for it. Not in parallel with S4-004 (same module files).

---

## Technical approach
*(cto-architect)*

**Owns:** `schedule/engine/**` (new, pure), `schedule/dependencies/**` including `hooks.py` (from S4-004's stub), `tests/tenancy/sections/schedule_dependencies.py`; frontend `features/schedule/dependencies/**`, `items/slots/ItemLinksSection.tsx` (from S4-004's stub) and the link functions of `shift/useScheduleChange.tsx` (then handed to S4-006). **Internal split (size L):** part 1 = engine (pure, can start in wave 1 against the S4-003 `WorkCalendar` signature, merged with part 2); part 2 = links table, endpoints, guard, UI (after S4-004).

**Rule (single definition used everywhere):** `earliest_start(pred, lag) = cal.add_workdays(cal.workday_after(pred.end_date), lag)`. A successor satisfies a link when `succ.start_date >= earliest_start`.

**Data / migrations:** one add-only migration `…_schedule_dependencies`.
| Table | Columns | Indexes / constraints |
|---|---|---|
| `schedule_dependencies` | `id`, `organization_id UUID NOT NULL`, `project_id UUID NOT NULL FK projects`, `predecessor_id UUID NOT NULL FK schedule_items ON DELETE CASCADE`, `successor_id UUID NOT NULL FK schedule_items ON DELETE CASCADE`, `lag_workdays smallint NOT NULL default 0`, `created_by_user_id UUID NULL`, timestamps | CHECK `predecessor_id <> successor_id`, `lag_workdays BETWEEN 0 AND 365`; unique `(predecessor_id, successor_id)`; `ix (organization_id, project_id)`; `ix (successor_id)` |
Link rows are hard-deleted (they are structure, not records); soft-deleting an item deletes its links in the same transaction (`hooks.on_item_deleted`).

**Backend (module, services, endpoints, permissions, jobs):**

*Engine (`engine/types.py`, `engine/plan.py`): pure, no DB, no I/O, inputs never mutated (AC7).*
```python
@dataclass(frozen=True, slots=True) class EItem: id: UUID; title: str; start: date; duration: int; end: date; percent_complete: int
@dataclass(frozen=True, slots=True) class ELink: predecessor_id: UUID; successor_id: UUID; lag: int
@dataclass(frozen=True, slots=True) class DateChange: item_id: UUID; start: date | None = None; duration: int | None = None
@dataclass(frozen=True, slots=True) class ItemMove: item_id: UUID; title: str; old_start: date; old_end: date; new_start: date; new_end: date; workdays_moved: int
class WarningKind(StrEnum): COMPLETED_NOT_MOVED = "completed_not_moved"; START_SNAPPED = "start_snapped"
@dataclass(frozen=True, slots=True) class PlanWarning: kind: WarningKind; item_id: UUID; title: str
@dataclass(frozen=True, slots=True) class Rejection: earliest_start: date; blocking_item_id: UUID; blocking_title: str
@dataclass(frozen=True, slots=True) class Plan: changed: ItemMove | None; moves: tuple[ItemMove, ...]; warnings: tuple[PlanWarning, ...]; rejection: Rejection | None
class CycleError(ValueError): path: tuple[UUID, ...]; titles: tuple[str, ...]      # message "This would make Framing depend on itself through Roofing"
class LinkRuleError(ValueError): code: Literal["self_link", "link_exists", "unknown_item"]

def earliest_start(pred_end: date, lag: int, cal: WorkCalendar) -> date
def find_cycle(item_ids: Iterable[UUID], links: Iterable[ELink]) -> tuple[UUID, ...] | None
def would_create_cycle(links: Iterable[ELink], predecessor_id: UUID, successor_id: UUID) -> tuple[UUID, ...] | None   # path successor..predecessor
def plan_date_change(items: Sequence[EItem], links: Sequence[ELink], cal: WorkCalendar, change: DateChange) -> Plan
def plan_new_link(items: Sequence[EItem], links: Sequence[ELink], cal: WorkCalendar, link: ELink, *, replacing: ELink | None = None) -> Plan   # also lag changes
def violations(items: Sequence[EItem], links: Sequence[ELink], cal: WorkCalendar) -> list[tuple[ELink, date]]
```
Algorithm of `plan_date_change`:
1. Index items by id; `find_cycle` on the input → `CycleError` (AC12). Topological order by Kahn's algorithm with ties broken by `(start, title, id)` so the result never depends on input order.
2. Changed item: `new_start = cal.next_workday(change.start or item.start)` (warning `START_SNAPPED` if it moved), `duration = change.duration or item.duration`, `new_end = cal.end_date(new_start, duration)`. If `new_start < max(earliest_start(p) for its predecessors)` → `Plan(rejection=Rejection(earliest, blocking pred, its title))` with no moves (AC10). Ties for the blocking predecessor: latest end, then title, then id.
3. Walk only the **descendants** of the changed item in topological order. For each descendant `d`: `need = max(earliest_start(p_current, lag))` over all its predecessors using already-planned dates. If `d.start >= need`, nothing (slack absorbs, AC9). Else if `d.percent_complete == 100`: keep its dates, add `COMPLETED_NOT_MOVED` (AC11) and its own successors keep computing from its unchanged dates. Else move it to `need`, `new_end = cal.end_date(need, d.duration)`. Each item is visited once, so a diamond moves D once by the larger requirement (AC9).
4. Moving earlier or shortening never pulls anything (only rule-violating successors move).
5. `workdays_moved = cal.workdays_between(old_start, new_start)`; `moves` sorted by `(new_start, title, id)` (AC12).
`plan_new_link` validates `self_link`, `link_exists`, `unknown_item`, `would_create_cycle` → `CycleError`, then plans as if the successor had been "changed" to `max(its start, need)` (a 100% successor stays, with a warning). Complexity O(V + E) plus workday arithmetic (S4-003's O(n/7 + holidays)).

*Links service (`dependencies/service.py`):*
```python
async def list_project_links(db, ctx, project_id: UUID) -> list[LinkOut]                    # SCHEDULE_VIEW
async def create_link(db, ctx, project_id: UUID, data: LinkCreate) -> LinkOut               # SCHEDULE_EDIT
async def update_lag(db, ctx, link_id: UUID, data: LagUpdate) -> LinkOut                    # SCHEDULE_EDIT
async def delete_link(db, ctx, link_id: UUID) -> None                                        # SCHEDULE_EDIT; moves nothing
async def create_links_bulk(db, ctx, project_id: UUID, links: Sequence[tuple[UUID, UUID, int]], *, commit: bool = False) -> int   # S4-009; validates acyclic as a whole, skips the dates rule
async def load_project_graph(db, ctx, project_id: UUID) -> tuple[list[EItem], list[ELink], WorkCalendar]   # S4-006
```
`LinkCreate{predecessor_id, successor_id, lag_workdays: int 0..365 strict}`, `LagUpdate{lag_workdays}`, `LinkOut{id, predecessor_id, successor_id, lag_workdays}`. Create/update: `lock_project_schedule`, both items must be live items of `project_id` in ctx's org (else 404, nothing saved), then `plan_new_link`; errors → 422 codes `self_link`, `link_exists`, `dependency_cycle` (message from `CycleError`), and while S4-006 is absent **any** plan that would move an item → 422 `dependency_violated` with `details=[{field: "body.lag_workdays", code: "dependency_violated", message: "Roofing can't start before Mon, Mar 10.", meta: {earliest_start, item_id}}]` (AC3). S4-006 adds a preview/apply path for violating links and leaves this rejection for direct calls.

*Hooks (`dependencies/hooks.py`, replacing S4-004's stub bodies):* `links_for_items` (two batched queries, titles joined from `schedule_items`); `guard_date_change` builds the project graph, runs `plan_date_change`: a rejection → 422 `dependency_violated` (earliest start and blocking predecessor's name, field `body.start_date`); a plan with any move → 409 `shift_required` (`"This change moves N other items. Review the moves before saving."`, `meta: {moved_count}`) so a direct PATCH never silently skips the rule (S4-006's UI uses preview/apply); `on_item_deleted` deletes the item's link rows.

*Endpoints (`dependencies/router.py`, tag `schedule`, handlers prefixed `links_`):*
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/schedule-links` | | `list[LinkOut]` | `SCHEDULE_VIEW` |
| `POST /api/v1/projects/{project_id}/schedule-links` | `LinkCreate` | 201 `LinkOut` | `SCHEDULE_EDIT` |
| `PATCH /api/v1/schedule-links/{id}` | `LagUpdate` | `LinkOut` | `SCHEDULE_EDIT` |
| `DELETE /api/v1/schedule-links/{id}` | | 204 | `SCHEDULE_EDIT` |
`ItemOut.predecessors/successors` (S4-004 schema) are now filled through the hook (AC4).

**Frontend (routes, screens, components, API calls):**
- `dependencies/api.ts`: `useProjectLinks(projectId)` (key `[…, "schedule", "links"]`), create/lag/delete mutations invalidating the schedule prefix.
- `items/slots/ItemLinksSection.tsx` (AC1, AC6): "Starts after" list ("Framing, +2 workdays" with lag stepper and Remove, 44 px) and "Followed by" list (read-only names); "Add predecessor" opens `dependencies/ItemSearchSheet.tsx` (full-screen below 768 px, searchable list of the project's other items, 44 px rows) then a lag stepper (0–365); empty state "No predecessors" with "Add predecessor" only for `schedule.edit`. Create and lag changes go through `useScheduleChange(projectId).addLink / changeLag` (implemented here as direct calls; a 422 `dependency_violated` or `dependency_cycle` shows the server message inline). S4-006 swaps these to preview/confirm.
- Error messages always come from the server (no client-side copies of the rule text).

**Security and tenancy:**
- Both ends of a link are loaded with `organization_id = ctx.org AND project_id = :project AND deleted_at IS NULL`; a foreign or other-project id gives 404 and nothing is saved (AC3, AC5).
- Field and Office read links only on visible projects; Client and Sub have no `schedule.view` (403).
- The engine is pure and has no tenant data access; the services feed it only rows already scoped to ctx.

**Tests to write (mapped to ACs):** engine tests in `backend/tests/schedule/engine/` (no DB, run in milliseconds); API tests in `backend/tests/schedule/test_links*.py`.
| AC | Tests |
|---|---|
| AC1 | `test_links_api.py::test_create_shows_on_both_items` (`ItemOut` predecessors/successors), `::test_update_lag`, `::test_remove_moves_nothing` |
| AC2 | `test_engine_cycles.py`: self-link, 2-cycle, A→B→C then C→A (message names Framing and Roofing), long loop of 50, `find_cycle` on cyclic input; API `::test_cycle_rejected_nothing_saved` |
| AC3 | API: foreign-org item 404, other-project item 404, duplicate 422 `link_exists`, lag -1/1.5/366 422, violating link 422 `dependency_violated` with `earliest_start` |
| AC4 | `::test_delete_item_removes_links_moves_nothing`; `::test_500_items_600_links_under_500ms` (list items + links); `test_engine_perf.py::test_cycle_check_500_chain_under_200ms` |
| AC5 | role matrix (Owner/PM write; Field/Office read, Field 404 off-team; Client/Sub 403); `sections/schedule_dependencies.py`: resource `schedule_link` (list via `RecordRef(project_id)`, update PATCH `{"lag_workdays": 1}`, delete), `ScopedRoute` for create with proof `test_links_isolation.py::test_link_to_foreign_item_404_not_saved` |
| AC6 | FE `ItemLinksSection.test.tsx` (empty state, add flow at 375 px, stepper 44 px, read-only for Field) |
| AC7 | `test_engine_plan.py::test_inputs_not_mutated` (deep-copy compare), plan shape |
| AC8 | `::test_chain_moves_three_workdays_skipping_weekend` (Thursday + 3 → next Tuesday), `::test_chain_skips_holiday`, `::test_lag_two_exact_before_and_after` |
| AC9 | `::test_slack_absorbs_3_not_6` (gap 5, need 1: +3 moves nothing, +6 moves B by exactly 1), `::test_multiple_predecessors_latest_drives`, `::test_diamond_moves_d_once` |
| AC10 | `::test_lengthen_pushes`, `::test_shorten_moves_nothing`, `::test_move_earlier_changes_only_item`, `::test_successor_earlier_than_allowed_rejected_with_blocking_name` |
| AC11 | `::test_completed_item_not_moved_warning`, `::test_successor_of_completed_computed_from_unchanged_dates`, `::test_plan_new_link_what_moves` |
| AC12 | `test_engine_calendars.py` (every date produced is a workday under Tue–Sat week, 7-day week with holidays, 5 consecutive holidays); `::test_input_order_independent` (shuffle 20 times, identical plans); `::test_tie_order_new_start_title_id`; `::test_cycle_in_input_raises` |
| AC13 | `test_engine_property.py`: seeded generator (`random.Random(seed)`, 1,000 cases, seeds logged on failure; no new library) builds random DAGs (10–80 items, random lags 0–5, random 100% items, random calendars) that start valid, applies a random change, then asserts `violations()` contains no non-completed successor and no item moved earlier; plus unit tests for month end, year end, 29 Feb 2028, holiday inside a lag, item spanning a holiday, empty plan |
| AC14 | `test_engine_perf.py`: 500-item chain move first item < 200 ms; 500 items with about 600 mixed links < 100 ms (median of 5 runs, `time.perf_counter`, generous CI margin documented) |
| guard | `test_items_guard.py`: PATCH earlier than allowed → 422 `dependency_violated`; PATCH that would move others → 409 `shift_required`, nothing saved; PATCH that moves nothing → 200 |

**Risks / open questions:**
1. Performance targets assume S4-003's week-jump `add_workdays`; a naive day loop would blow the 100 ms budget on long lags.
2. Pre-existing violations (for example after a calendar change) outside the changed item's descendants are left alone by design; they are fixed the next time an upstream item moves.

**Work split and order:** 1) backend-dev: engine and its tests first (wave 1), then migration, links service, hooks, router, section, API tests (after S4-004 merges). 2) frontend-dev: `make gen-api`; links API hooks, `ItemLinksSection`, item search sheet, `useScheduleChange` link functions, tests. **Not parallel** with S4-004 (hook hand-off) or S4-006 (it takes over `useScheduleChange`); parallel with S4-008, S4-010 to S4-013.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
