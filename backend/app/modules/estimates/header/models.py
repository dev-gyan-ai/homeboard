"""The `estimates` table: one row per estimate **version**; the versions of one estimate share
`chain_id` (v1's own id). An estimate belongs to exactly one lead or one project. Archive =
`deleted_at` on every row of the chain (never hard-deleted). Totals are written only by
`estimates.totals.refresh_totals` (S2-006); status and version columns by S2-009."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.core.money import MONEY_SQL
from app.core.numbers import PERCENT_SQL
from app.modules.estimates.enums import EstimateStatus

NAME_MAX = 120
_STATUSES = ", ".join(f"'{s.value}'" for s in EstimateStatus)


class Estimate(UUIDPk, Timestamps, Base):
    __tablename__ = "estimates"
    # Fetch server-set columns (timestamps, search_text) with RETURNING: no lazy loads in async.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 999", name="version_range"),
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint(f"status IN ({_STATUSES})", name="status"),
        CheckConstraint("global_markup_pct BETWEEN 0 AND 999.99", name="markup_range"),
        CheckConstraint("tax_rate_pct BETWEEN 0 AND 999.99", name="tax_range"),
        CheckConstraint("num_nonnulls(lead_id, project_id) = 1", name="exactly_one_owner"),
        UniqueConstraint("chain_id", "version", name="uq_estimates_chain_version"),
        Index(
            "uq_estimates_chain_latest",
            "chain_id",
            unique=True,
            postgresql_where=text("is_latest"),
        ),
        Index(
            "uq_estimates_chain_accepted",
            "chain_id",
            unique=True,
            postgresql_where=text("status = 'accepted'"),
        ),
        Index(
            "ix_estimates_org_lead",
            "organization_id",
            "lead_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_estimates_org_project",
            "organization_id",
            "project_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_estimates_org_latest_updated",
            "organization_id",
            text("updated_at DESC"),
            "id",
            postgresql_where=text("is_latest AND deleted_at IS NULL"),
        ),
        Index(
            "ix_estimates_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    chain_id: Mapped[UUID] = mapped_column(ForeignKey("estimates.id"), nullable=False)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    name: Mapped[str] = mapped_column(String(NAME_MAX), nullable=False)
    lead_id: Mapped[UUID | None] = mapped_column(ForeignKey("leads.id"))
    project_id: Mapped[UUID | None] = mapped_column(ForeignKey("projects.id"))
    origin_lead_id: Mapped[UUID | None] = mapped_column(ForeignKey("leads.id"))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=EstimateStatus.DRAFT.value
    )
    global_markup_pct: Mapped[Decimal] = mapped_column(
        PERCENT_SQL, nullable=False, server_default="0"
    )
    tax_rate_pct: Mapped[Decimal] = mapped_column(PERCENT_SQL, nullable=False, server_default="0")
    cost_total: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    markup_total: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    price_subtotal: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    tax_total: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    line_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    source_template_id: Mapped[UUID | None] = mapped_column()  # no FK: templates arrive in S2-010
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_text: Mapped[str] = mapped_column(Text, Computed("lower(name)", persisted=True))
