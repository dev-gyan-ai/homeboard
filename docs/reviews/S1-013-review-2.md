# Review: S1-013, round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S1-013-file-previews-and-photo-gallery` @ 53745ed (rebased onto `main` 9974f58) |
| Reviewed | 2026-12-12 |
| Checks run | `docker compose run --rm api pytest -q tests/files tests/tenancy`: **524 passed** (7 min; the only warning is the expected `DecompressionBombWarning` from the new B1 test). `docker compose run --rm web npx vitest run src/features/files`: **13 files, 142 passed**. I re-ran the round-1 container probe: a streamed 14000×14000 RGBA PNG (196 MP) through `make_derivatives` raised `MediaDecodeError("TooManyPixels")` in **0.015 s**, with peak RSS **29 MB both before and after**. In round 1 the same file decoded and peaked at 3.2 GB. With the limit monkeypatched to 100, a 121-pixel image (1.21×) is also rejected. |

## Round-1 findings
| # | Status | Evidence |
|---|---|---|
| B1 | **Closed** | `media_processing.py:92-93` checks `width * height > MAX_IMAGE_PIXELS` right after `Image.open`, before `_taken_on`, `draft`, `exif_transpose` and `_flatten`. `Image.open` reads only the header, so no pixel data is decoded. The probe above confirms a fast final failure at low memory. `MediaDecodeError` makes `process_media` mark the file `failed` with no retry. Test: `test_pixel_limit_is_hard_between_one_and_two_times` (1.44× image, fails if `draft` is reached). Above 2×, Pillow's own `DecompressionBombError` from `open` is still caught and mapped. |
| B2 | **Closed** | `service_media.py:146-148`: on entry, a row with `media_attempts >= MAX_ATTEMPTS` is marked `failed` and the job returns before any download. `media_attempts` is incremented and **committed** (`:149-153`) before the size check, download and decode, so an OOM kill or timeout still counts. `:184-189` handles any other `Exception`: it marks `failed` on the last attempt and re-raises on earlier ones so the queue retries. With `Upstash-Retries: 3` (`core/jobs.py:70`, 4 deliveries) and `MAX_ATTEMPTS = 3`, three crashing runs are followed by a fourth delivery that ends in `failed`. An unexpected error on the third run ends in `failed` immediately. Tests: `test_row_at_max_attempts_is_failed_without_download` and `test_unexpected_error_on_last_attempt_is_final` (attempts 1–2 re-raise and stay unfinished, attempt 3 gives `failed`/3). **Polling ends:** `polling.ts` returns `false` once no loaded item is `pending`, and every path now reaches `ready` or `failed`. |

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/files/service_media.py:146` | The give-up path relies on QStash delivering at least `MAX_ATTEMPTS + 1` times. That holds today (`Upstash-Retries: 3`). If either number changes, keep `Upstash-Retries >= MAX_ATTEMPTS`, or a third crash would again leave the row `pending`. A comment or a shared constant would make the coupling explicit. |
| A2 | `backend/app/modules/files/media_processing.py:90` | Setting `Image.MAX_IMAGE_PIXELS` still emits a `DecompressionBombWarning` for 1×–2× images before our check rejects them. This is harmless (it shows up as log noise only). Optional: raise `Image.MAX_IMAGE_PIXELS` or filter the warning, since the hard check now does the job. |
| A3–A6 | — | Round-1 A1–A4 still apply as recorded in the Build notes: per-page polling, confirming `FileOut` before the portals use it, the tech-stack wording for the pdfjs row (CTO), and sizing function memory for a 120 MP RGBA PNG (about 1.3 GB, CTO). None of them blocks this ticket. |

## New-issue scan of the fix diff
The fix commit touches only the two backend modules, three tests and the ticket. The new `except Exception` comes after the specific handlers, so classified errors are unchanged. It rolls back before `_mark_failed`, and `finally` still removes the temp file. `_mark_failed` filters by both `id` and `organization_id` and never overwrites `ready`. The entry check runs after the org-scoped `select`, so tenancy is unchanged (`test_job_filters_by_organization` passes). No new endpoints, migrations or dependencies.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | Round 1 was partial. Crash, timeout and unexpected-error paths now end in `failed` ("No preview"), and the pixel limit is hard (B1/B2 tests above). |
| AC2–AC12 | yes | Unchanged since round 1 (see `S1-013-review-1.md`). The files and tenancy suites pass. |
