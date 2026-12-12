# 0026: Sub portal identity: contact-scoped sessions, not user accounts

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S6-001, S6-009, S6-010, S6-014, S6-017 |

## Context
`tech-stack.md` §4 says "Client and sub portal login: magic links by default" and "project membership checked for clients and subs". S0-007 left open whether portal people are `users` with a membership or contact-scoped sessions. Sprint 5 (S5-002) chose **users plus a `client` membership** for homeowners, because clients may set a password and belong to several projects. M14 says subs get "no password in the MVP; links are signed, expire, and can be revoked", and S6-009 asks for one session per builder, revocation that bites on the next request, and no builder permissions at all.

## Options considered
1. **Users plus a `sub` membership (mirror S5).** Pros: reuses S0-006 sessions, refresh tokens and `TenantContext`. Cons: creates user rows and memberships for people who must never sign in to the builder app; a sub who is also a builder user (common for small trades) would share one session across organizations; password reset and social login would have to be blocked explicitly for sub-only users; membership counts must exclude subs everywhere (seat limits, team directory).
2. **Contact-scoped sessions (this record).** A `sub_sessions` table keyed by organization and contact, its own HttpOnly cookie per organization, and a `SubContext(organization_id, contact_id, access_id, session_id)` dependency. Pros: no user rows; no way to reach builder routes (different cookie and dependency); revocation and contact archiving are checked on every request; per-builder sessions fall out naturally. Cons: a second, small session mechanism to review; services that only accept a `TenantContext` need `system_`/sub variants for the sub audience.

## Decision
Subs use **contact-scoped sessions**:
- Links reuse S0-009 `auth_tokens` (purpose `sub_access`, scope `sub`, `scope_data {organization_id, contact_id, access_id, access_version}`, 256-bit token, HMAC hash only, `SUB_LINK_TTL_DAYS` default 14, token in the URL fragment, consumed only by a CSRF-checked POST after "Continue").
- A session is a random 256-bit value stored as an HMAC hash in `sub_sessions`; cookie `hb_sub_<organization_id hex>`, `HttpOnly`, `Secure` outside local and test, `SameSite=Lax`, `Path=/api/v1/sub/<organization_id>`; sliding expiry `SUB_SESSION_DAYS` (default 30) refreshed at most every 5 minutes.
- Sub API routes live under `/api/v1/sub/{organization_id}/...` and depend on `core/sub_context.get_sub_context`, which is added to the tenancy harness's `TENANT_DEPENDENCIES`. Every request re-checks session, access status and version, and that the contact still exists, is type `sub` and is not archived.
- Sub routes carry no `TenantContext` and no permissions; builder routes never accept the sub cookie.

## Consequences
- Sub reads have no `TenantContext`, so S6 adds thin `service_sub.py` wrappers keyed by `(organization_id, contact_id)` in schedule, tasks, files and projects (S6-008/S6-010). They reuse S4's `schedule.service.audience_items_clause`, `tasks.service.system_set_task_done(actor_contact_id=)` and the S1-012 sharing predicates, never a copy of the visibility rules.
- S5's `portal_accesses` and `CurrentPortal*` dependencies stay client-only; S3's account-less `access_links` (DR-0011) are not used for subs.
- Clients (users) and subs (contacts) authenticate differently; the difference is documented in the S6-009 design and the security review checklist.
- `tech-stack.md` §4 row "Client and sub portal login", once accepted: "Clients: magic link or password, as users with a `client` membership (S5-002). Subs: magic link only, contact-scoped sessions per organization (no user account)."
