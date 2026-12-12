# Review: S1-001, round 2

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/S1-001-sprint1-module-wiring-and-team-directory` @ `4eca91a` (round-1 fixes on top of `54e751d`), reviewed as `git show 4eca91a` plus the surrounding harness, audit and orgs code |
| Reviewed | 2026-12-12 |
| Checks run | Worktree `C:\Code\hb-wt\S1-001`, compose project `hb-s1001`. All in the `api` container: `ruff check .` clean; `ruff format --check .` 163 files formatted; `mypy app` clean (85 files); `mypy --explicit-package-bases -p tests.tenancy` clean (12 files); `pytest -q` → **707 passed, 1 skipped** (113 s; same empty action parametrization skip as round 1). B2 race test repeated **20 times → 20 passed, 0 failed** (round 1: 3 of 15 failed). **Mutation probe for B1:** a scratch copy of `backend/` (outside the repo, mounted read-only over `/srv/backend`) with only the new mixed-path block in `_api_by_id_isolation` disabled (`if id_header is None:` → `if False:`). `test_registry_sections.py -k "mixed or reverse"` → the four leak self-tests **fail** (`test_mixed_parent_idor_is_caught`, `test_mixed_parent_mutation_is_caught`, `test_mixed_parent_write_behind_a_404_is_caught`, `test_reverse_mix_is_caught`); the scoped-route test and the generator unit test pass, as they should. Frontend and migrations are unchanged in this commit (`git diff 54e751d 4eca91a -- frontend backend/migrations` is empty), so the round-1 web results stand. |

Scope: round 2 of a full review. I checked the B1, B2 and A1 fixes, the A3 and A4 docs, and the whole commit for new problems.

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `backend/app/modules/audit/service.py:42-71` (`users_seen_in_organization`) | The audit tie is safe **today**. I checked every `audit.record` call. Every row that carries an `organization_id` has `actor_user_id = ctx.user_id` (or, for `org.created`, the creating principal, who becomes Owner). `membership.removed` takes `metadata.user_id` from a membership loaded with `organization_id == ctx.organization_id` (`orgs/service.py:416-424`). Auth rows have no `organization_id`. So no request-supplied user id can reach a row this query trusts, and an org can't make another user's name resolvable. The guarantee depends on an unwritten invariant, though: org-scoped audit rows name only the acting member as `actor_user_id`, and only `orgs.remove_member` writes `membership.removed`. A later ticket could break it, for example with a client-portal or job audit row whose `actor_user_id` comes from a payload, or "acting on behalf of" a picked user. Suggest stating the invariant in the `audit.record` docstring and in `users_seen_in_organization`'s docstring. |
| A2 | `backend/tests/tenancy/harness.py:757-763` | The mixed loop checks only that **B's** row is unchanged. A reverse-mix mutation (B's `parent_id`, A's `id`) that answers 404 but has already re-parented or modified **A's own** row would pass. An example is a "move file to folder" action that writes A's file under B's folder before it notices. The 404 requirement already catches the 200 variant, and the write-then-404 variant is unlikely, so this is advisory. Optionally snapshot A's row too and require it unchanged after each mix. |
| A3 | `backend/app/modules/audit/service.py:56-66` | The fallback query filters by `organization_id` plus an OR on `actor_user_id` / JSON `metadata->>'user_id'`, so for large orgs it is an index range scan over the org's whole audit trail. It only runs for ids that aren't current members, and there are no callers yet. Watch it when S1-003/005/009 start resolving names on list pages (batch per page, as designed). |
| A4 | `docs/tickets/S1-001-…md`, Build notes "Review round 1 fixes" | Says "Nothing committed", but the fixes are in commit `4eca91a`. Cosmetic. |

Round-1 advisories A2 (audit `created_at` ordering), A5 (Radix import styles) and A6 (proof-test checklist) remain open as accepted follow-ups.

## Verification of round-1 findings
- **B1: fixed.**
  - `_api_by_id_isolation`, which serves get, update, delete and every `ApiAction` (`assert_api_action_isolation` delegates to it), keeps the original B-on-B negative case and the positive control unchanged. For non-`id_header` routes it now calls `_mixed_path_values`: every A/B combination of the path parameters whose values differ between the orgs, skipping the all-A and all-B cases.
  - Each mix must be a 404 with the `not_found` envelope and no echoed B identifiers (`_expect_not_found`, now with a `subject` label only), and B's row must be unchanged (`_require_unchanged`, which also flags deletion).
  - It works for any parameter names, including templates where the record id isn't a path parameter (`/p/{project_id}/t/{user_id}`). Single-parameter routes produce no mixes, so S0 behavior is identical.
  - The self-test routes are genuinely leaky. The tests themselves show A receiving B's row with B's `organization_id`, and B's row actually written. They fail with the check disabled (mutation probe above). Mounting them only on the isolation world's app keeps the route-coverage self-tests exact.
  - No existing assertion or message was weakened. The only change to existing code is the optional `subject` argument, which defaults to the old text.
  - Ordering: if a mix missed a required parameter, `_send(b)` raises `ValueError` first, so `_record_values` can't `KeyError` silently.
- **B2: fixed.** The test now rebuilds the chain from `from`/`to`. Exactly one row may start at `America/New_York` (a lost update gives two and fails), the second row's `from` equals the first's `to`, and its `to` is the stored zone. Run 20 out of 20 times in Docker.
- **A1 (deviation): sound.**
  - A name is returned only for a current member of `ctx.organization_id`, or for an id that this org's own audit trail names, as an actor or as a removed member.
  - Hard-deleted memberships make the audit tie necessary for AC9 and for the S1-003/005/009 history displays. The round-1 review suggested exactly this option.
  - Not forgeable today (see A1 above for the invariant to write down).
  - Layering is respected: orgs calls `audit.service` and doesn't read the audit model.
  - Tests cover another org's member, a user who acted only in another org, a member removed from another org (hidden here, visible there) and unknown ids.
  - `test_removed_member_not_listed` still passes.
- **A3, A4: done.** The pagination docstring and CONTRIBUTING state the cursor sort-bound rule and the `get_team_member` rule. S0-011's Build notes record the three-entry `vercel.json` header layout.

## Acceptance-criteria coverage
Unchanged from round 1 (all twelve ACs map to tests). The two caveats are now resolved:

| AC | Covered by test? | Notes |
|---|---|---|
| AC5 | yes | Mixed-parent IDOR now covered: `test_mixed_parent_idor_is_caught`, `test_mixed_parent_mutation_is_caught`, `test_mixed_parent_write_behind_a_404_is_caught`, `test_reverse_mix_is_caught`, `test_scoped_nested_route_passes_the_mixed_cases`, `test_mixed_path_values_cover_every_mix` |
| AC11 | yes | `test_concurrent_changes_serialize_and_audit_the_true_previous_zone` stable (20/20) |
| AC1-4, AC6-10, AC12 | yes | As in round 1 |
