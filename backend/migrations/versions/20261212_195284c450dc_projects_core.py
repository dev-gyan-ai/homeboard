"""projects core: projects, project_team_members, project_number_sequences (S1-008).

Revision ID: 195284c450dc
Revises: c0a7a1c70001
Create Date: 2026-12-12 20:40:53.159747
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "195284c450dc"
down_revision: str | None = "c0a7a1c70001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.create_table(
        "project_number_sequences",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_number_sequences_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("organization_id", name=op.f("pk_project_number_sequences")),
    )
    op.create_table(
        "projects",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("street", sa.String(length=200), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=50), nullable=True),
        sa.Column("postal_code", sa.String(length=20), nullable=True),
        sa.Column("contract_type", sa.String(length=20), nullable=True),
        sa.Column("contract_value", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("projected_completion_date", sa.Date(), nullable=True),
        sa.Column(
            "status", sa.String(length=20), server_default="pre_construction", nullable=False
        ),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status_changed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "search_text",
            sa.Text(),
            sa.Computed(
                "lower(name || ' ' || number || ' ' || coalesce(street, '') || ' ' || "
                "coalesce(city, '') || ' ' || coalesce(state, '') || ' ' || "
                "coalesce(postal_code, ''))",
                persisted=True,
            ),
            nullable=False,
        ),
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
            "contract_type IS NULL OR contract_type IN ('fixed_price', 'cost_plus')",
            name=op.f("ck_projects_contract_type"),
        ),
        sa.CheckConstraint(
            "status IN ('pre_construction', 'in_progress', 'warranty', 'closed')",
            name=op.f("ck_projects_status"),
        ),
        sa.CheckConstraint(
            "contract_value IS NULL OR contract_value >= 0",
            name=op.f("ck_projects_contract_value_not_negative"),
        ),
        sa.CheckConstraint(
            "start_date IS NULL OR projected_completion_date IS NULL "
            "OR projected_completion_date >= start_date",
            name=op.f("ck_projects_completion_after_start"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_projects_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index(
        "ix_projects_organization_id_status_deleted_at",
        "projects",
        ["organization_id", "status", "deleted_at"],
        unique=False,
    )
    op.create_index(
        "ix_projects_search_text_trgm",
        "projects",
        ["search_text"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_index(
        "uq_projects_organization_id_lower_number",
        "projects",
        ["organization_id", sa.literal_column("lower(number)")],
        unique=True,
    )
    op.create_table(
        "project_team_members",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("added_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_team_members_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_team_members_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_project_team_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_team_members")),
        sa.UniqueConstraint(
            "organization_id",
            "project_id",
            "user_id",
            name="uq_project_team_members_organization_id_project_id_user_id",
        ),
    )
    op.create_index(
        "ix_project_team_members_organization_id_user_id",
        "project_team_members",
        ["organization_id", "user_id"],
        unique=False,
    )


def downgrade() -> None:

    op.drop_index(
        "ix_project_team_members_organization_id_user_id", table_name="project_team_members"
    )
    op.drop_table("project_team_members")
    op.drop_index("uq_projects_organization_id_lower_number", table_name="projects")
    op.drop_index(
        "ix_projects_search_text_trgm",
        table_name="projects",
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.drop_index("ix_projects_organization_id_status_deleted_at", table_name="projects")
    op.drop_table("projects")
    op.drop_table("project_number_sequences")
