# S6-014: Enforce plan limits and feature gates with friendly upgrade prompts

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M1 Self-serve onboarding and billing |
| Size | M |
| Dependencies | S6-011, S6-013, S6-009, S6-006, S1-008, S3 (lead conversion) |
| Branch | `ticket/S6-014-plan-limits-and-upgrade-prompts` |

---

## User story
As a **builder owner on the Starter plan**, I want **to be told clearly and kindly when I reach my plan's limit, with a one-click way to upgrade**, so that **I am never surprised or blocked without an explanation**.

## Context
MVP spec M1: Starter has 3 internal users and 5 active projects; Pro adds unlimited users and projects, online payments and sub access. Mission principle 4 and promise 5: no hidden limits, upgrade prompts are honest. This ticket adds small hooks into modules built by other tickets (projects, team invitations, sub access, Stripe Connect and invoice sending), so it is built after them. Limits are enforced on the server; the screens only explain. Clients and subs never count. Entitlements come from S6-011. Entitlement-sensitive: full review.

## Acceptance criteria
- [ ] AC1: Active-project limit: given a Starter organization with 5 active projects (status not Closed, not archived), when a user creates a sixth project (or converts a lead into a project, S3, or reopens a Closed project), then the request fails with a machine-readable "plan limit reached" error naming the limit, current usage and plan, and nothing is created; for an automatic conversion after a signed proposal, the proposal stays Signed and the conversion is marked failed until the plan is upgraded (then it can be retried), and the lead stays intact. Closing or archiving a project frees a slot immediately.
- [ ] AC2: Concurrency: with 4 of 5 used, two simultaneous creations result in exactly one success and one limit error.
- [ ] AC3: User limit: given a Starter organization with 3 internal users counting active members plus pending invitations (Owner, Project Manager, Field, Office), when the Owner invites a fourth or a pending invitation is accepted over the limit, then it is blocked with the same error; Clients and Subs never count.
- [ ] AC4: Feature gates on Starter: starting Stripe Connect onboarding (S6-006), sending sub access links (S6-009) and turning on online payment for newly sent invoices (S6-006) return the "plan feature not included" error naming Pro. Offline payments, invoices, the client portal and the already-active sub access are unaffected.
- [ ] AC5: Fairness on downgrade or lapse: existing data above a limit is never deleted or hidden, and users can still view, edit and close existing items; only new creation is blocked. An invoice that was sent while online payments were included stays payable by the client afterwards; existing sub sessions keep working but new links cannot be sent.
- [ ] AC6: Trial and Pro and Scale: a trialing, Pro or Scale organization is never blocked by these rules (a test per plan state).
- [ ] AC7: Friendly prompt: each blocked action shows a dialog in plain words, for example "Your Starter plan includes 5 active projects. Upgrade to Pro for unlimited projects", with the current usage; the Owner sees an "Upgrade" button that goes to the plan screen (S6-012); other roles see "Ask your account owner to upgrade" with no button. Disabled buttons also carry a reason, not just grey. Prompts never block the page itself.
- [ ] AC8: Usage is visible before the wall: the project list and the Team screen show "4 of 5 active projects" and "2 of 3 users" on Starter, and a gentle notice at 80 % of the limit.
- [ ] AC9: Limits count only the organization's own rows (two-organization test); counting excludes archived projects and revoked invitations; usage numbers are consistent with Billing (S6-012 AC11).
- [ ] AC10: Permissions: the error and prompt reveal only plan facts, never another organization's data; Field, Client and Sub never see billing prompts that require billing permissions (they see "Ask your account owner").
- [ ] AC11: Mobile: the prompt dialog and usage hints are usable at 375 px with 44 px targets.
- [ ] AC12: A test lists every route that creates a project, invites a member, sends a sub link or starts Connect, and fails if one of them skips the check (so a future route cannot bypass limits).

## Out of scope
- Storage quotas, per-seat billing, soft overage, admin override, grace periods, limits on leads, contacts, estimates or invoices.

## Dependencies
- **Depends on:** S6-011 (entitlements), S6-013 (invitations), S6-009 (sub links), S6-006 (Connect and Pay), S1-008 (projects), S3 lead to project conversion; S6-012 for the upgrade destination (soft).
- **Blocks:** S6-017 (the full loop and plans spec must pass with limits on).
- **Can be built in parallel with:** S6-007, S6-010, S6-015 (different files). Build after the tickets it hooks into.

---

## Technical approach
*(cto-architect)*

The hooks already exist: S6-006 (`start_onboarding`) and S6-009 (`send_access_link`) call `billing.entitlements.require_feature`; S6-013 (invite, accept) calls `check_limit`; S6-003 stores `online_payments_allowed = has_feature(ONLINE_PAYMENTS)` at send (S6-011 body). This ticket fills `require_feature` and `check_limit` (S6-001 no-op stubs), adds the project hook, the usage endpoint and the prompts. Owns those two functions in `billing/entitlements.py`, `billing/usage/router.py` and extensions to `usage/{schemas,service}.py`, the limit hook in `projects/service.py` (`create_project`, `change_status`) and S3-012's `projects` conversion function (`system_create_project_for_lead`), FE `features/billing/{usage,prompts}/**`, the S6-001 stubs `ProjectUsageHintSlot.tsx`, `TeamUsageHintSlot.tsx`, the `globalErrors.ts` additions, section `billing_usage.py`, `tests/billing/test_limit_route_coverage.py`. Full review, opus. Wave 4 (after S6-006, S6-009, S6-011, S6-013).

### Data / migrations
None.

### Backend
**Errors** (`billing/errors.py`, new): `PlanLimitError` (403, code `plan_limit_reached`, `details {limit, used, max, plan, upgrade_plan: "pro"}`), `PlanFeatureError` (403, code `plan_feature_not_included`, `details {feature, plan, required_plan: "pro"}`). Both subclass the S0-004 `PermissionDeniedError` envelope; messages in plain words ("Your Starter plan includes 5 active projects. Upgrade to Pro for unlimited projects.").

**`billing/entitlements.py`:**
```python
async def require_feature(db, *, organization_id, feature: Feature) -> None
    # ents = system_get_entitlements(...); feature not in ents.features -> PlanFeatureError (trial = Pro, so never in trial)
async def check_limit(db, *, organization_id, limit: Limit, adding: int = 1) -> None
    # ents.limits[limit] is None -> return (trial, Pro, Scale; AC6)
    # SELECT pg_advisory_xact_lock(hashtextextended('plan_limit:' || :limit || ':' || :org, 0))   (held to commit: serializes concurrent creators, AC2)
    # used = usage.service.system_count(db, organization_id=…, limit=limit); used + adding > max -> PlanLimitError
```
**Counts (`billing/usage/service.py`):** `system_count(…, ACTIVE_PROJECTS)` = `projects.system_count_active_projects` (status not closed, not archived or deleted; AC1, AC9); `system_count(…, INTERNAL_USERS)` = `orgs.system_count_internal_members` (owner, PM, office, field) + `orgs.invitations.service.system_count_pending` (pending, not expired, not revoked). Clients and subs never count (AC3). The same function feeds S6-012's Billing page (AC9 consistency).

**Hooks (`adding` values):**
| Action | Call |
|---|---|
| `projects.service.create_project` | `check_limit(ACTIVE_PROJECTS, adding=1)` before insert, same transaction |
| `projects` `system_create_project_for_lead` (S3-012 manual and S3-013 automatic conversion) | `check_limit(ACTIVE_PROJECTS, adding=1)`; on error the conversion transaction rolls back, so the lead stays unconverted (AC1) |
| `projects.service.change_status` from closed to any active status | `check_limit(ACTIVE_PROJECTS, adding=1)`; closing frees a slot at once |
| `orgs.invitations.invite` (new email) / re-invite of a pending one | `check_limit(INTERNAL_USERS, adding=1)` / `adding=0` |
| `orgs.invitations.accept` | `check_limit(INTERNAL_USERS, adding=0)` (the pending invitation is already counted, so this blocks only when the org is over the limit, e.g. after a downgrade) |
| `payments.connect.start_onboarding`, `sub_portal.access.send_access_link` | `require_feature(ONLINE_PAYMENTS)` / `require_feature(SUB_ACCESS)` |
| `invoices.delivery.send_invoice` | not blocked; `online_payments_allowed` is false on Starter, so the portal shows "Contact your builder to pay" (AC4 "turning on online payment for newly sent invoices") |

Fairness (AC5): nothing filters reads, edits or closes by plan; checkout honours the invoice's stored `online_payments_allowed`, not the current plan; sub routes never check the plan, so existing sessions keep working.

**Endpoint:** `GET /api/v1/billing/usage` -> `UsageOut{plan, state, internal_users: {used, max | null, near_limit}, active_projects: {used, max | null, near_limit}}` (`near_limit` when `max` and `used >= ceil(0.8 * max)`), permission `app.access` (counts only; no names).

### Frontend
- `prompts/UpgradeDialog.tsx`, opened from `globalErrors.ts` for `plan_limit_reached` and `plan_feature_not_included` (text built from `details`, e.g. "Your Starter plan includes 5 active projects (5 used). Upgrade to Pro for unlimited projects."). Owner (`billing.manage`): "Upgrade" to `/settings/billing`; others: "Ask your account owner to upgrade", no button. Dismissible; never blocks the page (AC7, AC10).
- `usage/useUsage.ts` (`GET /billing/usage`, key `["org", orgId, "billing", "usage"]`, invalidated after project create, close, reopen, invite, revoke).
- `ProjectUsageHintSlot.tsx` (projects list) and `TeamUsageHintSlot.tsx` (Team screen): "4 of 5 active projects", "2 of 3 users" on Starter only; at 80 % a gentle notice "You're close to your plan's limit" (AC8).
- `usage/LimitReason.tsx`: used by the "New project", "Convert to project", "Invite", "Send access link" and "Set up online payments" buttons to disable them with a visible reason ("Starter includes 5 active projects" / "Included in Pro") when the server says the limit is reached or the feature is absent (via `billing/state.features` and `usage`). The server check remains the authority.
- 375 px, 44 px targets (AC11).

### Security and tenancy
- Counts and locks are keyed by the caller's organization only (two-organization test); errors carry only the caller's plan facts (AC9, AC10).
- Checks run in services, not routers, so every route to the same service is covered; the advisory lock makes check-then-insert atomic per organization and limit.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/billing/test_project_limit.py` (6th create 403 with details; lead conversion 403 and lead unchanged; reopen Closed 403; close frees a slot; S3-013 automatic conversion leaves the proposal Signed with `post_sign_status=failed`) |
| AC2 | `::test_concurrent_creates_one_succeeds` (two sessions, `asyncio.gather`, 4 of 5 used) |
| AC3 | `test_user_limit.py` (4th invite 403; members + pending counted; accept over limit 403; clients and subs not counted; revoked not counted) |
| AC4 | `test_feature_gates.py` (Starter: Connect onboarding and sub link 403 `plan_feature_not_included`; invoice sent with `online_payments_allowed=false`; offline payments, portal unaffected) |
| AC5 | `test_downgrade_fairness.py` (over-limit data readable, editable, closable; earlier invoice still gets a checkout; existing sub session works; new link 403) |
| AC6 | `test_entitlement_states.py` (trialing, Pro, Scale never blocked) |
| AC7, AC10, AC11 | FE `UpgradeDialog.test.tsx` (Owner button vs others text, 375 px), `LimitReason.test.tsx` |
| AC8 | FE `ProjectUsageHintSlot.test.tsx`, `TeamUsageHintSlot.test.tsx` (Starter only, 80 % notice) |
| AC9 | `test_usage.py` (two orgs; archived projects and revoked invitations excluded; equals the Billing overview numbers); section `billing_usage.py` (`ScopedRoute` `GET /billing/usage` with proof) |
| AC12 | `test_limit_route_coverage.py`: a reviewed table of every route that creates a project, converts a lead, reopens a project, invites or accepts a member, sends a sub link or starts Connect, each called as a Starter org at the limit expecting the plan error; plus an OpenAPI walk that fails on any unsafe route matching `/projects`, `/leads/{…}/convert`, `/team/invitations`, `/team-invitations/accept`, `/access/send`, `/connect/onboarding-link` that is missing from the table; plus a grep test that `Project(` is constructed only in the projects service helper that runs the check |

### Risks / open questions
1. **Automatic conversion on signing (S3-013) at the Starter limit:** the proposal stays Signed and the job marks `post_sign_status = failed` (the S3 alert tells the Owner/PM). QStash retries are harmless but pointless. Recommendation for product-manager: accept; after upgrading, the existing "Convert" button completes it.
2. A Starter org that downgraded with 6 active projects cannot reopen a seventh but keeps all six (by design).

### Work split and order
1. backend-dev (opus): errors, `require_feature`, `check_limit`, usage endpoint, project hooks, tests.
2. frontend-dev: dialog, usage hook and hints, button reasons, tests.
3. Wave 4, parallel with S6-007 and S6-016 (disjoint files).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
