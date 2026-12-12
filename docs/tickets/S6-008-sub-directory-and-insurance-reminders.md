# S6-008: Subcontractor directory with insurance expiry and reminders

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M14 Sub/vendor access (directory) |
| Size | M |
| Dependencies | S6-001, S1-002, S3 (`notify()`) |
| Branch | `ticket/S6-008-sub-directory-and-insurance-reminders` |

---

## User story
As a **project manager or office user**, I want **one list of my subcontractors with their trade, contact details and insurance expiry date, and a reminder before insurance expires**, so that **I can find the right sub fast and never let a sub work with expired insurance**.

## Context
MVP spec M14: "Org-level sub directory: company, trade, contacts, insurance expiration date (just a reminder field in the MVP)." S1-002 contacts already hold type `sub` or `vendor`, company, name, email, phone and trade (shown for sub and vendor). **Part A** adds a focused "Subcontractors" area on top of those contacts and one new field, the insurance expiry date, without creating a second record for the same company. Interface assumed from S1-002: contacts service (find, search, create, get-or-create, summaries) extended with the insurance date by the architect through the contacts module's service or a sub-profile owned by this module; the architect decides, keeping one person or company stored once. **Part B** is a daily cron (slot from S6-001) that notifies the builder team through S3 `notify()` (in-app and email); reminders go to the builder, never to the sub, in this sprint.

## Acceptance criteria

### Part A: directory
- [ ] AC1: Given a user with `contacts.manage`, when they open "Subcontractors", then they see the organization's contacts of type sub, with company, main contact name, trade, phone, email, insurance status and portal access status, searchable by company, name, trade, email or phone (case-insensitive, partial), filterable by trade and by insurance status, paginated, sorted by company.
- [ ] AC2: Given the list, when the user adds a subcontractor, then the form asks for company (required), contact name, email, phone, trade (a suggested list of common trades such as Electrical, Plumbing, HVAC, Framing, Drywall, Painting, Roofing, plus free text up to 60 characters), insurance expiry date and notes; it is saved as a contact of type sub, so it also appears in Contacts and in assignee pickers (S4).
- [ ] AC3: Insurance status is derived from the date in the organization's time zone: "No date" (unknown), "Valid", "Expiring soon" (within 30 days) and "Expired". Expired and expiring subs show a clear text badge (not color only). The date cannot be set to an invalid value; a past date is allowed (it just shows Expired).
- [ ] AC4: Editing and archiving: a sub can be edited; archiving removes it from lists and pickers but keeps its history (S1-002 AC4); archiving also revokes any portal access (S6-009 AC5).
- [ ] AC5: Duplicate check: creating a sub with an email that already exists in the organization shows the S1-002 "possible duplicate" choice (open existing, or save anyway).
- [ ] AC6: A contact of type vendor is not in this list but can be changed to sub from its detail screen (type change is audited); a client contact cannot be turned into a sub here.
- [ ] AC7: Detail screen: shows the contact details, insurance date and status, portal access status (from S6-009: Never invited, Active, Revoked, Expired; placeholder until then), and the jobs and open items assigned to this sub when S4 provides them (hidden when empty).
- [ ] AC8: Permissions: Owner, Project Manager and Office (`contacts.manage`) can read and write. Field, Client and Sub get 403 on every endpoint and do not see the nav entry. Field can still see the name of a sub assigned to an item through the contact summary interface (S1-002 AC11), unchanged.
- [ ] AC9: Tenancy: another organization cannot list, read, edit or archive these subs (404); the same email may exist in two organizations; registered in the isolation registry; the insurance-date storage has isolation tests.
- [ ] AC10: Audit: changes to the insurance expiry date are written to `audit_log` (it is a compliance record).
- [ ] AC11: Mobile: list becomes cards at 375 px with tap-to-call and tap-to-email, 44 px targets; empty state "Add your first subcontractor"; search with no match shows "No subcontractors match".

### Part B: insurance expiry reminders
- [ ] AC12: Given a non-archived sub with an insurance expiry date, when today (organization time zone) is 30 days before, 7 days before, or the day the insurance expires, then the Owner, the Project Manager users who have `contacts.manage`, and Office users receive one notification per step (in-app plus email by their preferences) naming the sub, trade and date, linking to the sub.
- [ ] AC13: Each step is sent at most once per sub per expiry date, even if the cron runs twice or fails and retries (idempotent). Changing the date to a new later date starts a new sequence; changing it to an earlier date does not re-send steps that already passed.
- [ ] AC14: A sub already expired when the date is first entered gets one "expired" notice, not the past steps; subs with no date or archived get none.
- [ ] AC15: A sub that is currently assigned to schedule items in the next 14 days (when S4 provides this) is flagged in the message as "assigned to upcoming work".
- [ ] AC16: Cron: requires the cron secret (401 otherwise); work is enqueued; one organization's failure does not stop the others; a run with 5,000 subs finishes within limits.
- [ ] AC17: Time zone: a test with two organizations in different zones shows the same instant gives different "today" and different step days.
- [ ] AC18: Permissions and tenancy: notifications go only to users of the same organization with the roles above; Field users are not notified; an organization cannot trigger or see another's reminders; registered in the isolation registry as a scoped system route (global cron handler with reason).
- [ ] AC19: Mobile: the in-app notification and email render correctly at 375 px (email is single column).
- [ ] AC20: Edge cases: leap day dates, month ends, a date exactly 30 days away, and an organization with no eligible users (nothing sent, no error).

## Out of scope
- Uploading certificates of insurance, license numbers, W-9 or 1099 data, prequalification, ratings, bids (Phase 4).
- Emailing subs about expiry, blocking assignment of expired subs, SMS.
- Access links (S6-009).
- Multiple people per sub company in one record (see Notes in S6-001: add each person as a contact with the same company name).

## Dependencies
- **Depends on:** S6-001 (cron slot, nav), S1-002 (contacts), S3 notifications.
- **Blocks:** nothing hard; S6-009 shows the access status in the detail screen (agree the interface first).
- **Can be built in parallel with:** the invoices track, Stripe tracks, billing track, S6-009.

---

## Technical approach
*(cto-architect)*

Layout and rules: `docs/architecture/sprint6-get-paid-layout.md`. A sub stays **one row in `contacts`** (S1-002); this ticket adds two columns there and a focused sub-package `app/modules/contacts/subs/` that calls `contacts.service` (same module, so it may also read `contacts.models` for its list query). Owns `contacts/subs/**`, creates `schedule/service_sub.py` (one function; S6-010 extends it later), the `contacts/models.py` column edit (no email template: reminders use `notify`), FE `features/subs/**` except `slots/SubAccessSlot.tsx`, a "Make this a subcontractor" button in S1-002 `features/contacts/ContactDetail*` (edit listed in the layout), section `subs_directory.py`. Parallel with S6-009 (disjoint files; S6-009 fills the access slot and status stub). Size M, standard review (no money), sonnet.

### Data / migrations
Migration `…_sub_insurance` (add-only):
- `contacts.insurance_expires_on date NULL`, `contacts.insurance_updated_on date NULL` (org-local date the expiry date was last set or changed; drives AC13 and AC14). Partial index `ix_contacts_org_insurance (organization_id, insurance_expires_on) WHERE type = 'sub' AND deleted_at IS NULL AND insurance_expires_on IS NOT NULL`.
- `sub_insurance_reminders(id, organization_id FK, contact_id FK contacts, expires_on date, step varchar(10) ('before_30', 'before_7', 'expired'), status varchar(8) ('sent', 'skipped'), created_at)` with `uq (organization_id, contact_id, expires_on, step)` and `ix (organization_id, created_at)`. Never deleted.

### Backend
**Schemas (`contacts/subs/schemas.py`):**
- `InsuranceStatus = Literal["no_date", "valid", "expiring_soon", "expired"]` (`expiring_soon`: `today <= d <= today + 30`; `expired`: `d < today`).
- `SubCreate{company: str 1..120 (required), name?: ≤120, email?: EmailStr, phone?, trade?: ≤60, insurance_expires_on?: date, notes?: ≤2000, confirm_duplicate: bool = False}`; `SubUpdate` all optional (PATCH via `model_fields_set`). Dates between 2000-01-01 and 2100-12-31 (else 422).
- `SubListItem{id, company, name, trade, phone, email, insurance_expires_on, insurance_status, access_status}`; `SubOut = SubListItem + {notes, archived, insurance_updated_on, access: SubAccessStatusOut, upcoming_assignments: list[UpcomingAssignmentOut]}`; `class SubPage(CursorPage[SubListItem])`.
- `access_status` comes from `sub_portal.access.service.get_access_statuses(db, ctx, ids)` (S6-001 stub returns `never_invited`; S6-009 fills it).

**Service (`contacts/subs/service.py`, every endpoint function `ctx.require(Perm.CONTACTS_MANAGE)`):**
```python
async def list_subs(db, ctx, *, q: str | None, trade: str | None, insurance_status: InsuranceStatus | None, cursor: str | None, limit: int = 50) -> SubPage
async def list_trades(db, ctx) -> list[str]                         # distinct trades in use (filter options) merged with SUGGESTED_TRADES
async def get_sub(db, ctx, contact_id) -> SubOut                    # 404 unless type sub in ctx org (archived readable)
async def create_sub(db, ctx, data: SubCreate) -> SubOut            # contacts.service.create_contact(type="sub", …, confirm_duplicate) then sets insurance columns in the same transaction
async def update_sub(db, ctx, contact_id, data: SubUpdate) -> SubOut
async def archive_sub(db, ctx, contact_id) -> None                  # contacts.service.archive_contact + sub_portal.access.service.system_revoke_for_contact(reason="archived")
async def convert_vendor_to_sub(db, ctx, contact_id) -> SubOut      # vendor only (client or sub -> 409 cannot_convert); audit contact.type_changed {from: vendor, to: sub}
def insurance_status(expires_on: date | None, today: date) -> InsuranceStatus   # pure
```
- List query: `contacts` with `organization_id = ctx.organization_id AND type = 'sub' AND deleted_at IS NULL`; search reuses the S1-002 `search_text` trigram predicate plus `lower(trade) LIKE`; trade filter `lower(trade) = lower(:trade)`; insurance filter as date predicates against `today = orgs.org_today(ctx)`; order and keyset `(lower(coalesce(company, name)), id)` with S1-001 cursor helpers.
- Duplicate check (AC5): `PossibleDuplicateError` from `create_contact` is mapped in the subs router to the same 409 `ContactDuplicateConflict` body as S1-002 (reuse its schema), so the S1 `DuplicateContactDialog` is reused.
- Insurance writes: when `insurance_expires_on` changes, set `insurance_updated_on = org_today` and write `audit.service.record(action="contact.insurance_changed", entity contact, data {from, to})` (AC10). Plain contact fields go through `contacts.service.update_contact` (no audit, as S1-002).
- Changing `type` away from sub through the generic contacts PATCH is not blocked in S6; such a contact simply leaves this list and its sub sessions fail the type check (S6-009).

**Endpoints** (`router = APIRouter(prefix="/subcontractors", tags=["subcontractors"])`, `require_permission(Perm.CONTACTS_MANAGE)` on every route):

| Method and path | Request | Response |
|---|---|---|
| `GET /api/v1/subcontractors` | `q?`, `trade?`, `insurance_status?`, `cursor?`, `limit?` | `SubPage` |
| `GET /api/v1/subcontractors/trades` | | `list[str]` |
| `POST /api/v1/subcontractors` | `SubCreate` | 201 `SubOut`; 409 `ContactDuplicateConflict`; 422 |
| `GET /api/v1/subcontractors/{contact_id}` | | `SubOut`; 404 |
| `PATCH /api/v1/subcontractors/{contact_id}` | `SubUpdate` | `SubOut` |
| `POST /api/v1/subcontractors/{contact_id}/archive` | | 204 |
| `POST /api/v1/subcontractors/{contact_id}/convert-from-vendor` | | `SubOut`; 409 |

**AC7 / AC15, assignments:** the detail screen uses S4-014 `schedule.service.list_upcoming_assignments_for_contact(db, ctx, *, contact_id, days=14) -> list[UpcomingAssignmentOut]` (items and tasks; `SubOut.upcoming_assignments` = that list, hidden when empty). The reminder job has no `TenantContext`, so this ticket creates `schedule/service_sub.py` with one system function, `system_upcoming_assignment_counts(db, *, organization_id, contact_ids, days=14) -> dict[UUID, int]`, built on the same S4 query (`audience_items_clause` for items, assignee contact for tasks) and never re-implementing the rule; S6-010 later extends the same file (sequential, wave 1 then wave 2).

**Part B, reminders (`contacts/subs/cron.py`, `jobs.py`)**
- `cron.run(db, jobs, settings, *, now)` (replaces the S6-001 stub behind `/api/cron/sub-insurance`, CRON_SECRET checked by the S0 cron dependency, 401 otherwise): keyset batches of 500 `SELECT DISTINCT organization_id FROM contacts WHERE type='sub' AND deleted_at IS NULL AND insurance_expires_on IS NOT NULL AND insurance_expires_on <= (now at UTC)::date + 31`; enqueue `contacts.sub_insurance_for_org {organization_id, run_at}` each. Nothing else in the request (AC16).
- Job `sub_insurance_for_org`: `today = orgs.system_org_today(db, organization_id=…, now=run_at)`; recipients `orgs.system_user_ids_with_permission(perm=CONTACTS_MANAGE)` (Owner, PM, Office; never Field); none -> return (AC20). For each candidate sub (batches of 500, each in `begin_nested()`, errors logged to Sentry and skipped):
  - `d = insurance_expires_on`, `u = insurance_updated_on`. Triggers: `before_30 = d - 30`, `before_7 = d - 7`, `expired = d`.
  - If `today >= d`: the step is `expired` (sent once per `d`, whatever `u` is, AC14).
  - Else the step is the latest of `before_7`, `before_30` with `trigger <= today` **and** `trigger >= u` (a date entered or moved after a trigger day never sends that past step, AC13, AC14). Earlier steps not yet stored are inserted as `skipped`.
  - `INSERT … ON CONFLICT DO NOTHING RETURNING id`; only a new row proceeds (idempotent across reruns and retries, AC13); `notify("sub.insurance_expiring", recipients, title "<Company> insurance expires <date>" or "… expired <date>", body with trade and "Assigned to upcoming work" when `system_upcoming_assignment_counts` (one batched call per job batch) is > 0, link `/subcontractors/{id}`, dedupe_key f"sub.insurance:{contact_id}:{d}:{step}", email_action_label="View subcontractor")`.
  - New date later than the old one gives new keys, so a new sequence starts (AC13).
- Date math uses `datetime.date` arithmetic only (leap days and month ends are plain day offsets, AC20).

### Frontend
- `SubsPage.tsx` at `/subcontractors` (nav entry from S6-001 gated by `contacts.manage`): search (debounced 250 ms, `q` in the URL), trade select (`GET /subcontractors/trades`), insurance status select; table at `md+`, cards below with tap-to-call and tap-to-email (44 px); status as text badges ("Expired", "Expiring soon", "No date"); access status text; `LoadMoreButton`; empty states "Add your first subcontractor" and "No subcontractors match" (AC11).
- `SubForm.tsx` (create and edit sheet): company required, name, email, phone, trade as a combobox with the suggested list (Electrical, Plumbing, HVAC, Framing, Drywall, Painting, Roofing, Concrete, Flooring, Cabinets, Tile, Insulation, Landscaping) plus free text ≤ 60, native date input for insurance expiry, notes. 409 opens the S1 `DuplicateContactDialog`.
- `SubDetailPage.tsx`: details, insurance date and status, `<SubAccessSlot contactId/>` (S6-009), upcoming assignments block (items and tasks with project and dates) when the list is not empty, Edit and Archive (confirm text: "Archiving also removes their portal access").
- S1-002 contact detail: "Make this a subcontractor" for vendor contacts with `contacts.manage` (calls `convert-from-vendor`, then navigates to the sub).
- Queries under `["org", orgId, "subs", …]`; generated client only.

### Security and tenancy
- Every query filters `organization_id = ctx.organization_id` and `type = 'sub'`; foreign or non-sub ids return 404 (AC9). The same email may exist in two organizations (no unique index).
- Field, Client and Sub get 403 from the permission dependency (AC8); Field keeps seeing sub names through `get_contact_summaries` (unchanged).
- Reminders only reach users of the same organization holding `contacts.manage`; jobs take `organization_id` from rows they selected and filter every query by it (AC18).
- The cron route is in `GLOBAL_ROUTES` with a reason (S6-001); the per-org job is covered by `sub_insurance_reminders` tenant tests.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/contacts/test_subs_directory.py::test_list_search_filters_sort_pagination` (company, name, trade, email, phone partial; trade and status filters; vendor and client never listed) |
| AC2, AC5 | `::test_create_sub_is_a_contact` (appears in `/contacts` and summaries), `::test_duplicate_email_409_then_save_anyway` |
| AC3 | `test_insurance_status.py` (pure: no date, today, today+30, today+31, yesterday); `::test_status_uses_org_timezone`; invalid date 422 |
| AC4 | `::test_archive_hides_and_calls_revoke` (spy on `system_revoke_for_contact`), history still readable |
| AC6 | `::test_vendor_converts_with_audit`, `::test_client_cannot_convert_409` |
| AC7 | FE `SubDetailPage.test.tsx` (access slot rendered, assignments hidden when null) |
| AC8 | `test_subs_permissions.py` (Owner/PM/Office 200; Field, Client, Sub 403 on all routes); FE nav hidden for Field |
| AC9 | section `subs_directory.py` (resource "subcontractors": list, get, patch, `ApiAction` archive and convert; `sub_insurance_reminders` with `RecordRef(contact)` and no API); `::test_same_email_two_orgs` |
| AC10 | `::test_insurance_change_audited` (from and to) |
| AC11, AC19 | FE `SubsPage.test.tsx` (cards at 375 px, tel/mailto links, empty and no-match), notification and email snapshot of the `sub.insurance_expiring` rendering |
| AC12 | `tests/contacts/test_sub_insurance_reminders.py::test_steps_on_their_days` (recipients Owner, PM, Office; never Field) |
| AC13 | `::test_cron_twice_one_notice`, `::test_job_retry_one_notice`, `::test_later_date_new_sequence`, `::test_earlier_date_no_resend_of_passed_steps` |
| AC14 | `::test_entered_already_expired_one_expired_notice`, `::test_no_date_and_archived_none` |
| AC15 | `::test_upcoming_work_flag` (sub assigned to a sub-visible item in 10 days flagged; 20 days not; hidden item not counted, per `audience_items_clause`) |
| AC16 | `test_sub_insurance_cron.py` (401 without secret; only enqueues; failing org does not stop others; 5,000 subs within limits) |
| AC17 | `::test_two_orgs_two_zones_same_instant` |
| AC18 | `::test_notifications_same_org_only` |
| AC20 | `::test_leap_day_month_end_exactly_30_days`, `::test_org_without_eligible_users` |

### Risks / open questions
1. Assignments use S4-014 `list_upcoming_assignments_for_contact` (detail) and the new `schedule/service_sub.system_upcoming_assignment_counts` (reminder job); `schedule/service_sub.py` is created here and extended by S6-010 afterwards.
2. The generic S1 contacts PATCH can still change a sub's type or archive it without the S6 audit or revoke call; access is still enforced (S6-009 checks type and archived on every request). Recommendation: accept for MVP.
3. `sub.insurance_expiring` is declared in `notifications/events/subs.py` (S6-001, S3-001 collector).

### Work split and order
1. backend-dev: migration, subs service and router, cron and job, section, tests.
2. frontend-dev: `make gen-api`; list, form, detail, contact-detail button, tests.
3. Wave 1, parallel with S6-002 PR 1, S6-005, S6-009, S6-011, S6-013.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
