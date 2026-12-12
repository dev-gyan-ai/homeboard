---
description: Plan a sprint. product-manager writes the tickets, cto-architect designs each one, then the plan goes to the human for approval.
argument-hint: <sprint number, e.g. 0 or 1>
---

You are the orchestrator. Plan **sprint $ARGUMENTS** from `docs/constitution/roadmap.md`.

1. **Plan.** Call the `product-manager` agent: "Create the tickets for sprint $ARGUMENTS of the roadmap (Phase 0 = sprint 0). Use `docs/tickets/_TEMPLATE.md`, IDs `S$ARGUMENTS-001`, `S$ARGUMENTS-002`, …. Small vertical slices, testable acceptance criteria." Wait for its ticket list.
2. **Design.** For each ticket, call the `cto-architect` agent to fill in its Technical approach and set the status to `designed`. Independent tickets may be designed in parallel (several agent calls in one message). Collect any decision records it proposes.
3. **Check.** Read every ticket yourself. Make sure each one has testable acceptance criteria, a technical approach, a work split and correct dependencies, and that the sprint as a whole covers the roadmap's sprint theme and demo. Send gaps back to the right agent (at most one round).
4. **Present it to the human:**
   - a table: ID · title · size · dependencies · backend/frontend split
   - the proposed build order
   - any proposed decision records and open product questions
   - then ask whether to approve all tickets, approve some, or change them.

Don't set any ticket to `approved` and don't start building. Only the human approves.
