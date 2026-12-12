# S3-001: Sprint 3 module wiring, navigation slots and extension points

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | Groundwork for M5, M15 and the lead conversion in M2 |
| Size | S |
| Dependencies | S0-010, S1-001, S1-003, S1-008 (all merged) |
| Branch | `ticket/S3-001-sprint3-module-wiring` |

---

## User story
As a **developer on the Sprint 3 team**, I want **the shared plumbing for proposals, signatures, comments and notifications laid down once**, so that **several developers can build those areas at the same time without editing the same shared files**. As a **builder team member**, I want **a Proposals entry and a notification bell in the app shell from the first merge**, so that **the new screens feel like one app**.

## Context
Sprint 3 ("Win") delivers M5 proposals and e-signature, the lead-to-project conversion from M2, and M15 comments and notifications. Like S1-001, this is the only S3 ticket allowed to edit the shared files (module registry, jobs registry, model registry, tenancy registry, nav, project frame, lead detail, `vercel.json`). Every later S3 ticket only adds or edits files inside its own module or feature folder. It follows the S1-001 pattern (module packages, prefix-less routers, public-router mount, tenancy section files, slot components that later tickets fill).

Because S3 builds two **reusable** modules (signatures, used again by Sprint 5 change orders; comments and notifications, used by every later sprint), this ticket also declares the **extension points** that let one module react to another without circular edits: the post-sign hooks, the lead-created hook for public-form leads, the notification event keys and the comment target registry.

The estimate side belongs to Sprint 2 (M4). The S2 interface this sprint assumes is listed in the Notes below, so the architect can reconcile names with the S2 design.

## Acceptance criteria
- [ ] AC1: Navigation. Given a signed-in builder user, when the shell renders, then "Proposals" appears in the navigation for roles with `proposals.view` (Owner, Project Manager, Office) and not for Field. Opening it shows a placeholder ("Coming soon in this sprint"); a Field user who opens the address directly sees the standard "not allowed" screen.
- [ ] AC2: Bell slot. Given the shell at desktop and at 375 px, then a notification bell button with the accessible name "Notifications" is shown in the header (and the mobile top bar), is at least 44 px square, and renders a placeholder popover with no console errors. S3-004 replaces the contents without editing the shell.
- [ ] AC3: Project tabs. Given a project detail, then tabs "Proposals" and "Discussion" are added after Overview and Files; each is its own placeholder component. The existing Overview and Files tabs and their tests are unchanged.
- [ ] AC4: Lead detail slots. Given a lead detail screen, then it renders three named slot components (proposals, discussion, convert-to-project) that currently render nothing visible. The S1 lead screens and their tests still pass. Each slot is one file owned by one later ticket (S3-006, S3-005, S3-012).
- [ ] AC5: Proposal detail frame. Given the address `/proposals/<id>`, then a frame with a header placeholder and named slot components exists for content (S3-006), client preview and PDF (S3-007), signed document (S3-011), send and tracking timeline (S3-008), and discussion (S3-007). The routes `/proposals`, `/proposals/<id>`, `/settings/proposal-templates`, `/settings/notifications` and `/notifications` exist as thin route files rendering placeholder feature components.
- [ ] AC6: Backend modules. Given the backend starts, then the packages `proposals`, `signatures`, `comments` and `notifications` are registered with the API (their tags appear in the OpenAPI document), their models are included in migration discovery, and their job registries are merged into `MODULE_JOBS` (a duplicate job name raises at import).
- [ ] AC7: Public slot. Given the public-router mount from S1-001, then a stub public router for proposals is mounted under `/api/v1/public` without CSRF or tenant dependencies and is listed in `GLOBAL_ROUTES` with a reason. On the frontend, the route `/p/$token` exists outside the builder shell and auth guard, rendering a shared `PublicLayout` (no app navigation, a skip-to-content link, a `main` landmark, `lang` set, a `noindex` meta tag, organization name slot in the header) around a placeholder.
- [ ] AC8: Public page headers. Given `vercel.json`, then an entry for `/p/(.*)` sets `Referrer-Policy: no-referrer` and `X-Robots-Tag: noindex` and keeps the global security headers. A test parses `vercel.json` and checks `/p/abc` matches the entry, `/api/v1/x` and `/projects/1` do not, and `Strict-Transport-Security` is still present on `/p/abc`.
- [ ] AC9: Tenancy sections. Given the tenant-isolation registry, then empty section files exist for each S3 area (`proposals_templates` S3-002, `signatures` S3-003, `notifications` S3-004, `comments` S3-005, `proposals_core` and `proposals_content` S3-006, `proposals_document` S3-007, `proposals_send` S3-008 and S3-011, `proposals_public` S3-009 and S3-010, `lead_conversion` S3-012), so no two S3 tickets edit the same lines. The registry coverage test passes.
- [ ] AC10: Permissions. Given the role map, then `proposals.view` exists and is granted to Owner, Project Manager and Office, and not to Field, Client or Sub; the existing `proposals.manage` (Owner, Project Manager) is unchanged. A test reads the role map.
- [ ] AC11: Notification event keys. Given the notification event registry, then these keys are declared once, each with a label and default channels: `proposal.viewed`, `proposal.signed`, `proposal.declined`, `comment.mention`, `lead.new_from_form` (default: in-app on, email on; emitted by S3-005 and S3-013). A unit test lists them; asking for an unknown key raises. Later tickets only emit events; they never add keys.
- [ ] AC12: Extension points. Given the code, then (a) an empty "proposal signed" subscriber aggregator with one stub file per subscriber (signed PDF S3-011, conversion and notifications S3-013), (b) an empty "lead created from public form" subscriber stub for S3-013, and (c) a comment-target registry with one stub per supported target (project and lead owned by S3-005, proposal by S3-007) exist, each a separate file. A test shows the aggregators run registered subscribers in order and that a failing subscriber does not stop the others.
- [ ] AC13: Shared frontend pieces exist and are tested: shadcn `popover`, `tabs`, `radio-group` and `scroll-area` (added once), and `formatDateTime(iso, timeZone)` in `lib/` (shows the date and time in the organization's time zone; an invalid time zone falls back to the browser's).
- [ ] AC14: No behavior change. Given the full existing S0 and S1 test suites, they pass unchanged, and no new database tables are created by this ticket.
- [ ] AC15: Mobile. At 375 px the Proposals navigation entry is reachable through the mobile navigation, the bell and new tabs are tap targets of at least 44 px, and there is no horizontal scroll.

## Notes (decided by the human, 2026-12-12)
All recommended answers to this sprint's open product questions are decided; the full list is in [DR-0028](../decisions/0028-sprint2-6-product-decisions.md).
- **Roles.** Owner and Project Manager create, edit, send, void and convert. Office can view proposals (read-only) and comment. Field has no access to proposals. Clients never log in during this sprint (client portal is Sprint 5); they act only through an emailed, expiring link.
- **One signer per proposal.** The signer is the person who got the link. Their email is the link's recipient and cannot be edited at signing; they may type a different display name (for example a spouse). No builder counter-signature in this sprint.
- **Client link.** Valid 30 days from sending; no password; a new send or a revision revokes the previous link. After signing, the same link shows the signed copy for 90 days from signing, and the builder can resend it.
- **Detail level default** is "groups only" (hides unit prices and quantities).
- **Optional and alternate items.** The builder decides at proposal creation which are included in the total; the client does not pick options while signing.
- **Contract value** on conversion is the signed proposal total (included items, tax included), exactly as signed.
- **Declined** is a status (the client can decline with an optional reason); it produces a notification, an addition to the event list you gave (`proposal.declined`).
- **Comment visibility.** The data model and service enforce internal, client and sub visibility now, but only the project discussion offers the selector; lead and proposal comments are internal only. No client or sub can read any comment until the portals (Sprints 5 and 6).
- **Notifications.** In-app bell plus email for builder team members only. Per-user, per-event preferences. **Daily digest email is out of scope (P1)**, as are SMS and push; it can go in a later sprint's backlog.
- **Branding** on the client page and PDF is the organization name and logo if the organization has one. A logo upload screen is not in this sprint unless the human adds it (see open questions in the sprint report).
- **E-signature wording.** The consent text is a versioned constant shipped for review; counsel review is a Phase 2 task (roadmap).
- **S2 interface assumed** (the architect reconciles names; sell prices only, never cost, markup or margin, in anything the client can see):
  1. `estimates.service.list_estimates_for_parent(db, ctx, *, lead_id=None, project_id=None)` returning id, name, version, status, total, line count.
  2. `estimates.service.get_estimate_for_proposal(db, ctx, estimate_id)` returning a client-safe snapshot: groups, lines (description, quantity, unit, sell unit price, sell total), optional, alternate and allowance flags, group totals, subtotal, tax rate and amount, grand total, all money as 2-decimal strings.
  3. Status transitions `mark_sent`, `mark_accepted` and `reopen` (Sent back to Draft), taking `commit: bool`. A Sent or Accepted estimate cannot be edited; editing makes a new version.
  4. `estimates.service.attach_to_project(db, ctx_or_system, *, lead_id, project_id, commit)`: re-points all of a lead's estimates to a project; idempotent.

## Out of scope
- Any real proposal, signature, comment or notification behavior (S3-002 onward); the routes `/settings/proposal-templates` (S3-002), `/settings/notifications` and `/notifications` (S3-004) are placeholders here.
- Logo upload and brand colors; a Settings landing page.
- Client portal and sub portal (Sprints 5 and 6).

## Dependencies
- **Depends on:** S0-010 (tenancy registry), S1-001 (wiring pattern, public mount), S1-003 (lead detail), S1-008 (project frame). No S2 ticket is required; S2 interfaces are only named.
- **Blocks:** every other S3 ticket (S3-002 to S3-014). Merge first, within the first day.
- **Can be built in parallel with:** nothing in S3.

---

## Technical approach
*(cto-architect)*

This ticket is the **Sprint 3 contract**, built like S1-001 and S2-001. It is the only S3 ticket that edits shared files; afterwards every S3 ticket edits only the files assigned to it in `docs/architecture/sprint3-win-layout.md`. It assumes Sprints 0–2 are merged and uses the S2 names from `docs/architecture/sprint2-estimates-layout.md` ("Interfaces for later sprints"). Size note: this is a large S (many small files, no business logic); keep it to one day.

### Data
- **No new tables.** One data-only migration `…_proposals_view_permission`: for every organization (`deleted_at IS NULL`), `INSERT INTO role_permissions (organization_id, role, permission) VALUES (:org, r, 'proposals.view') ON CONFLICT DO NOTHING` for `r in (owner, project_manager, office)`. Downgrade deletes those rows. (S0-007: requests read `role_permissions`, so a new permission needs this data migration.)

### Backend
**1. Permission (AC10).** `core/permissions.py`: add `Perm.PROPOSALS_VIEW = "proposals.view"` to Owner, Project Manager and Office in `DEFAULT_ROLE_PERMISSIONS`. `proposals.manage` unchanged.

**2. New core helpers (new files; frozen after this ticket).**
```python
# core/after_commit.py   (run work only after the producing transaction commits; AC12, S3-004 AC3)
def defer(db: AsyncSession, fn: Callable[[], Awaitable[None]], *, name: str) -> None   # appends to db.info["after_commit"]
async def commit_and_run_deferred(db: AsyncSession) -> None
    # await db.commit(); then pops and awaits each deferred fn in order; an exception is logged
    # ("deferred_task_failed", name) and sent to Sentry, never re-raised, and does not stop the rest.
# A sync "after_soft_rollback" listener on Session clears db.info["after_commit"], so rolled-back work never runs.

# core/events.py   (tiny in-process event fan-out; every subscriber is a queued job, so each retries on its own)
async def publish(job_names: Sequence[str], payload: BaseModel) -> None    # enqueue(name, payload) per name, in order; failures logged, not raised
def publish_after_commit(db: AsyncSession, job_names: Sequence[str], payload: BaseModel) -> None   # defer(publish(...))

# core/canonical.py   (shared by signatures S3-003 and the proposal hash S3-008)
def canonical_json_bytes(value: Any) -> bytes
    # json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8");
    # accepts only dict[str, ...], list, str, bool, None and int; raises TypeError on float, Decimal, datetime, UUID
    # (callers pass money as 2-decimal strings and ids as str, so the bytes are unambiguous)
def sha256_hex(data: bytes) -> str
def content_hash(value: Any) -> str   # sha256_hex(canonical_json_bytes(value))

# core/public.py   (public document endpoints)
async def public_document_headers(response: Response) -> None   # Cache-Control: no-store; X-Robots-Tag: noindex; Referrer-Policy: no-referrer
async def link_bearer_token(credentials = Depends(HTTPBearer(auto_error=False, scheme_name="LinkToken"))) -> str   # "" when missing
LinkToken = Annotated[str, Depends(link_bearer_token)]
```
- `core/storage.py` (S1-011) gains `async def put_object_if_absent(key, data, *, content_type) -> bool` (`PutObject` with `IfNoneMatch="*"`; HTTP 412 returns False; write-once keys for S3-007/S3-011; unit test against MinIO: second call returns False and the object is unchanged) and `async def get_object_bytes(key, *, max_bytes) -> bytes` (S3-011 hashes an already-stored file on a job retry).

**3. Module packages (AC6).** Create these, each with `__init__.py`, `models.py` (aggregator or docstring), `router.py`, `jobs.py` (`JOBS: dict[str, JobSpec] = {}` unless stated):

| Package | Router (no prefix) | Stub files created here (owner) |
|---|---|---|
| `modules/proposals/` | `APIRouter(tags=["proposals"])` including, in order, `templates.router`, `core.router`, `document.router`, `sending.router`, `signing.router`, `signed_copy.router` | sub-packages `templates/` (S3-002), `core/` (S3-006), `document/` (S3-007), `sending/` (S3-008), `public/` (S3-009), `signing/` (S3-010), `signed_copy/` (S3-011), each with `__init__.py`, docstring `models.py` where the owner adds a table, empty `router.py` (`APIRouter(tags=["proposals"])`), `jobs.py`. Frozen files: `enums.py`, `models.py` (imports every sub-package's models), `router.py`, `public_router.py`, `jobs.py` (merges every sub-package's `JOBS` and `subscribers.JOBS`), `events.py`, `subscribers/__init__.py` |
| `modules/signatures/` | `APIRouter(tags=["signatures"])` (stays empty in S3) | `public_router.py` (empty `APIRouter(tags=["public"])`, S3-003), `models.py`, `service.py`, `schemas.py`, `consent.py`, `validation.py` (S3-003) |
| `modules/comments/` | `APIRouter(tags=["comments"])` | `models.py`, `schemas.py`, `service.py` (S3-005), `enums.py` (frozen: `Visibility = internal/client/sub`, `Audience = team/client/sub`), `targets/` (below) |
| `modules/notifications/` | `APIRouter(tags=["notifications"])` | `models.py`, `schemas.py`, `service.py`, `jobs.py` (S3-004), `events/` (below) |
| `modules/access_links/` | none (service-only module, no routes) | `models.py`, `service.py`, `errors.py` (S3-008; DR-0011) |

- `proposals/enums.py` (frozen): `ProposalStatus(draft, sent, signed, declined, voided)`, `DetailLevel(line_items, groups, total_only)`, `ScheduleKind(percent, amount)`, `ProposalEventKind(sent, viewed, declined, signed)`, `PostSignStatus(pending, succeeded, failed, not_applicable)`.
- `proposals/public_router.py` (frozen): `router = APIRouter(tags=["public"], dependencies=[Depends(public_document_headers)])` including `public.router` (S3-009), `signing.public_router` (S3-010), `signed_copy.public_router` (S3-011), each created here as an empty `APIRouter(tags=["public"])`.
- `modules/registry.py`: add the five modules' models/routers/jobs; `V1_MODULE_ROUTERS` += proposals, signatures, comments, notifications routers; `PUBLIC_V1_ROUTERS` += `proposals.public_router.router`, `signatures.public_router.router`; `MODULE_TAGS` += proposals, signatures, comments, notifications. `models_registry.py` imports the five `models` modules.
- Route function names stay unique per module (operation id `{tag}_{function}`); public routes use tag `public`, so their names must be unique across all public routers (prefix them, e.g. `proposal_public_get`).

**4. Proposal events and subscribers (AC12a).**
```python
# proposals/events.py (frozen)
class ProposalEvent(BaseModel):            # job payload: ids only, never tokens or prices
    organization_id: UUID; proposal_id: UUID; kind: ProposalEventKind; revision: int
    signature_id: UUID | None = None; actor_user_id: UUID | None = None
def publish_proposal_event(db: AsyncSession, event: ProposalEvent) -> None   # publish_after_commit(db, SUBSCRIBERS[event.kind], event)

# proposals/subscribers/__init__.py (frozen)
SUBSCRIBERS: Mapping[ProposalEventKind, tuple[str, ...]] = {
    sent:     (sent_pdf.JOB_NAME,),                                       # S3-007: regenerate the client PDF
    viewed:   (notifications.VIEWED_JOB,),                                # S3-013
    declined: (notifications.DECLINED_JOB,),                              # S3-013
    signed:   (signed_pdf.JOB_NAME, signed_conversion.JOB_NAME, notifications.SIGNED_JOB),   # S3-011, S3-013, S3-013
}
JOBS = {**sent_pdf.JOBS, **signed_pdf.JOBS, **signed_conversion.JOBS, **notifications.JOBS}
```
- Stub files `subscribers/sent_pdf.py` (S3-007), `signed_pdf.py` (S3-011), `signed_conversion.py` (S3-013), `notifications.py` (S3-013) each define their job name constant(s) (`proposals.on_sent.pdf`, `proposals.on_signed.signed_pdf`, `proposals.on_signed.convert`, `proposals.on_viewed.notify`, `proposals.on_declined.notify`, `proposals.on_signed.notify`), a no-op `async def handle(db, event: ProposalEvent) -> None` and `JOBS = {name: JobSpec(ProposalEvent, handle)}`. Owners replace only the handler body.

**5. Lead-created-from-form hook (AC12b).** `leads/subscribers/__init__.py` (frozen): `ON_CREATED_FROM_FORM = (new_lead_notify.JOB_NAME,)`, `JOBS`; stub `leads/subscribers/new_lead_notify.py` (S3-013; job `leads.on_created_from_form.notify`, payload `LeadCreatedEvent{organization_id, lead_id}`). `leads/jobs.py` merges `subscribers.JOBS`. Edit `leads/lead_forms/public_service.submit_public_form` (S1-006): after a **real** lead is created (not duplicate, not honeypot), replace `await db.commit()` with `publish_after_commit(db, ON_CREATED_FROM_FORM, LeadCreatedEvent(...))` then `await commit_and_run_deferred(db)`. The response is unchanged even if enqueueing fails (logged only).

**6. Comment target registry (AC12c).**
```python
# comments/targets/base.py (frozen)
@dataclass(frozen=True) class TargetInfo: label: str; link_path: str; archived: bool
class CommentTarget(Protocol):
    type: str                                  # "project", "lead", "proposal", ... (max 40 chars)
    allowed_visibilities: frozenset[Visibility]
    async def resolve(self, db, ctx, target_id: UUID) -> TargetInfo                  # NotFoundError if missing, foreign or not visible to ctx
    async def mentionable_user_ids(self, db, ctx, target_id: UUID) -> set[UUID]       # team members who can open the record
# comments/targets/__init__.py (frozen): auto-discovers every module in the package (pkgutil) exporting TARGET;
#   TARGETS: Mapping[str, CommentTarget]; get_target(type) -> CommentTarget (unknown -> NotFoundError); duplicate type -> RuntimeError at import
```
Stub files exporting `TARGET = None` (skipped): `targets/project.py`, `targets/lead.py` (S3-005), `targets/proposal.py` (S3-007). Later sprints add `targets/<thing>.py`, never editing `__init__.py`.

**7. Notification event registry (AC11).**
```python
# notifications/events/types.py (frozen)
@dataclass(frozen=True) class NotificationEvent:
    key: str; label: str; description: str; required_any: tuple[Perm, ...]; default_in_app: bool = True; default_email: bool = True
    required: bool = False   # True (e.g. S6 billing and trial notices): cannot be muted; preferences are ignored and both channels always on
    # label: short heading ("Proposal signed"); description: the "when ..." phrase used in switch labels ("when a client signs a proposal")
# notifications/events/__init__.py (frozen): auto-discovers modules in the package exporting EVENTS: tuple[NotificationEvent, ...];
#   EVENTS: Mapping[str, NotificationEvent] (insertion order = screen order); get_event(key) raises UnknownNotificationEventError
#   (BusinessRuleError, code "unknown_event"); duplicate key -> RuntimeError at import
```
Files created here: `events/proposals.py` (`proposal.viewed` "Proposal viewed" / "when a client opens a proposal", `proposal.signed` "Proposal signed" / "when a client signs a proposal", `proposal.declined` "Proposal declined" / "when a client declines a proposal"; all `required_any=(PROPOSALS_VIEW,)`), `events/comments.py` (`comment.mention` "Mentions" / "when someone mentions you in a comment", `(APP_ACCESS,)`), `events/leads.py` (`lead.new_from_form` "New website lead" / "when a new lead arrives from your website form", `(LEADS_MANAGE,)`). All default in-app on, email on. Sprints 4–6 add `events/<module>.py` in their wiring tickets.

**Lead conversion slot.** Create `leads/conversion/__init__.py` and `leads/conversion/router.py` (empty `APIRouter(tags=["leads"])`, owned by S3-012) and include it in `leads/router.py` before the `/leads…` routes, like S1-003's sub-routers.

**"Project converted" hook (in-transaction extension point for later sprints).** `leads/conversion/hooks.py` (frozen):
```python
@dataclass(frozen=True) class ProjectConverted:
    organization_id: UUID; lead_id: UUID; project_id: UUID; estimate_id: UUID | None   # estimate the project was sold from
    source: Literal["manual", "proposal_signed"]; proposal_id: UUID | None; actor_user_id: UUID | None
ProjectConvertedHook = Callable[[AsyncSession, ProjectConverted], Awaitable[None]]
def project_converted_hooks() -> tuple[ProjectConvertedHook, ...]
    # cached; discovers every package app.modules.<name> having a submodule `on_project_converted`
    # (importlib.util.find_spec, so missing ones are skipped) that exports HOOK: ProjectConvertedHook and ORDER: int; sorted by (ORDER, module name)
async def run_project_converted_hooks(db: AsyncSession, event: ProjectConverted) -> None   # awaits each hook in order; exceptions propagate
```
Hooks run **inside** the conversion transaction, must not commit (`commit=False` calls only) and must be idempotent per `project_id`; an exception rolls back the whole conversion. The leads module never imports a subscriber: Sprint 5 adds `budget/on_project_converted.py` (`HOOK` calls `budget.service.system_create_original_budget(db, organization_id=…, project_id=…, estimate_id=…, actor_user_id=…, commit=False)` when `estimate_id` is set; `ORDER = 10`). S3 ships no hook. Unit test: a fake package in a test path is discovered and ordered; none found → empty tuple.

**8. Shared service additions** (S1/S0 modules; added here so parallel S3 tickets don't edit them):
```python
# orgs/service.py
@dataclass(frozen=True) class MemberAccess: user_id: UUID; role: Role; permissions: frozenset[str]; name: str
async def system_get_member_access(db, *, organization_id: UUID, user_ids: Collection[UUID] | None = None) -> list[MemberAccess]
    # team roles only (owner, project_manager, field, office); one query joining memberships, role_permissions, users;
    # user_ids=None lists everyone; foreign or removed users are simply absent. Used by notify (S3-004), mentions (S3-005), conversion team (S3-012).
# leads/service.py
async def get_lead_target(db, ctx, lead_id: UUID) -> LeadTarget            # LEADS_MANAGE; LeadTarget{id, title, status, archived, salesperson_user_id}; includes archived; foreign -> NotFoundError
async def advance_to_proposal_sent(db, ctx, lead_id: UUID, *, commit: bool = False) -> bool
    # LEADS_MANAGE; SELECT ... FOR UPDATE; if status in (new, contacted, estimating): set proposal_sent, history row (origin "user"), True; else unchanged, False
async def system_get_lead_brief(db, *, organization_id: UUID, lead_id: UUID) -> LeadBrief | None   # includes archived; for system producers (S3-013)
```

**9. Tenancy sections (AC9).** Empty files under `backend/tests/tenancy/sections/` exporting the four standard names: `proposals_templates.py` (S3-002), `signatures.py` (S3-003), `notifications.py` (S3-004), `comments.py` (S3-005), `proposals_core.py`, `proposals_content.py` (S3-006), `proposals_document.py` (S3-007), `proposals_send.py`, `access_links.py` (S3-008), `proposals_public.py` (S3-009), `proposals_signing.py` (S3-010), `proposals_signed_copy.py` (S3-011), `lead_conversion.py` (S3-012). (S3-010 and S3-011 get their own files instead of sharing S3-009's and S3-008's, so no file is edited by two tickets.) `GLOBAL_ROUTES` entries for public routes are added by the ticket that creates each route.

### Frontend
- **Permissions:** `features/orgs/perms.ts` adds `proposalsView: "proposals.view"`.
- **Navigation, one file per item (AC1, AC15).** `src/app/nav.ts` becomes a collector: `const modules = import.meta.glob<{ NAV_ITEM: NavItemDef }>("./nav/*.nav.ts", { eager: true })`, `NAV_ITEMS` sorted by `order` (type `NavItemDef = NavItem & { order: number }`). Move the existing entries to `src/app/nav/{dashboard,leads,contacts,projects,estimates,catalog}.nav.ts` unchanged (orders 10, 20, 30, 40, 50, 60) and add `proposals.nav.ts` (`/proposals`, `anyOf: [proposalsView]`, `FileSignature` icon, order 55). `NavLinks` is unchanged. Sprints 4–6 add `*.nav.ts` files only.
- **Project tabs, one file per tab (AC3).** `features/projects/frame/projectTabs.ts` becomes a collector over `./tabs/*.tab.ts` (`export const TAB: ProjectTabDef`; `ProjectTabDef = { id; order; label; to; exact?; anyOf?; Badge?: ComponentType<{ projectId: string }> }`), sorted by `order`, keeping the export name `PROJECT_TABS` so `ProjectFrame.tsx` only gains rendering of `Badge` after the label. Move Overview (10), Files (20) and S2's Estimate (30) into `tabs/`; add `proposals.tab.ts` (40, `anyOf: [proposalsView]`) and `discussion.tab.ts` (90, `Badge: DiscussionTabBadge`). Reserved orders for later sprints are listed in the layout doc.
- **Routes (thin; render one feature component each):**

| Route file | Renders | Owner of the feature component |
|---|---|---|
| `routes/_builder/proposals/index.tsx` | `RequirePermission(proposalsView)` > `features/proposals/list/ProposalsPage.tsx` (placeholder) | S3-006 |
| `routes/_builder/proposals/$proposalId.tsx` | `RequirePermission(proposalsView)` > `features/proposals/detail/ProposalDetailFrame.tsx` (frozen) | frame frozen; slots below |
| `routes/_builder/projects/$projectId/proposals.tsx` | `features/proposals/project/ProjectProposalsTab.tsx` (`{projectId}`) | S3-006 |
| `routes/_builder/projects/$projectId/discussion.tsx` | `features/comments/ProjectDiscussionTab.tsx` (`{projectId}`) | S3-005 |
| `routes/_builder/settings/proposal-templates.tsx` | `RequirePermission(proposalsView)` > `features/proposals/templates/ProposalTemplatesPage.tsx` | S3-002 |
| `routes/_builder/settings/notifications.tsx` | `features/notifications/NotificationPreferencesPage.tsx` | S3-004 |
| `routes/_builder/notifications.tsx` | `features/notifications/NotificationsPage.tsx` | S3-004 |
| `routes/p/$token.tsx` (outside `_builder`, no auth guard) | `<PublicLayout>` > `features/proposals/public/PublicProposalPage.tsx` (`{token}`) | S3-009 |

- **Proposal detail frame (AC5).** `ProposalDetailFrame` (`{proposalId}`) renders, single column on mobile, two columns at `lg` (main + side): `detail/ProposalHeaderSlot` (S3-006), then `slots/ProposalSendSlot` (S3-008: actions + timeline), `slots/ProposalSignatureSlot` (S3-010), `slots/ProposalSignedCopySlot` (S3-011), `slots/ProposalAutomationSlot` (S3-013), `slots/ProposalContentSlot` (S3-006), `slots/ProposalDocumentSlot` (S3-007: preview and PDF), `slots/ProposalDiscussionSlot` (S3-007). Every slot is a stub returning `null` with props `{ proposalId: string }`, except the header placeholder (heading "Proposal").
- **Lead detail slots (AC4).** `features/leads/LeadDetail.tsx` renders `<LeadConvertSlot lead/>` under the header (`features/leads/conversion/LeadConvertSlot.tsx`, S3-012), `<LeadProposalsSlot lead/>` after S2's estimates section (`features/proposals/lead/LeadProposalsSlot.tsx`, S3-006) and `<LeadDiscussionSlot lead/>` before the timeline (`features/comments/slots/LeadDiscussionSlot.tsx`, S3-005). Props `{ lead: LeadOut }`; stubs return `null`.
- **Project header slot.** `ProjectFrameHeader.tsx` renders `<ProjectSourceLeadSlot projectId/>` under the title (`features/projects/frame/slots/ProjectSourceLeadSlot.tsx`, stub, S3-012).
- **Bell (AC2).** `features/notifications/NotificationBell.tsx` (placeholder owned by S3-004 afterwards): `Button size="icon"` `aria-label="Notifications"` with a lucide `Bell`, opening a shadcn `Popover` with "Notifications are coming soon". `BuilderShell` renders it at the right of the desktop top bar and of the mobile top bar.
- **Public layout (AC7).** `components/layout/PublicLayout.tsx` (`{ orgName?: string; children }`): skip link "Skip to content" to `#main`, header showing `orgName` (or nothing), `<main id="main" tabIndex={-1}>`, sets `document.documentElement.lang = "en"` and adds `<meta name="robots" content="noindex">` on mount (removed on unmount). No app navigation, no `me` query.
- **Shared pieces (AC13).** shadcn `popover`, `tabs`, `radio-group`, `scroll-area`. `lib/datetime.ts`: `formatDateTime(iso: string, timeZone: string | null | undefined, opts?: { withZone?: boolean }): string` and `formatDate(iso, timeZone)` using `Intl.DateTimeFormat` (`dateStyle: "medium", timeStyle: "short"`, `timeZoneName: "short"` when `withZone`); an invalid zone (RangeError) falls back to the browser's zone. Also `useOrgTimeZone()` reading the current-organization query (S1-001).
- **`vercel.json` (AC8, backend-dev).** Add `{"source": "/p/(.*)", "headers": [{"key": "Referrer-Policy", "value": "no-referrer"}, {"key": "X-Robots-Tag", "value": "noindex"}]}` **after** the global entry so its `Referrer-Policy` wins; the app-policy entry (`/((?!f/).*)`, CSP and `X-Frame-Options: DENY`) keeps applying to `/p/*`.

### Security and tenancy
- No new data paths. Public routers are mounted without CSRF and without `TenantContext`; each public route must be in `GLOBAL_ROUTES` with a reason (harness-enforced). The `LinkToken` dependency reads the `Authorization` header only, so tokens never appear in URLs that reach the API, in our logs or in Sentry (DR-0011).
- `system_get_member_access` and `system_get_lead_brief` are documented system functions: the `organization_id` always comes from a server-resolved record (proposal, lead form), never from request input.
- Deferred work runs only after commit; a rollback clears it.

### Tests to write
| AC | Tests |
|---|---|
| AC1, AC15 | FE `NavLinks.test.tsx` (Owner/PM/Office see Proposals; Field does not; order from `order`), `nav.test.ts` (collector sorts, duplicate `to` fails); `placeholders.test.tsx` Field at `/proposals` sees `NotAllowedPage`; manual 375 px check recorded |
| AC2 | FE `NotificationBell.test.tsx` (name "Notifications", `size-11`, popover opens with no console errors, present in desktop and mobile bars) |
| AC3 | FE `projectFrame.test.tsx` (tab order Overview, Files, Estimate, Proposals, Discussion; Field sees no Estimate/Proposals; existing tests unchanged); `projectTabs.test.ts` (collector) |
| AC4 | FE `LeadDetail.test.tsx` renders with the three stub slots, S1 and S2 tests unchanged |
| AC5 | FE `proposalFrame.test.tsx` (`/proposals/<uuid>` renders header placeholder; every route in the table renders its placeholder) |
| AC6 | `tests/test_module_wiring.py` (tags proposals, signatures, comments, notifications; `MODULE_JOBS` contains the six proposal subscriber jobs and the lead hook job; duplicate job name raises; models_registry imports the modules) |
| AC7 | `test_module_wiring.py::test_public_routes_have_no_csrf_and_are_global`; FE `PublicLayout.test.tsx` (skip link, one `main`, `lang`, robots meta, no nav) |
| AC8 | `tests/test_vercel_headers.py`: `/p/abc` matches the new entry, `/api/v1/x` and `/projects/1` don't; effective headers for `/p/abc` include HSTS, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex`, `X-Frame-Options: DENY` |
| AC9 | `tests/tenancy/test_registry_coverage.py` passes with the new empty sections |
| AC10 | `tests/orgs/test_permissions_map.py::test_proposals_view_roles`; `tests/test_migrations.py::test_proposals_view_backfill` (an org created before the migration gains the rows for the three roles only) |
| AC11 | `tests/notifications/test_event_registry.py` (five keys with labels and defaults; `get_event("nope")` raises; duplicate key across files raises) |
| AC12 | `tests/core/test_after_commit.py` (runs after commit in order; failing task logged, later tasks still run; rollback clears); `tests/core/test_events.py` (publish enqueues in order; an enqueue failure does not stop the next; inline jobs run the stub handlers); `tests/comments/test_target_registry.py` (discovery, unknown type 404, duplicate raises); `tests/leads/test_public_form_hook.py` (real submission publishes once; duplicate and honeypot publish nothing; enqueue failure still returns success) |
| AC13 | FE `datetime.test.ts` (same instant in `America/Chicago` vs `Europe/Berlin`; invalid zone falls back); shadcn components present |
| AC14 | Full S0/S1/S2 suites green; `tests/test_migrations.py` single head and no new tables; `tests/core/test_canonical.py` (key order independence, floats and Decimals rejected, UTF-8 bytes); `tests/core/test_storage_put_if_absent.py` |
| interfaces | `tests/orgs/test_member_access.py` (roles and permissions, client/sub excluded, foreign user absent); `tests/leads/test_s3_interfaces.py` (`advance_to_proposal_sent` from each status, `commit=False` rolls back; `get_lead_target` archived included; `system_get_lead_brief` foreign org None) |

### Risks and open questions
1. Converting `nav.ts` and `projectTabs.ts` to per-file collectors touches S2-001's freshly merged files; the S4 and S5 wiring tickets must add `*.tab.ts` / `*.nav.ts` files instead of editing the list (noted in the layout doc for the S4/S5 architects).
2. The `/p/<token>` path is visible in Vercel's CDN request logs (DR-0011 residual risk).

### Work split and order
1. backend-dev: migration, permission, core helpers, module packages and stubs, registry, event/target/subscriber registries, leads/orgs additions, public-form hook, tenancy sections, `vercel.json`, tests. Then `make gen-api`.
2. frontend-dev: perms, nav and tab collectors, routes, frame and slot stubs, bell placeholder, `PublicLayout`, shadcn components, `lib/datetime.ts`, tests.
3. Merge on day 1; nothing in S3 runs in parallel with it.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
