"""Leads models. A module with several model files imports them all here, so
`app/models_registry.py` never changes again.

- `leads`: one prospect. Archive = `deleted_at` (never hard-deleted). `acknowledged_at` is NULL
  only for public-form leads nobody has opened or moved yet (`is_unseen`).
- `lead_contacts`: the lead's contacts, exactly one primary. Replaced as a set; links, not records.
- `lead_status_changes`: append-only status history (`from_status` NULL = creation).
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.core.money import MONEY_SQL
from app.modules.leads.options import LeadOrigin, LeadSource, LeadStatus, ProjectType, sql_in


class Lead(UUIDPk, Timestamps, Base):
    __tablename__ = "leads"
    # Fetch server-set columns (timestamps, search_text) with RETURNING: no lazy loads in async.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint(f"status IN ({sql_in(LeadStatus)})", name="status"),
        CheckConstraint(f"source IN ({sql_in(LeadSource)})", name="source"),
        CheckConstraint(f"project_type IN ({sql_in(ProjectType)})", name="project_type"),
        CheckConstraint(f"origin IN ({sql_in(LeadOrigin)})", name="origin"),
        CheckConstraint("estimated_value >= 0", name="estimated_value_non_negative"),
        CheckConstraint("confidence BETWEEN 0 AND 100", name="confidence_range"),
        Index(
            "ix_leads_org_status_created",
            "organization_id",
            "status",
            text("created_at DESC"),
            "id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_leads_org_salesperson", "organization_id", "salesperson_user_id"),
        Index(
            "ix_leads_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=LeadStatus.NEW.value
    )
    source: Mapped[str | None] = mapped_column(String(30))
    project_type: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(300))
    estimated_value: Mapped[Decimal | None] = mapped_column(MONEY_SQL)
    confidence: Mapped[int | None] = mapped_column(SmallInteger)
    projected_sale_date: Mapped[date | None] = mapped_column(Date)
    salesperson_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(String(5000))
    lost_reason: Mapped[str | None] = mapped_column(String(500))
    origin: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=LeadOrigin.USER.value
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the public form's honeypot tripped: kept out of every pipeline list, count and total
    # unless the list is asked for possible spam (S1-007, S1-006 review A2).
    possible_spam: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    search_text: Mapped[str] = mapped_column(
        Text, Computed("lower(title || ' ' || coalesce(address, ''))", persisted=True)
    )


class LeadContact(UUIDPk, Base):
    __tablename__ = "lead_contacts"
    __table_args__ = (
        UniqueConstraint("lead_id", "contact_id", name="uq_lead_contacts_lead_contact"),
        Index(
            "uq_lead_contacts_one_primary",
            "lead_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
        Index("ix_lead_contacts_org_contact", "organization_id", "contact_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    lead_id: Mapped[UUID] = mapped_column(ForeignKey("leads.id"), nullable=False)
    contact_id: Mapped[UUID] = mapped_column(ForeignKey("contacts.id"), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class LeadStatusChange(UUIDPk, Base):
    __tablename__ = "lead_status_changes"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint(f"origin IN ({sql_in(LeadOrigin)})", name="origin"),
        Index(
            "ix_lead_status_changes_org_lead_changed",
            "organization_id",
            "lead_id",
            "changed_at",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    lead_id: Mapped[UUID] = mapped_column(ForeignKey("leads.id"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    lost_reason: Mapped[str | None] = mapped_column(String(500))
    changed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# Sub-package models (S1-005 activity, S1-006 lead forms) register through this file.
from app.modules.leads.activity import models as _activity_models  # noqa: E402, F401
from app.modules.leads.lead_forms import models as _lead_form_models  # noqa: E402, F401
