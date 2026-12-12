"""Lead form models (S1-006).

- `lead_forms`: one public form per organization. `public_key` is the only identifier in the
  hosted URL (`/f/{public_key}`): random, unguessable, not derived from the org. `company_name` is
  a snapshot of the organization name shown on the public page (refreshed by `ensure_lead_form`),
  so the public read never touches `organizations`.
- `lead_form_submissions`: write-only idempotency ledger. One row per browser-generated
  `submission_id`, so a double click or retry creates one lead. No IP or form content is stored.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk

PUBLIC_KEY_MAX = 64
COMPANY_NAME_MAX = 120


class LeadForm(UUIDPk, Timestamps, Base):
    __tablename__ = "lead_forms"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_lead_forms_organization_id"),
        UniqueConstraint("public_key", name="uq_lead_forms_public_key"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    public_key: Mapped[str] = mapped_column(String(PUBLIC_KEY_MAX), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    company_name: Mapped[str] = mapped_column(String(COMPANY_NAME_MAX), nullable=False)
    key_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeadFormSubmission(UUIDPk, Base):
    __tablename__ = "lead_form_submissions"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "submission_id", name="uq_lead_form_submissions_org_submission"
        ),
        Index("ix_lead_form_submissions_lead_form_id", "lead_form_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    lead_form_id: Mapped[UUID] = mapped_column(ForeignKey("lead_forms.id"), nullable=False)
    submission_id: Mapped[UUID] = mapped_column(nullable=False)
    lead_id: Mapped[UUID | None] = mapped_column(ForeignKey("leads.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
