"""project_files: project file metadata for direct-to-storage uploads (S1-011).

Add-only. Holds every column S1-012 (folders, sharing) and S1-013 (media) need; S1-012 only adds
the folder_id foreign key.

Revision ID: d4c8e2f6a1b3
Revises: 195284c450dc
Create Date: 2026-12-12 21:05:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4c8e2f6a1b3"
# S1-011 stub head; at merge this becomes S1-008's projects migration (see 195284c450dc).
down_revision: str | None = "195284c450dc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_files",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("folder_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("extension", sa.String(length=10), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="pending", nullable=False),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visible_to_client", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("visible_to_subs", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("media_status", sa.String(length=10), server_default="none", nullable=False),
        sa.Column("media_attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("thumb_key", sa.String(length=300), nullable=True),
        sa.Column("preview_key", sa.String(length=300), nullable=True),
        sa.Column("photo_date", sa.Date(), nullable=True),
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
        sa.CheckConstraint(
            "kind IN ('document', 'image', 'other')", name=op.f("ck_project_files_kind")
        ),
        sa.CheckConstraint(
            "size_bytes > 0 AND size_bytes <= 104857600", name=op.f("ck_project_files_size_bytes")
        ),
        sa.CheckConstraint("status IN ('pending', 'ready')", name=op.f("ck_project_files_status")),
        sa.CheckConstraint(
            "media_status IN ('none', 'pending', 'ready', 'failed')",
            name=op.f("ck_project_files_media_status"),
        ),
        sa.CheckConstraint(
            "status = 'pending' OR uploaded_at IS NOT NULL",
            name=op.f("ck_project_files_ready_uploaded_at"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_files_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_files_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_project_files_storage_key")),
    )
    op.create_index(
        "ix_project_files_listing",
        "project_files",
        ["organization_id", "project_id", sa.text("uploaded_at DESC")],
        unique=False,
        postgresql_where=sa.text("status = 'ready' AND deleted_at IS NULL"),
    )
    op.create_index(
        "ix_project_files_organization_id_folder_id",
        "project_files",
        ["organization_id", "folder_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_files_name_trgm",
        "project_files",
        [sa.text("lower(name) gin_trgm_ops")],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "ix_project_files_organization_id_status_created_at",
        "project_files",
        ["organization_id", "status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_project_files_organization_id_status_created_at", table_name="project_files")
    op.drop_index("ix_project_files_name_trgm", table_name="project_files")
    op.drop_index("ix_project_files_organization_id_folder_id", table_name="project_files")
    op.drop_index("ix_project_files_listing", table_name="project_files")
    op.drop_table("project_files")
