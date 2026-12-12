# Builder Management Platform: MVP Specification

*Working title: "BuildDesk". Draft 1, 2026-12-11.*

---

## 1. Research summary: what Buildertrend is

Buildertrend is an all-in-one construction management SaaS. It replaces a builder's separate tools (CRM, spreadsheets, scheduling, accounting hand-offs, client emails) with one system. Source: buildertrend.com marketing pages, read 2026-12-11. Their claims were not independently verified.

**Who it's for:** residential home builders, remodelers, specialty/trade contractors (pool, landscape, kitchen/bath) and smaller commercial GCs. The sweet spot is a builder running 5+ projects a year.

**How it's sold:** pricing is custom-quote only. There are no published prices or tiers, and every lead goes through a 3-step form and then a sales call. It includes unlimited users and projects, and the mobile app is free for the team and clients. Payments take a per-transaction fee.

**Their feature map:**

| Area | Modules |
|---|---|
| Sales | CRM / lead pipeline, proposals with e-signature, email drip marketing |
| Project management | Gantt scheduling (dependencies, critical path, baselines, auto-shift), tasks / punch lists, daily logs (photos, weather, attendance), change orders, selections (finishes and allowances), warranty claims, time clock (GPS geofence), plans and specs, submittals |
| Financial | Estimates (cost catalog, markup), takeoff (measure on blueprints), bids (send to subs, compare), job-costing budget (actual vs. estimate), purchase orders, bills / payables (AI bill capture), owner invoices (progress / schedule of values), online payments (ACH, card, Apple/Google Pay) |
| Communication | Client portal (schedule, logs, photos, change-order and selection approvals, invoices, payments, AI weekly summary), sub/vendor portal, messaging, file storage |
| Integrations | QuickBooks, Xero, Sage Intacct, Gusto, HubSpot, Salesforce, Pipedrive, Bluebeam, Google/Outlook calendar, public API |
| Mobile | iOS/Android: daily logs, time clock, tasks, schedule, files and photo markup, approvals, offline mode |

**Three portals, one dataset:**
1. **Builder team** (owner, PM, superintendent, office/bookkeeper), with configurable permissions.
2. **Client / homeowner**, who sees only what the builder shares: approves change orders and selections, pays invoices.
3. **Subcontractor / vendor**: schedule, POs, bids, documents. Many actions work through an email link with no account.

### Where a self-serve product can win
- **Transparent pricing with instant sign-up.** Buildertrend makes every buyer sit through a sales call; we let a builder start a free trial in 2 minutes.
- **Faster time-to-value.** Their onboarding runs for weeks. We ship templates (schedule, cost codes, estimate) so a builder can run a real job on day 1.
- **Simpler for the 1–15 person builder or remodeler.** Fewer modules, done well.
- **Optional self-hosting later.** Containerized deployment, for builders or resellers who want their own data.

---

## 2. MVP goal and principles

**Goal:** a small builder or remodeler signs up alone, and within one week runs a live project end to end: **lead → estimate → signed proposal → schedule → daily logs → change orders → invoices paid online**, with the homeowner using the client portal.

**Principles**
1. **The core money loop first.** Estimate → proposal → change order → invoice → payment is what builders pay for.
2. **Client portal from day one.** It's the feature homeowners see, and it sells the product to the builder's next customer.
3. **Mobile-first web (PWA) before native apps.** Field users need phone access, not app-store binaries.
4. **Templates everywhere.** Schedules, cost codes, estimates and proposal text.
5. **Multi-tenant from the start.** Every row is scoped to an `organization_id`.

---

## 3. MVP scope

### 3.1 In scope (v1.0)

| # | Module | Priority |
|---|---|---|
| M1 | Self-serve sign-up, organization, team, roles, subscription billing | P0 |
| M2 | Leads / CRM pipeline (light) | P0 |
| M3 | Projects (jobs) and job dashboard | P0 |
| M4 | Cost catalog and estimates | P0 |
| M5 | Proposals with e-signature | P0 |
| M6 | Scheduling (Gantt and calendar, dependencies) | P0 |
| M7 | Tasks / punch list | P0 |
| M8 | Daily logs with photos | P0 |
| M9 | Files and photos | P0 |
| M10 | Change orders with client e-approval | P0 |
| M11 | Budget / job costing (estimate vs. actual, manual cost entry) | P1 |
| M12 | Owner invoices and online payments (Stripe) | P0 |
| M13 | Client portal | P0 |
| M14 | Sub/vendor access (magic link: schedule, tasks, files) | P1 |
| M15 | Per-job comments / messaging and notifications (email and in-app) | P0 |

### 3.2 Out of scope for MVP (roadmap)

| Phase | Features |
|---|---|
| **v1.1** (+6–8 wks) | Selections and allowances · purchase orders and bills · bids to subs · QuickBooks Online sync · CSV import (leads, cost catalog) |
| **v1.2** | Time clock with GPS and timesheets · warranty claims · progress invoicing / schedule of values · lien waivers · Google/Outlook calendar sync |
| **v2** | Native mobile apps with offline mode · takeoff on PDFs · critical path and baselines · AI weekly client summary · AI bill capture (OCR) · email drip campaigns · Xero / Gusto · public API and webhooks · self-hosted edition |

---

## 4. Users and roles

| Role | Portal | Default permissions |
|---|---|---|
| **Owner / Admin** | Builder | Everything, including billing and org settings |
| **Project Manager** | Builder | Full access to assigned (or all) projects; create estimates, change orders and invoices |
| **Field / Superintendent** | Builder (mobile) | Schedule, tasks, daily logs, files. No financials. |
| **Office / Bookkeeper** | Builder | Financials, invoices, payments, cost catalog |
| **Client** | Client portal | Read shared items; approve or sign proposals, change orders and selections; pay invoices; comment |
| **Sub / Vendor** | Magic link (no password) | Read assigned schedule items, tasks and files; mark tasks complete; upload photos |

Permissions are a role → permission-set map, stored per organization so they can be edited later. The MVP ships these fixed roles; a custom role editor comes later.

**Visibility flags:** every shareable record (schedule item, daily log, file, photo) has `visible_to_client` and `visible_to_subs` booleans. Budgets are never visible to clients in the MVP.

---

## 5. Module specifications

### M1: Self-serve onboarding and billing
- Sign up with email/password or Google → create an organization (name, logo, trade type, address, default markup %, tax rate).
- **Onboarding wizard:** pick a business type (home builder, remodeler, specialty) to seed cost codes, a sample schedule template and proposal boilerplate. Then invite teammates.
- 14-day free trial with no card required. Stripe Billing (Checkout and Customer Portal) handles subscriptions.
- **Plans (suggested, transparent):**
  - *Starter* $99/mo: 3 internal users, 5 active projects.
  - *Pro* $249/mo: unlimited users and projects, online payments, sub access.
  - *Scale* $449/mo: QuickBooks sync, custom roles, priority support (later features).
  - Clients and subs are always free and unlimited.
- **Acceptance:** a new user reaches the dashboard with seeded templates in under 3 minutes.

### M2: Leads / CRM
- Lead fields: contact(s), address, source, project type, estimated value, confidence %, projected sale date, salesperson, status.
- Kanban pipeline with columns New → Contacted → Estimating → Proposal Sent → Won / Lost. A list view has filters.
- Activity log on each lead: notes, calls and emails logged manually, with follow-up date reminders.
- **Public lead form:** an embeddable HTML snippet or hosted URL that creates a lead.
- **Convert to project:** when a proposal is signed (or manually), the lead becomes a project. Contacts become the project's clients, and the estimate carries over.

### M3: Projects
- Fields: name, number, address (with map), clients, team members, contract type (fixed price or cost-plus), contract value, start date / projected completion, status (Pre-construction, In progress, Warranty, Closed).
- **Job dashboard:** schedule progress, open tasks, recent daily logs and photos, pending change orders, invoiced vs. paid, budget vs. actual (internal only).
- Org-wide dashboard: all active jobs, today's schedule, overdue items, cash due.

### M4: Cost catalog and estimates
- **Cost codes:** hierarchical (e.g., 03 Concrete > 03-100 Footings), seeded per business type.
- **Catalog items:** name, cost code, cost type (Labor, Material, Subcontractor, Equipment, Other), unit, unit cost, default markup %.
- **Estimate builder:** grouped line items (by cost code or custom group), quantity × unit cost, markup per line or global, optional and alternate items, allowances, tax, subtotal and grand total. Shows cost, markup and margin %.
- Estimate templates (save as / start from). Version history (v1, v2…).
- The approved estimate becomes the project's **original budget** (M11).

### M5: Proposals and e-signature
- Generate a proposal from an estimate. Choose how much detail the client sees: line items, groups only or total only. Add rich-text intro, scope, exclusions, terms and payment schedule from saved templates.
- Branded PDF and a web view. Send by email link; the client doesn't need a password to view.
- Track sent, viewed (timestamp) and signed status.
- **E-signature:** typed or drawn signature, name, IP address, timestamp and document hash, stored as a signature record with a PDF audit page.
- On signing: the lead is marked Won and becomes a project, the contract value is set, and the team is notified.

### M6: Scheduling
- Schedule items: title, start, duration (workdays) / end, assignees (team members and/or subs), phase, color, % complete, notes, and visibility flags for clients and subs.
- **Dependencies:** finish-to-start with lag. Moving an item **auto-shifts its dependents**, and a confirmation dialog shows what will move.
- **Views:** Gantt (drag to move or resize, drag to link), calendar (month/week), and a list/agenda view.
- Workdays: org-level work week and holiday list.
- Apply a schedule template to a project with a start date, which generates all items.
- Notifications: assignees are notified on assignment and when dates shift.
- *Deferred:* critical path, baselines, external calendar sync.

### M7: Tasks / punch list
- Task: title, description, project, assignee (user or sub), due date, priority, status (open / done), photo attachments, optional link to a schedule item.
- Punch-list mode: the same model with `type = punch`, and you can create it from a photo on mobile.
- "My Tasks" view for every user; subs see their tasks through a magic link.

### M8: Daily logs
- One or more logs per project per day: date, author, notes (rich text), weather (auto-filled from a weather API by project location), crew on site (team and subs), work completed, delays (yes/no plus reason), photos/videos, and visibility flags for clients and subs.
- Mobile-optimized form, opened with a "+ Log" button, with camera capture.
- Shared logs appear in the client portal feed.

### M9: Files and photos
- Per project: a folder tree (Plans, Contracts, Permits, Photos…), uploads (drag and drop, or camera on mobile), previews for PDFs and images, and visibility flags per file or folder.
- Photo gallery grouped by date, with simple markup (draw, arrows, text) saved as a new version. *Markup can slip to v1.1.*
- Storage: S3-compatible with signed URLs. Plan-based storage quotas.

### M10: Change orders
- Fields: number, title, description, line items (from the catalog or ad hoc, with cost, markup and price), flat-fee option, schedule impact (days), attachments, internal notes.
- Status flow: Draft → Pending client approval → Approved / Declined. Client approval uses the same e-signature as M5.
- **When approved:** the contract value is updated, lines are added to the budget as a "CO" revision, it can optionally create an invoice draft, and it can optionally extend the linked schedule item.
- The client sees the change order in the portal and by email link.

### M11: Budget / job costing
- Budget lines = original estimate + approved change orders (revised budget).
- Actual costs are entered manually in the MVP: date, vendor, cost code, amount, receipt photo. In v1.1 they also come from bills/POs and QuickBooks.
- Budget report by cost code: Original | Change orders | Revised | Actual | Variance | % spent. Also shows project profit: contract value vs. revised cost vs. actual.
- Export to CSV/PDF.

### M12: Invoices and payments
- Invoice types: **flat amount** (e.g., "Deposit 10%"), **from line items** (estimate or change-order lines), or **payment-schedule milestone** (defined in the proposal).
- Fields: number, due date, lines, tax, retainage % (optional), notes. Status flow: Draft → Sent → Viewed → Partially paid → Paid → Overdue.
- Branded PDF, email link, and visible in the client portal.
- **Online payments with Stripe Connect** (Express accounts): ACH and card, plus Apple/Google Pay through Stripe Checkout. Option to pass card fees on to the client. Webhooks mark invoices paid.
- Record offline payments (check, wire, cash).
- Automatic reminders before the due date and when overdue.
- Platform revenue: an optional small application fee per transaction on top of Stripe fees.

### M13: Client portal
- Branded with the builder's logo and colors, at `app.example.com/c/{org}`. Login by magic link or password.
- **Tabs:** Overview (progress, next milestones, builder contact), Schedule (shared items only), Updates feed (shared daily logs and photos), Files, Change orders (approve/decline), Invoices (pay), Messages.
- A client can belong to several projects (repeat customers).

### M14: Sub/vendor access
- Org-level sub directory: company, trade, contacts, insurance expiration date (just a reminder field in the MVP).
- Assign subs to schedule items and tasks. The sub gets an email or SMS with a **magic link** to a lightweight portal: their schedule items across this builder's jobs, their tasks (mark complete and upload photos), and shared files.
- No password in the MVP. Links are signed, expire, and can be revoked.

### M15: Messaging and notifications
- **Comments thread** on every major record (project, change order, task, daily log, invoice), with @mentions and per-comment visibility (internal / client / sub).
- **Project message channel** between the builder team and the clients.
- **Notifications:** in-app bell and email. Each user sets preferences per event type. Daily digest email option. SMS (Twilio) for sub assignments and schedule changes is P1.

---

## 6. Core data model (simplified)

```
Organization(id, name, logo, settings, plan, stripe_customer_id, stripe_connect_id)
User(id, email, name, auth_provider)
Membership(user_id, org_id, role)                         -- internal team
Contact(id, org_id, type[client|sub|vendor], company, name, email, phone, trade)

Lead(id, org_id, contact_ids[], status, source, est_value, confidence, sale_date, owner_id)
Project(id, org_id, lead_id?, name, number, address, status, contract_type, contract_value, start, end)
ProjectMember(project_id, user_id | contact_id, role[team|client|sub])

CostCode(id, org_id, parent_id, code, name)
CatalogItem(id, org_id, cost_code_id, name, cost_type, unit, unit_cost, markup_pct)
Estimate(id, org_id, lead_id?|project_id?, version, status, totals...)
EstimateLine(id, estimate_id, group, catalog_item_id?, cost_code_id, desc, qty, unit, unit_cost, markup_pct, is_allowance, is_optional)
Proposal(id, estimate_id, content_json, status, sent_at, viewed_at, signed_at)
Signature(id, signable_type, signable_id, signer_contact_id, name, image, ip, user_agent, doc_hash, signed_at)

ScheduleItem(id, project_id, title, start, end, duration, phase, pct_complete, color, visible_client, visible_sub)
ScheduleDependency(predecessor_id, successor_id, type='FS', lag_days)
ScheduleAssignee(schedule_item_id, user_id | contact_id)
Task(id, project_id, type[todo|punch], title, assignee, due, status, schedule_item_id?)
DailyLog(id, project_id, date, author_id, notes, weather_json, delays, visible_client, visible_sub)
File(id, project_id, folder_id, name, storage_key, mime, size, version, visible_client, visible_sub)
Attachment(file_id, attachable_type, attachable_id)

ChangeOrder(id, project_id, number, title, status, amount, schedule_days, approved_at)
ChangeOrderLine(...same shape as EstimateLine)
BudgetLine(id, project_id, cost_code_id, source[estimate|change_order], source_id, amount)
CostEntry(id, project_id, cost_code_id, vendor_contact_id, date, amount, receipt_file_id)

Invoice(id, project_id, number, status, due_date, subtotal, tax, retainage, total, balance)
InvoiceLine(id, invoice_id, desc, amount, source_type?, source_id?)
Payment(id, invoice_id, method[card|ach|check|cash|wire], amount, stripe_payment_intent_id, received_at)

Comment(id, org_id, commentable_type, commentable_id, author, body, visibility)
Notification(id, recipient, event, payload, read_at)
AuditLog(id, org_id, actor, action, entity_type, entity_id, diff, at)
Template(id, org_id, kind[schedule|estimate|proposal], name, body_json)
```

---

## 7. Tech stack

Superseded. See [constitution/tech-stack.md](constitution/tech-stack.md): React + TypeScript (Vite), FastAPI on Vercel, Neon Postgres, Google/Apple/email sign-in, and container-only local development.

---

## 8. Non-functional requirements
- **Security:** tenant isolation tests on every query path; signed, expiring portal links; file access only through signed URLs; audit log on financial records and signatures; encryption at rest; nightly backups.
- **E-signature validity:** capture intent, identity (email), timestamp, IP and document hash, with an immutable signed PDF. This follows the US ESIGN/UETA approach; check local requirements before launching outside the US.
- **Performance:** dashboard loads in under 2 s; Gantt handles 500 items per project smoothly.
- **Mobile:** every field workflow (daily log, task, photo, schedule view) works one-handed on a 375 px screen.
- **Accessibility:** WCAG 2.1 AA for the portals.
- **Data export:** a full CSV/ZIP export per organization (builds trust and lowers the risk of switching).

---

## 9. Delivery plan

Superseded. See [constitution/roadmap.md](constitution/roadmap.md) for phases, sprints and exit criteria.

---

## 10. Success metrics
- **Activation:** % of sign-ups who create a project and send a proposal or invoice within 7 days (target: 40%).
- **Client portal adoption:** % of projects with at least one client login (target: 70%).
- **Payment volume:** payments processed per active organization per month.
- **Trial → paid conversion:** target 15–20%.
- **Weekly active field users:** daily logs per project per week.

---

## 11. Open decisions
1. **Self-hosted edition:** a v1 requirement, or later? (This decides Docker-first versus a managed stack.)
2. **Market:** US only at first (simplest for Stripe ACH and sales tax) or international?
3. **Primary segment:** home builders (scheduling-heavy) or remodelers (selections- and change-order-heavy)? This decides whether Selections moves into v1.0.
4. **Accounting:** is QuickBooks sync needed at launch for target buyers? It's often a deal-breaker, so consider pulling it into v1.0 for the Pro plan.
5. **Gantt component:** buy a commercial license (dhtmlx) or build it.
