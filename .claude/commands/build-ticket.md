---
description: Build one approved ticket end to end. Developers implement, tests run in Docker, code-reviewer reviews, fixes loop, then a PR is prepared.
argument-hint: <ticket id, e.g. S1-003>
---

You are the orchestrator. Build ticket **$ARGUMENTS** (`docs/tickets/$ARGUMENTS-*.md`).

## 0. Pre-flight
- Read the ticket. Its status must be `approved`; if not, stop and tell the human.
- Check that its dependency tickets are `done`. If they aren't, stop and report.
- Make sure the working tree is clean, then create the branch `ticket/$ARGUMENTS-<slug>` from `main`.

## 1. Build
- Follow the ticket's **work split** and order:
  - backend work → call `backend-dev` with: "Implement the backend part of ticket $ARGUMENTS as designed. Run all backend checks in Docker until green. Update Build notes and Test evidence."
  - frontend work → after the backend is done (so the API client can be regenerated), call `frontend-dev` with the same kind of brief.
  - If the ticket is only backend or only frontend, call just that agent.
- Read each agent's report. If an agent reports an API gap or a design problem, decide whether it's small (send it back to the developer) or architectural (call `cto-architect`, or escalate to the human).

## 2. Verify (yourself, don't take the agents' word for it)
Run in Docker: backend lint, types and tests; frontend lint, types and tests (see CLAUDE.md). Every acceptance criterion must map to a test listed in Test evidence. If anything fails, send it back to the responsible developer.

## 3. Review
Set the ticket status to `in-review`, then call `code-reviewer`: "Review ticket $ARGUMENTS on the current branch (round 1)."

## 4. Fix loop (at most 2 rounds)
- On **CHANGES REQUESTED**: send each BLOCKING finding to the developer who owns that file, re-verify (step 2), then ask `code-reviewer` for the next round.
- After 2 rounds with blocking findings still open, stop and escalate to the human with the review files.
- ADVISORY findings: list them for the human; don't loop on them.

## 5. Ship
- On **APPROVE**: commit with a Conventional Commit message that mentions $ARGUMENTS, and update the ticket status to `done` (pending merge).
- Ask the human before pushing or opening the PR. When approved, push the branch and open the PR, with the ticket's acceptance criteria and test evidence in the description.
- Summarize: what was built, test counts, review verdict, advisory findings, and the PR link.
