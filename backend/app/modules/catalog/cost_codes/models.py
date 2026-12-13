"""catalog.cost_codes models: the hierarchical `cost_codes` table (S2-002).

Archive is a soft delete (`deleted_at`); rows are never hard-deleted because estimate lines
(and later budgets and costs) reference them. `sort_key` is computed in Python on every write
(`sorting.natural_sort_key`).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk


class CostCode(UUIDPk, Timestamps, Base):
    __tablename__ = "cost_codes"
    __table_args__ = (
        CheckConstraint("code <> ''", name="code_not_empty"),
        CheckConstraint("name <> ''", name="name_not_empty"),
        Index("uq_cost_codes_org_code", "organization_id", func.lower(text("code")), unique=True),
        Index(
            "uq_cost_codes_org_seed_key",
            "organization_id",
            "seed_key",
            unique=True,
            postgresql_where=text("seed_key IS NOT NULL"),
        ),
        Index("ix_cost_codes_org_parent", "organization_id", "parent_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("cost_codes.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_key: Mapped[str] = mapped_column(String(240, collation="C"), nullable=False)
    seed_key: Mapped[str | None] = mapped_column(String(80))
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
