"""catalog_items

Revision ID: bcf141f8ace9
Revises: 8a2efd825f33
Create Date: 2026-12-13 19:42:27.411511
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "bcf141f8ace9"
down_revision: str | None = "8a2efd825f33"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "catalog_items",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("cost_code_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("cost_type", sa.String(length=20), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("default_markup_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("seed_key", sa.String(length=80), nullable=True),
        sa.Column(
            "search_text", sa.Text(), sa.Computed("lower(name)", persisted=True), nullable=False
        ),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cost_type IN ('labor','material','subcontractor','equipment','other')",
            name=op.f("ck_catalog_items_cost_type_valid"),
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_catalog_items_name_not_empty")),
        sa.CheckConstraint("unit <> ''", name=op.f("ck_catalog_items_unit_not_empty")),
        sa.CheckConstraint(
            "default_markup_pct IS NULL OR default_markup_pct BETWEEN 0 AND 999.99",
            name=op.f("ck_catalog_items_default_markup_pct_range"),
        ),
        sa.CheckConstraint("unit_cost >= 0", name=op.f("ck_catalog_items_unit_cost_not_negative")),
        sa.ForeignKeyConstraint(
            ["cost_code_id"],
            ["cost_codes.id"],
            name=op.f("fk_catalog_items_cost_code_id_cost_codes"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_catalog_items_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_catalog_items_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_catalog_items_updated_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalog_items")),
    )
    op.create_index(
        "ix_catalog_items_org_cost_code",
        "catalog_items",
        ["organization_id", "cost_code_id"],
        unique=False,
    )
    op.create_index(
        "ix_catalog_items_org_cost_type",
        "catalog_items",
        ["organization_id", "cost_type"],
        unique=False,
    )
    op.create_index(
        "ix_catalog_items_search_text_trgm",
        "catalog_items",
        ["search_text"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_index(
        "uq_catalog_items_active_name",
        "catalog_items",
        ["organization_id", "cost_code_id", sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_catalog_items_org_seed_key",
        "catalog_items",
        ["organization_id", "seed_key"],
        unique=True,
        postgresql_where=sa.text("seed_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_catalog_items_org_seed_key",
        table_name="catalog_items",
        postgresql_where=sa.text("seed_key IS NOT NULL"),
    )
    op.drop_index(
        "uq_catalog_items_active_name",
        table_name="catalog_items",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_index(
        "ix_catalog_items_search_text_trgm",
        table_name="catalog_items",
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.drop_index("ix_catalog_items_org_cost_type", table_name="catalog_items")
    op.drop_index("ix_catalog_items_org_cost_code", table_name="catalog_items")
    op.drop_table("catalog_items")
