"""estimates (S2-005: estimate header, one row per version)

Revision ID: a2b4c6d8e0f1
Revises: e5f1a2b3c4d6
Create Date: 2026-12-15 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a2b4c6d8e0f1"
down_revision: str | None = "e5f1a2b3c4d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "estimates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("chain_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("is_latest", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("origin_lead_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("global_markup_pct", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.Column("tax_rate_pct", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.Column("cost_total", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("markup_total", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("price_subtotal", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("tax_total", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("grand_total", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("line_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lock_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("source_template_id", sa.Uuid(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_changed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "search_text", sa.Text(), sa.Computed("lower(name)", persisted=True), nullable=False
        ),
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
        sa.CheckConstraint("version BETWEEN 1 AND 999", name=op.f("ck_estimates_version_range")),
        sa.CheckConstraint("name <> ''", name=op.f("ck_estimates_name_not_empty")),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'superseded')",
            name=op.f("ck_estimates_status"),
        ),
        sa.CheckConstraint(
            "global_markup_pct BETWEEN 0 AND 999.99", name=op.f("ck_estimates_markup_range")
        ),
        sa.CheckConstraint(
            "tax_rate_pct BETWEEN 0 AND 999.99", name=op.f("ck_estimates_tax_range")
        ),
        sa.CheckConstraint(
            "num_nonnulls(lead_id, project_id) = 1", name=op.f("ck_estimates_exactly_one_owner")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_estimates_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["chain_id"], ["estimates.id"], name=op.f("fk_estimates_chain_id_estimates")
        ),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], name=op.f("fk_estimates_lead_id_leads")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_estimates_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["origin_lead_id"], ["leads.id"], name=op.f("fk_estimates_origin_lead_id_leads")
        ),
        sa.ForeignKeyConstraint(
            ["status_changed_by_user_id"],
            ["users.id"],
            name=op.f("fk_estimates_status_changed_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name=op.f("fk_estimates_created_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"], ["users.id"], name=op.f("fk_estimates_updated_by_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_estimates")),
        sa.UniqueConstraint("chain_id", "version", name="uq_estimates_chain_version"),
    )
    op.create_index(
        "uq_estimates_chain_latest",
        "estimates",
        ["chain_id"],
        unique=True,
        postgresql_where=sa.text("is_latest"),
    )
    op.create_index(
        "uq_estimates_chain_accepted",
        "estimates",
        ["chain_id"],
        unique=True,
        postgresql_where=sa.text("status = 'accepted'"),
    )
    op.create_index(
        "ix_estimates_org_lead",
        "estimates",
        ["organization_id", "lead_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_estimates_org_project",
        "estimates",
        ["organization_id", "project_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_estimates_org_latest_updated",
        "estimates",
        ["organization_id", sa.text("updated_at DESC"), "id"],
        postgresql_where=sa.text("is_latest AND deleted_at IS NULL"),
    )
    op.create_index(
        "ix_estimates_search_trgm",
        "estimates",
        ["search_text"],
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_table("estimates")
