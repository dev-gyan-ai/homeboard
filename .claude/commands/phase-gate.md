---
description: Check a roadmap phase's exit criteria with evidence, and report whether the phase can close.
argument-hint: <phase number, e.g. 0>
---

You are the orchestrator. Assess whether **Phase $ARGUMENTS** of `docs/constitution/roadmap.md` meets its exit criteria.

1. Read the phase's deliverables and exit-criteria checklist.
2. For each criterion, gather **evidence** yourself: run the relevant commands in Docker (tests, end-to-end, startup), check the tickets in `docs/tickets/` (all of the phase's tickets `done`?), check CI status and deployments where possible. Mark each criterion **MET** (with evidence), **NOT MET** (with the gap) or **CAN'T VERIFY** (and what the human should check by hand, e.g., Apple sign-in on staging).
3. Call `product-manager` to propose tickets for any NOT MET items (status `draft`).
4. Report to the human: a criteria table with evidence, open tickets, and a recommendation (close the phase / not yet).

Only the human decides to close the phase. If they do, tick the checkboxes in `roadmap.md` and record the date.
