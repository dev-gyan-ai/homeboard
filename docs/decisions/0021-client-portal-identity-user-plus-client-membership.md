# 0021: Client portal identity: users with a `client` membership, portal sign-in links, and builder routes closed to portal roles

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S5-001, S5-002, S5-007, S5-008 to S5-011, S5-015, S5-016; S0-006, S0-007, S0-009; DR-0011 (document links), DR-0026 (sub portal) |

## Context
`tech-stack.md` §4 says "Client and sub portal login: magic links by default" and "project membership checked for clients and subs". S0-007 created the `client` and `sub` roles (`portal.client`, `portal.sub`) but left open whether portal people are users with a membership or contact-scoped sessions. Sprint 5 needs a decision because homeowners:
- may **set a password** (S5-002 AC4) and sign in again without an email;
- may be clients of **several projects** with one builder and of **several builders** (S5-002 AC5, AC10);
- must sign a change order under a stable identity (S5-011 signature: signer user, contact, IP, time, hash);
- arrive from an emailed change-order link that **signs them in and lands on the change order** (S5-007 AC2, S5-011 AC8).

Also, S0-007 maps roles to permissions, but a builder route that forgot its permission dependency would accept any member, including a client.

Two other records touch this: DR-0011 (S3) introduces multi-use, account-less `access_links` for proposals and says S5 change orders will reuse them; DR-0026 (S6) gives **subs** contact-scoped sessions.

## Options considered
1. **User + `client` membership + `portal_accesses` row (this record).** Pros: S0-006 sessions, refresh rotation, CSRF, rate limits, password rules, revocation and audit apply unchanged; S0-007 memberships are per (org, user), so several builders means several memberships with no new mechanism; S0-009 `issue_token` already carries `user_id` and `scope_data`; "set a password" is the existing credential table; one identity signs. Cons: client users live in `users`; the builder app must filter client memberships out of its org switcher; a client who later becomes a builder user under the same email needs care.
2. **Contact-scoped sessions (as DR-0026 does for subs).** Pros: no user rows. Cons: a second principal type, cookie, CSRF and refresh path for a population that *does* want passwords and multi-builder access; signature identity becomes a contact only; every S1/S3/S4 service taking a `TenantContext` needs contact variants.
3. **Account-less document links only (DR-0011 `access_links`) for change orders.** Pros: no sign-in at all. Cons: contradicts S5-011 AC8 and S5-007 AC2 (the link signs the client into the portal); no stable identity across tabs (Overview, Messages) — the portal is an app, not a single document.

## Decision
Option 1:
- A client is a **user** with a **`client` membership** in the builder's organization plus one **`portal_accesses`** row per (organization, contact) with status `invited | active | revoked` and a `link_epoch`. Which projects they see comes only from `project_clients` (S1-009). Revoking access removes the client membership (when no other access remains) and bumps the epoch, so sessions and outstanding links stop working on the next request.
- Portal API routes live under `/api/v1/portal/orgs/{organization_id}/...` and depend on `get_portal_context` / `get_portal_project_context` (401 anonymous; 404 non-member; 403 builder roles; 404 revoked; 404 not a client of the project). The portal frontend lives at `/portal/{orgSlug}/...`; slugs are global and unique, with history for renamed slugs.
- **`get_tenant_context` refuses (403) any membership without `app.access`.** Client and Sub roles can never call a builder route, even one that forgot its permission check.
- Portal sign-in links reuse S0-009 `issue_token` / `consume_token` with purpose `portal_access`, scope `client`, `scope_data {organization_id, access_id, project_id, link_epoch, redirect[, change_order_id, revision]}`; URL `/portal/{slug}/magic?next=<path>#token=<token>`; consumed only by a CSRF-checked POST after "Continue"; an already signed-in client follows `next` without consuming. TTL setting `PORTAL_LINK_TTL_MINUTES`, default 4320 (72 hours), portal links only.
- Portal API routers register through a collector: one file per feature in `app/modules/portal/sections/` exporting `ROUTER` (S6 adds `invoices.py`).
- Change-order signatures use S3's `signatures.service.system_record_signature(..., signer_user_id=<portal user>, signer_contact_id=<client contact>)`; the S3 layout already records this (DR-0021 reference there).
- Change-order email links are **portal sign-in links**, not DR-0011 `access_links`; DR-0011's consequence "S5 change orders reuse `access_links`" does not apply. `access_links` remains the mechanism for account-less documents (S3 proposals).
- Subs are **not** covered: DR-0026 (contact-scoped sessions) stands for subs. The difference is deliberate: subs get no password and no account in the MVP, clients do.

## Consequences
- Easier: one session system; one signer identity; multi-builder clients; a central guard that keeps portal roles out of builder routes.
- Harder: the builder app filters `client`/`sub` memberships out of org selection; client invitations must refuse emails that belong to a team member of the same org (S5-002 AC13); seat counts and team lists must exclude `client` members (S1 lists already filter by builder roles; S5-001 checks).
- DR-0011 still lists S5 change orders under reuse; the S3 layout doc already states access links are not used for S5 change orders. DR-0011's owner should amend its Consequences line; until then this record takes precedence for change orders.
- `tech-stack.md` §4, once accepted (together with DR-0026): row "Client and sub portal login" becomes "Clients: users with a `client` membership; magic link (S0-009 purpose `portal_access`) or password; portal API under `/api/v1/portal/orgs/{organization_id}` with `get_portal_context`; builder routes require `app.access` (DR-0021). Subs: contact-scoped sessions (DR-0026)."
