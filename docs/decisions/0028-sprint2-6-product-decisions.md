# 0028: Product decisions for Sprints 2–6

| Field | Value |
|---|---|
| Status | accepted |
| Date | 2026-12-12 |
| Decided by | The human (CEO), approving PR #10 "docs: Sprint 2–6 plan" |
| Related | All S2-* to S6-* tickets; DR-0010 to DR-0027 |

## Context
While planning Sprints 2–6, the product-manager and cto-architect agents raised open product questions, each with a recommended answer. The tickets recorded the recommendations as "assumptions the human can override". The human approved the plan ("approve all"), so every recommended answer below is now a decision, not an assumption. To change one, write a new decision record and update the tickets it names.

## Decisions

### Human-only decisions
- Approve all 77 tickets S2-001 to S6-017.
- Decision records:
  - **Accept** DR-0010, 0011, 0015, 0016, 0018, 0021, 0025, 0026 and 0027.
  - **Reject** DR-0017 (the paid Open-Meteo plan). Weather is entered by hand in the daily log, and no weather API is called (S4-012, S4-013).
- **Platform application fee: 0%** (`PLATFORM_APPLICATION_FEE_BPS=0`, set only by env) (S6-007).
- **Card-fee pass-through** is off by default and stays test-mode only until a lawyer reviews the card-surcharge rules (S6-007).
- **Field role** loses `schedule.edit`. Field updates % complete and notes only (S4-001 data migration).
- **PM and actual costs.** Project Managers do not enter actual costs in the MVP. `financials.manage` stays with Owner and Office (S5-004).
- **Still open (human actions before Sprint 6 or beta):**
  - Stripe test keys, price IDs and dashboard setup.
  - Lawyer review of the e-signature consent wording and of the card-surcharge rules.
  - A builder sanity check of the starter-pack pricing (S2-011).

### Sprint 2: Estimate
- **Permissions:**
  - `financials.view` (Owner, PM, Office) reads estimates and the catalog.
  - `estimates.manage` (Owner, PM) writes estimates and templates.
  - `catalog.manage` (Owner, Office) writes cost codes and items. A PM reads the catalog but does not edit it.
- **Tax:**
  - Each line has a taxable flag.
  - Material, Equipment, Other and hand-typed lines are taxable by default; Labor and Subcontractor lines are not.
  - One rate per estimate, rounded once at total level.
  - No org default until Sprint 6 (0.00). Starter templates have tax 0.00.
- **Optional and alternate lines:** optional lines are off by default, with a per-line include switch. Alternates never count in the total; the builder picks them when creating the proposal.
- **Markup and margin:** markup = profit ÷ cost; margin = profit ÷ price.
- **Precision:** unit cost has 2 decimals; quantity has 3.
- **Several estimates per lead or project**, each with versions. The budget sums all accepted estimates.
- **Locking and versions:**
  - Accepted estimates are locked; changes go through change orders.
  - A new version can only be made from Sent.
  - Only a Draft v1 can be archived.
- **Starter packs:**
  - Applied by an Owner button, and automatically by the Sprint 6 wizard.
  - The specialty pack is trade-neutral (roof replacement).
  - The kitchen template total is between $225k and $275k.
- **Business type** is passed as a parameter; Sprint 6 stores it on the organization.

### Sprint 3: Win
- **Branding:** the organization name, plus a logo if one exists. Logo and colour upload come with the Sprint 5 portal branding.
- **Signing:**
  - One signer per proposal, and no counter-signature. The signer's email is fixed; the display name is editable.
  - Proposal links last 30 days from sending, then 90 days after signing for the signed copy.
- **Outcomes:**
  - "Declined" is a status, and the builder is notified.
  - A signature voids any other Sent proposals for the same lead.
  - A signature converts the lead even if it was archived.
- **Comments:** visibility is enforced in the service. The client/sub selector appears only on project comments; lead and proposal comments are internal.
- **Daily digest email:** deferred (P1).
- **Contract value:** if the project already has one, it is kept unless empty, and the difference is written to the audit log.
- **Proposal document:**
  - Shows quantity, unit and line price, with no unit price.
  - "Groups only" hides optional items.
  - "Total only" shows "includes tax".
- **Consent text:** a versioned placeholder until the lawyer's review.

### Sprint 4: Plan and build
- **Auto-shift:**
  - Moving an item later pushes its dependents; moving it earlier does not pull them.
  - Lag is 0–365 workdays, with no negative lead time.
  - Items at 100% never move.
- **Weather:** entered manually (DR-0017 rejected).
- **Starter schedule templates:** three are seeded to every organization until the Sprint 6 wizard picks one by business type.
- **Media:**
  - A task or log attachment is visible exactly when its parent is shared.
  - The gallery groups photos by the day taken, or the day uploaded.
  - Video formats: MP4, MOV and WebM up to 100 MB, with no transcoding.
- **Daily-log editing:** the author edits their own logs. Owner and PM edit any log through `projects.manage`. Removal is soft.
- **Subs:** they can be assigned now, but get notifications and a portal only in Sprint 6. There are no "notes for subs" in the MVP.
- **Comments on tasks and daily logs** are added in S5-008.

### Sprint 5: Change and track
- **Budget:**
  - The original budget is created when a lead converts, through the S3 `on_project_converted` hook. A manual project can create it from an estimate or start empty.
  - The budget holds cost and the contract value holds price. Profit = contract value − revised cost.
  - Budget lines become read-only once the project has any cost.
- **Receipts** go in their own table, not in Files.
- **What clients see on a change order:** line descriptions, quantities, line prices and the total. Never cost, markup or margin.
- **Change-order limits:**
  - Credit change orders are deferred.
  - An approved change order cannot be reversed in Sprint 5.
  - Any one linked client can approve.
  - The builder cannot sign for the client.
- **Markup cap:** 999.99%.
- **Portal:** the URL is `/portal/{orgSlug}/…` with an editable slug. Portal links last 72 hours. The builder's contact phone and email are set in the portal settings.
- **Budget export:** CSV only; PDF later.
- **Signed change-order PDF:** kept with the change order.

### Sprint 6: Get paid
- **Trial:**
  - 14 days, with Pro entitlements and no card.
  - Subscribing mid-trial keeps the remaining trial days.
  - A trial with under 48 hours left may get up to one extra day.
- **After the trial ends:**
  - The builder app is read-only. Reads, downloads, PDFs, billing and personal notification state stay allowed; comments are blocked.
  - The client and sub portals, webhooks and client payments keep working.
  - Invoices already sent stay payable after a downgrade.
- **Scale plan:** shown, labelled "QuickBooks sync and custom roles coming soon".
- **Sub links:**
  - Valid for 14 days before first use, then a 30-day sliding session.
  - Sent by users with `contacts.manage`; never sent automatically.
  - One contact record per person.
- **Retainage and tax:** retainage is computed on subtotal plus tax and only shown; releasing it is Phase 5. One tax rate per invoice.
- **Milestone invoices** use the signed schedule amount.
- **Refunds and disputes:** out of scope. They are stored and the Owner is notified.
- **Voids and overpayment:**
  - A paid invoice cannot be voided.
  - Voiding expires any open Checkout sessions, but an ACH payment still processing blocks the void.
  - An offline overpayment is rejected. An online overpayment is recorded and the balance floors at 0.
- **Plan limit on automatic conversion:** above the Starter limit, the proposal stays Signed and its conversion is marked failed until the builder upgrades.
- **End-to-end payment tests:**
  - Level 1 runs on every PR: a real test-mode session plus a signed synthetic webhook.
  - Level 2 runs nightly against hosted Checkout.
  - Card must reach Paid within 60 seconds; ACH within 5 minutes.
- **Team screen** label: "Last opened".
- **Proposal boilerplate:** one generic text for every business type.

## Consequences
The tickets' "Notes" sections now say "decided by the human, 2026-12-12". Where a ticket's Technical approach still says "Recommend …" for one of the questions above, this record decides it.
