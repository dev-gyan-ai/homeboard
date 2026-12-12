# Phase 0 gate report (2026-12-12, main at 8a96711)

| Exit criterion | Status | Evidence |
|---|---|---|
| A new developer runs the app locally within 30 minutes, with only Docker installed | MET | The CI `setup-stack` job builds the whole compose stack from a clean runner. Green CI runs take 2.5–4 minutes; the cold run 49006799528 took 2m57s, not counting e2e. Locally, `docker compose build && up -d` and then `alembic upgrade head` (head 8a94a792477f) succeed. All four tickets that make up the stack (S0-002 to S0-005) are `done`. To confirm it by hand: a fresh clone on a second machine, following the README. |
| A merged pull request deploys to production automatically, and preview URLs work | DEFERRED | S0-011 was deferred by the human to after Sprint 1. S0-001 AC2–AC7 and AC10–AC12 (the accounts) stay with it. |
| Sign-up works with Google and email (on staging), and a user can create an organization | MET locally; staging DEFERRED | The S0-008 Google sign-in (mock OIDC) and the S0-006 email sign-up are both merged. In a browser check at 375 px: mock Google sign-in, then onboarding, then a created company. Magic link via Mailpit worked too. The staging part is deferred with S0-011. |
| A tenant-isolation test fails the build if one organization can read another's data | MET | The S0-010 harness runs as the `tenant-isolation` CI job. Throwaway PR #9 (run 49007617855) proved that a deliberate leak fails the build. |

**Test evidence on main 8a96711 (Docker):** backend pytest 646 passed. Frontend 236 passed in 28 files. CI run 49021859412 on main passed all 7 jobs, including e2e and secrets-scan. A local `make e2e` didn't run, because the host bash has no `make`, so the CI e2e job is the evidence.

**Tickets:**
- `done`: S0-002 to S0-007, S0-009, S0-010.
- S0-008: merged in #13. The status change to `done` is in docs PR #14.
- S0-011: approved and deferred.
- S0-001: approved, with human account tasks still open (AC2–AC7, AC10–AC13), all tied to S0-011.

**Follow-up note on S0-001 AC11 (branch protection):** this needs GitHub Pro or Team on the private repo, which is a human decision.

**NOT MET items:** none, so no new tickets.

**Recommendation:** close Phase 0 for local development, with the deploy and staging criteria carried by S0-011, which is deferred to after Sprint 1. The human decides. If they close it, tick criteria 1 and 4 in roadmap.md, along with the local part of criterion 3, and record the date.
