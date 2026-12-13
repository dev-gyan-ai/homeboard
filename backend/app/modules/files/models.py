"""Files models. A module with several model files imports them all here, so
`app/models_registry.py` never changes again.

`project_files` (S1-011) already holds the columns S1-012 (folders, sharing) and S1-013 (media)
need; S1-012 only adds the `folder_id` foreign key. Rows are soft-deleted only (`deleted_at`),
and the stored object stays for recovery.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk

MAX_FILE_BYTES_SQL = 104857600  # files.types.MAX_FILE_BYTES


class ProjectFile(UUIDPk, Timestamps, Base):
    __tablename__ = "project_files"
    __table_args__ = (
        CheckConstraint("kind IN ('document', 'image', 'other')", name="kind"),
        CheckConstraint(
            f"size_bytes > 0 AND size_bytes <= {MAX_FILE_BYTES_SQL}", name="size_bytes"
        ),
        CheckConstraint("status IN ('pending', 'ready')", name="status"),
        CheckConstraint(
            "media_status IN ('none', 'pending', 'ready', 'failed')", name="media_status"
        ),
        CheckConstraint("status = 'pending' OR uploaded_at IS NOT NULL", name="ready_uploaded_at"),
        Index(
            "ix_project_files_listing",
            "organization_id",
            "project_id",
            text("uploaded_at DESC"),
            postgresql_where=text("status = 'ready' AND deleted_at IS NULL"),
        ),
        Index("ix_project_files_organization_id_folder_id", "organization_id", "folder_id"),
        Index(
            "ix_project_files_organization_id_status_created_at",
            "organization_id",
            "status",
            "created_at",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    folder_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("file_folders.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="pending", default="pending"
    )
    uploaded_by_user_id: Mapped[UUID] = mapped_column(nullable=False)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    visible_to_client: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(), default=False
    )
    visible_to_subs: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(), default=False
    )
    # S1-013 (previews, thumbnails, photo date)
    media_status: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="none", default="none"
    )
    media_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="0", default=0
    )
    thumb_key: Mapped[str | None] = mapped_column(String(300))
    preview_key: Mapped[str | None] = mapped_column(String(300))
    photo_date: Mapped[date | None] = mapped_column(Date)
    # soft delete
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_user_id: Mapped[UUID | None] = mapped_column()


class FileFolder(UUIDPk, Timestamps, Base):
    """A folder of a project's file tree (S1-012), at most 3 levels deep. Folders never move, so
    `path_ids` (ancestor ids, then the folder's own id) never changes. Soft-deleted only."""

    __tablename__ = "file_folders"
    __table_args__ = (
        CheckConstraint("depth BETWEEN 1 AND 3", name="depth"),
        # sibling names are unique, case-insensitive; top-level folders share parent NULL
        Index(
            "uq_file_folders_sibling_name",
            "organization_id",
            "project_id",
            "parent_id",
            text("lower(name)"),
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # a removed or renamed default is never created again (all rows count)
        Index(
            "uq_file_folders_system_key",
            "organization_id",
            "project_id",
            "system_key",
            unique=True,
        ),
        Index("ix_file_folders_organization_id_project_id", "organization_id", "project_id"),
        Index("ix_file_folders_path_ids", "path_ids", postgresql_using="gin"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("file_folders.id", ondelete="RESTRICT")
    )
    path_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), nullable=False)
    depth: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    system_key: Mapped[str | None] = mapped_column(String(20))
    visible_to_client: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(), default=False
    )
    visible_to_subs: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(), default=False
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_user_id: Mapped[UUID | None] = mapped_column()


# Name search (`lower(name) LIKE '%q%'`); declared outside the class to reference the column.
Index(
    "ix_project_files_name_trgm",
    func.lower(ProjectFile.name).label("lower_name"),
    postgresql_using="gin",
    postgresql_ops={"lower_name": "gin_trgm_ops"},
)
