# <ID>: <Title>

| Field | Value |
|---|---|
| Status | draft · designed · approved · in-progress · in-review · done · blocked |
| Sprint / Phase | |
| MVP module | e.g., M2 Leads |
| Size | S · M · L |
| Dependencies | ticket IDs, or "none" |
| Branch | `ticket/<ID>-<slug>` |

---

## User story
*(product-manager)*
As a **<role>**, I want **<capability>**, so that **<benefit>**.

## Context
*(product-manager)* Why this matters and links to the MVP spec / roadmap.

## Acceptance criteria
*(product-manager)* Each one is testable.
- [ ] AC1: Given … when … then …
- [ ] AC2: Permissions: … can / … cannot
- [ ] AC3: Tenancy: another organization cannot see or change it
- [ ] AC4: Mobile (field workflows): usable at 375 px
- [ ] AC5: Edge cases: empty state, validation, …

## Out of scope
*(product-manager)*

---

## Technical approach
*(cto-architect)*
**Data / migrations:**
**Backend (module, services, endpoints, permissions, jobs):**
**Frontend (routes, screens, components, API calls):**
**Security and tenancy:**
**Tests to write (mapped to ACs):**
**Risks / open questions:**
**Work split and order:** 1) backend-dev: … 2) frontend-dev: …

---

## Build notes
*(backend-dev / frontend-dev)* Files changed, decisions, **Deviations** from the design and why.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*
| AC | Test(s) | Result |
|---|---|---|
| AC1 | `backend/tests/...::test_...` | pass |

Commands run and pass counts:

---

## Review
*(code-reviewer)* Round · verdict (APPROVE / CHANGES REQUESTED) · link to `docs/reviews/<ID>-review-<n>.md`
