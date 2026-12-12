"""Projects models (S1-008): projects, their team rows and the per-organization number counter;
project client links (S1-009).

A module with several model files imports them all here, so `app/models_registry.py` never
changes again.

Projects are never hard-deleted: archiving sets `deleted_at`. The project number is unique per
organization case-insensitively, archived rows included, so a number is never reused.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.core.money import MONEY_SQL


class ProjectStatus(StrEnum):
    PRE_CONSTRUCTION = "pre_construction"
    IN_PROGRESS = "in_progress"
    WARRANTY = "warranty"
    CLOSED = "closed"


class ContractType(StrEnum):
    FIXED_PRICE = "fixed_price"
    COST_PLUS = "cost_plus"


def _in(values: type[StrEnum]) -> str:
    return ", ".join(f"'{v.value}'" for v in values)


NUMBER_UNIQUE_INDEX = "uq_projects_organization_id_lower_number"

SEARCH_TEXT_SQL = (
    "lower(name || ' ' || number || ' ' || coalesce(street, '') || ' ' || coalesce(city, '')"
    " || ' ' || coalesce(state, '') || ' ' || coalesce(postal_code, ''))"
)


class Project(UUIDPk, Timestamps, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            f"contract_type IS NULL OR contract_type IN ({_in(ContractType)})",
            name="contract_type",
        ),
        CheckConstraint(
            "contract_value IS NULL OR contract_value >= 0", name="contract_value_not_negative"
        ),
        CheckConstraint(f"status IN ({_in(ProjectStatus)})", name="status"),
        CheckConstraint(
            "start_date IS NULL OR projected_completion_date IS NULL "
            "OR projected_completion_date >= start_date",
            name="completion_after_start",
        ),
        Index(NUMBER_UNIQUE_INDEX, "organization_id", text("lower(number)"), unique=True),
        Index(
            "ix_projects_organization_id_status_deleted_at",
            "organization_id",
            "status",
            "deleted_at",
        ),
        Index(
            "ix_projects_search_text_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )
    # INSERT/UPDATE ... RETURNING fetches created_at, updated_at and search_text, so nothing
    # lazy-loads after a flush (async sessions can't).
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    number: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    street: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(50))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    contract_type: Mapped[str | None] = mapped_column(String(20))
    contract_value: Mapped[Decimal | None] = mapped_column(MONEY_SQL)
    start_date: Mapped[date | None] = mapped_column(Date)
    projected_completion_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=ProjectStatus.PRE_CONSTRUCTION.value
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status_changed_by_user_id: Mapped[UUID | None] = mapped_column()
    created_by_user_id: Mapped[UUID] = mapped_column(nullable=False)
    updated_by_user_id: Mapped[UUID | None] = mapped_column()
    search_text: Mapped[str] = mapped_column(Text, Computed(SEARCH_TEXT_SQL, persisted=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectTeamMember(UUIDPk, Base):
    """A builder user on a project's team. Field users see only projects they are on."""

    __tablename__ = "project_team_members"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "project_id",
            "user_id",
            name="uq_project_team_members_organization_id_project_id_user_id",
        ),
        Index("ix_project_team_members_organization_id_user_id", "organization_id", "user_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    added_by_user_id: Mapped[UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ProjectNumberSequence(Base):
    """Last auto-assigned project number per organization. Internal; never returned."""

    __tablename__ = "project_number_sequences"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    last_value: Mapped[int] = mapped_column(Integer, nullable=False)


class ProjectClient(UUIDPk, Base):
    """A client contact linked to a project (S1-009). A link, not a user-facing record: removing
    it hard-deletes the row (the audit log keeps the history). Archived contacts keep their links,
    so the project still shows their names."""

    __tablename__ = "project_clients"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "project_id",
            "contact_id",
            name="uq_project_clients_organization_id_project_id_contact_id",
        ),
        Index("ix_project_clients_organization_id_contact_id", "organization_id", "contact_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    contact_id: Mapped[UUID] = mapped_column(
        ForeignKey("contacts.id", ondelete="RESTRICT"), nullable=False
    )
    added_by_user_id: Mapped[UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
