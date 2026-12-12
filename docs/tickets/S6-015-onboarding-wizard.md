# S6-015: Onboarding wizard: business type, starter templates, invite teammates

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M1 Self-serve onboarding and billing |
| Size | M |
| Dependencies | S6-011, S6-013, S2 (seed packs), S3 (proposal boilerplate), S4 (schedule template seed) |
| Branch | `ticket/S6-015-onboarding-wizard` |

---

## User story
As a **new builder owner**, I want **to say what kind of builder I am and have my cost codes, catalog, estimate, schedule and proposal templates ready, then invite my team**, so that **I can run a real job on day one without setup work**.

## Context
MVP spec M1 acceptance: "a new user reaches the dashboard with seeded templates in under 3 minutes"; roadmap Phase 1 exit criterion; mission promise 1 (start in minutes, ready-made templates) and principle 7 (time-to-value). S0-007 creates the organization from a company name only and sends the Owner to the dashboard; this wizard sits between those. Interfaces assumed (the architect reconciles names): S2 provides an onboarding seed-pack apply-to-organization service by business type (cost codes, catalog items, an estimate template); S4 provides a schedule template seed per business type; S3 provides proposal boilerplate (intro, scope, exclusions, terms, payment schedule) as saved proposal templates; each is idempotent and reports counts. Teammate invites use S6-013.

## Acceptance criteria
- [ ] AC1: Given a newly created organization, when its Owner first lands in the app, then they are taken to the wizard (not the dashboard) with a progress indicator of 3 steps and a visible "Skip for now" that goes to the dashboard; non-Owner members never see the wizard.
- [ ] AC2: Step 1, business type: choose Home builder, Remodeler or Specialty contractor (required to continue), plus optional default markup percent and sales tax rate (0 to 100, up to 2 decimals) that become the organization's estimate defaults when S2 has them; logo and address are not asked (settings later). The choice is stored on the organization.
- [ ] AC3: Step 2, templates: pressing "Set up my templates" applies, for the chosen type, the S2 seed pack (cost codes, catalog, estimate template), the S4 schedule template and the S3 proposal boilerplate, with a progress state, then shows a summary with counts (for example "Cost codes: N, Catalog items: N, Estimate template: 1, Schedule template: 1, Proposal template: 1") and the dashboard (and Estimates and Schedule templates screens) then show them.
- [ ] AC4: Speed: applying all packs completes in under 15 seconds in the test environment without blocking the request beyond limits (slow parts run as queued work with progress shown), so the whole wizard can be finished well inside the 3-minute target.
- [ ] AC5: Idempotency and recovery: pressing the button twice, reloading mid-way, or re-running the wizard later never creates duplicates; each pack applies atomically (all or nothing); if one pack fails, the others stay applied, the summary says which one failed with a "Try again" button, and the user can still continue.
- [ ] AC6: Step 3, invite teammates: add up to 5 emails with roles (S6-013) in one screen, optional; invalid emails show inline errors; sending creates invitations exactly as S6-013 does, and plan limits apply (S6-014). "Skip" finishes the wizard.
- [ ] AC7: Resumable: leaving and coming back returns the Owner to the first unfinished step; once finished or skipped the wizard does not reappear but remains reachable from Settings ("Starter templates") where re-applying adds only what is missing and changing the business type later is not supported in this sprint.
- [ ] AC8: Existing organizations (before this ticket) never see the wizard automatically.
- [ ] AC9: Permissions: only the Owner can run it (`org.manage`); other roles get 403; applying templates is audited (who, business type, counts); the other organization's data is untouched (two-organization test: applying for A never writes to B).
- [ ] AC10: Tenancy: all seeded rows belong to the organization; registered where S2/S3/S4 tables require isolation tests, plus a wizard-progress record with its own isolation test.
- [ ] AC11: Mobile: all three steps are usable at 375 px, one-handed, 44 px targets, with the primary action always reachable.
- [ ] AC12: A measurable check exists (an end-to-end spec, S6-017) proving that from sign-up submit to the dashboard showing seeded templates takes under 180 seconds of scripted time.

## Out of scope
- Logo, brand colors, address and company settings (settings and S5 branding), importing existing data (Phase 4), tours and checklists (Phase 3), changing business type and re-seeding a different type, custom packs.

## Dependencies
- **Depends on:** S6-011 (organization trial state), S6-013 (invites), S2 seed packs and apply service, S3 proposal boilerplate, S4 schedule template seed.
- **Blocks:** S6-017.
- **Can be built in parallel with:** S6-004, S6-007, S6-012, S6-014, subs track, Stripe tracks.

---

## Technical approach
*(cto-architect)*

The wizard only orchestrates existing seeders; it adds one progress table. Interfaces reconciled:
- S2-012 `seeding.service.apply_pack_for_new_organization(db, ctx, *, business_type: PackId, commit)` (cost codes, catalog, estimate template; skips existing rows).
- S4-009 `seed_starter_templates(db, ctx, *, keys=[STARTER_KEY_BY_PACK[business_type]], commit)` (accepts `ORG_MANAGE`, idempotent; `STARTER_KEY_BY_PACK`: `home_builder → starter.home_build`, `remodeler → starter.kitchen_bath_remodel`, `specialty → starter.specialty_trade`).
- S3-002 `proposal_templates.service.add_starter_template(db, ctx)` (one "Standard proposal", idempotent by `starter_key`; S3 has no per-business-type boilerplate, so all three types get the same starter).
- S6-013 `orgs.invitations.service.invite`.
- S6-001 `orgs.service.set_business_type` and `set_estimate_defaults` (stored in organization settings).

Owns `app/modules/onboarding/**` (S6-001 stubs), the defaults read inside S2-005 `create_estimate` (the single place estimate defaults are read), FE `features/onboarding/**` (including the `onboardingRedirect.ts` stub body), section `onboarding.py`. Standard review (Owner-only, no money), sonnet. Wave 2, after S6-011 and S6-013.

### Data / migrations
Migration `…_onboarding_progress` (add-only): `onboarding_progress(organization_id UUID PK FK, business_type varchar(20) NULL, business_done_at, packs jsonb NOT NULL DEFAULT '{}'` (per pack `{status: "not_started"|"done"|"failed", counts: {…}, error_code, updated_at}` for keys `estimates`, `schedule`, `proposal`)`, invites_done_at, finished_at, skipped_at, created_at, updated_at)`. A row is created **only** by `onboarding/on_org_created.py` (registered in `ORG_CREATED_HOOKS` by S6-001) for organizations created after this ships, so existing organizations never get the wizard (AC8).

### Backend
**`onboarding/service.py`** (every function `ctx.require(Perm.ORG_MANAGE)`, Owner only):
```python
async def get_state(db, ctx) -> OnboardingOut
async def save_business(db, ctx, data: BusinessStepIn) -> OnboardingOut
async def apply_pack(db, ctx, pack: Literal["estimates","schedule","proposal"]) -> PackStepOut
async def send_invites(db, ctx, rl, jobs, data: InvitesStepIn) -> InvitesStepOut
async def finish(db, ctx, *, skipped: bool) -> OnboardingOut
```
- `OnboardingOut{show_wizard (row exists and not finished or skipped), current_step: 1|2|3|"done" (first unfinished), business_type, default_markup_pct, default_tax_rate_pct, packs, finished}`. No row -> `show_wizard: false`, `current_step` computed as for a settings visit (AC7, AC8).
- **Step 1 (AC2):** `BusinessStepIn{business_type: PackId, default_markup_pct?: PercentInput (0..100), default_tax_rate_pct?: PercentInput (0..100)}`. Business type can be set once (a different value later -> 409 `business_type_locked`, "Changing business type isn't supported yet"). Calls `set_business_type` and, when given, `set_estimate_defaults` (audited by S6-001's helper); sets `business_done_at`. S2-005 `create_estimate` (the only place defaults are read) is edited to prefill markup and tax from `orgs.get_estimate_defaults` (0.00 when unset; existing behaviour unchanged for orgs without defaults).
- **Step 2 (AC3, AC4, AC5):** one request per pack, so each pack is one transaction (all or nothing) and well under the function limits: 
  - `estimates` -> `apply_pack_for_new_organization(business_type=…, commit=False)`;
  - `schedule` -> `seed_starter_templates(keys=[STARTER_KEY_BY_PACK[business_type]], commit=False)` (S4-009's map; reports the template as skipped if S4's default seeding already created it);
  - `proposal` -> `add_starter_template`.
  - Then update `packs[pack]` with counts, audit `onboarding.pack_applied {pack, business_type, counts}` (AC9), commit.
  - On any exception: rollback, then in a fresh transaction set `packs[pack] = failed` with an error code, and return 200 `PackStepOut{status: "failed", error_code}` (the other packs stay applied; the browser shows "Try again"). Re-running is safe because every seeder is idempotent.
  - Requires step 1 done (409 otherwise).
  - Measured budget: each pack must finish in 5 s in the test stack. If the S2 pack is slower, that step moves to a job (`onboarding.apply_pack`) with the same progress record, and the browser polls `GET /onboarding`. This is a build-time switch, and the API shape stays the same.
- **Step 3 (AC6):** `InvitesStepIn{invites: list[{email, role}] 0..5}`; each row calls `orgs.invitations.service.invite` in its own transaction (plan limits from S6-014 apply through it); returns per-row results `{email, status: "sent"|"error", error_code, message}` so invalid or limited rows show inline while others go out; sets `invites_done_at`.
- **Finish:** `finished_at` or `skipped_at` ("Skip for now" from any step; AC1).
- Templates screen re-run from Settings (AC7): the same endpoints; seeders add only what is missing.

**Endpoints** (`onboarding/router.py`, tag `onboarding`, `require_permission(ORG_MANAGE)`): `GET /api/v1/onboarding`, `PUT /api/v1/onboarding/business`, `POST /api/v1/onboarding/packs/{pack}/apply`, `POST /api/v1/onboarding/invites`, `POST /api/v1/onboarding/finish {skipped}`. All are writes blocked in read-only mode except `GET` (a new organization is always trialing).

### Frontend
- `onboardingRedirect.ts` (S6-001 stub, called by `_builder.tsx` after organization selection): only for the Owner (`org.manage`), fetch `GET /onboarding` once per session; `show_wizard` -> redirect to `/welcome` unless the current path is already `/welcome` or `/settings/billing`. Other roles never call it (AC1).
- `WizardPage.tsx` at `/welcome`: progress "Step N of 3", sticky bottom action bar (primary action always reachable at 375 px), "Skip for now" in the header.
  - `BusinessStep.tsx`: three large radio cards (Home builder, Remodeler, Specialty contractor), optional markup and sales tax `PercentInput` fields.
  - `TemplatesStep.tsx`: "Set up my templates" runs the three apply calls in sequence, showing per-pack progress ("Cost codes and catalog…", "Schedule template…", "Proposal template…"), then a summary with counts ("Cost codes: 42, Catalog items: 120, Estimate template: 1, Schedule template: 1, Proposal template: 1") and per-pack "Try again" for failures; the button is disabled while running (double press is harmless anyway).
  - `InviteStep.tsx`: up to 5 rows (email, role select), inline errors per row from the response; "Send invites" or "Skip".
  - After finishing, the app invalidates estimates, schedule templates and proposal templates queries and goes to the dashboard.
- Settings entry "Starter templates" (`/welcome?mode=settings`, `org.manage`) opens the same page without the redirect logic.

### Security and tenancy
- Owner only (`org.manage`); PM, Office, Field, Client, Sub 403 (AC9). The ctx is the Owner's request context, so every seeder writes only `ctx.organization_id` (two-organization test, AC9, AC10).
- `onboarding_progress` is keyed by organization; registered with an isolation test.

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC8 | `tests/onboarding/test_state.py::test_new_org_shows_wizard_existing_org_never`, `::test_non_owner_403`; FE `onboardingRedirect.test.ts` (Owner redirected; PM not; skip goes to dashboard) |
| AC2 | `::test_business_step_sets_type_and_defaults`, `::test_type_locked_409`, `test_estimate_defaults.py::test_new_estimate_uses_org_defaults` |
| AC3 | `test_packs.py::test_three_packs_apply_with_counts_and_lists_show_them` (cost codes, catalog, estimate template, schedule template, proposal template listed via their services) |
| AC4 | `::test_all_packs_under_15s` (timed, test stack) |
| AC5 | `::test_double_apply_no_duplicates`, `::test_failed_pack_isolated_and_retry` (S4 seeder patched to raise once) |
| AC6 | `test_invites_step.py` (5 rows; invalid email inline; plan limit row error; others sent) |
| AC7 | `::test_resume_first_unfinished_step`, `::test_settings_reapply_adds_missing_only` |
| AC9, AC10 | `::test_audit_pack_applied`, `::test_apply_for_a_never_writes_b`; section `onboarding.py` (singleton resource: `ScopedRoute` `GET /onboarding` with proof; `ApiAction`s for the POSTs) |
| AC11 | FE `WizardPage.test.tsx` (375 px, sticky action, 44 px) |
| AC12 | S6-017 `onboarding-timing` spec |

### Risks / open questions
1. No per-business-type proposal boilerplate in S3; every type gets S3-002's generic "Standard proposal". Recommendation: accept for MVP.
2. Org estimate defaults are stored in organization settings (S6-001 helpers) and read only in S2-005 `create_estimate` (one small edit to an S2 file, owned here).

### Work split and order
1. backend-dev: migration, hook, service, router, `create_estimate` defaults read, section, tests.
2. frontend-dev: redirect, wizard steps, settings entry, tests.
3. Wave 2; S6-017 `onboarding-timing` depends on it.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
