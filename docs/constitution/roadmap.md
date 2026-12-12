# Roadmap

*Part 3 of the project constitution: Mission · Tech Stack · **Roadmap***
*Adopted 2026-12-11*

---

## How to read this roadmap

- **Phases are ordered by the [mission](mission.md):** the money loop first (estimate → proposal → change order → invoice → payment), the client portal from day one, field-first on mobile.
- **Each phase has exit criteria.** We move on when the criteria are met, not when the calendar says so.
- **Timeboxes assume 2–3 engineers** working in 2-week sprints. Dates are targets measured from the project start (Week 0).
- **Everything is built on the [tech stack](tech-stack.md):** a React + TypeScript SPA, FastAPI on Vercel, Neon Postgres, Google/Apple/email sign-in, and container-only local development.
- Detailed module specs live in [MVP_SPEC.md](../MVP_SPEC.md).

### At a glance

| Phase | Name | Timebox | Outcome |
|---|---|---|---|
| 0 | Foundation | Weeks 1–2 | The skeleton runs locally in containers and deploys to Vercel |
| 1 | MVP build: the core loop | Weeks 3–14 | A builder can run a job end to end, from lead to paid invoice |
| 2 | Private beta | Weeks 15–18 | 5–10 real builders run real projects |
| 3 | Public launch (v1.0) | Week 19–20 | Self-serve sign-up and paid plans open to everyone |
| 4 | v1.1: Purchasing and selections | +6–8 weeks | Builders control costs as well as revenue |
| 5 | v1.2: Field and after-sale | +6–8 weeks | Crew time, warranty, progress billing |
| 6 | v2: Scale and intelligence | Later | Native apps, AI, takeoff, API, self-hosting |

---

## Phase 0: Foundation (Weeks 1–2)

**Goal:** a developer clones the repo, runs `docker compose up`, and gets a working, deployable skeleton.

| Area | Deliverables |
|---|---|
| Repo and tooling | Monorepo (`/frontend`, `/backend`, `/api`, `/docs`), `Makefile`, pre-commit hooks (Ruff, mypy, ESLint, Prettier, gitleaks), Conventional Commits |
| Local stack | `docker-compose.yml` with web, api, postgres, redis + redis-http, qstash, cron, minio, mailpit, mock-oidc |
| Backend skeleton | FastAPI app factory, settings, async SQLAlchemy + Alembic, `TenantContext`, error envelope, `/api/health`, structured logging, Sentry |
| Frontend skeleton | Vite + React + TypeScript, TanStack Router (builder, client portal and sub portal route trees), TanStack Query, Tailwind + shadcn/ui, generated API client |
| Auth core | Email/password sign-up, **Google** sign-in (mock provider locally; Apple deferred to a later phase), sessions with refresh tokens, magic-link plumbing, the `DEV_LOGIN` shortcut |
| Tenancy | Organizations, memberships, roles and permission map; tenant-isolation test harness |
| CI/CD | GitHub Actions running compose-based checks; Vercel project linked with preview deployments and a Neon branch per preview; staging domain set up (the Vercel part, S0-011, is deferred to after Sprint 1 by the human 2026-12-12) |
| Accounts | Vercel Pro, Neon, Upstash, Cloudflare R2, Resend, Stripe (test mode), Google OAuth client |

**Phase status: closed by the human on 2026-12-12.** The deploy criteria (production auto-deploy, preview URLs, staging sign-up) stay open and are carried by S0-011, scheduled after Sprint 1.

**Exit criteria**
- [x] A new developer is running the app locally within 30 minutes, with only Docker installed. *(Met 2026-12-12.)*
- [ ] A merged pull request deploys to production automatically; preview URLs work. *(Deferred with S0-011 to after Sprint 1, by the human 2026-12-12.)*
- [ ] Sign-up works with Google and email on staging; a user can create an organization. *(Apple deferred 2026-12-11. The staging part is deferred with S0-011 to after Sprint 1, by the human 2026-12-12; locally it is checked against the mock Google provider.)* *(Local part met 2026-12-12; staging part still open with S0-011.)*
- [x] A tenant-isolation test fails the build if one organization can read another's data. *(Met 2026-12-12.)*

---

## Phase 1: MVP build, the core loop (Weeks 3–14)

**Goal:** every module of the money loop, plus the client portal and the field tools, built and connected.

| Sprint | Weeks | Theme | Modules (see MVP spec) | Demo at sprint end |
|---|---|---|---|---|
| 1 | 3–4 | **Sell** | M2 Leads / CRM pipeline, contacts, public lead form; M3 Projects and job dashboard (basic); M9 Files and photos (direct-to-R2 upload) | A lead from the website form lands in the pipeline; upload plans to a project |
| 2 | 5–6 | **Estimate** | M4 Cost codes, catalog, estimate builder with markup, templates; onboarding seed data per business type | Build a $250k kitchen-remodel estimate from templates in under 15 minutes |
| 3 | 7–8 | **Win** | M5 Proposals, PDF generation, e-signature with audit trail; lead → project conversion; M15 comments and email notifications | The client signs a proposal on their phone; the lead becomes a project with its estimate |
| 4 | 9–10 | **Plan and build** | M6 Scheduling (Gantt and calendar, dependencies, auto-shift, templates); M7 Tasks / punch list; M8 Daily logs (weather, photos), mobile PWA polish | Apply a schedule template, slip a task and watch the dependent tasks move; post a daily log from a phone |
| 5 | 11–12 | **Change and track** | M10 Change orders with client e-approval; M11 Budget / job costing (estimate vs. actual, manual costs); M13 Client portal | The client approves a change order in the portal; the budget and contract value update |
| 6 | 13–14 | **Get paid** | M12 Invoices, Stripe Connect payments, reminders; M14 Sub magic-link portal; M1 subscription billing, free trial, onboarding wizard | Invoice a deposit, the client pays by card or ACH, the invoice shows as paid |

**Cross-cutting work in every sprint:** tenant-isolation tests for every new table, unit tests on all money logic, accessibility checks on portal screens, mobile layout at 375 px, and the audit log for financial and signature events.

**Exit criteria**
- [ ] The full core loop passes as a Playwright end-to-end test: lead → estimate → signed proposal → schedule → daily log → approved change order → invoice → Stripe test payment.
- [ ] Every field workflow (daily log, task, photo, schedule view) works one-handed on a phone.
- [ ] The client portal shows only items the builder chose to share; the budget is never visible to clients.
- [ ] A new builder reaches the dashboard with seeded templates in under 3 minutes.
- [ ] No open P0 or P1 bugs.

---

## Phase 2: Private beta (Weeks 15–18)

**Goal:** prove the product on real jobs with real money.

- Recruit **5–10 builders and remodelers** (1–15 staff) and give them free use in exchange for weekly feedback.
- White-glove setup: import their cost codes and one live project.
- Switch Stripe to live mode; process real client payments.
- Weekly feedback calls; triage bugs within 24 hours; fix the top usability issues.
- Turn on product analytics (PostHog funnels) for the activation steps.
- Finish legal and trust basics: Terms of Service, Privacy Policy, data processing terms, e-signature consent text, a status page, and a support inbox.

**Exit criteria**
- [ ] At least 5 builders have each run a real project in the product for 2+ weeks.
- [ ] At least one real client payment has been processed in production.
- [ ] At least 3 beta builders say they would pay at the planned price.
- [ ] Activation (project created and proposal or invoice sent within 7 days) is at least 40% among beta sign-ups.

---

## Phase 3: Public launch, v1.0 (Weeks 19–20)

**Goal:** anyone can find us, sign up, see the price and start, with no sales call.

- Marketing site with **published pricing** (Starter / Pro / Scale), a feature tour, and a comparison with "sales-call" competitors.
- Self-serve sign-up open to everyone, with a 14-day trial and no card required.
- In-app onboarding checklist (create a project → send a proposal → invite a client → send an invoice).
- Help center with short how-to videos for each core workflow.
- Full data export (CSV/ZIP), honoring the "your data is yours" promise.
- Launch through builder communities, remodeler groups, local builder associations and the beta builders' referrals.

**Exit criteria**
- [ ] The full trial → paid conversion path works with no human involved.
- [ ] Uptime is at least 99.5% over the first 30 days.
- [ ] The first 25 paying organizations are on board.

---

## Phase 4: v1.1, Purchasing and selections (about 6–8 weeks after launch)

**Goal:** control costs as well as revenue, and serve remodelers better.

| Feature | Why now |
|---|---|
| **Selections and allowances** (client picks finishes in the portal; allowance tracking; deadlines linked to the schedule) | Remodelers' biggest source of disputes and change orders |
| **Purchase orders** (by cost code, approval limits, e-sign by subs with no account) | Committed costs make the budget reliable |
| **Bills / payables** (convert POs to bills, mark them paid, attach receipts) | Actual costs flow in automatically instead of by hand |
| **Bids to subs** (send a bid package, compare responses, accept and turn into a PO) | Faster, more accurate estimates |
| **QuickBooks Online sync** (customers, invoices, payments, bills) | Often a deal-breaker for paying builders |
| **CSV import** (leads, contacts, cost catalog) | Faster switching from spreadsheets and competitors |
| **SMS notifications** (Twilio) | Subs act on texts, not email |

**Exit criteria:** budget-vs-actual comes mostly from POs and bills, not manual entries; at least 30% of paying organizations connect QuickBooks.

---

## Phase 5: v1.2, Field and after-sale (about 6–8 weeks later)

| Feature | Notes |
|---|---|
| **Time clock** | Clock in/out with GPS, cost-code assignment, timesheet approval, labor cost into the budget |
| **Warranty claims** | Homeowner submits with photos; builder assigns to staff or subs; tracked to closure |
| **Progress invoicing / schedule of values** | Draw-based billing with retainage, for bank-financed builds |
| **Lien waivers** | Collected from subs with payments |
| **Calendar sync** | Google and Outlook feeds of schedule items |
| **Multi-factor authentication and custom roles** | For growing teams |
| **Photo markup** | Draw on photos and plans |

**Exit criteria:** at least 25% of active projects use the time clock or warranty; churn below 3% a month.

---

## Phase 6: v2, Scale and intelligence (later; ordered by customer demand)

- **Native iOS/Android apps** (React Native / Expo) with **offline mode** for job sites with no signal.
- **AI features:** a weekly client update drafted from daily logs; bill and receipt capture (OCR); estimate suggestions from past jobs.
- **Takeoff:** measure areas, lengths and counts on PDF plans, feeding estimates.
- **Schedule power tools:** critical path, baselines, scheduling across several jobs at once.
- **Sales automation:** email follow-up sequences for leads.
- **Integrations:** Xero, Gusto payroll, HubSpot; a **public API and webhooks**.
- **Self-hosted edition:** the containerized backend packaged for builders or resellers who want their own infrastructure.
- **Platform scaling:** move the backend from Vercel functions to a container host if cost or workload demands it (the Dockerfiles are already in place).

---

## Success metrics by stage

| Stage | Primary metric | Target |
|---|---|---|
| Beta | Builders running a real project for 2+ weeks | 5+ |
| Launch | Activation (project + proposal or invoice sent within 7 days) | 40% |
| Launch +3 months | Trial → paid conversion | 15–20% |
| Ongoing | Client portal adoption (projects with a client login) | 70% |
| Ongoing | **North star: active projects with at least one paid invoice through the platform each month** | Growing month over month |
| Ongoing | Monthly churn of paying organizations | Below 3% |

---

## Key risks and how we handle them

| Risk | Mitigation |
|---|---|
| The Gantt scheduler takes longer than planned | Spike on the library choice in Phase 0; keep critical path and baselines out of the MVP |
| Limits of Vercel functions (time, size) | Background jobs via QStash and direct-to-R2 uploads from day one; the Dockerfiles allow a move off Vercel |
| Apple sign-in setup delays | Deferred out of Phase 0 (2026-12-11); add it in a later phase once Apple enrollment is done. The design keeps providers generic |
| Stripe Connect onboarding friction for builders | Use Stripe Express onboarding inside the app; allow manual payment records as a fallback |
| E-signature legal challenge | Store the full audit trail (identity, IP, timestamp, document hash); have counsel review the consent text before beta |
| Scope creep toward the competitor's full feature list | Every new feature is checked against the mission's principles and non-goals; anything outside the current phase goes to the backlog |
| Builders won't switch mid-project | Fast setup, CSV import, and a pitch to start with their *next* project |

---

## Rules for changing the roadmap

1. **Review it every 6 weeks** (every 3 sprints) against the success metrics and beta feedback.
2. A feature can move up only if it serves the mission's promises and something of equal size moves out.
3. Changes are recorded in a short decision record (`docs/decisions/NNNN-title.md`) and the dates in this file are updated.
