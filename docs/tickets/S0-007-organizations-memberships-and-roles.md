# S0-007: Organizations, memberships and role-permission map

| Field | Value |
|---|---|
| Status | done |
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

---

## Build notes
*(backend-dev, step 1: backend only; the frontend half is still open)*

**What changed**
- `backend/app/core/permissions.py` (new): `Role`, `Perm`, `DEFAULT_ROLE_PERMISSIONS`, `BUILDER_PERMISSIONS`, `PORTAL_PERMISSIONS`, and `require_permission(perm)`, which is built on `get_tenant_context`. The docstring records the rule that a permission added later needs a data migration for existing organizations.
- `backend/app/core/tenancy.py`: the final `TenantContext` (`organization_id`, `user_id`, `session_id`, `membership_id`, `role`, `permissions`, plus `has()` and `require()`), `ORG_HEADER = "X-Organization-Id"`, `OrganizationRequiredError` (400 `organization_required`) and the real `get_tenant_context`. It resolves anonymous → 401, missing or blank header → 400, malformed or non-ASCII header → 404, non-member, unknown or soft-deleted org → 404, then binds `organization_id` and `user_id` to the logs. The docstring says it **must stay `async def`** (S0-004 A6).
- `backend/app/modules/orgs/` (new): `models.py` (`Organization`, `Membership`, `RolePermission`), `schemas.py`, `service.py` and `router.py`. The service functions follow the design signatures. `resolve_membership` is one query: memberships JOIN live organizations LEFT JOIN role_permissions with a filtered `array_agg`. `create_organization` does one commit and rolls back on any exception. `change_member_role` and `remove_member` call `ctx.require(Perm.MEMBERS_MANAGE)`, lock the org's owner rows `FOR UPDATE` (in id order), then load the target scoped to `ctx.organization_id` `FOR UPDATE`. They raise `LastOwnerError` (422 `last_owner`) and write the audit rows `membership.role_changed {user_id, from, to}` and `membership.removed {user_id, role}`.
- Endpoints (`tags=["orgs"]`, all under the CSRF-checked `/api/v1`): `POST /api/v1/organizations` (201 `OrganizationOut`), `GET /api/v1/organizations/current` (header `X-Organization-Id`; `CurrentOrganizationOut`), `POST /api/v1/organizations/{organization_id}/activate` (204; 404 for non-members). Operation IDs: `orgs_create_organization`, `orgs_get_current_organization`, `orgs_activate_organization`.
- `MeResponse` gains the **required** fields `memberships: MembershipSummary[]` (ordered by organization name, soft-deleted organizations excluded) and `default_organization_id: uuid | null`. `auth.service.get_me` calls `orgs.service.memberships_for_user`, so auth depends on orgs and never the reverse.
- Migration `backend/migrations/versions/20261212_a517af8c8781_orgs.py` (autogenerated, revision ID from Alembic, tidied comments only). It is add-only: the three tables, `ck_memberships_role`, `uq_memberships_organization_id_user_id`, `ix_memberships_user_id`, and `fk_audit_log_organization_id_organizations` (ON DELETE RESTRICT; the column stays nullable). The downgrade drops them in reverse order.
- `audit_log.organization_id` now has the FK in the model, and `models_registry.py` imports the orgs models.
- **S0-006 A5, CSRF cookie name:** `app/core/csrf.py` adds `csrf_cookie_name(settings)`. `verify_csrf` now takes `settings` through `Depends(get_settings)` and reads **only** the name for the current environment. `cookies.py` (`_set_csrf`, `clear_session_cookies`, `ensure_csrf_cookie`) uses the same function.
- Test helpers: `ApiClient` echoes whichever CSRF cookie is present (`csrf_cookie()`) and accepts `base_url` (for https/Secure tests). `signed_in_client` plants the cookie under `csrf_cookie_name(settings)`. `tests/factories.py` gains `principal_of`, `make_org`, `add_member` and `tenant_context` (the S0-010 adapter interface). All S0-006 auth tests still pass unchanged, apart from `test_me_shape`, which now expects the two new `/me` fields.
- `tests/test_tenancy.py` moved to `tests/core/test_tenancy.py` and was rewritten for the final `TenantContext`. Its old "signed-in user without an organization gets 403" placeholder is now covered by the 400 `organization_required` and 404 cases.
- `tests/test_table_registry.py` classifies the new tables as `TENANT_TABLES` (`organizations` → `id`, `memberships` and `role_permissions` → `organization_id`), with checks for NOT NULL, the FK, the audit FK and the uniqueness constraint led by `organization_id`. S0-010 replaces this with its registry, using the entries listed in the Technical approach.

**CSRF cookie-name contract (frontend-dev, please read)**
| Environment | Cookie name | Attributes |
|---|---|---|
| production, staging, preview (Secure) | `__Host-csrf_token` | Secure, Path=/, no Domain, SameSite=Lax, not HttpOnly |
| local, test (http) | `csrf_token` | Path=/, no Domain, SameSite=Lax, not HttpOnly |

The header is still `X-CSRF-Token`. The client should read whichever of the two cookies is present (for example `__Host-csrf_token`, then `csrf_token`) and echo that value. The server accepts only the name for its own environment, so an unprefixed `csrf_token` planted on a Secure deployment is ignored.

**AC3: written permission list** (`app/core/permissions.py`, copied into `role_permissions` per organization at creation; requests read the rows)
| Permission | Owner | Project Manager | Field | Office | Client | Sub |
|---|---|---|---|---|---|---|
| `app.access` | ✓ | ✓ | ✓ | ✓ | | |
| `org.manage` | ✓ | | | | | |
| `members.manage` | ✓ | | | | | |
| `billing.manage` | ✓ | | | | | |
| `audit.view` | ✓ | | | | | |
| `projects.view_all` | ✓ | ✓ | | ✓ | | |
| `projects.view_assigned` | ✓ | ✓ | ✓ | ✓ | | |
| `projects.manage` | ✓ | ✓ | | | | |
| `leads.manage` | ✓ | ✓ | | | | |
| `estimates.manage` | ✓ | ✓ | | | | |
| `proposals.manage` | ✓ | ✓ | | | | |
| `change_orders.manage` | ✓ | ✓ | | | | |
| `contacts.manage` | ✓ | ✓ | | ✓ | | |
| `catalog.manage` | ✓ | | | ✓ | | |
| `financials.manage` | ✓ | | | ✓ | | |
| `payments.manage` | ✓ | | | ✓ | | |
| `financials.view` | ✓ | ✓ | | ✓ | | |
| `invoices.manage` | ✓ | ✓ | | ✓ | | |
| `schedule.view` | ✓ | ✓ | ✓ | ✓ | | |
| `schedule.edit` | ✓ | ✓ | ✓ | | | |
| `tasks.manage` | ✓ | ✓ | ✓ | | | |
| `daily_logs.manage` | ✓ | ✓ | ✓ | | | |
| `files.manage` | ✓ | ✓ | ✓ | ✓ | | |
| `portal.client` | | | | | ✓ | |
| `portal.sub` | | | | | | ✓ |

Field has no `financials.*`, `invoices.*`, `payments.*`, `estimates.*`, `change_orders.*` or `billing.*`. Client and Sub hold only their `portal.*` permission and no `app.access`. Owner holds every builder permission and no portal permission. This matches spec §4 and the design table, and `tests/core/test_permissions.py::test_matches_the_design_table` asserts it cell by cell.

**Deviations (smallest reasonable choices)**
1. **Name validation** uses `BeforeValidator(strip)` + `AfterValidator` with `PydanticCustomError` (codes `org_name_required`, `org_name_too_long`, `org_name_invalid`) instead of `StringConstraints`. `StringConstraints` would emit pydantic's default messages, not the designed ones. The OpenAPI schema still shows `minLength: 1, maxLength: 120` (via `WithJsonSchema`). The validator also rejects control characters and lone surrogates (`org_name_invalid`, "Company name can't contain control characters."), because a NUL byte would otherwise reach Postgres and become a 500.
2. **`memberships_for_user(db, *, user_id) -> UserMemberships(memberships, default_organization_id)`** was added so `/me` gets the list and the default from one query. `list_memberships` stays, as designed, and is a thin wrapper.
3. **`last_active_at` uses the database's `clock_timestamp()`** for both create and activate, not `now()` or the Python clock. `now()` is the transaction start time, and mixing clocks could order "last used" wrongly.
4. **Owner rows are locked before the target row** (the design listed the target load first). Locking the owner set first, in id order, avoids a deadlock when two owners demote each other at the same time. The target is still loaded `WHERE id = :id AND organization_id = :ctx_org` (missing → 404).
5. `change_member_role` to the member's current role is a no-op: no write, no audit row.
6. `system_add_member` flushes and leaves the commit to the caller (like `auth.create_user`). The `add_member` factory commits.
7. A malformed `organization_id` **path** parameter on `/activate` returns 422 (FastAPI validation), not 404. A malformed **header** returns 404, as designed.
8. `X-Organization-Id` is read from `request.headers` inside the dependency, so it doesn't appear as a declared parameter in OpenAPI. The frontend middleware adds it.

**Carry-forward items closed**
- S0-004 A6: the docstring note is in place, and `tests/core/test_tenancy.py::test_request_completed_log_carries_org_and_user` proves end to end that the middleware's `request_completed` line has `organization_id` and `user_id`. `::test_get_tenant_context_is_async` guards the `async def`.
- S0-006 A5: `__Host-csrf_token` in Secure environments (see the contract above), with tests for both modes.

**Notes for frontend-dev**
- Regenerate the client (`make gen-api`). The new operations are `orgs_create_organization`, `orgs_get_current_organization` and `orgs_activate_organization`, plus the new schemas `OrganizationOut`, `CurrentOrganizationOut`, `MembershipSummary`, `CreateOrganizationRequest` and `Role` (enum `owner | project_manager | field | office | client | sub`). `MeResponse` gains `memberships` and `default_organization_id`, both always present.
- Error codes to map: 400 `organization_required` (header missing), 404 `not_found` (clear the stored org and re-run the guard), 403 `permission_denied`, 422 `validation_error` with `details[0].field == "body.name"` and the codes `org_name_required`, `org_name_too_long` and `org_name_invalid`.
- CSRF cookie name: read `__Host-csrf_token` or `csrf_token`, whichever is present (see the table above).

*(frontend-dev, step 2: frontend)*

**What changed**
- Regenerated `frontend/src/api/schema.d.ts` (`npm run gen:api`; `check:api` passes). `routeTree.gen.ts` was regenerated by the router plugin.
- `src/api/client.ts`:
  - **S0-006 A5:** `readCsrfToken()` reads `__Host-csrf_token` first, then `csrf_token`. It's used for the "do we need `/csrf`" check, the `X-CSRF-Token` echo and the `csrf_failed` retry.
  - **Organization header:** `ORG_HEADER` and `setRequestOrganization(id)`. The middleware adds `X-Organization-Id` whenever a value is set. If a request already carries the header (a query bound to one organization), it is left alone.
- `src/api/errors.ts`: `errorDetails()` now also returns each detail's `code`, so field errors can be worded by code.
- `src/features/orgs/` (new):
  - `activeOrg.ts`: `getActiveOrgId` and `setActiveOrgId`, plus `localStorage["bm.activeOrgId"]` and `installActiveOrgSync()` (the `storage` listener reloads the tab; it's installed in `main.tsx`).
  - `queries.ts`: `orgKeys` (the `["org", orgId, ...]` convention), `orgHeaders()` and `currentOrgQuery(orgId)` (key `["org", orgId, "current"]`, staleTime 60 s).
  - `guard.ts`: `pickActiveOrg` and `requireActiveOrg`.
  - `hooks.ts`: `useCurrentOrg`, `usePermission`, `useCreateOrganization` and `useSwitchOrganization`.
  - `switching.ts`: `useSwitchAndGo`, the one switch routine shared by the select screen and the shell switcher.
  - `permissions.ts`: `roleLabel()` and a `Permission` union that mirrors the AC3 catalogue (it only exists to hide UI).
  - `schemas.ts`: the Zod name rule and the code-to-message map.
  - `CreateCompanyForm.tsx`, `SelectOrganization.tsx` and `OrgSwitcher.tsx` (with `OrgIdentity`).
- **Routes:**
  - `_builder.tsx` now runs `requireActiveOrg` and puts `{ me, orgId, current }` in the route context.
  - `_account.tsx` is a new pathless layout: signed in, no organization needed. It uses `components/layout/AccountLayout.tsx`, a minimal header with Sign out.
  - `_account/onboarding/company.tsx` serves `/onboarding/company`.
  - `_account/select-organization.tsx` serves `/select-organization?redirect=`.
- **Shell (AC10):** the top bar shows the organization name over the role label. With two or more memberships it becomes the `OrgSwitcher` trigger, a shadcn `dropdown-menu` (new `components/ui/dropdown-menu.tsx`, 44 px items). The same switcher sits in the mobile nav Sheet and closes the Sheet after a switch. Below `sm`, Sign out shows only its icon; its accessible name stays "Sign out". This frees width for the company name, which is truncated.
- **Sign-out** (`useSignOut`) also clears the active organization, so the next person on the device doesn't inherit the selection. Other tabs reload and land on sign-in.
- **Dependency:** `@radix-ui/react-dropdown-menu` ^2 (shadcn's dropdown-menu primitive) was added through `npm install` in the web container.
- **Lint config:** `@typescript-eslint/only-throw-error` now allows TanStack Router's `Redirect` type through the rule's `allow` option. The two existing `eslint-disable` comments in `features/auth/guards.ts` were removed. The new guard needs none.
- **Test helpers:**
  - `test/render.tsx`: `testMe` has one membership; `testCurrentOrg` and `testOrgId` are new; `renderRoute(path, { currentOrgs })` seeds `["org", id, "current"]` (or `"fetch"`).
  - `test/orgs.ts`: fixtures.
  - `test/setup.ts`: also clears `__Host-csrf_token` and the active organization after each test.
  - `EmailVerificationBanner.test.tsx`: the fixture spreads `testMe` so it carries the new required `/me` fields (a type fix only; no assertion changed).

**Behaviour notes**
- **Guard order:**
  1. Signed in.
  2. Memberships: none means `/onboarding/company`.
  3. Pick: this tab's or the device's stored ID if it's still a membership, then `default_organization_id`, then the only membership. Several with no default go to `/select-organization?redirect=<href>`.
  4. `setActiveOrgId`, then load `["org", orgId, "current"]`.
  5. On a 404: clear the stored ID, drop `["org", orgId]`, refetch `/me` and re-run **once**. A second 404 also clears the ID and then shows the route error screen, so it never loops.
- **Per-tab safety:** the header comes from this tab's in-memory choice, not from `localStorage`. A switch in another tab can therefore never send this tab's writes to another company before the reload happens.
- **Switch routine:**
  1. `POST …/activate`.
  2. `setActiveOrgId`.
  3. `removeQueries(["org"])`.
  4. Navigate (to `redirect` on the select screen, `/` from the shell), then `router.invalidate()`.
  - Failures show a toast and change nothing. A 404 says "That company is no longer available to you." and refetches `/me`, so the list drops it.
- **Create company:**
  - Zod mirrors the backend rule: trimmed, 1 to 120 characters counted in **code points** like Python (an emoji counts as 1), and no control characters or lone surrogates.
  - Server 422s on `body.name` are worded by code (`org_name_required`, `org_name_too_long`, `org_name_invalid`) and never show raw validator text. 429 shows the wait time. Anything else, including empty-body 5xx, shows "We couldn't create your company. Please try again."
  - On success: `setActiveOrgId`, drop `["org"]`, refetch `/me`, then go to `/`.

**Deviations**
1. **The header store lives in `client.ts`** (`setRequestOrganization`), not in `activeOrg.ts`. `activeOrg.ts` calls it, so the API layer doesn't import a feature module.
2. **Tenant query functions bound to an organization send the header explicitly** (`orgHeaders(orgId)`), and the middleware doesn't override it. The key's `orgId` and the header therefore can't disagree, even mid-switch.
3. **The select screen has a "Create a new company" link.** The onboarding route doesn't redirect members away, because multiple organizations are allowed (AC5).
4. **The shell switcher navigates to `/` after a switch**, not the current URL. A page from the old company (for example a project) would 404 in the new one.

**API notes (no change needed for this ticket)**
- The `400` response of `GET /organizations/current` has no body schema in OpenAPI (`content?: never`), while the server sends the error envelope. This is harmless for the client (`unwrap` handles it), but it could be declared for consistency.
- A Client or Sub membership opens the builder shell (the guard doesn't check `app.access`). Every builder endpoint still refuses them on the server. Routing those roles to their portal belongs to the portal tickets.

**Mobile, 375 px:** **not checked in a real browser.** This session has no browser automation; desktop browsers are view-only to computer use. By construction:
- Forms are full width inside `max-w-sm` with `px-4`.
- Every target is 44 px or more: buttons are `h-11` or `size-11`, dropdown items are `min-h-11`, select-screen buttons are `min-h-14`.
- The company name in the top bar is `truncate`, with `min-w-0` up the flex chain.
- Dropdown content is capped at `calc(100vw - 2rem)`.
- Sign out is icon-only below 640 px.

The orchestrator or a Playwright pass should confirm this visually.

- Review advisory A1 fixed (frontend): `readCsrfToken` in `frontend/src/api/client.ts` now reads only `__Host-csrf_token` on https pages and only `csrf_token` on http, so a planted unprefixed cookie is ignored and `/csrf` is fetched (also on the `csrf_failed` retry); tests added in `client.csrf.test.ts`.
- Review advisories A2 and A5 applied (backend): `BuilderTenant` (`Annotated[TenantContext, Depends(require_app_access)]`, requires `app.access`) added to `backend/app/core/tenancy.py` and documented as mandatory for builder-app endpoints (Client/Sub get 403, non-members 404); `GET /organizations/current` keeps `CurrentTenant` because any member may call it; tested via a test-only route in `tests/core/test_tenancy.py` (owner 200, client/sub 403, outsider 404). `ck_role_permissions_role` CHECK added to the `RolePermission` model and the S0-007 migration `a517af8c8781` (edited in place, not merged yet), tested in `tests/orgs/test_create_org.py`. Docker: ruff, format check, mypy clean; pytest 356 passed; downgrade -1 / upgrade head round trip verified on the test DB.

## Test evidence
*(backend-dev)*

Commands, all run in Docker:
- `docker compose run --rm api ruff check .`: All checks passed.
- `docker compose run --rm api ruff format --check .`: 98 files already formatted.
- `docker compose run --rm api mypy app`: Success, no issues found in 44 source files.
- `docker compose run --rm api pytest`: **351 passed**, 2 warnings (an existing sentry-sdk `send_default_pii` deprecation in `test_hardening.py`).
- `docker compose run --rm api alembic upgrade head && alembic downgrade -1 && alembic upgrade head` on the dev DB: clean, head `a517af8c8781`. `tests/test_migrations.py` also runs upgrade → base → upgrade, with a single head.
- Concurrency check: the test `test_concurrent_demotions_keep_one_owner` fails when the owner-row `FOR UPDATE` is removed and passes with it (5 of 5 repeat runs green).

| AC | Tests |
|---|---|
| AC1 (backend) | `tests/orgs/test_create_org.py::test_create_org_makes_owner` (201, owner membership, `/me` lists it, default equals it, `settings == {}`), `::test_create_org_accepts_name_only` (single field; `trade_type`/`logo`/`markup`/`tax_rate`/`settings` ignored), `::test_create_requires_sign_in`, `::test_create_requires_csrf` |
| AC2 | `test_create_org.py::test_name_validation` (`""`, `"   "`, 121 chars, NUL, tab → 422, `details[0].field == "body.name"`), `::test_name_validation_messages`, `::test_wrong_types_are_422`, `::test_name_at_limit_and_unicode_ok` (120 chars, non-ASCII), `::test_duplicate_names_allowed` |
| AC3 | `tests/core/test_permissions.py` (every role has an entry; Field has no financial, invoice, payment, estimate, change-order or billing permission; Client and Sub only `portal.*`, no `app.access`; Owner has every builder permission; owner-only permissions; the full design table cell by cell; column lengths); `test_create_org.py::test_role_permissions_seeded`; `tests/orgs/test_activate.py::test_current_org_reads_per_org_rows_not_the_constant` |
| AC4 | `tests/core/test_tenancy.py` with test routes `CurrentTenant` and `require_permission(Perm.FINANCIALS_VIEW)`: `::test_owner_passes_permission_check` (200), `::test_member_without_permission_gets_403` (`permission_denied`, envelope), `::test_non_member_gets_404_not_403`, `::test_missing_header_is_400_organization_required`, `::test_malformed_or_unknown_header_is_404` (garbage, 5000 chars, non-ASCII bytes, nil UUID, `1e10`), `::test_non_ascii_digit_header_is_rejected_before_lookup`, `::test_tenant_route_requires_auth` and `::test_permission_route_anonymous_401` (401) |
| AC5 | `tests/auth/test_me.py::test_me_lists_memberships_and_default` (one membership → default; two unused → null; ordered by name; creating makes it default; soft-deleted orgs excluded), `::test_me_shape`; `tests/orgs/test_activate.py::test_activate_is_remembered`, `::test_activate_non_member_404`, `::test_activate_requires_sign_in_and_csrf`, `::test_current_org_shape` |
| AC6 | `tests/core/test_tenancy.py::test_foreign_org_header_404` (body has neither B's name nor B's ID), `::test_deleted_org_is_404_for_its_members` |
| AC7 | `tests/orgs/test_service_permissions.py::test_change_member_role_requires_members_manage` (PM, Field, Office and Client contexts raise `PermissionDeniedError` for change and remove, no HTTP); `tests/core/test_tenancy.py::test_tenant_context_require` |
| AC8 | `test_create_org.py::test_audit_written` (action, org, entity, actor, IP, user agent), `::test_atomic_on_failure` (`audit.service.record` forced to raise: zero `organizations`, `memberships` and `role_permissions` rows, both via the service and via the route, which returns a 500 envelope) |
| AC9 | `tests/orgs/test_last_owner.py`: `::test_demoting_sole_owner_fails`, `::test_removing_sole_owner_fails`, `::test_with_two_owners_demoting_one_succeeds_and_is_audited`, `::test_removing_a_member_is_audited`, `::test_removing_one_of_two_owners_succeeds`, `::test_target_in_another_org_is_not_found`, `::test_same_role_is_a_no_op`, `::test_concurrent_demotions_keep_one_owner[demote/remove]` (real committed rows, two connections) |
| AC10 | frontend (open) |
| Tenant isolation (new tables) | `tests/orgs/test_tenant_isolation.py` (`organizations`, `memberships`, `role_permissions`); `tests/test_table_registry.py` (classification, NOT NULL org column, FKs) |
| S0-004 A6 | `tests/core/test_tenancy.py::test_request_completed_log_carries_org_and_user`, `::test_get_tenant_context_is_async`, `::test_bind_tenant_to_log_adds_org_and_user` |
| S0-006 A5 | `tests/auth/test_csrf.py::test_csrf_cookie_name_per_environment`, `::test_host_prefixed_cookie_attributes`, `::test_secure_mode_issues_and_checks_host_cookie`, `::test_check_reads_only_the_environment_cookie_name[4 cases]`; the existing `test_csrf.py` and `test_cookies.py` tests still pass |

*(frontend-dev)*

Commands, all run in Docker:
- `docker compose run --rm web npm run gen:api`: wrote `src/api/schema.d.ts`. Afterwards `npm run check:api` reports it in sync.
- `docker compose run --rm web npm run lint`: clean (`--max-warnings=0`).
- `docker compose run --rm web npm run typecheck`: clean.
- `docker compose run --rm web npm test`: **21 files, 141 tests passed** (before this ticket: 16 files, 95 tests).
- `npx prettier --check .` and `npm run build`: clean.
- **Mutation checks:**
  - Removing `removeQueries(["org"])` from the switch routine fails `OrgSwitcher.test.tsx::switching calls activate, clears ['org'] queries…`.
  - Reading only `csrf_token` fails the four `__Host-` tests.
  - Both files were restored afterwards.
- **One-off flake:** the very first full run right after `npm install` failed 7 existing route tests. They timed out with an empty `<body>` during cold module transforms. The next three full runs were all green with no changes.

| AC | Frontend tests |
|---|---|
| AC1 | `src/features/orgs/builderGuard.test.tsx::sends a signed-in user with no memberships to Create your company`; `src/features/orgs/CreateCompanyForm.test.tsx::asks for the company name only: no trade, logo, markup or tax fields` (exactly one input, labelled "Company name"), `::creates the organization, then shows the dashboard with its name` (POST body `{name}` trimmed, `/me` refetched, active org stored, `X-Organization-Id` sent, top bar shows name and "Owner") |
| AC2 (UI) | `CreateCompanyForm.test.tsx::shows an inline error for an empty or blank name and does not submit` (`aria-invalid`, `aria-describedby`), `::shows an inline error over 120 characters`, `::counts characters like the server (code points) and rejects control characters`, `::maps a server 422 on body.name to plain wording by code, never the raw text` (focus moves to the field) |
| AC5 | `builderGuard.test.tsx::opens the only membership without asking and sends its ID as X-Organization-Id`, `::with two memberships and nothing remembered, shows /select-organization and returns after a pick` (activate called, choice stored, redirect honoured), `::reuses a stored choice that is still a membership`, `::uses the server's remembered default when nothing is stored on this device`, `::ignores a stored ID that is no longer a membership`, `::on a 404 clears the stored organization, refetches /me and re-runs the guard`, `::does not loop when the organization is still 404 after refetching /me`; `src/features/orgs/activeOrg.test.ts` (store, blocked storage, cross-tab reload, per-tab header wins over another tab's write, middleware header, explicit header wins, query-key convention, role labels) |
| AC10 | `src/components/layout/BuilderShell.test.tsx::shows the organization name and the user's role in the top bar`, `::labels the project_manager/field/office role as …`; `src/features/orgs/OrgSwitcher.test.tsx::switching calls activate, clears ['org'] queries, stores the ID and shows the new company`, `::keeps the current company and toasts plain wording when the switch fails`, `::on a 404 says the company is gone and refreshes the membership list`, `::shows no switcher with a single membership`, `::works inside the mobile navigation sheet`; `CreateCompanyForm.test.tsx::shows the loading state while creating`, `::shows a friendly error and stays on the form when creation fails`, `::treats an empty-body error response as a failure`, `::shows the wait time on 429`, `::offers sign-out in the account layout`; 375 px **not checked in a browser** (see Build notes) |
| `usePermission` | `src/features/orgs/usePermission.test.tsx` (true only for held permissions; false while not loaded) |
| S0-006 A5 (FE) | `src/api/client.csrf.test.ts` › cookie names: `echoes __Host-csrf_token on Secure deployments, without calling /csrf`, `prefers __Host-csrf_token when both cookies are present`, `falls back to csrf_token locally`, `fetches /csrf when neither cookie exists, then echoes the __Host- cookie it set`, `re-reads the rotated __Host- cookie on a csrf_failed retry` |

## Review
*(code-reviewer)*

**Round 1 (2026-12-12, full review, commit `a6f408a`): APPROVE.** 0 blocking, 7 advisory. See [docs/reviews/S0-007-review-1.md](../reviews/S0-007-review-1.md).
- Re-ran in Docker: backend pytest 351 passed, ruff and mypy clean; frontend 141 tests passed, lint, typecheck and `check:api` clean.
- Tenancy, 404-before-403, per-org permission rows, org-scoped member lookups, the last-owner lock, atomic org creation, audit rows and both carry-forwards (S0-004 A6, S0-006 A5) verified.
- Recommended before merge (advisory): A1, the frontend CSRF retry can't recover from a stray unprefixed `csrf_token` cookie on https (lock-out, not bypass); A6, record the 375 px browser check for AC10.

Orchestrator follow-up (2026-12-12): round 1 APPROVE (0 blocking). Advisories applied: A1 (on https the client reads only `__Host-csrf_token`; a planted `csrf_token` is ignored and `/csrf` is re-fetched, with tests), A2 (`BuilderTenant` alias requiring `app.access`; Client/Sub 403, outsider 404, tested; builder endpoints must use it), A5 (`ck_role_permissions_role` CHECK, tested). A6: manual 375 px check done in the in-app browser at 375x812 on the dev stack: create-company form full width, empty submit shows "Company name is required.", creating "Gate Check Remodeling" lands on Home with the company name and "Owner" in the top bar, no horizontal overflow (scrollWidth 375). Left as follow-ups: A3 (rate-limit org creation), A4 (user hard-delete cascade vs last-owner rule; nothing deletes users yet), A7 (UI permissions stale until reload; server enforces). Note: downgrading `a517af8c8781` and re-upgrading fails if `audit_log` holds org-scoped rows (the FK cannot be re-added); acceptable for an add-only migration, but don't downgrade dev databases that have audit rows.
