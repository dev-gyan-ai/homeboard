# Review: chore-shared-validation (commit 85ce381), light review, round 1

Verdict: **APPROVE** (0 blocking, 3 advisory)

Verified: `pytest -q tests/core tests/contacts tests/projects tests/leads tests/files` gives 830 passed. `ruff check .` and `mypy app` are clean.

## Behaviour comparison
- Error codes and field paths are unchanged. Cursor failures raise `InvalidCursorError`, which is still a 422 `invalid_cursor`. Text failures keep their codes: `text_invalid` in leads and projects, and `invalid_characters` in contacts, which still uses its own wrapper over the shared predicate.
- Projects cursors are now stricter, as claimed. They need `+00:00` and a lower-case UUID. The server writes exactly that, because `encode_cursor` is given asyncpg's UTC datetimes and `UUID`s. Nothing the server writes is rejected.
- Leads UUIDs are now strict lower-case. This is the same as files and is safe. Leads estimated_value cursors keep the `-1` sentinel and now bind it as `Decimal("-1")`, the same type as before (`_NULL_VALUE_SENTINEL = Decimal("-1")`).
- Nothing crafted is newly accepted. Every parser uses an ASCII-only `fullmatch` regex and then converts inside a `try` that catches `ValueError` and `OverflowError`. One range changed: the leads created_at cursor used to reject years outside 1 to 9998, and now accepts 9999-12-31T23:59:59+00:00. That value is a valid Python datetime and a valid asyncpg and Postgres `timestamptz`, and the `+00:00` offset means no overflow on conversion. Year 0000 still fails `fromisoformat`. It is harmless.
- Bidi controls are still rejected in projects (`bidi=True` for fields and search). Contacts, leads and the cursor decoder never rejected bidi, and still don't. No bidi behaviour changed.
- `decode_cursor` still rejects control characters and lone surrogates while allowing tab, LF and CR.
- No remaining references to the removed `has_control_chars`, `_cursor_datetime` or the contacts `has_forbidden_characters`.

## Findings
1. ADVISORY: `cursor_int` in `app/core/pagination.py:149` has no caller in the codebase. It is covered by the new helper tests, but it is speculative API surface. Keep it only if a list needs it soon.
2. ADVISORY: The commit message says "no behaviour change", but the projects cursor tightening and the leads year-9999 acceptance are small changes. The first is stated in the task and the second isn't. Mention both in the PR description.
3. ADVISORY: `single_line()` and `multi_line()` are called at import time, so each annotated alias gets its own closure. That is fine. Contacts still has its own `invalid_characters` wrapper, so the text rules aren't fully unified. A later cleanup could pass `code="invalid_characters"` to the helper.

## Tests
`backend/tests/core/test_validation_helpers.py` (154 lines) covers the helpers directly. The existing per-module crafted-cursor and control-character tests still pass unchanged, so the 422-not-500 behaviour is preserved end to end.
