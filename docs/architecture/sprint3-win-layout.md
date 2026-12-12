# Sprint 3: "Win" (proposals, signatures, notifications, comments, conversion), module layout and file ownership

*cto-architect, 2026-12-12. Applies to S3-001 .. S3-014. Builds on the S1-001 contract (module registry, tenancy sections, `RecordRef`/`ScopedRoute`/`ApiAction`, public mount without CSRF, merge rules for generated files and Alembic heads) and the S2 interfaces in `docs/architecture/sprint2-estimates-layout.md`.*

The goal: after S3-001 has merged, every other S3 ticket edits only the files assigned to it below, so tickets in the same wave can be built in parallel worktrees. S3-001 lays down every shared edit (registry, permissions, enums, routers, slots, collectors, core helpers, service additions to S0/S1 modules). Later tickets fill stubs or add new files; they never edit a frozen file.

Decision records for this sprint: **DR-0010** (signature font, pypdf and axe tooling; proposed) and **DR-0011** (document access links; proposed). Both must be accepted before S3-003/S3-011 (font) and S3-008 (links) start. Rich text uses Tiptap (already in the tech stack) with a pure-Python allow-list sanitizer (`core/richtext.py`), so no sanitizer library and no DR. `signature_pad` is already in the tech stack.

## Build order (waves)

| Wave | Tickets (parallel inside a wave) | Needs merged |
|---|---|---|
| 0 | S3-001 | Sprint 2 (S2-001, S2-005, S2-006, S2-009 at least) |
| 1 | S3-002, S3-003, S3-004 | S3-001 |
| 2 | S3-005 (needs S3-004), S3-006 (needs S3-002) | wave 1 as listed |
| 3 | S3-007 (needs S3-005, S3-006), S3-008 (needs S3-003, S3-006), S3-012 (needs S3-006) | wave 2 |
| 4 | S3-009 (needs S3-007, S3-008) | wave 3 |
| 5 | S3-010 (needs S3-003, S3-009) | S3-009 |
| 6 | S3-011 (needs S3-007, S3-010), S3-013 (needs S3-004, S3-009, S3-010, S3-012) | S3-010 |
| 7 | S3-014 | all |

Changes from the PM's dependency lists: **S3-012 now also depends on S3-006** (it reads the signed proposal total and moves a lead's proposals through S3-006's service). If S3-007 is split as recommended (S3-007a document, preview and comments; S3-007b PDF), S3-009 needs only S3-007a and S3-011 needs S3-007b.

## Backend

```
backend/app/core/after_commit.py         # S3-001 (frozen): defer, commit_and_run_deferred
backend/app/core/events.py               # S3-001 (frozen): publish, publish_after_commit
backend/app/core/canonical.py            # S3-001 (frozen): canonical_json_bytes, sha256_hex, content_hash
backend/app/core/public.py               # S3-001 (frozen): public_document_headers, link_bearer_token, LinkToken
backend/app/core/storage.py              # S3-001 appends put_object_if_absent, get_object_bytes
backend/app/core/richtext.py             # S3-002 (new): RichTextIn, sanitize_doc, is_empty, to_plain_text, render_html
backend/app/core/pdf.py                  # S3-007 (new): render_pdf, render_pdf_async, pdf_key, store_pdf, render_and_store_pdf, pdf_download_url
backend/app/core/permissions.py          # S3-001: Perm.PROPOSALS_VIEW (+ data migration for existing orgs)
backend/app/modules/registry.py          # S3-001 (frozen again after)
backend/app/models_registry.py           # S3-001 (frozen again after)
backend/app/modules/orgs/service.py      # S3-001 appends MemberAccess, system_get_member_access
backend/app/modules/leads/service.py     # S3-001 appends get_lead_target, advance_to_proposal_sent, system_get_lead_brief
backend/app/modules/leads/lead_forms/public_service.py  # S3-001: publish LeadCreatedEvent after commit
backend/app/modules/leads/router.py      # S3-001 includes conversion.router
backend/app/modules/leads/jobs.py        # S3-001 merges subscribers.JOBS
backend/app/modules/leads/subscribers/__init__.py       # S3-001 (frozen): ON_CREATED_FROM_FORM, JOBS
backend/app/modules/leads/subscribers/new_lead_notify.py # stub S3-001 -> S3-013
backend/app/modules/leads/conversion/{__init__,schemas,service,router}.py   # router stub S3-001 -> S3-012
backend/app/modules/leads/conversion/hooks.py           # S3-001 (frozen): ProjectConverted, project_converted_hooks, run_project_converted_hooks
backend/app/modules/projects/service.py  # S3-005 edits require_visible_project(include_archived) + ProjectRef.archived (only S3 ticket touching it)
backend/app/modules/projects/service_conversion.py      # S3-012 (new)
backend/app/modules/projects/models.py   # S3-012 adds lead_id (only S3 ticket touching it)
backend/app/modules/contacts/service.py  # S3-012 appends system_get_contact_summaries (only S3 ticket touching it)
backend/app/modules/auth/service.py      # S3-004 appends get_user_email (only S3 ticket touching it)

backend/app/modules/proposals/            # tags "proposals" and "public"
  __init__.py  enums.py  events.py  models.py  router.py  public_router.py  jobs.py    # S3-001 (frozen)
  subscribers/__init__.py                 # S3-001 (frozen): SUBSCRIBERS, JOBS
  subscribers/sent_pdf.py                 # stub S3-001 -> S3-007
  subscribers/signed_pdf.py               # stub S3-001 -> S3-011
  subscribers/signed_conversion.py        # stub S3-001 -> S3-013
  subscribers/notifications.py            # stub S3-001 -> S3-013 (viewed, declined, signed)
  templates/{models,schemas,service,router,starter}.py      # S3-002
  core/{models,schemas,snapshot,schedule,status,queries,service,router}.py   # S3-006 (queries.py and status.py are same-module helpers for S3-007..S3-013)
  document/{builder,schemas,service,router,jobs,models}.py  # S3-007
  sending/{models,schemas,hashing,service,router,jobs}.py   # S3-008
  public/{schemas,service,router}.py      # S3-009 (resolve_public_proposal reused by S3-010, S3-011)
  signing/{schemas,service,router,public_router}.py         # S3-010
  signed_copy/{models,schemas,service,router,public_router,jobs}.py   # S3-011

backend/app/modules/access_links/{models,service,errors}.py # S3-008 (DR-0011)
backend/app/modules/signatures/{models,schemas,service,consent,validation,public_router}.py   # S3-003
backend/app/modules/signatures/certificate.py              # S3-011 (new file in the S3-003 module)
backend/app/modules/notifications/{models,schemas,service,router,jobs}.py   # S3-004
backend/app/modules/notifications/events/{__init__,types}.py  # S3-001 (frozen collector)
backend/app/modules/notifications/events/{proposals,comments,leads}.py      # S3-001 (event keys)
backend/app/modules/comments/{models,schemas,service,router}.py             # S3-005
backend/app/modules/comments/enums.py, targets/{__init__,base}.py           # S3-001 (frozen)
backend/app/modules/comments/targets/{project,lead}.py                      # stub S3-001 -> S3-005
backend/app/modules/comments/targets/proposal.py                            # stub S3-001 -> S3-007

backend/app/templates/email/proposal_sent.*.j2     # S3-008
backend/app/templates/email/signed_copy.*.j2       # S3-011
backend/app/templates/email/notification.*.j2      # S3-004 (mentions and all S3-013 events use it)
backend/app/templates/pdf/_layout.html.j2, _proposal_body.html.j2, proposal.html.j2, _selftest.html.j2   # S3-007
backend/app/templates/pdf/_signature_certificate.html.j2, proposal_signed.html.j2  # S3-011
backend/app/static/fonts/DancingScript-Regular.ttf # S3-011 (DR-0010)

backend/app/dev/e2e_sales_fixtures.py              # S3-014 (+ one include line in dev/router.py)

backend/tests/tenancy/sections/                    # empty files by S3-001, one owner each:
  proposals_templates.py (S3-002)  signatures.py (S3-003)  notifications.py (S3-004)  comments.py (S3-005)
  proposals_core.py, proposals_content.py (S3-006)  proposals_document.py (S3-007)
  proposals_send.py, access_links.py (S3-008)  proposals_public.py (S3-009)  proposals_signing.py (S3-010)
  proposals_signed_copy.py (S3-011)  lead_conversion.py (S3-012)
```

**Migrations.** One add-only migration per ticket that adds tables: S3-001 (permission data), S3-002, S3-003, S3-004, S3-005, S3-006, S3-007, S3-008, S3-011, S3-012. Parallel branches will both create Alembic heads: the second to merge rebases and re-points `down_revision` to the current head (S1-001 rule); never a merge migration.

## Frontend

```
frontend/src/app/nav.ts                         # S3-001: collector over ./nav/*.nav.ts (frozen)
frontend/src/app/nav/*.nav.ts                   # one file per nav item (S3-001 moves existing ones; adds proposals.nav.ts)
frontend/src/features/projects/frame/projectTabs.ts   # S3-001: collector over ./tabs/*.tab.ts, exports PROJECT_TABS (frozen)
frontend/src/features/projects/frame/tabs/*.tab.ts    # one file per project tab
frontend/src/features/projects/frame/slots/ProjectSourceLeadSlot.tsx   # stub S3-001 -> S3-012
frontend/src/features/orgs/perms.ts             # S3-001: proposalsView
frontend/src/lib/datetime.ts                    # S3-001: formatDateTime, formatDate, useOrgTimeZone
frontend/src/components/layout/PublicLayout.tsx # S3-001
frontend/src/components/ui/{popover,tabs,radio-group,scroll-area}.tsx   # S3-001 (shadcn)
frontend/src/components/richtext/{RichTextEditor,RichTextView}.tsx      # S3-002
frontend/src/routes/_builder/proposals/*, projects/$projectId/{proposals,discussion}.tsx,
  settings/{proposal-templates,notifications}.tsx, notifications.tsx, p/$token.tsx   # S3-001 (thin, frozen)

frontend/src/features/proposals/
  templates/**                     # S3-002 (+ ProposalsSubNav)
  list/**, lead/LeadProposalsSlot.tsx, project/ProjectProposalsTab.tsx, detail/ProposalHeaderSlot.tsx,
  detail/slots/ProposalContentSlot.tsx, editor/**                       # S3-006
  document/**, detail/slots/{ProposalDocumentSlot,ProposalDiscussionSlot}.tsx   # S3-007
  sending/**, detail/slots/ProposalSendSlot.tsx                          # S3-008
  public/** (PublicProposalPage, DeclineDialog, states)                  # S3-009
  public/slots/PublicSignSlot.tsx, public/signing/**, detail/slots/ProposalSignatureSlot.tsx   # S3-010
  public/slots/PublicSignedCopySlot.tsx, signed-copy/**, detail/slots/ProposalSignedCopySlot.tsx   # S3-011
  detail/slots/ProposalAutomationSlot.tsx                                # S3-013
  detail/ProposalDetailFrame.tsx                                         # S3-001 (frozen)
frontend/src/features/signatures/**                  # S3-003 (SignatureCapture, useConsent)
frontend/src/features/notifications/**               # S3-004 (bell placeholder by S3-001)
frontend/src/features/comments/**                    # S3-005 (CommentsPanel, slots/LeadDiscussionSlot, ProjectDiscussionTab, DiscussionTabBadge)
frontend/src/features/leads/conversion/**            # S3-012 (LeadConvertSlot, ConvertLeadDialog)
e2e/tests/win-demo.spec.ts, e2e/helpers/{mailpit,sales,a11y,signature}.ts   # S3-014
```

`frontend/src/api/schema.d.ts` (generated) conflicts on every parallel merge: the second branch to merge rebases and re-runs `make gen-api`; never hand-merge it (S1-001 rule).

## Conflict-avoiding collectors (for Sprints 4–6)

Every list that several tickets extend is a directory collected by a frozen file. Later sprints add one file per item and never edit the collector.

| Extension point | Add a file | Collector (frozen) |
|---|---|---|
| Sidebar navigation | `frontend/src/app/nav/<name>.nav.ts` exporting `NAV_ITEM` (`order`) | `src/app/nav.ts` |
| Project tabs | `frontend/src/features/projects/frame/tabs/<name>.tab.ts` exporting `TAB` (`order`, optional `Badge`) | `projectTabs.ts` (`PROJECT_TABS`) |
| Notification event keys | `backend/app/modules/notifications/events/<module>.py` exporting `EVENTS` | `notifications/events/__init__.py` |
| Comment targets | `backend/app/modules/comments/targets/<type>.py` exporting `TARGET` | `comments/targets/__init__.py` |
| Proposal event subscribers | new job file under `proposals/subscribers/`; only adding to `SUBSCRIBERS` requires a wiring ticket | `proposals/subscribers/__init__.py` |
| "Project converted" (in-transaction) | `backend/app/modules/<module>/on_project_converted.py` exporting `HOOK` and `ORDER` (S5: `budget/on_project_converted.py`, ORDER 10) | `leads/conversion/hooks.py` (discovers by module name; leads imports no subscriber) |

**Navigation orders in use:** dashboard 10, leads 20, contacts 30, projects 40, estimates 50, proposals 55, catalog 60. Free for later sprints: schedule/calendar 45, daily logs 47, change orders 57, invoices 65, settings 90+.

**Project tab orders:** overview 10, files 20, estimate 30, proposals 40, discussion 90 (S3). **Reserved:** schedule 50, tasks 55, daily logs 60, change orders 70, budget 75, invoices 80. Each sprint's wiring ticket creates its tab files (stub component allowed) so feature tickets never touch the collector.

## Reusable interfaces for Sprints 4–6

All functions take `db: AsyncSession` first. `ctx` functions enforce permissions and tenancy; `system_` functions take an explicit `organization_id` that must come from a server-resolved record (never from a request body). Functions with `commit: bool` default to not committing unless stated; callers finish with `core.after_commit.commit_and_run_deferred(db)` when they used `notify`, `defer` or `publish_after_commit`.

**After-commit work and events (S3-001)**
```python
core.after_commit.defer(db, fn, *, name: str) -> None
core.after_commit.commit_and_run_deferred(db) -> None
core.events.publish(job_names, payload) -> None
core.events.publish_after_commit(db, job_names, payload) -> None
proposals.events.publish_proposal_event(db, ProposalEvent) -> None
```

**Hashing and public endpoints (S3-001)**
```python
core.canonical.canonical_json_bytes(value) -> bytes        # rejects float/Decimal/datetime/UUID: pass strings
core.canonical.content_hash(value) -> str                   # SHA-256 hex
core.public.public_document_headers                         # router dependency for public document routes
core.public.LinkToken                                       # Authorization: Bearer <token> dependency
```

**Rich text (S3-002)**: `core.richtext.RichTextIn`, `sanitize_doc(doc) -> RichTextDoc`, `is_empty(doc) -> bool`, `to_plain_text(doc: RichTextDoc | None) -> str` (blocks joined by newlines, list items prefixed; callers cut excerpts themselves), `render_html(doc) -> Markup` (PDF and email). Frontend `RichTextEditor` / `RichTextView`.

**Signatures (S3-003; change orders S5, lien waivers later)**
```python
signatures.service.document_hash(content: Mapping) -> str                # THE public document hash for any signable type
signatures.service.verify(signature: SignatureOut, content: Mapping) -> bool
signatures.service.system_record_signature(db, *, organization_id, signable: SignableRef, signer_email,
    signer_contact_id, capture: SignatureCaptureIn, content: Mapping, expected_document_hash: str | None,
    ip: str | None, user_agent: str | None, signer_user_id: UUID | None = None,
    commit: bool = False) -> SignatureRecord      # 409 document_changed / already_signed
    # SignableRef{type, id}: any snake_case type, e.g. "change_order". Portal clients (DR-0021) pass signer_user_id
    # plus their client contact id and email from the session; access-link signers (S3 proposals) pass signer_user_id=None.
signatures.service.list_signatures(db, ctx, signable: SignableRef) -> list[SignatureOut]
signatures.service.get_signature_record(db, ctx, signature_id) -> SignatureRecord
signatures.service.get_signature_image(db, ctx, signature_id) -> bytes                     # NotFoundError if foreign or typed
signatures.service.system_get_signature_record(db, *, organization_id, signature_id) -> SignatureRecord | None
signatures.service.system_get_signature_image(db, *, organization_id, signature_id) -> bytes | None
signatures.certificate.build_certificate(record, image, *, document: CertificateDocument, time_zone) -> SignatureCertificateData   # S3-011
templates/pdf/_signature_certificate.html.j2 macro signature_certificate(cert)                                                 # S3-011
```
Frontend: `features/signatures/SignatureCapture` (`defaultName`, `email`, `consent`, `submitLabel`, `onSubmit(payload: SignatureCapturePayload)`), `useConsent()`. S5 change orders sign as a signed-in portal client (DR-0021): S5 calls `system_record_signature(..., signer_user_id=<portal user>, signer_contact_id=<client contact>)` and `get_signature_record`; the "request" is a portal sign-in link email, not an access link.

**Access links (S3-008, DR-0011; proposals, and potentially invoices viewed without an account. Not used for S5 change orders, which use portal sign-in links per DR-0021)**
```python
access_links.service.issue_link(db, *, organization_id, subject_type, subject_id, recipient_email, recipient_contact_id,
    revision, ttl: timedelta, created_by_user_id) -> LinkRecord
access_links.service.link_token(db, *, organization_id, link_id) -> str      # re-derive for re-sends; never store or log
access_links.service.link_url(token, *, path_prefix: str) -> str
access_links.service.resolve_link(db, token, *, subject_type) -> LinkRecord  # LinkInvalidError (404 link_invalid)
access_links.service.revoke_links(db, *, organization_id, subject_type, subject_id, reason, except_link_id=None) -> int
access_links.service.extend_link(db, *, organization_id, link_id, expires_at) -> None
access_links.service.get_active_link(db, *, organization_id, subject_type, subject_id) -> LinkRecord | None
```
A new document type adds its own public router under its module (tag `public`, `GLOBAL_ROUTES` entry, `public_document_headers`, a `resolve_public_<thing>` like S3-009's) and a frontend route under `/p/...` or a sibling prefix (e.g. `/i/<token>` for account-less invoices), plus a `vercel.json` rewrite in its wiring ticket.

**Notifications (S3-004)**
```python
notifications.service.notify(db, *, organization_id, event_key, recipient_user_ids, title, body, link_path,
    dedupe_key=None, payload=None) -> NotifyResult     # never commits; filters to members with the event's required_any
```
No ctx by design: system events, jobs and portal or public actions call it with the organization from their server-resolved record.
New keys: add `notifications/events/<module>.py` (`EVENTS = (NotificationEvent(key, label, description, required_any, ..., required=False),)`) in the sprint's wiring ticket. `required=True` events (S6 billing and trial notices) cannot be muted.

**Comments (S3-005)**
```python
comments.service.list_comments(db, ctx, *, target_type, target_id, cursor, limit) -> CommentPage
comments.service.create_comment(db, ctx, data: CommentCreate) -> CommentOut      # mentions notify via comment.mention
comments.service.system_list_comments_for_audience(db, *, organization_id, target_type, target_id, audience: Audience,
    cursor=None, limit=50) -> CommentPage
comments.service_portal.system_create_comment(db, *, organization_id, target_type, target_id, author_kind,
    author_user_id: UUID | None, author_contact_id, author_name, body, visibility) -> CommentOut   # built by S5-008, not S3
```
The `comments` table already has `author_kind` (team/client/sub), nullable `author_user_id`, `author_contact_id` and `author_name` (S3-005), so S5/S6 need no migration on it. Client-audience project threads: the `project` target allows `client`; a builder "visible to client" reply is `create_comment(visibility="client")`, and the portal reads it with `system_list_comments_for_audience(audience="client")`.
New target: `comments/targets/<type>.py` exporting `TARGET` (type, allowed_visibilities, resolve, mentionable_user_ids). Frontend `CommentsPanel({ targetType, targetId, allowedVisibilities })`.

**PDF (S3-007; invoices, change orders, reports)**
```python
core.pdf.render_pdf(template_name: str, context: Mapping) -> bytes     # xhtml2pdf + Jinja2; local link_callback only
core.pdf.render_pdf_async(template_name, context) -> bytes             # asyncio.to_thread
core.pdf.pdf_key(*, organization_id, owner_type, owner_id, name) -> str  # "org/{org}/{owner_type}/{owner_id}/{name}.pdf"
core.pdf.store_pdf(key, data) -> StoredPdf                             # write-once via put_object_if_absent; StoredPdf{key, size_bytes, sha256, created}
core.pdf.render_and_store_pdf(template_name, context, *, key) -> StoredPdf   # the one call other modules use in their own jobs
signatures.certificate.build_certificate(...) + templates/pdf/_signature_certificate.html.j2 macro signature_certificate(cert)   # S3-011
core.pdf.pdf_download_url(key, *, filename, ttl_s=300) -> str           # presigned GET, attachment
proposals.document.builder.build_document(p, *, organization_name, as_of) -> ProposalDocument   # pure, client-safe
proposals.document.service.system_build_document(db, *, organization_id, proposal_id) -> ProposalDocument | None
proposals.document.service.system_request_pdf(db, *, organization_id, proposal_id) -> UUID      # defers proposals.render_pdf
proposals.document.service.system_current_pdf(db, *, organization_id, proposal_id) -> ProposalPdfRecord | None   # ready and not stale
```
Render in a queued job, never in a request; templates under `templates/pdf/` extend `_layout.html.j2`.

**Proposals (S3-006, S3-008)**
```python
proposals.core.service.get_signed_proposal_for_lead(db, ctx, lead_id) -> SignedProposalRef | None
proposals.core.service.get_signed_payment_schedule(db, ctx, *, project_id) -> list[PaymentMilestoneOut]
    # S6-002 milestones: {id (schedule row id, stable after signing), proposal_id, proposal_number, position, label, percent: str | None, amount: str (2 decimals)}
proposals.core.service.system_get_proposal(db, *, organization_id, proposal_id) -> ProposalRecord | None
proposals.core.service.system_attach_lead_proposals_to_project(db, *, organization_id, lead_id, project_id, commit=False) -> int
proposals.core.schedule.allocate_percent_schedule(total: Decimal, percents) -> list[Decimal]   # exact-cent allocation, last row takes remainder
proposals.core.schedule.check_schedule(kind, rows, total) -> ScheduleCheck
proposals.sending.service.system_void_proposal(db, *, organization_id, proposal_id, reason, commit=False) -> bool
proposals.sending.hashing.compute_document_hash(p: ProposalRecord) -> str
```
S6 billing milestones take their amounts from `get_signed_payment_schedule` (stored strings, never recalculated); any new percent split (for example over a changed contract value) uses `allocate_percent_schedule` so cents always add up.

**Lead conversion and projects (S3-012)**
```python
leads.conversion.service.convert_lead(db, ctx, lead_id, data: ConvertLeadIn) -> ConversionResult
leads.conversion.service.system_convert_lead(db, *, organization_id, lead_id, source, actor_user_id=None, team_user_ids=None,
    proposal_id=None, proposal_sender_user_id=None, name=None, street=None, contract_type=None, contract_value: Decimal | None = None,
    start_date=None, allow_lost=False, include_archived=False, audit_extra=None, commit=True) -> ConversionResult
projects.service_conversion.system_create_project_for_lead(...) -> ProjectRef
projects.service_conversion.system_get_project_for_lead(db, *, organization_id, lead_id) -> ProjectRef | None
projects.service_conversion.system_set_contract_value_if_empty(db, *, organization_id, project_id, value: Decimal, actor_user_id, audit_metadata, commit=False) -> bool
projects.service_conversion.system_get_contract_value(db, *, organization_id, project_id) -> Decimal | None
```
`projects.lead_id` (unique per organization) links a project to its source lead.
```python
leads.conversion.hooks.ProjectConverted{organization_id, lead_id, project_id, estimate_id, source, proposal_id, actor_user_id}
leads.conversion.hooks.run_project_converted_hooks(db, event)   # called by system_convert_lead inside its transaction, only when a project is created
```
A module joins by adding `app/modules/<module>/on_project_converted.py` with `HOOK(db, event)` (no commit, idempotent per project) and `ORDER`. Sprint 5: `budget/on_project_converted.py` calling `budget.service.system_create_original_budget(..., commit=False)`. A hook error rolls back the conversion (the signed path retries via S3-013).

**Organization and lead helpers (S3-001)**: `orgs.service.system_get_member_access(db, *, organization_id, user_ids=None) -> list[MemberAccess]`, `leads.service.get_lead_target`, `leads.service.advance_to_proposal_sent(commit=False)`, `leads.service.system_get_lead_brief`, `auth.service.get_user_email` (S3-004), `contacts.service.system_get_contact_summaries` (S3-012).

**Frontend shared pieces**: `lib/datetime.ts` (`formatDateTime`, `formatDate`, `useOrgTimeZone`), `components/layout/PublicLayout`, `components/richtext/*`, `features/signatures/SignatureCapture`, `features/comments/CommentsPanel`, the nav and tab collectors.

## S2 interface gaps found while designing Sprint 3

Each has a fallback in the S3 ticket that depends on it, so S3 is not blocked; S2 should close them if possible.
1. `estimates.lines.service.get_estimate_for_proposal(..., include_line_ids=...)`: price chosen optional and alternate lines with S2's engine (S3-006). Fallback: use the estimate's own include flags.
2. `estimates.versions.service.system_reopen_as_draft(db, *, organization_id, estimate_id, commit=False)`, tolerant (no-op when not Sent or a newer version exists) for the public decline (S3-009); the ctx `reopen_as_draft` should tolerate the same cases for revise/void (S3-008).
3. `mark_sent` should be a no-op when the estimate is already Sent (two proposals from one estimate) (S3-008).
4. `system_mark_accepted` should not raise when the estimate is Superseded or no longer Sent; return an outcome (S3-010 uses a savepoint fallback).
5. `get_lead_refs` / `get_project_refs` must work for Office users (`proposals.view` without `leads.manage`) (S3-006 list).
6. The estimate summary in `list_estimates_for_parent` should include `line_count` (S3-006 create sheet).
7. `ProposalEstimateSnapshot` has no sell unit price per line; the proposal document shows quantity, unit and line price only (S3-007).
