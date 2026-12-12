"""AC3: the default role-to-permission map matches spec §4."""

import pytest

from app.core.permissions import (
    BUILDER_PERMISSIONS,
    DEFAULT_ROLE_PERMISSIONS,
    PORTAL_PERMISSIONS,
    Perm,
    Role,
)

FINANCIAL_PREFIXES = (
    "financials.",
    "invoices.",
    "payments.",
    "estimates.",
    "change_orders.",
    "billing.",
)


def test_every_role_has_an_entry() -> None:
    assert set(DEFAULT_ROLE_PERMISSIONS) == set(Role)


def test_field_has_no_financial_permissions() -> None:
    field = {perm.value for perm in DEFAULT_ROLE_PERMISSIONS[Role.FIELD]}
    assert not [p for p in field if p.startswith(FINANCIAL_PREFIXES)]
    assert Perm.APP_ACCESS in DEFAULT_ROLE_PERMISSIONS[Role.FIELD]


@pytest.mark.parametrize(
    ("role", "portal"), [(Role.CLIENT, Perm.PORTAL_CLIENT), (Role.SUB, Perm.PORTAL_SUB)]
)
def test_client_and_sub_have_no_builder_access(role: Role, portal: Perm) -> None:
    perms = DEFAULT_ROLE_PERMISSIONS[role]
    assert Perm.APP_ACCESS not in perms
    assert perms == {portal}
    assert not perms & BUILDER_PERMISSIONS


def test_owner_has_every_builder_permission_and_no_portal() -> None:
    owner = DEFAULT_ROLE_PERMISSIONS[Role.OWNER]
    assert owner == BUILDER_PERMISSIONS
    assert not owner & PORTAL_PERMISSIONS


def test_only_owner_manages_org_members_billing_and_audit() -> None:
    owner_only = {Perm.ORG_MANAGE, Perm.MEMBERS_MANAGE, Perm.BILLING_MANAGE, Perm.AUDIT_VIEW}
    for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
        if role is not Role.OWNER:
            assert not perms & owner_only, role


def test_matches_the_design_table() -> None:
    """The exact table from the ticket's Technical approach (spec §4)."""
    o, pm, f, of = Role.OWNER, Role.PROJECT_MANAGER, Role.FIELD, Role.OFFICE
    table: dict[str, set[Role]] = {
        "app.access": {o, pm, f, of},
        "org.manage": {o},
        "members.manage": {o},
        "billing.manage": {o},
        "audit.view": {o},
        "projects.view_all": {o, pm, of},
        "projects.view_assigned": {o, pm, f, of},
        "projects.manage": {o, pm},
        "leads.manage": {o, pm},
        "estimates.manage": {o, pm},
        "proposals.manage": {o, pm},
        "change_orders.manage": {o, pm},
        "contacts.manage": {o, pm, of},
        "catalog.manage": {o, of},
        "financials.manage": {o, of},
        "payments.manage": {o, of},
        "financials.view": {o, pm, of},
        "invoices.manage": {o, pm, of},
        "schedule.view": {o, pm, f, of},
        "schedule.edit": {o, pm, f},
        "tasks.manage": {o, pm, f},
        "daily_logs.manage": {o, pm, f},
        "files.manage": {o, pm, f, of},
        "portal.client": {Role.CLIENT},
        "portal.sub": {Role.SUB},
    }
    assert set(table) == {perm.value for perm in Perm}
    for perm in Perm:
        holders = {role for role, perms in DEFAULT_ROLE_PERMISSIONS.items() if perm in perms}
        assert holders == table[perm.value], perm


def test_permission_names_fit_the_column() -> None:
    assert all(len(perm.value) <= 60 for perm in Perm)
    assert all(len(role.value) <= 30 for role in Role)
