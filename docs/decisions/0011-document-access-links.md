# 0011: Document access links (multi-use, expiring, revocable, re-sendable)

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S3-008 (send, resend, revise, new link), S3-009 (client page), S3-010 (signing), S3-011 (signed-copy email, 90-day life); possibly reused by S6 invoice links (S5 change orders use portal sign-in links, DR-0021) |

## Context
Clients act on proposals (and later change orders and invoices) through an emailed link with no account. Tech stack §4 says magic links are "single-use, signed, expiring tokens (stored as hashes)", and S0-006/S0-009 built `auth_tokens` for that: single-use sign-in tokens, consumed atomically, token only in the email. A document link is different:

- it is **multi-use** (open, come back, download, sign) and must not create a session;
- it must be **re-sendable**: S3-008 AC7 "Resend email sends the same link", S3-011 AC5 "resend the signed-copy email (same link)";
- it must be **revocable** at once (revise, void) and **extendable** (30 days, then 90 days after signing);
- S0-006's rule "job payloads never carry tokens" still applies, so the email job must be able to produce the token itself, and the token must never reach logs.

A random token stored only as a hash cannot be re-sent: once the first email is gone, nobody can rebuild it.

## Options considered
1. **Reuse `auth_tokens`** with a new purpose and skip consumption. Cons: the table and `consume_token` are single-use by design; no revocation reason, no extension, no subject columns; overloads an auth table with tenant data (it has no `organization_id`, so it is registered as global).
2. **New `access_links` table; token = random, store only its hash; on every resend issue a new token and revoke the old one.** Pros: simplest crypto. Cons: breaks "same link" on resend; a client who clicks an older email gets "invalid"; the retry of a failed email job would also have to rotate the link.
3. **New `access_links` table; token derived server-side: `token = base64url(HMAC-SHA256(derive_key("access-link"), link_id || salt))`, with `salt` 32 random bytes stored on the row and `token_hash = core.security.token_hash(token)` stored for lookup.** Pros: 256-bit unguessable token; the database alone never reveals a token (needs `SECRET_KEY`); the email job rebuilds the token from the link id, so payloads stay token-free and resend sends the identical link; revocation and expiry are row updates. Cons: rotating `SECRET_KEY` invalidates outstanding links (acceptable: same effect as for sessions); one more derived-key label.
4. **Store the token encrypted (Fernet).** Cons: same effect as option 3 with more moving parts and key management.

## Decision
Option 3. A small generic module `app/modules/access_links/` owns the `access_links` table (`organization_id`, `subject_type`, `subject_id`, `purpose`, `recipient_email`, `recipient_contact_id`, `revision`, `salt`, `token_hash` unique, `expires_at`, `revoked_at`, `revoked_reason`, `created_by_user_id`) and these rules:
- Token in the email URL path (`/p/<token>`) per the S3 acceptance criteria; the browser sends it to the API only in the `Authorization: Bearer` header of `/api/v1/public/...` calls, so it never appears in API paths, our logs or Sentry (Sentry already strips `Authorization`). Public pages send `Referrer-Policy: no-referrer`.
- Lookup hashes the presented token; unknown, revoked and expired are distinguished only after a successful hash match (unknown tokens get one generic answer).
- Links never create sessions or cookies; each public request re-resolves the link.
- Per-IP and per-token rate limits through the existing `RateLimiter`.

## Consequences
- Later document types may reuse `access_links.service` (`issue_link`, `resolve_link`, `link_token`, `revoke_links`, `extend_link`) with their own `subject_type`; no new table.
- **Amendment (2026-12-12, Sprint 5 design):** Sprint 5 change-order emails use portal sign-in links (DR-0021), not account-less access links. Access links remain for proposals, and potentially for invoices viewed without an account.
- Residual exposure: the static page request `/p/<token>` is visible in Vercel's CDN request logs (our account only). If the human wants zero exposure, the product manager can switch the link to `/p#<token>` later without schema changes.
- `tech-stack.md` change, applied only after acceptance: §4 add a row "Document links | Multi-use, expiring, revocable links for account-less client documents (proposals; possibly invoices): HMAC-derived tokens stored as hashes, sent in the `Authorization` header, never a session (DR-0011)".
