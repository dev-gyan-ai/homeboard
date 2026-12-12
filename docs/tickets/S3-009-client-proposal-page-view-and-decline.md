# S3-009: Client proposal page: view, viewed tracking and decline

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals |
| Size | M |
| Dependencies | S3-007, S3-008 |
| Branch | `ticket/S3-009-client-proposal-page-view-and-decline` |

---

## User story
As a **homeowner**, I want **to open the emailed link on my phone and read the proposal without creating an account, and to decline it if I do not want it**, so that **I can decide quickly and the builder knows where I stand**.

## Context
MVP spec M5 (branded web view, no password, track viewed) and section 8 (signed, expiring links; WCAG 2.1 AA for the portals). This is the first screen a client ever sees, on a phone. It builds the public endpoints under the public mount from S3-001 and the page at `/p/<token>`, using the document component (S3-007) and the token service (S3-008). Signing is S3-010. Mobile at 375 px and WCAG 2.1 AA are hard requirements. Full review applies (public endpoints).

**S2 interface needed:** `estimates.service.reopen` on decline.

## Acceptance criteria
- [ ] AC1: View. A valid, unexpired link to a Sent proposal, opened with no login, shows the branded document at the proposal's detail level, total and payment schedule, and a "Download PDF" link when a current PDF exists (short-lived link scoped to this proposal).
- [ ] AC2: Viewed tracking. When the rendered page calls the "viewed" endpoint, `viewed_at` is set once (first time) and the view count increases. A plain GET of the document (mail scanner, link preview) does not set it. Reopening does not change `viewed_at`. Builder previews, invalid and expired links never count. Concurrent first views produce one `viewed_at`.
- [ ] AC3: Link states. Unknown or tampered token: generic "This link isn't valid" with no organization details. Expired: says so and shows the organization name and contact email. Revised: "This proposal has been updated. Ask <organization> for a new link." Voided: "This proposal was withdrawn." Each is a distinct API error code and none reveals prices.
- [ ] AC4: Final states. A Signed proposal shows a read-only "Signed on <date>" summary with no sign or decline button; a Declined one shows "You declined this proposal on <date>" with no decline button.
- [ ] AC5: Decline. "Decline" with an optional reason (up to 1,000 characters) and a confirmation dialog sets Declined with time and reason, keeps the link showing the declined state, reopens the estimate, leaves the lead status unchanged and writes an `audit_log` entry. Declining twice returns 409 `already_declined`; declining a Signed proposal returns 409 `already_signed`.
- [ ] AC6: Headers and privacy. Public responses send `Cache-Control: no-store`, `X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`; no response contains cost, markup, margin, internal notes, other proposals or other organizations' data.
- [ ] AC7: Abuse limits. More than 60 requests per minute from one address to one token return 429; unknown tokens are rate limited per address and answered like a revoked token.
- [ ] AC8: Mobile (375 px): no horizontal scroll, body text at least 16 px, targets at least 44 px, a bottom bar with the total and the primary action (Decline and Download now; "Review and sign" once S3-010 lands), first view within 2 seconds on a throttled mobile profile in a Playwright check.
- [ ] AC9: Accessibility (WCAG 2.1 AA): skip link, one `h1`, logical headings and landmarks, visible focus, labeled controls, a decline dialog that traps focus and returns it to its button, contrast at least 4.5:1, usable at 200% zoom, zero axe violations in each state (view, expired, invalid, revised, signed, declined, dialog open).
- [ ] AC10: Times show in the organization's time zone with the zone name. The builder timeline (S3-008) shows first viewed time, view count, declined time and reason as they occur.
- [ ] AC11: Tenancy: the organization is resolved only from the token; a token of organization A never returns organization B's data; routes are in `GLOBAL_ROUTES` with a reason and covered by `proposals_public` isolation tests.

## Out of scope
- Signing (S3-010), signed copy (S3-011), client accounts or portal (Sprint 5), client questions or comments, choosing optional items, translation.

## Dependencies
- **Depends on:** S3-007 (document component, PDF link), S3-008 (token service, Sent proposals).
- **Blocks:** S3-010, S3-013.
- **Can be built in parallel with:** S3-012, and the finishing of S3-003, S3-004, S3-005.

---

## Technical approach
*(cto-architect)*

Owns `backend/app/modules/proposals/public/{__init__,schemas,service,router}.py`, `tests/tenancy/sections/proposals_public.py`, `frontend/src/features/proposals/public/**` (creating the stubs `public/slots/PublicSignSlot.tsx` for S3-010 and `public/slots/PublicSignedCopySlot.tsx` for S3-011). The routes live on S3-001's `proposals/public_router.py` mount (`/api/v1/public`, no CSRF, no `TenantContext`, response headers from `core.public.public_document_headers`). The token arrives only in `Authorization: Bearer <token>` (`core.public.LinkToken`), never in the URL of an API call (DR-0011).

### Data
No new table. Writes the S3-006 columns `first_viewed_at`, `last_viewed_at`, `view_count`, `status`, `declined_at`, `decline_reason`, `lock_version`.

### Backend
**Resolution (`public/service.py`), shared with S3-010 and S3-011 (same module, read-only use):**
```python
@dataclass(frozen=True) class PublicContext: link: LinkRecord; proposal: ProposalRecord; state: Literal["open", "signed", "declined"]
async def resolve_public_proposal(db, rl: RateLimiter, *, token: str, ip: str | None, for_update: bool = False) -> PublicContext
```
1. **Rate limits (AC7):** if the token is malformed or unknown: `rl.hit("proposal_link_bad", ip, 60)`; above 30 → 429; otherwise `LinkInvalidError` (404 `link_invalid`, "This link isn't valid.", no organization data). For a known link: `rl.hit("proposal_link", f"{ip}:{link.id}", 60)`; above 60 → 429 `rate_limited` with `Retry-After`. (Keys are hashed by `RateLimiter`; the raw token is never a key.)
2. `link = access_links.resolve_link(db, token, subject_type="proposal")`; `proposal = core.service.system_get_proposal(db, organization_id=link.organization_id, proposal_id=link.subject_id)` (or `core.queries.lock_proposal` when `for_update`). The organization comes **only** from the link row (AC11).
3. **State mapping (AC3, AC4)**, each a distinct code; 410 responses use `PublicLinkGoneError(AppError)` (status 410) with a server-composed message:
| Condition | Result |
|---|---|
| link revoked `revised`, or `link.revision != proposal.revision` while Sent | 410 `proposal_revised`: "This proposal has been updated. Ask {organization} for a new link." |
| link revoked `voided`, or proposal Voided | 410 `proposal_withdrawn`: "This proposal was withdrawn." |
| link revoked `replaced`, or `now > link.expires_at` | 410 `link_expired`: "This link has expired. Contact {organization} at {reply_to_email} for a new one." |
| proposal Signed | 200 state `signed` (the link was extended to 90 days after signing by S3-010) |
| proposal Declined | 200 state `declined` |
| proposal Sent | 200 state `open` |
   `{organization}` and `{reply_to_email}` come from the `branding` captured at send; none of the messages contain prices.

**Endpoints (`public/router.py`, tag `public`, all in `GLOBAL_ROUTES` with the reason "token-scoped client document endpoint; organization resolved only from the link row; no session"):**
| Method, path | Body | Response | Function |
|---|---|---|---|
| `GET /api/v1/public/proposal` | | 200 `PublicProposalOut`; 404 `link_invalid`; 410; 429 | `proposal_public_get` |
| `POST /api/v1/public/proposal/viewed` | | 204 (no-op unless state `open`) | `proposal_public_viewed` |
| `POST /api/v1/public/proposal/decline` | `DeclineIn{reason: str \| None (strip, ≤1000)}` | 200 `PublicProposalOut`; 409 `already_declined` / `already_signed` | `proposal_public_decline` |
| `POST /api/v1/public/proposal/pdf-link` | | 200 `DownloadLinkOut{url, expires_at}`; 404 `pdf_not_available` | `proposal_public_pdf_link` |

- `PublicProposalOut{state, organization_name, time_zone, number, title, recipient_name, recipient_email, document: ProposalDocumentOut, total: Money, sent_at, expires_at, signed_at, signer_name, declined_at, decline_reason, pdf_available: bool}`. The document comes from S3-007's `document.service.system_build_document` (client-safe by construction). The response carries no proposal, organization or contact ids.
- **GET (AC1, AC2):** read-only; never changes view tracking (mail scanners and link previews only GET the static page, and even an API GET does not count).
- **Viewed (AC2):** in one transaction: `UPDATE proposals SET first_viewed_at = now() WHERE id=:id AND organization_id=:org AND status='sent' AND first_viewed_at IS NULL RETURNING id` (row → first view), then `UPDATE … SET view_count = view_count + 1, last_viewed_at = now() WHERE … AND status='sent'`. Row locks make concurrent first views produce one `first_viewed_at`. On a first view: `publish_proposal_event(db, ProposalEvent(kind=viewed, revision))` (S3-013 notifies). `commit_and_run_deferred`. Expired, invalid and non-open links never count; builder previews use a different endpoint (S3-007).
- **Decline (AC5):** `resolve_public_proposal(for_update=True)`; Declined → 409 `already_declined`; Signed → 409 `already_signed`; must be `open`. Set `status=declined` (`core.status.assert_transition`), `declined_at=now()`, `decline_reason`, bump `lock_version`. Estimate: `estimates.versions.service.system_reopen_as_draft(db, organization_id=…, estimate_id=…, commit=False)` when the estimate is Sent (**S2 gap**: a system, tolerant reopen). Lead status unchanged. Audit `proposal.declined {revision, reason_present}` with actor NULL, `ip`, `user_agent`, metadata `{"actor": "client", "recipient_email"}`. `publish_proposal_event(kind=declined)`. `commit_and_run_deferred`. The link stays valid and shows the declined state.
- **PDF link (AC1):** only for states `open`/`declined`/`signed`; `document.service.system_current_pdf(...)` (ready **and** matching the current content, never stale) → `core.pdf.pdf_download_url(key, filename=f"{number}.pdf")` (5 minutes). None → 404 `pdf_not_available`.
- **Privacy (AC6):** besides the router-level headers (`Cache-Control: no-store`, `X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`), responses never include internal notes, other proposals, lead data or any id.

### Frontend (`features/proposals/public/`; imports only `features/proposals/document/`, `components/**`, `lib/**`, `features/signatures/**` later; no builder features)
- `api.ts`: `usePublicProposal(token)` (`api.GET("/api/v1/public/proposal", { headers: { Authorization: \`Bearer ${token}\` } })`, key `["public", "proposal", tokenHash]` where `tokenHash` is a short SHA-256 of the token from `crypto.subtle`, so the token never sits in cache keys or devtools labels; `retry: false`), `useMarkViewed`, `useDecline`, `usePdfLink`.
- `PublicProposalPage.tsx` (replaces the S3-001 placeholder): `PublicLayout orgName` around one of: loading skeleton; `open` → one `h1` (title) via `ProposalDocument headingStart={1}`, then a **sticky bottom bar** (`fixed bottom-0`, safe-area padding) showing the total and the actions "Download PDF" (when `pdf_available`), "Decline" and `<PublicSignSlot token proposal/>` (stub returning `null`; S3-010 adds "Review and sign"); `signed` → "Signed on {date, org time zone and zone name}" summary with `<PublicSignedCopySlot token proposal/>` (stub; S3-011); `declined` → "You declined this proposal on {date}"; errors → `PublicLinkState` (invalid: "This link isn't valid"; expired/revised/withdrawn: the server message), each with one `h1`.
- `useMarkViewed` is called once per page load after the document has rendered (`useEffect` when `state === "open"`; a ref prevents a second call on re-render).
- `DeclineDialog.tsx`: shadcn `Dialog` (focus trapped, focus returns to the Decline button), optional reason `Textarea` with a 1,000-character counter, confirm "Decline proposal"; errors in `role="alert"`.
- Mobile and accessibility (AC8, AC9): body text ≥ 16 px, 44 px targets, page padding reserves space for the bottom bar, no horizontal scroll (document tables stack below `md`), skip link and landmarks from `PublicLayout`, visible focus, times show the org zone name.
- Performance (AC8): the `/p/$token` route is lazy and its chunk must not include Tiptap or builder features (a Vitest test inspects the route module's static imports); Playwright measures first contentful document render under the "Fast 3G"-like throttled profile < 2 s.

### Security and tenancy
- The organization and proposal are resolved only from the link (AC11); a token from organization A can only ever reach A's proposal. Unknown and malformed tokens get one generic answer and are rate limited per IP; known tokens per IP and link (AC7).
- The token is a bearer credential in a header: no cookies, no CSRF exposure, nothing in logs; `Referrer-Policy: no-referrer` on the page and the API.
- Only client-safe data is returned (document schema from S3-007).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/proposals/public/test_public_view.py::test_valid_link_returns_document_total_schedule_no_login`, `::test_pdf_link_when_current_pdf`, `::test_no_pdf_link_when_stale_or_missing` |
| AC2 | `test_viewed.py::test_get_does_not_count`, `::test_first_view_sets_once_count_increments`, `::test_concurrent_first_views_one_timestamp` (`asyncio.gather` with two sessions), `::test_expired_invalid_never_count`, `::test_preview_never_counts` (S3-007 endpoint), `::test_first_view_publishes_event_once` |
| AC3 | `test_link_states.py`: tampered (one character changed) → 404 `link_invalid` with no org name in the body; expired → 410 `link_expired` with org name and email; revised → 410 `proposal_revised`; voided → 410 `proposal_withdrawn`; no body contains a money string |
| AC4 | `::test_signed_state_summary`, `::test_declined_state` ; FE no sign or decline button in these states |
| AC5 | `test_decline.py::test_decline_sets_status_time_reason_audit_estimate_reopened_lead_unchanged`, `::test_decline_twice_409_already_declined`, `::test_decline_signed_409_already_signed`, `::test_reason_1001_chars_422` |
| AC6 | `test_privacy.py::test_headers_on_every_public_response` (200, 404, 410, 429), `::test_no_forbidden_keys_values_notes_or_other_proposals` (walk JSON; fixture lead notes and a second proposal's title must not appear; S3-006 `FORBIDDEN_KEYS`) |
| AC7 | `test_rate_limits.py::test_61st_request_per_minute_429`, `::test_unknown_tokens_limited_per_ip_and_generic` |
| AC8 | FE `PublicProposalPage.test.tsx` (bottom bar with total and actions, 16 px body class, no Tiptap import in the route graph); Playwright (S3-014 file or `e2e/public-proposal.spec.ts`): 375 px no horizontal scroll, throttled first render < 2 s |
| AC9 | Playwright + `@axe-core/playwright` scans in each state (view, expired, invalid, revised, signed, declined, dialog open) with zero violations; FE dialog focus trap and return test |
| AC10 | FE times include the zone name; `test_timeline_after_public_actions.py` (S3-008 timeline shows first viewed, count, declined time and reason) |
| AC11 | `sections/proposals_public.py`: `GLOBAL_ROUTES` for the four routes with the reason above; `test_public_isolation.py::test_token_of_org_a_never_returns_org_b` (two orgs with proposals of identical titles; A's token returns A's number only; decline with A's token leaves B unchanged) |

### Risks and open questions
1. **S2 gap:** `system_reopen_as_draft` (tolerant). Without it, decline leaves the estimate Sent and the builder reopens it manually.
2. The page URL `/p/<token>` is visible in Vercel CDN logs (DR-0011).

### Work split and order
1. backend-dev: resolution, four endpoints, rate limits, section, tests; `make gen-api`.
2. frontend-dev: page, states, decline dialog, bottom bar, slot stubs, Playwright/axe checks.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
