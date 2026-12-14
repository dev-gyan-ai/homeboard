"""`estimate_status_changes`: the append-only history of estimate status changes and of new
versions (`from_status` is NULL for a version created by "new version"). Rows are never updated
or deleted; the `audit_log` row written with each change is the second record."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPk
from app.modules.estimates.enums import EstimateStatus

ACTOR_USER = "user"
ACTOR_SYSTEM = "system"
_STATUSES = ", ".join(f"'{s.value}'" for s in EstimateStatus)


class EstimateStatusChange(UUIDPk, Base):
    __tablename__ = "estimate_status_changes"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("actor_kind IN ('user', 'system')", name="actor_kind"),
        CheckConstraint(f"to_status IN ({_STATUSES})", name="to_status"),
        CheckConstraint(f"from_status IS NULL OR from_status IN ({_STATUSES})", name="from_status"),
        Index(
            "ix_estimate_status_changes_org_estimate_changed",
            "organization_id",
            "estimate_id",
            "changed_at",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    estimate_id: Mapped[UUID] = mapped_column(ForeignKey("estimates.id"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    changed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
