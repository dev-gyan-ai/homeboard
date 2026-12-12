# Review: S1-008, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-008-projects-core` @ `c2f1d82` (backend `b821ffd`, frontend `c2f1d82`), reviewed as `git diff main..HEAD` (main `c2cac9d`) |
| Reviewed | 2026-12-12 |
| Checks run | Worktree `C:\Code\hb-wt\S1-008`, compose project `hb-s1008`, image rebuilt. `docker compose run --rm api pytest -q` → **938 passed** (283 s). `ruff check .` clean, `mypy app` clean (89 files), `alembic heads` → single head `195284c450dc`. `web npm test` → **413 passed / 42 files**; `npm run lint`, `npm run typecheck` clean; `npm run check:api` → "API client is up to date". A read-only probe (scratch dir mounted at `/probe:ro`, importing `tests.conftest` and `tests.projects.conftest`) exercised cursors, control/format characters, extreme dates, money bounds, body `organization_id`/`status` overrides, PATCH edge cases and role checks (results below). No browser and no E2E run. |

Scope: full review (tenancy, visibility, permissions, money, audit, numbering race, input validation, and the AC11 service interface that S1-009, S1-010, S1-011 and S1-014 build on).

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/modules/projects/service.py:510-524` (`_parse_cursor`), used at `:552` | The cursor's `created_at` is parsed with `datetime.fromisoformat` and only checked for a time zone. A valid ISO datetime close to the range limits passes and then overflows when asyncpg converts it to UTC while binding `$2`. This is a **500 instead of 422**, and it breaks the documented contract in `core/pagination.py` ("a conversion failure must raise `InvalidCursorError` too"). It's the same class of bug as the S1-002 NUL 500, and this function is the first datetime keyset parser in the codebase, so later list endpoints are likely to copy it. | Probe, signed in as Owner: `GET /api/v1/projects?cursor=<base64url of ["0001-01-01T00:00:00+14:00","<any uuid>"]>` → **500 `internal_error`** (log: `OverflowError: date value out of range` in `asyncpg … timestamptz_encode`, then `DataError: invalid input for query argument $2`). `["9999-12-31T23:59:59-14:00", uuid]` → **500** too. Any signed-in user, Field included, can trigger it and fill Sentry with noise. (A NUL inside the cursor is handled: 200 or 422.) | In `_parse_cursor`, normalise inside the `try` and catch the overflow: `created_at = datetime.fromisoformat(created).astimezone(UTC)` and `except (ValueError, OverflowError): raise InvalidCursorError from None`. Keep the tz-aware check before it. Add both probe cursors to `test_cursor_pagination` and expect 422 `invalid_cursor`. Consider a shared `cursor_datetime()` helper in `core/pagination.py` in a later core-owning ticket (see A7). |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/projects/service.py:126`, `:375`; `frontend/src/features/projects/overview/ProjectOverview.tsx` (`money.visible` block) | `contract_type` (Fixed price / Cost-plus) is always returned, including to Field, and can be PATCHed without `financials.view`. Meanwhile the frontend treats it as a financial field: the Overview hides it when the money key is absent, and the form hides and never sends it without `financials.view`. AC9 only names amounts, so this isn't a confirmed leak, but the API and UI disagree. Ask the PM whether the contract type counts as a financial field. If it does, gate it the same way as `contract_value` (unset in `_to_out`, `ctx.require(FINANCIALS_VIEW)` when sent). If it doesn't, show it to Field in the Overview. |
| A2 | `frontend/src/features/projects/ProjectsList.tsx:33`, `ProjectAddress.tsx:18`, `people/ProjectPeopleCell.tsx:10` (375 px) | `break-words` (`overflow-wrap: break-word`) doesn't lower an element's min-content width. Here the text spans are flex items (`min-width: auto`) inside an `inline-flex` link or a `flex-col items-start` wrapper, so one long unbroken token (a pasted URL in the name, a long street token, `"Smith/Residence/Kitchen…"`) keeps its full width and **overflows the card** at 375 px. The table is fine because it scrolls inside its own container. Fix: add `min-w-0` to those spans and use `[overflow-wrap:anywhere]` (or `break-all` for the address line). The same applies to the address inside the Overview `Fact`. Also, the 375 px check was never done in a browser: run one (a Playwright project at 375×812 over `/projects`, the cards and the create sheet) before merge, or record it as a follow-up. |
| A3 | `backend/app/modules/projects/service.py:613-660` (`add_team_member_rows`) | The helper checks that the project is in the caller's organization, but takes `user_ids` on trust (only the FK to `users`). Since it's a shared interface, a future caller that forgets `orgs.service.get_team_member` would let a user from another organization onto a team (they still couldn't open it without a membership, but their name would appear in `people.team`). Consider filtering `user_ids` to active members of `ctx.organization_id` inside the helper (one join on memberships) or raising on any id that isn't a member. |
| A4 | `backend/app/modules/projects/schemas.py:39` (`_FORBIDDEN_CATEGORIES`) | Only `Cc`/`Cs` are rejected, so bidi controls such as U+202E (category `Cf`) are accepted in names and addresses (probe: `"a\u202eb"` → 201). That's not a 500, but it allows text spoofing in lists, and later in PDFs and emails. Consider rejecting U+202A–U+202E and U+2066–U+2069 as `text_invalid`. |
| A5 | `backend/tests/projects/test_projects_api.py:301-322` (`test_cursor_pagination`) | All rows created in one test transaction share `created_at` (`now()` is the transaction start), so the keyset only ever orders by `id`, and the `created_at` half of the tuple compare is never exercised with distinct values. Add a case that sets distinct `created_at` values (an explicit UPDATE in the test) so a wrong comparison direction or column would fail. |
| A6 | Build notes, frontend Deviation 3 (AC13 wording for Office) | It's reasonable, but it changes AC13's text. Get PM sign-off and note it in the ticket. |
| A7 | `backend/app/core/pagination.py` (not in this diff) | Every keyset list with a timestamp column will need the same safe conversion as B1. A `decode_datetime_cursor` helper in core (in whichever ticket owns core next) would stop the overflow bug from being copied. |

## Probe results (verified, no action needed)
- Control characters: NUL in name, street, city (create and PATCH) and number, and lone surrogates → 422 with the right field. `q` with NUL or tab → 422 `search_invalid`. `%`, `_` and `\` in `q` are literal (200).
- Body `organization_id` and `status` on create are ignored (row in the caller's org, status `pre_construction`).
- Money: `"999999999999.99"` → 201; `"1000000000000.00"` → 422 `money_invalid`; PATCH `"5"` on a stored `5.00` → 200 with no audit row (Decimal equality).
- Dates `0001-01-01` to `9999-12-31` → 201. PATCH with completion before the stored start → 422 on `body.projected_completion_date`. Clearing the start and setting an early completion in one PATCH → 200 (correct).
- PATCH `number: null` → 422 `number_required`. Field PATCH → 403. A PM who isn't on the team can PATCH (has `view_all`).

## What I verified as sound
- **Tenancy.** Every query goes through `visible_projects_clause` (org + `deleted_at IS NULL` + `view_all` or team `EXISTS`, `false()` otherwise), or org + id for the team helpers and the counter. `_load_for_write` locks only visible rows. The registry has `project` (service get/list/update/delete plus `change_status` and `require_visible_project` actions; API list/get/update/delete plus the status action), `project_number_sequence` (no-access reason, keyed by `organization_id`), `project_team_member` (no-access reason) and a `ScopedRoute` for create. The proof test does A-on-B with a body `organization_id`, checks B's row is unchanged, and sends a foreign `X-Organization-Id` (404). No routes are nested, so the mixed-parent check doesn't apply yet; `project_team_members` will need it when S1-009 adds routes.
- **Visibility.** Field sees only team projects; foreign, archived and unassigned projects are 404 (`not_found`) on read and on every write; `require_visible_project` never raises 403. Writes check `projects.manage` before the lookup (403 for Office and Field, 404 never leaks existence to them).
- **AC9.** `contract_value` is set on `ProjectOut` only with `financials.view`, and every `ProjectOut` route uses `response_model_exclude_unset=True`. Tests assert the key is absent in the raw JSON for get, list and the status-change response. Writing `contract_value` also needs `financials.view` (Deviation 1, a sound addition). Audit rows aren't exposed by any route (the audit module has no router).
- **Money.** `NUMERIC(14,2)` with a CHECK `>= 0`, strict `MoneyInput` in, `Money` 2-decimal string out. The audit metadata uses strings or null. The frontend keeps the value as a string end to end, and `formatMoney` formats the string without `parseFloat`.
- **Audit (rule 8).** `project.contract_value_changed {from,to}` on create and on any real change, under a `FOR UPDATE` lock so `from` is the true previous value. No row for an unchanged value or a rejected change. `project.status_changed` and `project.archived` carry actor, IP and user agent.
- **Numbering.** The counter is an atomic `INSERT … ON CONFLICT DO UPDATE … RETURNING`, which serializes creators per org. Typed numbers are pre-checked; the insert runs in a savepoint with a constraint-named `IntegrityError` check; the unique index on `(organization_id, lower(number))` includes archived rows; there's a bounded loop then 409. The concurrency tests (6 parallel auto, 2 parallel typed duplicates) pass on real commits.
- **Archive** is soft (`deleted_at`), the team rows stay, and it's audited.
- **Migration** is add-only and reversible (the round trip passes), `pg_trgm` comes from an earlier migration, and there's a single head.
- **Frontend.** It uses only the generated client (`check:api` is clean). Contract fields aren't rendered or sent without `financials.view` (tested with a PM role stripped of that permission). Errors map 422 codes, 403 (and refetch the role), 404, 409, 429 and generic failures; there's no success toast on failure. `@tanstack/react-table@9.3.1` is the tech stack's table library (`tech-stack.md`, "Tables: TanStack Table"), MIT, and is used by `ProjectsList`.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_create_minimal_and_full`; FE form tests (exact POST body) |
| AC2 | yes | `test_numbering.py` (sequential, skips typed, case-insensitive, archived not reused, per-org, real-commit concurrency) |
| AC3 | yes | money, date and name rules; bad inputs 422; B1 is a cursor 500 outside AC3's fields |
| AC4 | yes | `test_projects_audit.py` (set, change, clear, unchanged, rejected) |
| AC5 | yes | list filter, search, pagination (see A5); FE columns, chips, debounced search, maps link, `mapsUrl` tests |
| AC6 | yes | `test_status_change_recorded`; FE status control tests |
| AC7 | yes | `test_archive_soft_deletes`; FE archive confirm tests |
| AC8 | yes | `test_projects_access.py` (all roles, Field team-only 404, creator on team, 403s, portal roles, CSRF) |
| AC9 | yes | raw-JSON key-absence tests (get, list, status); FE Field and no-`financials.view` tests; see A1 on `contract_type` |
| AC10 | yes | registry entries + `test_isolation.py[project-*]` + `test_projects_isolation.py` |
| AC11 | yes | `test_projects_interface.py` |
| AC12 | partly | class assertions only, no browser check at 375 px (see A2) |
| AC13 | yes | FE empty-state tests (Office wording deviates, see A6) |
