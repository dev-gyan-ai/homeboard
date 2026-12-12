"""Audit-log and membership schema rules that the tenancy registry doesn't express.

Table classification (tenant vs global, organization column, foreign key and organization-led
index) lives in one place: `tests/tenancy/registry.py`, checked by
`tests/tenancy/test_registry_coverage.py::test_every_table_registered`."""

from app.core.db import Base
from app.models_registry import audit_models, auth_models, orgs_models  # noqa: F401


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


def test_audit_log_organization_references_organizations() -> None:
    col = Base.metadata.tables["audit_log"].c.organization_id
    assert {fk.target_fullname for fk in col.foreign_keys} == {"organizations.id"}
    assert all(fk.ondelete == "RESTRICT" for fk in col.foreign_keys)


def test_memberships_unique_index_is_led_by_organization() -> None:
    table = Base.metadata.tables["memberships"]
    uniques = [
        [c.name for c in con.columns]
        for con in table.constraints
        if con.__class__.__name__ == "UniqueConstraint"
    ]
    assert ["organization_id", "user_id"] in uniques
