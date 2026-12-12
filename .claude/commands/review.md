---
description: Run code-reviewer on the current branch's changes, with or without a ticket.
argument-hint: [ticket id, optional]
---

You are the orchestrator. Call the `code-reviewer` agent on the current branch's changes.

- If a ticket ID was given ($ARGUMENTS), brief it with: "Review ticket $ARGUMENTS on the current branch. Find the next review round number from existing files in `docs/reviews/`."
- If no ticket was given, brief it with: "Review the uncommitted and branch changes against `main`. Write the findings to `docs/reviews/adhoc-<YYYY-MM-DD>-review.md`."

Then show the human the verdict and the BLOCKING findings (file:line plus one line each), and ask whether to send them to the developers for fixing.
