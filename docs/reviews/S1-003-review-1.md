# Review: S1-003, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S1-003-leads-core-and-list` @ `428cbb9` (8a19b63 backend, c7fe0b3 contacts-error remap, 428cbb9 frontend), on `main` 6d5a30a |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q` → **1179 passed** (3 existing Sentry warnings). `docker compose run --rm web npm test` → **439 passed** (45 files). Playwright `tests/leads.spec.ts` → 2 passed (desktop, mobile 375 px); `tests/sprint1-shell.spec.ts` → 2 passed when run on its own (in the same run as `leads.spec.ts` it failed at the S1-001 "Create company" step, before any line this ticket changed, because of the per-IP rate limit; that's environmental). Reviewer probes (scratch pytest file mounted read-only, run through `tests.conftest`): see B1 and B2. |

Scope reviewed: the leads module (`models`, `options`, `schemas`, `service`, `router`), the migration, the slot stubs (`activity/`, `lead_forms/`), `tests/tenancy/sections/leads_core.py`, the backend tests, and the whole `features/leads` frontend with its routes and the e2e specs.

What holds up well:
- **Tenancy:** every query filters `organization_id` and `deleted_at`. Contacts are reached only through `contacts.service` (`assert_contacts_linkable`, `get_contact_summaries`, `search_contact_ids`, `create_linked_contact`), and people only through `orgs.service`. A PATCH with another org's contact returns 404 and leaves the set unchanged (probed). A Client member as salesperson returns 422 (probed). Cursor values are used only as sort bounds inside an org-scoped query. All three tables are registered, with get/list/update/delete cases and the scoped-route proof.
- **Slot stubs:** they expose no routes or tables. `activity/router.py` and `lead_forms/router.py` are empty `APIRouter`s, and the two `models.py` files are docstring-only.
- **Permissions:** `leads.manage` is on every route and re-checked in every service function.
- **Money:** `NUMERIC(14,2)`, `Decimal`, strings in JSON, and the totals are summed in SQL. The frontend never parses money; it uses `formatMoney` and `moneyInputError` string handling.
- **Other:** `localStorage` holds only the view, option values and a teammate id. The 15 s expect timeout in `leads.spec.ts` doesn't hide failures (the spec passes and its assertions are unchanged). The `sprint1-shell.spec.ts` edit only moves `/leads` and `/contacts` from the placeholder loop to a "heading + fits" check.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `backend/app/modules/leads/service.py:556-577` (`_parse_cursor`) | Three kinds of crafted cursor pass validation and then crash in the driver or the database with a 500. This is the same class of bug as in the sibling tickets. (a) A `created_at` value whose time-zone offset pushes it outside the datetime range: `datetime.fromisoformat` accepts it, then asyncpg's `astimezone(UTC)` raises `OverflowError`. (b) A tiny-exponent decimal is finite and under 10^12, but asyncpg can't encode it ("exponent is too small"). (c) A value that rounds up past the column at `NUMERIC(14,2)` gives Postgres "numeric field overflow". The `except (ValueError, InvalidOperation)` catches none of these, because they're raised at execute time. | Verified: `GET /api/v1/leads?sort=created_at&cursor=<b64 ["0001-01-01T00:00:00+05:00", uuid]>` → 500 (also `"9999-12-31T23:59:59-05:00"`). `?sort=estimated_value&cursor=<["1E-100000", uuid]>` → 500 (also `"0E-100000"`). `?sort=estimated_value&cursor=<["999999999999.999", uuid]>` → 500. Each one is an unhandled exception logged at error level. | Accept only what `encode_cursor` produces. For `estimated_value`, `raw` must fullmatch `-?[0-9]{1,12}\.[0-9]{2}` or be the sentinel `-1` (what `_sort_value` emits), else `InvalidCursorError`. For `created_at`, convert inside the `try` (`moment = moment.astimezone(UTC)`), require `1 <= year <= 9998` (or similar), and catch `OverflowError` too. Add these five values to `test_bad_cursor_is_422` (both orders). |
| B2 | `backend/app/modules/leads/service.py:625-631` with `backend/app/core/money.py:55-65` (`Money` output bound) | The page totals are typed `Money`, and `Money`'s validator rejects anything ≥ 10^12 (a single-column bound). The sum of valid leads can pass that bound, so building `LeadPage` raises a pydantic `ValidationError`, which becomes a 500. | Verified: two leads with `estimated_value "999999999999.99"` (each allowed by AC3) → `GET /api/v1/leads` → 500 (`ValidationError: 2 validation errors for LeadPage`). From then on the org's Leads list is down for every user until a lead is edited or archived. The same thing happens with about 1,001 leads near $1B, or any filtered set whose total reaches $1T. The S1-004 board reuses this endpoint and its totals, so it inherits the outage. One PM can break the list for the whole org with two valid saves. | Give aggregate totals an output-only type with no 12-digit bound: for example, a `MoneyTotal` in `core/money.py` (a `Decimal` serialized as a 2-decimal string, no range check). Alternatively, quantize without bounding for `estimated_value_total` and `open_estimated_value_total`. Make sure `schema.d.ts` still types it as a string, then regenerate. Add a test that sums two maximum-value leads and gets `"1999999999999.98"`. |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/leads/service.py:524` | The contact-side search goes through `search_contact_ids`, which is capped at `MAX_SUMMARY_IDS = 500`. In an org with more than 500 contacts matching `q` (for example, a common surname or a mail domain), leads linked to the other matches silently drop out of both the results and the totals. That's fine at MVP scale and the design accepted it. Consider noting it in the docstring or logging when the cap is hit. |
| A2 | `frontend/src/features/leads/filters.ts:64` | The URL `q` is parsed with `z.string().trim().max(100)` and isn't checked for control characters. A shared or bookmarked link like `/leads?q=%01` is sent to the API, gets a 422 (`query.q` pattern), and the page shows "We couldn't load your leads" instead of ignoring the bad value as it does for the other params. Drop control characters, or `.catch(undefined)` on a regex refine. |
| A3 | `backend/app/modules/leads/service.py:682-735` (`system_create_inbound_lead`) | `contact_id` isn't checked against `organization_id`; the function relies on the documented caller contract (S1-006). Reads are still scoped, so a mismatch wouldn't leak data. Still, a cheap defensive check (that the contact's org equals `organization_id`, through a contacts system function) would stop a future caller bug from writing a cross-tenant `lead_contacts` row. At minimum, S1-006's review should check this. |
| A4 | `docs/tickets/S1-003-leads-core-and-list.md` (Build notes and Test evidence) | Some lines still describe the pre-rebase state: "Alembic: single head `bf61fe995742` … which revises `e5c0a7ac7001` (contacts stub)", "Not committed", and frontend `npm test` "430 passed" (I measured 439, which includes the S1-002 tests). A later paragraph corrects the head, but tidy these so the ticket stays the source of truth. |
| A5 | `backend/app/modules/leads/schemas.py:132` | `projected_sale_date` accepts a midnight datetime string (`"2026-12-12T00:00:00"` → 201; pydantic lax mode) and dates like `0001-01-01`. That's harmless, but `strict=True` on the date field, or a sane year range, would match the strictness of the other inputs. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test_leads_api.py` create (existing and inline contact, rollback, title default, exactly one primary, duplicates, archived); `LeadForm.test.tsx`; e2e |
| AC2 | yes | `::test_invalid_enums` (field named), `::test_every_listed_option_is_accepted`; FE mapping |
| AC3 | yes | `::test_estimated_value_accepted` / `_rules`, `::test_confidence`; FE schema tests. See B2 for the totals edge |
| AC4 | yes, with gaps | `test_leads_list.py` filters, search, sorts with nulls, cursor completeness, totals with exact decimals. Missing: hostile-cursor cases (B1) and totals above the single-value bound (B2) |
| AC5 | yes | `::test_status_any_transition_and_lost_reason`, `::test_won_creates_nothing`, concurrency; FE `LeadDetail.test.tsx`; e2e Lost |
| AC6 | yes | `::test_update_and_replace_contacts`, `::test_archive_hides_keeps_row`; FE edit and archive tests |
| AC7 | yes | `::test_updated_by_and_history`; FE "Updated by" |
| AC8 | yes | `test_leads_permissions.py` (4 roles x 7 routes, 10 service functions x 4 roles, salesperson); FE route guards |
| AC9 | yes | `tenancy/sections/leads_core.py` (3 resources, all isolation cases passing), `::test_foreign_contact_rejected`; probe: PATCH with foreign contact → 404, unchanged |
| AC10 | yes | `test_leads_interface.py` |
| AC11 | yes | `LeadsPage.test.tsx` / `LeadForm.test.tsx` layout tests; e2e mobile project at 375 px |
| AC12 | yes | `LeadsPage.test.tsx` empty states; e2e |
