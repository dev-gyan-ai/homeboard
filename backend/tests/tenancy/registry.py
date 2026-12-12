"""The tenancy registry: every table and every route is either tenant-scoped (with an isolation
test) or explicitly global (with a reason).

RULE FOR EVERY TICKET: a new table or route is registered here in the same PR, or the coverage
tests in `tests/tenancy/test_registry_coverage.py` fail.

- A tenant-owned table gets a `TenantResource`: how to create one row for an organization, and
  the service functions and API routes that read, list, update or delete it. The isolation suite
  calls each of them as organization A against organization B's row.
- A table or route that holds no organization data goes in `GLOBAL_TABLES` / `GLOBAL_ROUTES`,
  with a reason a reviewer can check.
"""

from __future__ import annotations

import builtins
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import ORG_HEADER, TenantContext, get_tenant_context
from tests.tenancy import adapters

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld

Op = Literal["list", "get", "update", "delete"]
OPS: tuple[Op, ...] = ("get", "list", "update", "delete")

ServiceList = Callable[[TenantContext, AsyncSession], Awaitable[Sequence[Any]]]
ServiceById = Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]]
CreateRow = Callable[["TenantWorld", "OrgHandle", AsyncSession], Awaitable[UUID]]


@dataclass(frozen=True)
class ServiceOps:
    """Each callable takes `(ctx, session[, id])` and calls the real service function."""

    list: ServiceList | None = None
    get: ServiceById | None = None
    update: ServiceById | None = None
    delete: ServiceById | None = None


@dataclass(frozen=True)
class ApiOps:
    """`"METHOD /path/{param}"` templates with the full served path, as `harness.app_routes`
    lists it. The one path parameter (whatever its name) receives the record id."""

    list: str | None = None
    get: str | None = None
    update: tuple[str, Callable[[], dict[str, Any]]] | None = None  # (template, valid body)
    delete: str | None = None
    # When set, the record id travels in this request header instead of a path parameter (the
    # routes then take none). Used for the tenant root, selected by `X-Organization-Id`.
    id_header: str | None = None

    def route_keys(self) -> builtins.list[str]:
        keys = [self.list, self.get, self.update[0] if self.update else None, self.delete]
        return [k for k in keys if k is not None]


@dataclass(frozen=True)
class TenantResource:
    name: str  # test id, e.g. "membership"
    table: str  # SQL table name
    create: CreateRow  # makes one row owned by the org and returns its id
    org_column: str = "organization_id"  # "id" only for the tenant root table (organizations)
    id_column: str = "id"  # primary key used to snapshot the row
    service: ServiceOps | None = None
    api: ApiOps | None = None
    no_access_path_reason: str | None = None  # required when service and api are both None
    nullable_reason: str | None = None  # required when `org_column` is nullable


# Route dependencies that mean "this route resolves a tenant". S0-007's `require_permission` and
# `BuilderTenant` (`require_app_access`) are both built on `get_tenant_context`, so the recursive
# walk finds them without being listed here (test_registry_coverage proves it).
TENANT_DEPENDENCIES: set[Callable[..., Any]] = {get_tenant_context}

TENANT_RESOURCES: list[TenantResource] = [
    # The tenant root. A request selects it with the X-Organization-Id header; access comes from
    # the session plus a membership row (S0-007).
    TenantResource(
        name="organization",
        table="organizations",
        org_column="id",
        create=adapters.create_organization_row,
        service=ServiceOps(
            list=adapters.current_organization_as_list,
            get=adapters.select_organization,
        ),
        api=ApiOps(get="GET /api/v1/organizations/current", id_header=ORG_HEADER),
    ),
    TenantResource(
        name="membership",
        table="memberships",
        create=adapters.create_membership_row,
        service=ServiceOps(update=adapters.change_member_role, delete=adapters.remove_member),
    ),
    TenantResource(
        name="role_permission",
        table="role_permissions",
        create=adapters.create_role_permission_rows,
        no_access_path_reason=(
            "no service or endpoint returns these rows; they are read only inside "
            "orgs.service.resolve_membership, joined on the membership's organization_id "
            "(tests/orgs/test_tenant_isolation.py::test_role_permissions_isolated)"
        ),
    ),
    TenantResource(
        name="audit_log",
        table="audit_log",
        create=adapters.create_audit_row,
        nullable_reason=(
            "sign-up and sign-in events happen before or outside any organization; only rows "
            "with an organization_id are tenant data, and tenant reads filter on it"
        ),
        no_access_path_reason=(
            "append-only and written only; no read service or endpoint yet (the audit viewer "
            "registers its ops here)"
        ),
    ),
]

_PERSON_LEVEL = "person-level auth data, not owned by an organization"

GLOBAL_TABLES: dict[str, str] = {
    "alembic_version": "Alembic bookkeeping",
    "users": _PERSON_LEVEL,
    "password_credentials": _PERSON_LEVEL,
    "auth_sessions": _PERSON_LEVEL,
    "refresh_tokens": _PERSON_LEVEL,
    "auth_tokens": _PERSON_LEVEL,
    # S0-008: a user's linked Google/Apple identity (provider + subject); keyed by user_id.
    "auth_identities": "person-level sign-in identity (user-owned), not owned by an organization",
}

_AUTH = "person-level authentication; no organization data"

# "METHOD path" -> reason.
GLOBAL_ROUTES: dict[str, str] = {
    "GET /api/health": "ops endpoint, no tenant data",
    "POST /api/jobs/{name}": (
        "QStash-signed job callback with no user; each job handler scopes its own work"
    ),
    "GET /api/v1/auth/csrf": "issues the CSRF cookie; no data",
    "POST /api/v1/auth/sign-up": _AUTH,
    "POST /api/v1/auth/sign-in": _AUTH,
    "POST /api/v1/auth/refresh": _AUTH,
    "POST /api/v1/auth/sign-out": _AUTH,
    "POST /api/v1/auth/password/forgot": _AUTH,
    "POST /api/v1/auth/password/reset": _AUTH,
    "POST /api/v1/auth/email/verify": _AUTH,
    "POST /api/v1/auth/email/verify/resend": _AUTH,
    "POST /api/v1/auth/magic-link": (
        "person-level magic-link request; takes an email, returns a uniform response, no "
        "organization data"
    ),
    "POST /api/v1/auth/magic-link/consume": (
        "person-level magic-link sign-in (single-use token); sets the session, no organization data"
    ),
    "GET /api/v1/auth/config": (
        "public auth feature flags (social providers, dev-login); static, no tenant data"
    ),
    # Mounted only when APP_ENV=local (app/main.py); never served in a deployed env. It lists
    # users across organizations (with org names) on purpose, so a developer can pick one to
    # sign in as; acceptable because it exists only on a local machine with seed data.
    "GET /api/v1/auth/dev-login/users": (
        "local-only dev-login user picker; lists users with org names across tenants, "
        "acceptable only because it is never mounted outside APP_ENV=local"
    ),
    "POST /api/v1/auth/dev-login": (
        "local-only dev-login; signs in as a chosen seed user, never mounted outside APP_ENV=local"
    ),
    "GET /api/v1/auth/me": "returns only the caller's own user and memberships",
    # S0-008: social sign-in and the caller's own sign-in methods. auth_identities is user-owned
    # (GLOBAL_TABLES); every route below reads or changes only the signed-in user's own rows.
    "GET /api/v1/auth/oidc/{provider}/start": (
        "person-level social sign-in/link start; redirects to the provider, no organization data"
    ),
    "GET /api/v1/auth/oidc/{provider}/callback": (
        "person-level social sign-in/link callback; signs in or links the caller's own identity, "
        "no organization data"
    ),
    "GET /api/v1/auth/sign-in-methods": (
        "returns only the caller's own password flag and linked identities"
    ),
    "DELETE /api/v1/auth/identities/{identity_id}": (
        "unlinks one of the caller's own identities; 404 for anyone else's "
        "(tests/auth/oidc/test_sign_in_methods.py::test_cannot_see_or_unlink_other_users_identity)"
    ),
    "PUT /api/v1/auth/password": "sets or changes the caller's own password",
    "DELETE /api/v1/auth/password": "removes the caller's own password",
    "POST /api/v1/organizations": "creates a new tenant; no foreign record",
    "POST /api/v1/organizations/{organization_id}/activate": (
        "membership-checked selector; 404 for non-members; returns no data "
        "(tests/orgs/test_activate.py)"
    ),
    # Mounted only when APP_ENV=local (app/main.py); never served in a deployed env.
    "POST /api/jobs/_smoke": "local-only QStash smoke test; no tenant data",
    "GET /api/cron/_smoke": "local-only cron smoke test (CRON_SECRET bearer); no tenant data",
}
