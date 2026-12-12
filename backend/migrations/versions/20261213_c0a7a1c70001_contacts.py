"""contacts: the shared directory of clients, subs and vendors (S1-002).

Add-only. `sort_name` and `search_text` are generated columns; `search_text` is trigram-indexed
(`pg_trgm` exists since S0-004). No unique constraint on email: duplicates are allowed on purpose
(AC5 "save anyway", AC7 same email in two organizations).

Revision ID: c0a7a1c70001
Revises: 60fe6178a92d
Create Date: 2026-12-13 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0a7a1c70001"
down_revision: str | None = "60fe6178a92d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SORT_NAME_SQL = "lower(coalesce(nullif(btrim(name), ''), company))"
SEARCH_TEXT_SQL = (
    "lower(coalesce(name, '') || ' ' || coalesce(company, '') || ' ' || coalesce(email, '') "
    "|| ' ' || coalesce(phone, '') || ' ' || regexp_replace(coalesce(phone, ''), '\\D', '', 'g'))"
)


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column("company", sa.String(length=120), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("trade", sa.String(length=80), nullable=True),
        sa.Column("address", sa.String(length=300), nullable=True),
        sa.Column("notes", sa.String(length=2000), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sort_name", sa.String(), sa.Computed(SORT_NAME_SQL, persisted=True)),
        sa.Column("search_text", sa.String(), sa.Computed(SEARCH_TEXT_SQL, persisted=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("type IN ('client', 'sub', 'vendor')", name=op.f("ck_contacts_type")),
        sa.CheckConstraint(
            "coalesce(btrim(name), '') <> '' OR coalesce(btrim(company), '') <> ''",
            name=op.f("ck_contacts_name_or_company"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_contacts_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_contacts_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_contacts_updated_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_index(
        "ix_contacts_org_sort",
        "contacts",
        ["organization_id", "sort_name", "id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_contacts_org_email", "contacts", ["organization_id", "email"])
    op.create_index(
        "ix_contacts_search_trgm",
        "contacts",
        ["search_text"],
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_contacts_search_trgm", table_name="contacts", postgresql_using="gin")
    op.drop_index("ix_contacts_org_email", table_name="contacts")
    op.drop_index("ix_contacts_org_sort", table_name="contacts")
    op.drop_table("contacts")
