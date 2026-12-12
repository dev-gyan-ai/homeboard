# Review: S1-002, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-002-contacts` @ `f63c4ec` (round 1 fixes on top of `ecf4bcd`) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q` → 980 passed; `ruff check .` clean; `ruff format --check .` clean (187 files); `mypy app` clean (88 files). `docker compose run --rm web npm test` → 41 files, 374 passed; `npm run lint`, `npm run typecheck` clean; `npm run check:api` "API client is up to date". Probes (read-only mounted scratch tests, not committed): the round 1 probe again plus a 43-case round 2 probe that covers POST, PATCH, `q`, raw percent-encoded query bytes, the cursor and the three interface functions. Playwright was not re-run; I read the spec and the build notes report 2 passed. |

Scope: `git show f63c4ec` (23 files): `app/core/pagination.py`, contacts `schemas.py`/`service.py`, `orgs/service.py` (new system function), backend tests, the contacts frontend files, `e2e/tests/contacts.spec.ts`.

## B1 from round 1: closed

I checked each path through Docker (status codes are from the probe):

| Path | Input | Result |
|---|---|---|
| `POST /contacts` | NUL in name, company, email (local part and domain), phone, trade, address, notes; lone surrogate in name and notes; C1 `\x85` in name; name that is only NUL | 422 `invalid_characters` on `body.<field>` for all 12 |
| `PATCH /contacts/{id}` | same 12 inputs | 422 `invalid_characters` for all 12 |
| `GET /contacts?q=` | `a\0`, `\0`, `a\x85b`, `5\05` (phone-like) | 422, field `q` |
| `GET /contacts?q=` raw bytes | `%ED%A0%80`, `%FF`, `%C0%80` (invalid UTF-8) | 200 (Starlette substitutes U+FFFD, no 500); `a%00` → 422 |
| `GET /contacts?cursor=` | NUL or lone surrogate in sort name, NUL in the id slot | 422 `invalid_cursor`; tab and newline → 200 |
| `get_or_create_by_email`, `system_get_or_create_by_email`, `create_linked_contact` | NUL in email, name or phone; surrogate in name | `BusinessRuleError` (422) every time, before any SQL runs |
| round 1 probe | NUL name, NUL `q`, NUL PATCH notes; unknown org on the `system_` variant | 422, 422, 422; `NotFoundError` (was 500 / `IntegrityError`) |

The check runs in the shared `BeforeValidator` after trimming, so every contacts schema type, including `Email` before `EmailStr`, goes through it. Multi-line fields (address, notes) keep `\t`, `\n` and `\r`. The new tests cover each field, PATCH, `q`, cursors and all three interface functions, and they assert that nothing is saved.

**Core `decode_cursor` change.** This is correct and safe for the other callers. `contacts.service.list_contacts` is the only caller of `decode_cursor` in `app/` (checked with grep), so no other module's paging behaviour changes. Contacts sort names come from validated single-line fields, which can't contain `Cc`/`Cs` any more, so a cursor the server issued always decodes again. Tab, newline and carriage return are still allowed, so a future module that sorts on multi-line text keeps paging. Surrogates reach `json.loads` only as `\uXXXX` escapes (the cursor must be ASCII), and the `Cs` check catches them. New unit tests cover both slots, C0, DEL, C1, both surrogate halves, a raw escaped NUL and a real route.

## Round 1 advisories

| # | Status |
|---|---|
| A1 | Fixed. `mailto.ts` percent-encodes the local part and the domain separately, so `a?cc=evil@x.com` → `mailto:a%3Fcc%3Devil@x.com`. `tel:` is digits-only and encoded. Tested in `ContactLinks.test.tsx`. |
| A2 | Fixed. `system_get_or_create_by_email` calls the new `orgs.service.system_organization_is_active` (service-to-service, the layering rule holds) and raises `NotFoundError` for an unknown or soft-deleted org (probe and test). |
| A3 | Documented in the module, `_validated_new` and `system_` docstrings. Acceptable. |
| A4 | Fixed. `"company" not in info.data` skips the rule only when company failed its own validation. Probe: company too long with a blank name → only `body.company`. |
| A5 | Fixed. The search box re-syncs from the URL `q` during render. See new A2 below for a minor edge case. |
| A6 | Fixed. The Trade length check moved into `superRefine` and runs only for non-clients. |
| A7 | Fixed. `maxLength={100}` on the picker input, with a test. |
| A8 | Not done, deliberately. **Accepted:** AC5 and the Technical approach scope the duplicate rule to create, and a PATCH 409 would need new edit-form handling. It should be a follow-up ticket if users report duplicates, not part of this one. |
| A9 | Fixed. `e2e/tests/contacts.spec.ts` runs on the desktop and the 375 px mobile project, creates a sub with long values and asserts there is no horizontal overflow on the empty list, form, list and detail. |
| A10 | Still open for the PM (AC11 sign-off before S1-009). This doesn't block the merge. |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/contacts/mailto.ts:8` | `encodeURIComponent` on the domain also percent-encodes an internationalized domain (for example `bücher.de` → `b%C3%BCcher.de`). Most mail clients decode it, but some may not. Encode only the characters that matter for a mailto URI (`?`, `&`, `#`, `%`, `=`), or keep the domain raw when it has none of them. Low impact. |
| A2 | `frontend/src/features/contacts/ContactsPage.tsx:48-52` | When the debounced `navigate` lands after the user has typed another character, `filters.q` changes to the older text, `filters.q !== text.trim()` is true, and the box is reset to the older value, dropping the keystroke. The window is only one navigation, so this is rare. Tracking the last value this component wrote (a ref) and ignoring URL changes equal to it would remove the race. |
| A3 | `e2e/tests/contacts.spec.ts` | The e2e suite now makes 6 sign-ups per run (3 specs × 2 projects), or up to 12 with the CI retry, against `SIGN_UP_MAX_PER_IP = 10`. `make e2e` clears the `rl:local:*` keys first, but every further spec that signs up adds 2. Consider a shared signed-in fixture (storage state), or a higher limit in the e2e environment, before the suite grows. |
| A4 | Follow-up (platform) | Older modules' text inputs may still let NUL reach Postgres (round 1 note). Worth a small platform ticket that reuses `has_forbidden_characters`, perhaps moved to `app/core`, since the cursor guard is already there. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | Unchanged from round 1. |
| AC2 | yes | The B1 gap is closed: `test_contacts_api.py::test_validation` (11 new rows), `::test_invalid_characters_error_shape_and_nothing_saved`, `::test_multiline_fields_keep_line_breaks_and_tabs`, `::test_update_rejects_invalid_characters`, `::test_company_too_long_with_blank_name_reports_company_only`; FE A6 tests. |
| AC3 | yes | Plus `test_contacts_search.py::test_query_with_control_characters_is_422`, NUL and surrogate cursors in `::test_bad_cursor_is_422`, core `test_pagination.py`. |
| AC4 | yes | Unchanged. |
| AC5 | yes | Unchanged. The PATCH duplicate check is out of scope (A8 accepted). |
| AC6 | yes | Unchanged. |
| AC7 | yes | Unchanged. |
| AC8 | yes | Plus the interface control-character tests (all three functions) and `::test_system_get_or_create_unknown_or_deleted_org_is_not_found`. |
| AC9 | yes | Now browser-checked: `e2e/tests/contacts.spec.ts` (375 px mobile project, no horizontal overflow). |
| AC10 | yes | Unchanged. |
| AC11 | yes | Tests unchanged. PM confirmation still pending (round 1 A10). |
