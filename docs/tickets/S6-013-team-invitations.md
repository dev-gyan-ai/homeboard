# S6-013: Invite teammates and manage the team (roles, remove)

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M1 Self-serve onboarding and billing (team) |
| Size | M |
| Dependencies | S6-001, S0-006, S0-007, S0-009 |
| Branch | `ticket/S6-013-team-invitations` |

---

## User story
As a **builder owner**, I want **to invite my project manager, office person and field crew by email, choose their role and remove them when they leave**, so that **my whole team works in one place with the right access**.

## Context
MVP spec M1: "Then invite teammates." Checked against S0-007 and S1-001: both explicitly left invitations, role changes and team screens out of scope; S0-007 built only the services `change_member_role` and `remove_member` (with the last-owner rule and audit) and `system_add_member`, with no endpoints or screens. So this ticket builds invitations and the team screens on top of those services. Roles that can be invited: Project Manager, Field, Office and Owner (spec §4); Client and Sub are never invited here (they use portals). Invitees may be new users (sign up or Google with the same email) or existing users joining a second organization (S0-007 AC5). Interfaces assumed: S0-006 sign-up and sign-in, S0-009 token service (purpose `team_invite`, scope data carrying organization and role), email sender. Permission-sensitive: full review.

## Acceptance criteria
- [ ] AC1: Given an Owner (`members.manage`) on Settings > Team, when they enter an email and choose a role (Project Manager, Field, Office or Owner) and send, then a pending invitation is created and the invitee receives an email naming the company, the inviter and the role, with an "Accept invitation" link.
- [ ] AC2: Given the link, when opened (Continue-style landing, nothing consumed on open), then the invitee signs in or signs up with that same email (email/password or Google; a mismatching email is refused with "This invitation was sent to {masked email}"), accepts, and becomes a member with the chosen role of that organization only; the organization becomes their active one. Accepting twice, an expired (7 days) or revoked invitation shows a clear message and adds nothing.
- [ ] AC3: Existing users: an invitee who already has an account (or already belongs to other organizations) gets the new membership added without losing the others; an invitee who is already a member gets "Already on your team" and no email.
- [ ] AC4: The Team screen lists members (name, email shown to Owner only, role, "Last opened") and pending invitations (email, role, sent date, status), with actions: resend (rate-limited), revoke invitation, change role, remove member. The email address is visible on this screen to the Owner only; the S1-001 team directory used by pickers still returns no emails.
- [ ] AC5: Role change and removal use the existing services: the last Owner cannot be demoted or removed (clear message); removing a member ends their sessions for this organization at the next request, keeps their historical records (names on past logs, signatures), and reassigns nothing automatically. Changes are written to `audit_log` (permission changes).
- [ ] AC6: Duplicate and validation: an invalid email is rejected; inviting the same email twice updates the existing pending invitation (new link, old link stops working) instead of creating two; the role must be one of the four; more than 50 invitations per organization per day returns 429.
- [ ] AC7: Seat hook: invitation creation and acceptance call the plan-limit check (S6-014); until it ships, always allowed.
- [ ] AC8: Permissions: only the Owner can invite, resend, revoke, change roles or remove; Project Manager, Office, Field get 403 and do not see the Team entry; the invitation acceptance endpoints are public but token-protected, rate limited and give identical responses for unknown tokens.
- [ ] AC9: Tenancy: invitations belong to one organization; another organization's Owner cannot list, resend or revoke them (404); an invitation token for organization A can only create a membership in A; registered with isolation tests.
- [ ] AC10: Tokens are single use, stored as hashes, and never appear in logs or queued job payloads.
- [ ] AC11: Mobile: the Team screen and the acceptance flow are usable at 375 px with 44 px targets, with loading, error and expired states.
- [ ] AC12: Empty state: a team of one shows "You're the only one here. Invite your team."

## Out of scope
- Custom roles and permission editing (later), SSO/SAML, bulk or CSV invites, per-project assignment during invite (S1-009 covers project team), inviting clients or subs here, transferring ownership beyond adding a second Owner.

## Dependencies
- **Depends on:** S6-001, S0-006, S0-007, S0-009.
- **Blocks:** S6-014 (seat limit), S6-015 (wizard invite step).
- **Can be built in parallel with:** the invoices track, Stripe tracks, subs track, S6-011.

---

## Technical approach
*(cto-architect)*

Builds on S0-007 services (`change_member_role`, `remove_member` with the last-owner rule and audit, `system_add_member`, `activate_organization`) and the S0-006 principal and CSRF. Owns `orgs/invitations/**` (S6-001 stub service), `orgs/team_admin/**`, `auth/service.py` `get_user_emails` (one added function), `templates/email/team_invitation.*`, FE `features/team-admin/**`, `routes/join.tsx`, section `team_invitations.py`. Permission-sensitive: full review, opus. Wave 1, parallel with S6-011.

**Token design choice:** the invitation stores its own token hash instead of using S0-009 `auth_tokens`, because the flow must **look up without consuming** (preview, then sign in, then accept, and an email mismatch must not burn the link), and resending must invalidate the old link. Same primitives as S0-009: 256-bit random, HMAC-SHA256 hash with `SECRET_KEY`, token only in the URL fragment, Continue-style landing. No new library or pattern, so no decision record.

### Data / migrations
Migration `…_team_invitations` (add-only):

| Column | Type | Notes |
|---|---|---|
| `id`, `organization_id` FK | UUID | |
| `email` | varchar(320) | normalized lower-case |
| `role` | varchar(20) | `owner`, `project_manager`, `office`, `field` (CHECK) |
| `status` | varchar(10) | `pending`, `accepted`, `revoked` (expired is derived from `expires_at`) |
| `version` | int default 1 | bumped on resend and re-invite |
| `token_hash` | char(64) NULL UNIQUE | for the current version only |
| `token_version` | int NULL | version the hash belongs to |
| `invited_by_user_id`, `created_at`, `last_sent_at`, `email_sent_at`, `expires_at` | | `expires_at = last_sent_at + TEAM_INVITE_TTL_DAYS` (7) |
| `accepted_at`, `accepted_by_user_id`, `revoked_at`, `revoked_by_user_id` | NULL | |

Partial `uq (organization_id, email) WHERE status = 'pending'`; `ix (organization_id, status, created_at)`. Rows are kept (history).

### Backend
**`orgs/invitations/service.py`:**
```python
async def invite(db, ctx, rl: RateLimiter, jobs, data: InviteIn) -> InvitationOut          # members.manage
async def resend(db, ctx, rl, jobs, invitation_id) -> InvitationOut
async def revoke(db, ctx, invitation_id) -> InvitationOut
async def list_pending(db, ctx) -> list[InvitationOut]
async def system_count_pending(db, *, organization_id) -> int                               # replaces the S6-001 stub; pending and not expired
async def preview(db, rl, *, token: str, ip: str | None) -> InvitationPreviewOut            # public, never consumes
async def accept(db, rl, principal: Principal, *, token: str, ip, user_agent) -> AcceptedOut
```
- `InviteIn{email: EmailStr, role: Literal["owner","project_manager","office","field"]}` (other roles 422, AC6).
- **Invite (AC1, AC3, AC6, AC7):** org-wide limit `rl.hit("team_invite_org", org, 86400) > 50` -> 429. A user with that email already a member of this org (any internal role) -> 409 `already_member` "Already on your team", no email. `billing.entitlements.check_limit(db, organization_id=…, limit=Limit.INTERNAL_USERS, adding=1)` (no-op until S6-014). Existing pending invitation for the email -> update role, `version += 1`, clear `token_hash` (old link dies at once), new `expires_at`; else insert. Audit `member.invited {email, role}`; commit; enqueue `orgs.send_team_invitation {organization_id, invitation_id, version}` (no token in the payload, AC10).
- **Job:** re-read; skip if not pending or `version` changed. If `token_version == version and email_sent_at` is set, do nothing (retry after success). Otherwise generate a token, store `token_hash`/`token_version`, commit, send `team_invitation` (company, inviter name, role label, "Accept invitation" -> `{APP_BASE_URL}/join#token=<token>`, "Expires in 7 days"), set `email_sent_at`.
- **Resend:** pending only (else 409); `rl.hit("team_invite_resend", invitation_id, 86400) > 5` -> 429; same as re-invite (new version, new link, old link stops). **Revoke:** status `revoked`, clear hash, audit `member.invitation_revoked`.
- **Preview (AC2, AC8):** `rl.hit("team_invite_ip", ip, 900) > 30` -> 429. Lookup by hash; unknown -> 400 `invitation_invalid` (one generic answer). Known -> `InvitationPreviewOut{status: "pending" | "expired" | "revoked" | "accepted", organization_name, inviter_name, role, masked_email ("j***@example.com")}`.
- **Accept (AC2, AC3, AC7):** requires a signed-in principal (S0-006; no `TenantContext`, so the read-only gate does not apply). Lock the invitation by hash `FOR UPDATE`; unknown -> `invitation_invalid`; not pending or expired -> 409 with the status ("This invitation was already used / has expired / was revoked"). Principal email (lower-case) must equal `email`; otherwise 403 `invitation_email_mismatch` "This invitation was sent to j***@example.com" and nothing changes. Already a member -> mark accepted, return `already_member: true` with no change. Else `check_limit(… adding=0)` (S6-014 decides the accept rule), `orgs.service.system_add_member(organization_id, user_id, role)`, `activate_organization` semantics (`last_active_at = now`), set `email_verified_at` if null (inbox proven), status `accepted`, audit `member.invitation_accepted {role}`; one commit. Response `AcceptedOut{organization_id, organization_name, already_member}`. The token only ever matches its own organization's row, so it can create a membership only there (AC9).

**`orgs/team_admin/service.py`** (all `ctx.require(Perm.MEMBERS_MANAGE)`, Owner only):
```python
async def get_team(db, ctx) -> TeamOut            # members (internal roles only; clients and subs excluded) + pending invitations
async def change_role(db, ctx, membership_id, role: InternalRole) -> TeamMemberOut     # S0-007 change_member_role (last owner -> 409 last_owner)
async def remove_member(db, ctx, membership_id) -> None                               # S0-007 remove_member
```
`TeamMemberOut{membership_id, user_id, name, email, role, last_active_at, is_you}`: emails come from `auth.service.get_user_emails(db, user_ids) -> dict[UUID, str]` (new, batched) and only through this Owner-only endpoint; the S1-001 team directory is unchanged (no emails, AC4). "Last active" is `memberships.last_active_at` (last time they opened this organization; labelled "Last opened"). Removal deletes the membership through S0-007, so the next request of that user to this org gets 404 from `get_tenant_context` (sessions for other orgs continue); historical records keep the user id and name (AC5).

**Endpoints**

| Method and path | Body | Response | Auth |
|---|---|---|---|
| `GET /api/v1/team` | | `TeamOut` | `members.manage` |
| `POST /api/v1/team/invitations` | `InviteIn` | 201 `InvitationOut`; 409, 422, 429 | `members.manage` |
| `POST /api/v1/team/invitations/{id}/resend` | | `InvitationOut`; 409, 429 | `members.manage` |
| `POST /api/v1/team/invitations/{id}/revoke` | | `InvitationOut` | `members.manage` |
| `PATCH /api/v1/team/members/{membership_id}` | `{role}` | `TeamMemberOut`; 409 `last_owner` | `members.manage` |
| `DELETE /api/v1/team/members/{membership_id}` | | 204; 409 `last_owner` | `members.manage` |
| `POST /api/v1/team-invitations/preview` | `{token}` | `InvitationPreviewOut`; 400, 429 | public, CSRF |
| `POST /api/v1/team-invitations/accept` | `{token}` | `AcceptedOut`; 400, 403, 409 | signed-in principal, CSRF |

### Frontend
- `TeamSettingsPage.tsx` at `/settings/team` (nav item gated by `members.manage`): members list (cards below `md`) with role select and Remove (confirm; last-owner message from the 409), pending invitations with sent date, status ("Expired" text), Resend and Revoke; "Invite" opens `InviteSheet.tsx` (email, role radio with one-line descriptions); empty "You're the only one here. Invite your team." (AC12). `<TeamUsageHintSlot/>` stays rendered (S6-014).
- `JoinPage.tsx` at `/join` (outside `_builder`): reads `#token`, stores it in `sessionStorage` (`hb_invite_token`), removes the fragment, calls preview, shows "Join {company} as {role}" with Continue. Not signed in: "Sign in" and "Create an account" go to the S0-006 pages with `redirect=/join` (the token survives in `sessionStorage`, including the Google round trip in the same tab). Signed in: "Accept" -> on success switch the active organization (S0-007 client helper) and go to `/`; mismatch shows the masked email with "Sign out and use that email". Terminal states (used, expired, revoked, invalid) clear the stored token. 375 px, 44 px, loading and error states (AC11).

### Security and tenancy
- Owner-only management (`members.manage`); PM, Office, Field 403 and no nav entry (AC8). Every query filters `organization_id`; foreign invitation or membership ids are 404 (AC9).
- Tokens: hash only, rotated on resend, single use, never in job payloads, logs or audit data (AC10). Preview and accept answer unknown tokens identically and are rate-limited.
- Acceptance is bound to the invited email; a different signed-in user cannot use a forwarded link.
- Client and Sub roles cannot be invited here (schema).

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/orgs/test_invitations.py::test_invite_creates_pending_and_emails` (company, inviter, role, `/join#token=`) |
| AC2 | `test_accept.py::test_preview_does_not_consume`, `::test_accept_with_same_email_adds_member_and_activates`, `::test_mismatch_403_masked_not_consumed`, `::test_accept_twice_expired_revoked_messages` |
| AC3 | `::test_existing_user_keeps_other_memberships`, `::test_already_member_409_no_email` |
| AC4 | `test_team_admin.py::test_team_lists_members_with_emails_owner_only`, `::test_directory_still_without_emails`; FE `TeamSettingsPage.test.tsx` |
| AC5 | `::test_last_owner_cannot_be_demoted_or_removed`, `::test_removed_member_404_next_request`, `::test_history_kept`, audit rows |
| AC6 | `::test_invalid_email_and_role_422`, `::test_reinvite_rotates_link_old_invalid`, `::test_51st_invite_429` |
| AC7 | `::test_invite_and_accept_call_limit_hook` (spy) |
| AC8 | `test_team_permissions.py` (PM, Office, Field 403; nav hidden); `::test_unknown_token_identical_response`, rate limit 429 |
| AC9 | section `team_invitations.py` (resource `team_invitations`: list via `GET /team`, `ApiAction` resend and revoke; memberships admin actions; proof `::test_token_for_org_a_only_joins_a`) |
| AC10 | `::test_only_hash_stored`, `::test_job_payload_has_no_token`, log capture |
| AC11, AC12 | FE `JoinPage.test.tsx` (fragment removed, sign-in round trip with stored token, states at 375 px), empty state |

### Risks / open questions
1. **S0-006 gap check:** sign-up and Google sign-in must honour `redirect=/join` through `safe_redirect` (S0-009 provides `safe_redirect`; confirm the sign-up page passes it).
2. "Last active" is approximated by `memberships.last_active_at` (updated when the user opens or switches to the organization); a true activity timestamp would need a write per request. Recommendation: accept the approximation, labelled "Last opened".
3. Invite while read-only is blocked by the gate (an invite is a write); accepting an earlier invite still works.

### Work split and order
1. backend-dev (opus): migration, invitation and team services, job and template, `get_user_emails`, routers, section, tests.
2. frontend-dev (opus, auth flow): team page, invite sheet, join page, tests.
3. Wave 1; blocks S6-014 and S6-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
