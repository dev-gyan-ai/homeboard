# S0-007: Organizations, memberships and role-permission map

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | M1 (organization part), Users and roles (spec §4) |
| Size | M |
| Dependencies | S0-006 |
| Branch | `ticket/S0-007-organizations-memberships-and-roles` |

---

## User story
As a **builder owner**, I want **to create my company's organization after signing up and have my own role in it**, so that **my team's data lives in one private space that only we can access**.

## Context
Roadmap Phase 0 "Tenancy" and exit criterion 3 (a user can create an organization). MVP spec §4: fixed roles Owner/Admin, Project Manager, Field, Office, Client, Sub, with a role-to-permission map stored per organization so a custom editor can come later. The `TenantContext` from S0-004 now carries a real organization and role. Inviting teammates and the onboarding wizard (seed data, trade type, logo) belong to Phase 1 (M1).

## Acceptance criteria
- [ ] AC1: Given a signed-in user with no organization, when opening the app, then they are sent to a "Create your company" screen asking for the organization name only: the form has no trade type, logo, markup or tax rate fields, and the organization is created with default settings. Submitting creates the organization and makes the user its Owner, then shows the builder dashboard placeholder with the organization name.
- [ ] AC2: Validation: an empty name or one over 120 characters shows an inline error. Two organizations may share a name.
- [ ] AC3: The role to permission map covers Owner, Project Manager, Field, Office, Client and Sub, and is seeded per organization when it is created. A written permission list (for example `billing.manage`, `financials.view`, `schedule.edit`, `projects.view_all`) is in the build notes and matches the spec §4 table: Field has no financial permissions, Client and Sub have no builder-app access.
- [ ] AC4: Authorization dependency: given an endpoint requiring a permission, when called by a member whose role lacks it, then it returns 403 in the standard envelope. When called by someone not in the organization, then it returns 404 (not 403), so existence is not revealed. A test route per case exists.
- [ ] AC5: A user can belong to more than one organization. `GET /api/v1/auth/me` lists their memberships. When a user belongs to more than one, they pick which organization is active, and the choice is remembered. With exactly one, the app opens it without asking.
- [ ] AC6: Every request that needs an organization takes it from the verified session and membership, never from a client-supplied organization ID alone. A test sends an organization ID of an organization the user does not belong to, and receives 404.
- [ ] AC7: Role permission checks happen both in the route layer and in a service function. A test calls the service directly with an under-privileged `TenantContext` and gets a permission error.
- [ ] AC8: Creating an organization writes an audit-log entry, and the Owner membership and permission rows are created in one transaction (a forced failure leaves no partial data).
- [ ] AC9: The last Owner of an organization cannot be removed or demoted (a service-level rule with test). The user interface for team management is out of scope, but the rule is enforced.
- [ ] AC10: Frontend: the create-organization screen is usable at 375 px with loading and error states. The shell shows the organization name and the user's role.

## Out of scope
- Inviting teammates, org settings and the onboarding wizard (Phase 1, M1). In particular the create-organization form does not ask for trade type, logo, markup or tax rate.
- Project-level membership for clients and subs (arrives with portals).
- Custom role editor (later), Postgres row-level security (P1).
- Subscription and trial logic (Phase 1 Sprint 6).

---

## Technical approach
*(cto-architect)*

This ticket builds on the S0-006 conventions (IDs, audit, `Principal`, CSRF, test helpers). It completes `TenantContext` in `app/core/tenancy.py`.

**Data / migrations:** one add-only migration, `…_orgs`.

| Table | Columns | Indexes / constraints | S0-010 registry |
|---|---|---|---|
| `organizations` | `id`, `name varchar(120) NOT NULL`, `settings jsonb NOT NULL default '{}'`, timestamps, `deleted_at NULL` | PK | tenant resource, `org_column="id"` |
| `memberships` | `id`, `organization_id UUID NOT NULL FK organizations`, `user_id UUID NOT NULL FK users ON DELETE CASCADE`, `role varchar(30) NOT NULL` with `CHECK (role IN ('owner','project_manager','field','office','client','sub'))`, `last_active_at timestamptz NULL`, timestamps | `uq_memberships_organization_id_user_id` (led by `organization_id`), `ix (user_id)` | tenant |
| `role_permissions` | `organization_id UUID NOT NULL FK organizations`, `role varchar(30) NOT NULL`, `permission varchar(60) NOT NULL` | PK `(organization_id, role, permission)` | tenant |

- The same migration adds the FK `audit_log.organization_id → organizations.id` (`ON DELETE RESTRICT`); see S0-006. The column stays nullable, with the documented `nullable_reason`.
- **Remembered choice:** `memberships.last_active_at` stores which organization a user last used. It lives in the orgs module, so `auth` depends on `orgs` and never the other way round.
- Memberships may be hard-deleted (an audit row records it). Organizations are only soft-deleted (`deleted_at`).

**Backend (module, services, endpoints, permissions, jobs):**

*Permission catalogue: `app/core/permissions.py`.* `class Role(StrEnum)` (`owner`, `project_manager`, `field`, `office`, `client`, `sub`); `class Perm(StrEnum)`; and `DEFAULT_ROLE_PERMISSIONS: Mapping[Role, frozenset[Perm]]`. This list goes into Build notes for AC3.

| Permission | Owner | PM | Field | Office | Client | Sub |
|---|---|---|---|---|---|---|
| `app.access` (builder app) | ✓ | ✓ | ✓ | ✓ | | |
| `org.manage`, `members.manage`, `billing.manage`, `audit.view` | ✓ | | | | | |
| `projects.view_all` | ✓ | ✓ | | ✓ | | |
| `projects.view_assigned` | ✓ | ✓ | ✓ | ✓ | | |
| `projects.manage`, `leads.manage`, `estimates.manage`, `proposals.manage`, `change_orders.manage` | ✓ | ✓ | | | | |
| `contacts.manage` | ✓ | ✓ | | ✓ | | |
| `catalog.manage`, `financials.manage`, `payments.manage` | ✓ | | | ✓ | | |
| `financials.view`, `invoices.manage` | ✓ | ✓ | | ✓ | | |
| `schedule.view` | ✓ | ✓ | ✓ | ✓ | | |
| `schedule.edit`, `tasks.manage`, `daily_logs.manage` | ✓ | ✓ | ✓ | | | |
| `files.manage` | ✓ | ✓ | ✓ | ✓ | | |
| `portal.client` | | | | | ✓ | |
| `portal.sub` | | | | | | ✓ |

- Field has no `financials.*`, `invoices.*`, `payments.*`, `estimates.*`, `change_orders.*` or `billing.*`. Client and Sub have no `app.access` and nothing else from the builder app. This matches spec §4.
- The map is **copied into `role_permissions`** when an organization is created. Requests read the rows, not the constant, so a later role editor only needs to edit rows. A permission added later needs a data migration that inserts it for existing organizations, by role. Document this in a comment on the constant.

*`TenantContext` (final shape, `core/tenancy.py`)*
```python
@dataclass(frozen=True, slots=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID
    session_id: UUID
    membership_id: UUID
    role: Role
    permissions: frozenset[str]
    def has(self, perm: Perm) -> bool: ...
    def require(self, perm: Perm) -> None: ...   # raises PermissionDeniedError("You don't have permission to do this.")

ORG_HEADER = "X-Organization-Id"
async def get_tenant_context(request: Request, principal: CurrentPrincipal, db: DbSession) -> TenantContext
```

`get_tenant_context` resolves the organization like this:
1. Anonymous: 401 (from `get_principal`).
2. Header missing: `OrganizationRequiredError(AppError)`, 400, code `organization_required`.
3. Header isn't a UUID: `NotFoundError`.
4. It calls `orgs.service.resolve_membership(db, user_id=…, organization_id=…) -> MembershipGrant | None`. This is **one query**: memberships JOIN organizations (`deleted_at IS NULL`) LEFT JOIN role_permissions ON (org, role), with `array_agg(permission)`.
5. `None`: `NotFoundError("Organization not found.")`. A non-member gets 404, never 403 (AC4 and AC6).
6. It binds `organization_id` to the logs.

**Why a header** (and not a path segment or a cookie):
- The organization ID the client sends is only a *selector*. Access always comes from the verified session plus a membership row (AC6).
- A header is per tab. A cookie would silently switch every open tab, so a write in one tab could land in the wrong company.
- It keeps URLs and the generated client simple: one middleware adds the header.

*Permission dependency* (`core/permissions.py`). It's **built on `get_tenant_context`**, so S0-010's `TENANT_DEPENDENCIES = {get_tenant_context}` detects it with no registry change:
```python
def require_permission(perm: Perm) -> Any:
    async def _dep(ctx: CurrentTenant) -> TenantContext:
        ctx.require(perm)
        return ctx
    return Depends(_dep)
# usage: ctx: Annotated[TenantContext, require_permission(Perm.SCHEDULE_EDIT)]
```
- The membership is resolved before the permission is checked, so outsiders always get 404 and members without the permission get 403.
- **Service-level rule (AC7):** every tenant service function that needs a permission calls `ctx.require(Perm.X)` first, whether or not the router already checked.

*Module `app/modules/orgs/`* (`models.py`, `schemas.py`, `service.py`, `router.py`):
```python
async def create_organization(db, principal: Principal, *, name: str, ip: str | None, user_agent: str | None) -> OrganizationOut
async def resolve_membership(db, *, user_id: UUID, organization_id: UUID) -> MembershipGrant | None
async def list_memberships(db, *, user_id: UUID) -> list[MembershipSummary]        # used by auth.get_me
async def get_current_organization(db, ctx: TenantContext) -> CurrentOrganizationOut
async def activate_organization(db, principal: Principal, organization_id: UUID) -> None
async def change_member_role(db, ctx: TenantContext, *, membership_id: UUID, role: Role) -> None
async def remove_member(db, ctx: TenantContext, *, membership_id: UUID) -> None
async def system_add_member(db, *, organization_id: UUID, user_id: UUID, role: Role) -> UUID   # seed/tests only; no endpoint, no ctx; documented as a system function
```
- **`create_organization`** takes a `Principal`, not a `TenantContext` (no tenant exists yet). That's the documented exception. It runs as **one transaction with a single `commit()` at the end**:
  - insert the organization;
  - insert the owner membership (`last_active_at=now()`);
  - bulk-insert `role_permissions` from `DEFAULT_ROLE_PERMISSIONS`;
  - write the audit row `org.created` (`organization_id`, actor, IP).
  
  Any exception before the commit leaves nothing behind (AC8).
- **Name rule:** `Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]`. Errors use `PydanticCustomError` messages: "Company name is required." and "Company name must be 120 characters or fewer." There's no uniqueness rule (AC2).
- **`activate_organization`:** a non-member gets `NotFoundError`. Otherwise set `last_active_at=now()` and commit.
- **Last owner (AC9):** `change_member_role` and `remove_member` work like this:
  - `ctx.require(Perm.MEMBERS_MANAGE)`;
  - load the target with `WHERE id=:id AND organization_id=:ctx_org` (missing gives 404);
  - lock the owners with `SELECT id FROM memberships WHERE organization_id=:org AND role='owner' FOR UPDATE`;
  - if the target is the only owner and would stop being an owner: `LastOwnerError(BusinessRuleError)`, 422, code `last_owner`;
  - audit `membership.role_changed {from, to}` or `membership.removed` (permission changes go to `audit_log`, CLAUDE.md rule 8).
  
  There are no endpoints for this; the team UI is out of scope.

*Endpoints* (`tags=["orgs"]`, prefix `/api/v1/organizations`; unsafe methods are CSRF-checked):

| Method and path | Request | Response | Auth |
|---|---|---|---|
| `POST /` | `CreateOrganizationRequest{name}` | 201 `OrganizationOut{id, name, role}`; 422 | principal |
| `GET /current` | header `X-Organization-Id` | `CurrentOrganizationOut{id, name, role, permissions: list[str]}` | `CurrentTenant` (any member) |
| `POST /{organization_id}/activate` | — | 204; 404 for non-members | principal |

*`MeResponse` extension* (`auth.service.get_me` calls `orgs.service.list_memberships`):
- `memberships: list[MembershipSummary{organization_id, organization_name, role}]`, ordered by name.
- `default_organization_id: UUID | None`: the membership with the latest non-null `last_active_at`, else the only membership, else `null`.

*S0-010 registry entries this ticket adds:*
- `TENANT_RESOURCES`:
  - `organizations` (`org_column="id"`; service `get_current_organization`; API get `GET /api/v1/organizations/current` with the header set to B's ID);
  - `memberships` and `role_permissions` (no API yet; reach them through `get_current_organization` or `resolve_membership`, or give a `no_access_path_reason`);
  - `audit_log` (`nullable_reason` as in S0-006).
- `GLOBAL_ROUTES`: `POST /api/v1/organizations` ("creates a new tenant; no foreign record") and `POST /api/v1/organizations/{organization_id}/activate` ("membership-checked selector; returns 404 for non-members; no data returned").

*Interface S0-010's `adapters.py` can call directly:*
- `tests.factories.make_user`;
- `orgs.service.create_organization(db, principal, name=…)`, with a `Principal` built by the test helper;
- `orgs.service.resolve_membership` plus `TenantContext(...)`, giving `tenant_context(session, user_id, organization_id)`;
- `signed_in_client`: real `POST /api/v1/auth/sign-in`, then the CSRF cookie is echoed in `X-CSRF-Token`, and `X-Organization-Id` is set as a default header.

**Frontend (routes, screens, components, API calls):**
- **`src/features/orgs/activeOrg.ts`:**
  - `getActiveOrgId()` and `setActiveOrgId(id | null)` use `localStorage["bm.activeOrgId"]`; the device remembers the choice and the server remembers it through `activate`.
  - A `storage` event listener reloads the page when another tab switches organizations.
  - The `client.ts` middleware adds `X-Organization-Id` whenever a value is set.
- **`_builder.tsx` guard** (extends S0-006):
  1. `me` is null: go to sign-in.
  2. `memberships` is empty: go to `/onboarding/company`.
  3. Pick the active organization: the stored ID if it's still a membership, else `default_organization_id`, else the only membership; with several and no default, redirect to `/select-organization?redirect=…`.
  4. Call `setActiveOrgId`, then `ensureQueryData(currentOrgQuery(orgId))` (key `["org", orgId, "current"]`).
  5. A 404 there clears the stored ID and re-runs the guard.
- **Routes:**
  - `routes/_account.tsx`: a pathless layout that requires sign-in but no organization, with a minimal header and sign-out.
  - `_account/onboarding/company.tsx`: `CreateCompanyForm` (Zod: trimmed, 1..120; server errors mapped onto fields). On success: `setActiveOrgId(id)`, invalidate `me`, navigate to `/`.
  - `_account/select-organization.tsx`: one large button per membership (name plus role). A click calls `POST …/activate`, then `setActiveOrgId`, then `queryClient.removeQueries({ queryKey: ["org"] })`, then navigates to the redirect.
- **Shell (AC10):** the top bar shows the organization name and a role label (`roleLabel()`: Owner, Project Manager, Field, Office, Client, Sub). With more than one membership, `OrgSwitcher` (shadcn `dropdown-menu`) uses the same switch routine.
- **Convention fixed here:** every tenant query key starts with `["org", orgId, …]`, so switching never shows another organization's cached data. `usePermission(perm)` reads `current.permissions` to hide UI only; the server enforces.
- **Mobile:** forms at full width; 44 px targets; the switcher works inside the mobile Sheet.

**Security and tenancy:**
- The organization comes only from header plus session plus a membership row. Unknown and foreign organizations both return 404.
- Role checks run in the dependency (403) **and** in services through `ctx.require`.
- Permissions are read from per-org rows on each request, in the same query as the membership.
- Client and Sub roles carry no builder permissions.
- Organization creation is atomic and audited; role changes and removals are audited; the last owner is protected under a row lock.
- New tables are registered in S0-010.

**Tests to write (mapped to ACs):** backend files go under `backend/tests/orgs/` unless another path is given.

| AC | Tests |
|---|---|
| AC1 | `test_create_org.py::test_create_org_makes_owner` (201; owner membership; `/me` lists it; `default_organization_id` equals it; `organizations.settings == {}`, the defaults); `::test_create_org_accepts_name_only` (`CreateOrganizationRequest` has the single field `name`; extra fields such as `trade_type` are ignored and not stored); FE `builderGuard.test.tsx` (no memberships redirects to `/onboarding/company`); `CreateCompanyForm.test.tsx` (exactly one input, labelled company name, with no trade, logo, markup or tax fields; submit then dashboard shows the name) |
| AC2 | `::test_name_validation` (parametrized: `""`, `"   "`, 121 characters each give 422 with `details[0].field == "body.name"`; 120 characters is OK); `::test_duplicate_names_allowed` |
| AC3 | `tests/core/test_permissions.py`: every `Role` has an entry; Field has no financial, invoice, payment, estimate, change-order or billing permission; Client and Sub lack `app.access` and hold only `portal.*`; Owner has every builder permission. `test_create_org.py::test_role_permissions_seeded` (rows equal the default map) |
| AC4 | `tests/core/test_tenancy.py` with test-only routes added in the fixture (`require_permission(Perm.FINANCIALS_VIEW)`): owner gets 200; field member gets 403 `permission_denied`; non-member gets 404 `not_found`; missing header gives 400 `organization_required`; malformed header gives 404; anonymous gives 401 |
| AC5 | `tests/auth/test_me.py::test_me_lists_memberships_and_default`; `test_activate.py::test_activate_is_remembered` (activate B, then `/me` default is B); `::test_activate_non_member_404`; FE: two memberships with nothing stored shows `/select-organization`; one membership opens directly; a stored valid choice is reused |
| AC6 | `tests/core/test_tenancy.py::test_foreign_org_header_404` (A sends B's ID to `GET /organizations/current`: 404, and the body contains neither B's name nor B's ID) |
| AC7 | `test_service_permissions.py::test_change_member_role_requires_members_manage` (a project-manager context raises `PermissionDeniedError` with no HTTP involved) |
| AC8 | `test_create_org.py::test_audit_written`; `::test_atomic_on_failure` (monkeypatch `audit.service.record` to raise; then zero rows in `organizations`, `memberships` and `role_permissions`) |
| AC9 | `test_last_owner.py`: demoting the sole owner raises `LastOwnerError`; removing the sole owner raises it too; with two owners, demoting one succeeds and writes an audit row; a target in another organization gives `NotFoundError` |
| AC10 | FE `BuilderShell.test.tsx` (organization name and role label shown); `OrgSwitcher.test.tsx` (switching calls activate, clears `["org"]` queries, stores the ID); `CreateCompanyForm.test.tsx` loading and error states; manual 375 px check recorded |

**Risks / open questions:**
- **Client and Sub as memberships:** both roles exist in the map, but no flow creates them yet. The portal tickets must decide whether a client or sub is a membership plus `ProjectMember`, or a contact-scoped session (spec §6 models them as `Contact` plus `ProjectMember`). The map doesn't block either option.
- **Adding a permission later** needs a data migration for existing organizations. The pattern is documented in code.
- **Cross-tab behavior:** `localStorage` is shared, so a switch in one tab reloads the others. That's acceptable and safer than silent divergence.

**Work split and order:**
1. backend-dev: `core/permissions.py`, `TenantContext` and the dependency; the `orgs` module and migration (including the `audit_log` FK); the `/me` extension; tests.
2. frontend-dev: `make gen-api`; then the active-organization store and middleware header, guard, onboarding and select screens, shell switcher and tests.
