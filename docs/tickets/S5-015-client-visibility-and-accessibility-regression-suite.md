# S5-015: Client-visibility and accessibility regression suite for the portal

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M13 Client portal (cross-cutting) |
| Size | M |
| Dependencies | S5-008, S5-009, S5-010, S5-011, S5-012, S5-013 |
| Branch | `ticket/S5-015-client-visibility-and-accessibility-regression-suite` |

---

## User story
As a **builder owner**, I want **proof that my clients can never see my budget, costs, margins or internal notes, and that the portal works for everyone**, so that **I can trust the portal with real jobs and real homeowners**.

## Context
Roadmap Phase 1 exit criterion: "The client portal shows only items the builder chose to share; the budget is never visible to clients." Mission principle 5 and CLAUDE.md rule 7. Each portal ticket already tests its own routes with the S5-001 helper; this ticket is the **whole-portal safety net**: it exercises **every** portal route together against one richly seeded project with sentinel values in every internal field, and adds the accessibility pass (spec §8: WCAG 2.1 AA for portals). It writes tests, not features; any leak it finds is fixed in the owning module (in this ticket's PR, with the finding recorded). Full review (client visibility), opus.

## Acceptance criteria
- [ ] AC1: Given a seeded project that has: a budget with original, change-order and actual amounts, cost entries with vendors and receipts, change orders in every status with cost, markup, internal notes, internal attachments and approval options, schedule items shared and not shared, daily logs shared and not shared with photos, files and folders shared and not shared, internal and client comments, a contract value, and a second client and a second organization with the same shape, when the test signs in as a linked client and calls **every** route in the portal route registry, then `assert_client_safe` passes for each response (no forbidden keys, no sentinel strings, in bodies, error messages or headers).
- [ ] AC2: Given the route registry, then the test fails if any route under the portal prefix is missing from the sweep, and also fails if any non-portal route that returns budget, cost, contract value or margin data accepts a client session (the client gets 403 or 404 on every builder route; a generated list of all builder routes is called with the client's session).
- [ ] AC3: Given the same client, then the client cannot obtain a shared item of another project they are not linked to, another client's decline reason, another organization's data, or an unshared item by id guessing (404 in every case, never a 403 that reveals existence); signed file links for unshared files are refused.
- [ ] AC4: Given the emails and PDFs a client receives (invitation, change-order notice, decision confirmation, signed PDF), then a text scan finds no sentinel, cost, markup, margin or internal-note content.
- [ ] AC5: Given sharing flags, when the builder turns a schedule item, log, file or comment from shared to not shared, then the next client call no longer returns it, and when turned back on it returns (no caching of old visibility; test with the real service and the HTTP route).
- [ ] AC6: Given the Field, Sub and Client roles, then every financial route (change orders, budget, cost entries, report and exports, dashboard financial cards) returns 403 for each of them (a table-driven test over the registry), except the explicitly listed client routes of the portal change-order module for Clients.
- [ ] AC7: Given automated accessibility checks (axe or equivalent, in the Playwright or component test layer), then every portal screen (sign-in, picker, Overview, Schedule, Updates, Files, Change orders list and detail, signing dialog, Messages, Invoices placeholder, account) at 375 px and at 1280 px reports zero serious or critical violations for color contrast, labels, names, headings, focus order and landmarks.
- [ ] AC8: Given keyboard-only use, then a scripted test completes sign-in via magic link, opens a change order, and approves it with a typed signature without a mouse, with visible focus at each step and no keyboard trap in dialogs; zoom to 200 % and 320 px reflow produce no loss of content or horizontal scroll.
- [ ] AC9: Given the client-safe helper itself, then its own self-test (from S5-001) runs in the same suite and fails the build if the forbidden-keys list is emptied.
- [ ] AC10: The suite runs in CI as part of the normal backend test command and the Playwright accessibility job, takes under 3 minutes, and a failure names the route and the leaked key.

## Out of scope
- New product behavior; manual screen reader testing on real devices (done by hand in the phase gate); penetration testing; the sub portal (S6).

## Dependencies
- **Depends on:** all portal tickets (S5-002, S5-008, S5-009, S5-010, S5-011), S5-012 (approval emails and PDFs exist, effects), S5-013 (budget and report data), S5-001 (helper and registry).
- **Blocks:** S5-016.
- **Can be built in parallel with:** S5-014 (it only adds tests). Start once the portal tickets are merged; the budget and change-order sweeps can be added incrementally.

---

## Technical approach
*(cto-architect)*

Tests only (plus fixes in owning modules if a leak is found, recorded in Build notes). Owns: `backend/tests/client_visibility/test_*.py` (the sweep files below), `e2e/tests/portal-a11y/**`, `e2e/helpers/portalSeed.ts` (reuses S3-014's `e2e/helpers/{a11y,mailpit,signature}.ts`). Uses the S5-001 kit: `client_world` (seeders from every ticket already put sentinels into each internal field), `assert_client_safe`, `assert_text_client_safe`, the `PORTAL_ROUTES` registry. Accessibility tooling per the S3 record **DR-0010** (`@axe-core/playwright`, `vitest-axe`; proposed with Sprint 3).

### Backend sweeps (`backend/tests/client_visibility/`)
- **`test_portal_route_walk.py` (AC1, AC10):** collects every `PortalRoute` from all tenancy sections; for each, builds the path with `client_world.path_params(route)` (ids for the client's own project and for one record of each kind: a pending, approved and declined change order, a shared file and folder, a shared log and photo, a client message, a client-visible attachment), body from `sweep_body(world)` for POST/PATCH (approve uses a fresh pending change order per run so it really approves and the after-effects are swept too); calls it with the signed-in client and runs `assert_client_safe(response)` on the body, error envelope and headers. Parametrized by route id, so a failure names the route and the leaked JSON path (helper message). After the approve call, the walk repeats the GET routes (contract value and budget now changed; seeders' sentinel values still absent).
- **`test_portal_registry_complete.py` (AC2):** every app route under `/api/v1/portal/` or `/api/v1/public/portal/` is in `PORTAL_ROUTES` or `PORTAL_UNAUTHENTICATED_ROUTES` (re-asserts S5-001's coverage test inside this suite) and every `PORTAL_ROUTES` entry was exercised by the walk (a session-scoped set records visited routes).
- **`test_builder_routes_refuse_client.py` (AC2, AC6):** generates the list of all `/api/v1/` routes not under `/portal` and not in the public/auth allowlist (`/auth/*`, `/me`, `/portal/me`, `/public/*`, `/health`); calls each with the client's session, the client's own organization id header and real path ids of the client's own project and records (worst case for leaks); asserts status in {403, 404} and `assert_client_safe` on the body. Table-driven over the registry; Sub uses a `sub`-role membership created with S0-007 `system_add_member(role=sub)` (defense in depth; real subs use DR-0026 contact sessions, whose cookie builder routes never read) and Field a field member: every route tagged `change_orders`, `budget` or `dashboard` financial (collected from the route table by tag and path, not a hand list) returns 403 for Field, Sub and Client, except the change-order portal routes for Client (AC6).
- **`test_id_guessing.py` (AC3):** as client C1 of project P: P2 (same org, not linked) routes 404; other org's same-shaped project 404; unshared item/log/file/folder/attachment ids under P's portal routes 404; another client's decline reason not returned (C2 declined → C1's detail has `reason=None`); file and photo link routes for unshared files 404; every 404 body equals the generic not-found body (byte comparison minus the request id), so status and body never reveal existence.
- **`test_client_documents.py` (AC4):** renders through the real code paths and captures the outbox: invitation (S5-002), change-order sent and withdrawn (S5-007), approval confirmation (S5-011); the signed PDF HTML from S5-011's `pdf.py` render function (before PDF conversion) and, if `pypdf` is already a test dependency from S3, the PDF text too; `assert_text_client_safe` on each.
- **`test_visibility_toggles.py` (AC5):** for schedule item, daily log, file (and parent folder), and comment: shared → visible through the portal HTTP route; builder flips the flag through the builder HTTP route → next portal call omits it; flip back → present again. No caching layer exists; the test proves it.
- **`test_helper_guard.py` (AC9):** imports the S5-001 self-tests and asserts `len(FORBIDDEN_KEY_PATTERNS) >= 20` and that each must-have key (`unit_cost`, `markup_pct`, `total_cost`, `internal_notes`, `contract_value`, `margin_pct`, `budget`, `actual`, `vendor_name`, `storage_key`, `decision_ip`) matches a pattern, so emptying the list fails the build.
- Runtime (AC10): one `client_world` per module (fixture scope `module` with transaction rollback per test where possible); target < 3 min with the normal `pytest` command; marked `client_visibility` for selective runs.

### Accessibility suite (`e2e/tests/portal-a11y/`, Playwright, DR-0010)
- Seed: `e2e/helpers/portalSeed.ts` calls the S5-016 local-only seed endpoint (`POST /api/v1/dev/e2e/sprint5-seed`, owned by S5-016; if this ticket lands first it adds the endpoint and S5-016 extends it), which returns the org slug, project id, change-order ids and a ready portal sign-in URL for the client.
- `portal-screens.a11y.spec.ts` (AC7): for each screen (sign-in, picker, Overview, Schedule agenda and month, Updates and photo viewer, Files root and folder, Change orders list and detail, approve dialog, decline dialog, Messages, Invoices placeholder, account) at viewports 375x812 and 1280x800: `new AxeBuilder({ page }).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze()`; fail on `impact in ("serious","critical")`, using the S3-014 helper `e2e/helpers/a11y.ts` (not edited; a small local formatter if it lacks one).
- `keyboard-approve.spec.ts` (AC8): opens the magic link, then keyboard only (`Tab`, `Enter`, `Space`): Continue, navigate to the change order, open Approve, type the name, choose the typed signature, tick consent, Sign; asserts a visible focus indicator on each focused element (computed outline/box-shadow non-empty) and that `Tab` cycles inside dialogs and `Esc` returns focus to the opener.
- `reflow.spec.ts` (AC8): viewport 320 px width and CSS zoom 200 % at 1280 px on each screen: `document.documentElement.scrollWidth <= clientWidth + 1` and key text visible.
- CI: runs in the existing Playwright profile; the axe job is part of the e2e workflow (AC10).

### Security and tenancy
The suite signs in through real sessions (S5-001 factory), never bypasses dependencies, and uses a second organization and a second client for cross-access checks.

### Tests to write (mapping)
| AC | Test |
|---|---|
| AC1 | `test_portal_route_walk.py` |
| AC2 | `test_portal_registry_complete.py`, `test_builder_routes_refuse_client.py` |
| AC3 | `test_id_guessing.py` |
| AC4 | `test_client_documents.py` |
| AC5 | `test_visibility_toggles.py` |
| AC6 | `test_builder_routes_refuse_client.py::test_financial_routes_403_for_field_sub_client` |
| AC7 | `e2e/tests/portal-a11y/portal-screens.a11y.spec.ts` |
| AC8 | `keyboard-approve.spec.ts`, `reflow.spec.ts` |
| AC9 | `test_helper_guard.py` + S5-001 self-tests |
| AC10 | CI timing recorded in Test evidence |

### Risks / open questions
1. Leaks found here are fixed in the owning module inside this PR (Context); if a fix is large, the orchestrator opens a follow-up and this ticket stays `in-review`.
2. The axe dependencies come from DR-0010 (S3). If the human rejects DR-0010, the accessibility ACs here (AC7) are checked manually and recorded in Test evidence, as DR-0010's "if rejected" clause says; the keyboard and reflow specs (AC8) need no new dependency.
3. Builder route walk with real ids may hit routes needing bodies; the walker sends `{}` (validation runs after the dependency, so 403 still comes first). Confirmed by S5-001's `get_tenant_context` hardening.

### Work split and order
1. backend-dev (opus): backend sweeps. 2. frontend-dev (opus): Playwright a11y specs and support files.
**After:** S5-002, S5-008 to S5-013. **Parallel with:** S5-014.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
