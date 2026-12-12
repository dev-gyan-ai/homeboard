"""Roles, the permission catalogue and the route-level permission dependency.

The role-to-permission map below is only the **default**. It is copied into the per-organization
`role_permissions` table when an organization is created, and requests read those rows (in the
same query that resolves the membership), never this constant. A later custom-role editor only
edits rows.

Adding a permission later: add it to `Perm` and to `DEFAULT_ROLE_PERMISSIONS`, then write a data
migration that inserts `(organization_id, role, permission)` for every existing organization,
per role, so existing tenants get it too.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from fastapi import Depends


class Role(StrEnum):
    OWNER = "owner"
    PROJECT_MANAGER = "project_manager"
    FIELD = "field"
    OFFICE = "office"
    CLIENT = "client"
    SUB = "sub"


class Perm(StrEnum):
    APP_ACCESS = "app.access"
    ORG_MANAGE = "org.manage"
    MEMBERS_MANAGE = "members.manage"
    BILLING_MANAGE = "billing.manage"
    AUDIT_VIEW = "audit.view"
    PROJECTS_VIEW_ALL = "projects.view_all"
    PROJECTS_VIEW_ASSIGNED = "projects.view_assigned"
    PROJECTS_MANAGE = "projects.manage"
    LEADS_MANAGE = "leads.manage"
    ESTIMATES_MANAGE = "estimates.manage"
    PROPOSALS_MANAGE = "proposals.manage"
    CHANGE_ORDERS_MANAGE = "change_orders.manage"
    CONTACTS_MANAGE = "contacts.manage"
    CATALOG_MANAGE = "catalog.manage"
    FINANCIALS_MANAGE = "financials.manage"
    PAYMENTS_MANAGE = "payments.manage"
    FINANCIALS_VIEW = "financials.view"
    INVOICES_MANAGE = "invoices.manage"
    SCHEDULE_VIEW = "schedule.view"
    SCHEDULE_EDIT = "schedule.edit"
    TASKS_MANAGE = "tasks.manage"
    DAILY_LOGS_MANAGE = "daily_logs.manage"
    FILES_MANAGE = "files.manage"
    PORTAL_CLIENT = "portal.client"
    PORTAL_SUB = "portal.sub"


PORTAL_PERMISSIONS: frozenset[Perm] = frozenset({Perm.PORTAL_CLIENT, Perm.PORTAL_SUB})
BUILDER_PERMISSIONS: frozenset[Perm] = frozenset(Perm) - PORTAL_PERMISSIONS

DEFAULT_ROLE_PERMISSIONS: Mapping[Role, frozenset[Perm]] = {
    Role.OWNER: BUILDER_PERMISSIONS,
    Role.PROJECT_MANAGER: frozenset(
        {
            Perm.APP_ACCESS,
            Perm.PROJECTS_VIEW_ALL,
            Perm.PROJECTS_VIEW_ASSIGNED,
            Perm.PROJECTS_MANAGE,
            Perm.LEADS_MANAGE,
            Perm.ESTIMATES_MANAGE,
            Perm.PROPOSALS_MANAGE,
            Perm.CHANGE_ORDERS_MANAGE,
            Perm.CONTACTS_MANAGE,
            Perm.FINANCIALS_VIEW,
            Perm.INVOICES_MANAGE,
            Perm.SCHEDULE_VIEW,
            Perm.SCHEDULE_EDIT,
            Perm.TASKS_MANAGE,
            Perm.DAILY_LOGS_MANAGE,
            Perm.FILES_MANAGE,
        }
    ),
    Role.FIELD: frozenset(
        {
            Perm.APP_ACCESS,
            Perm.PROJECTS_VIEW_ASSIGNED,
            Perm.SCHEDULE_VIEW,
            Perm.SCHEDULE_EDIT,
            Perm.TASKS_MANAGE,
            Perm.DAILY_LOGS_MANAGE,
            Perm.FILES_MANAGE,
        }
    ),
    Role.OFFICE: frozenset(
        {
            Perm.APP_ACCESS,
            Perm.PROJECTS_VIEW_ALL,
            Perm.PROJECTS_VIEW_ASSIGNED,
            Perm.CONTACTS_MANAGE,
            Perm.CATALOG_MANAGE,
            Perm.FINANCIALS_MANAGE,
            Perm.PAYMENTS_MANAGE,
            Perm.FINANCIALS_VIEW,
            Perm.INVOICES_MANAGE,
            Perm.SCHEDULE_VIEW,
            Perm.FILES_MANAGE,
        }
    ),
    Role.CLIENT: frozenset({Perm.PORTAL_CLIENT}),
    Role.SUB: frozenset({Perm.PORTAL_SUB}),
}


def require_permission(perm: Perm) -> Any:
    """Route dependency: resolve the tenant (non-members get 404), then require `perm` (403).

    Built on `get_tenant_context`, so the tenancy registry detects it. Services must still call
    `ctx.require(...)` themselves.

    Usage: `ctx: Annotated[TenantContext, require_permission(Perm.SCHEDULE_EDIT)]`
    """
    from app.core.tenancy import CurrentTenant, TenantContext

    async def _dep(ctx: CurrentTenant) -> TenantContext:
        ctx.require(perm)
        return ctx

    _dep.__name__ = f"require_{perm.value.replace('.', '_')}"
    return Depends(_dep)


def require_any_permission(*perms: Perm) -> Any:
    """Route dependency: like `require_permission`, but any one of `perms` is enough (403 if the
    context has none of them; non-members still get 404). Services must still check, e.g. with
    `ctx.require_any(...)`.

    Usage: `ctx: Annotated[TenantContext, require_any_permission(Perm.A, Perm.B)]`
    """
    if not perms:
        raise ValueError("require_any_permission needs at least one permission")
    from app.core.tenancy import CurrentTenant, TenantContext

    async def _dep(ctx: CurrentTenant) -> TenantContext:
        ctx.require_any(*perms)
        return ctx

    _dep.__name__ = "require_any_" + "_or_".join(p.value.replace(".", "_") for p in perms)
    return Depends(_dep)
