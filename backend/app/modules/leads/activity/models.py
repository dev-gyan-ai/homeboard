"""Lead activity and follow-up models (S1-005).

- `lead_activities`: manual notes, calls and emails on a lead, plus the system entry
  `follow_up_completed`. Removal is a soft delete (`deleted_at`, `deleted_by_user_id`); the row
  then shows as a tombstone on the timeline. Never hard-deleted.
- `lead_follow_ups`: follow-up reminders. At most one `open` row per lead (partial unique index);
  setting a new one marks the old one `replaced`. Never hard-deleted.
"""

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.modules.leads.options import sql_in

ACTIVITY_BODY_MAX = 2000
FOLLOW_UP_NOTE_MAX = 200


class ActivityKindValue(StrEnum):
    NOTE = "note"
    CALL = "call"
    EMAIL = "email"
    FOLLOW_UP_COMPLETED = "follow_up_completed"  # system entry


MANUAL_KINDS: frozenset[str] = frozenset(
    {ActivityKindValue.NOTE.value, ActivityKindValue.CALL.value, ActivityKindValue.EMAIL.value}
)


class FollowUpStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    CLEARED = "cleared"
    REPLACED = "replaced"


class LeadActivity(UUIDPk, Timestamps, Base):
    __tablename__ = "lead_activities"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint(f"kind IN ({sql_in(ActivityKindValue)})", name="kind"),
        Index(
            "ix_lead_activities_org_lead_occurred",
            "organization_id",
            "lead_id",
            text("occurred_at DESC"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    lead_id: Mapped[UUID] = mapped_column(ForeignKey("leads.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    body: Mapped[str] = mapped_column(String(ACTIVITY_BODY_MAX), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    author_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class LeadFollowUp(UUIDPk, Timestamps, Base):
    __tablename__ = "lead_follow_ups"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint(f"status IN ({sql_in(FollowUpStatus)})", name="status"),
        Index(
            "uq_lead_follow_ups_open",
            "organization_id",
            "lead_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index(
            "ix_lead_follow_ups_org_assignee_due",
            "organization_id",
            "assignee_user_id",
            "due_on",
            postgresql_where=text("status = 'open'"),
        ),
        Index(
            "ix_lead_follow_ups_org_due",
            "organization_id",
            "due_on",
            postgresql_where=text("status = 'open'"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    lead_id: Mapped[UUID] = mapped_column(ForeignKey("leads.id"), nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(FOLLOW_UP_NOTE_MAX))
    assignee_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(
        String(12), nullable=False, server_default=FollowUpStatus.OPEN.value
    )
    created_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
