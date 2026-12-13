"""catalog.items models: the `catalog_items` table (S2-004).

Archive is a soft delete (`deleted_at`): estimate lines keep a copy of the price but still point
at the item, so rows are never hard-deleted. `search_text` is a generated lower(name) column
with a trigram index for substring search.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.core.money import MONEY_SQL
from app.core.numbers import PERCENT_SQL


class CatalogItem(UUIDPk, Timestamps, Base):
    __tablename__ = "catalog_items"
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("unit <> ''", name="unit_not_empty"),
        CheckConstraint(
            "cost_type IN ('labor','material','subcontractor','equipment','other')",
            name="cost_type_valid",
        ),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
        CheckConstraint(
            "default_markup_pct IS NULL OR default_markup_pct BETWEEN 0 AND 999.99",
            name="default_markup_pct_range",
        ),
        Index(
            "uq_catalog_items_active_name",
            "organization_id",
            "cost_code_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_catalog_items_org_seed_key",
            "organization_id",
            "seed_key",
            unique=True,
            postgresql_where=text("seed_key IS NOT NULL"),
        ),
        Index("ix_catalog_items_org_cost_code", "organization_id", "cost_code_id"),
        Index("ix_catalog_items_org_cost_type", "organization_id", "cost_type"),
        Index(
            "ix_catalog_items_search_text_trgm",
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
    cost_code_id: Mapped[UUID] = mapped_column(
        ForeignKey("cost_codes.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    cost_type: Mapped[str] = mapped_column(String(20), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False)
    default_markup_pct: Mapped[Decimal | None] = mapped_column(PERCENT_SQL)
    seed_key: Mapped[str | None] = mapped_column(String(80))
    search_text: Mapped[str] = mapped_column(Text, Computed("lower(name)", persisted=True))
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
