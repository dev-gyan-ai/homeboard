"""file_folders: the folder tree of a project's files, and the folder_id foreign key (S1-012).

Add-only. `project_files.folder_id` already exists (all NULL), so the foreign key is added
NOT VALID and validated in the same migration.

Revision ID: e5a1c9d37b20
Revises: 8736c4be61d8
Create Date: 2026-12-14 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5a1c9d37b20"
down_revision: str | None = "8736c4be61d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "file_folders",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("path_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("depth", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("system_key", sa.String(length=20), nullable=True),
        sa.Column("visible_to_client", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("visible_to_subs", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by_user_id", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint("depth BETWEEN 1 AND 3", name=op.f("ck_file_folders_depth")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_file_folders_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_file_folders_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["file_folders.id"],
            name=op.f("fk_file_folders_parent_id_file_folders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_folders")),
    )
    op.create_index(
        "uq_file_folders_sibling_name",
        "file_folders",
        ["organization_id", "project_id", "parent_id", sa.text("lower(name)")],
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_file_folders_system_key",
        "file_folders",
        ["organization_id", "project_id", "system_key"],
        unique=True,
    )
    op.create_index(
        "ix_file_folders_organization_id_project_id",
        "file_folders",
        ["organization_id", "project_id"],
        unique=False,
    )
    op.create_index(
        "ix_file_folders_path_ids",
        "file_folders",
        ["path_ids"],
        unique=False,
        postgresql_using="gin",
    )
    op.execute(
        "ALTER TABLE project_files ADD CONSTRAINT fk_project_files_folder_id_file_folders "
        "FOREIGN KEY (folder_id) REFERENCES file_folders (id) ON DELETE RESTRICT NOT VALID"
    )
    op.execute(
        "ALTER TABLE project_files VALIDATE CONSTRAINT fk_project_files_folder_id_file_folders"
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_project_files_folder_id_file_folders", "project_files", type_="foreignkey"
    )
    op.drop_index("ix_file_folders_path_ids", table_name="file_folders", postgresql_using="gin")
    op.drop_index("ix_file_folders_organization_id_project_id", table_name="file_folders")
    op.drop_index("uq_file_folders_system_key", table_name="file_folders")
    op.drop_index("uq_file_folders_sibling_name", table_name="file_folders")
    op.drop_table("file_folders")
