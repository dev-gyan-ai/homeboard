"""Tenancy bookkeeping until S0-010's registry exists: every table is either tenant-owned
(has `organization_id`) or explicitly global with a written reason. A table that has an
`organization_id` can never be registered as global."""

from app.core.db import Base
from app.models_registry import audit_models, auth_models  # noqa: F401

GLOBAL_TABLES = {
    "users": "person-level auth data, not owned by an organization",
    "password_credentials": "person-level auth data, not owned by an organization",
    "auth_sessions": "person-level auth data, not owned by an organization",
    "refresh_tokens": "person-level auth data, not owned by an organization",
    "auth_tokens": "person-level auth data, not owned by an organization",
}
# Tenant resource with a nullable organization_id: sign-in and sign-up events happen before or
# outside any organization. Only rows that carry an organization_id are tenant data.
NULLABLE_TENANT_TABLES = {"audit_log"}


def test_every_table_is_classified() -> None:
    tables = set(Base.metadata.tables)
    classified = set(GLOBAL_TABLES) | NULLABLE_TENANT_TABLES
    assert tables == classified, f"unclassified tables: {sorted(tables - classified)}"


def test_global_tables_have_no_organization_column() -> None:
    for name in GLOBAL_TABLES:
        assert "organization_id" not in Base.metadata.tables[name].c, name


def test_audit_log_organization_is_nullable_and_indexed_for_tenant_reads() -> None:
    table = Base.metadata.tables["audit_log"]
    assert table.c.organization_id.nullable is True
    assert any(
        [c.name for c in index.columns] == ["organization_id", "created_at"]
        for index in table.indexes
    )


def test_audit_log_is_append_only_in_application_code() -> None:
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    pattern = re.compile(r"(update|delete)\(\s*AuditLog|session\.delete\([^)]*audit", re.I)
    offenders = [
        str(p) for p in root.rglob("*.py") if pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
