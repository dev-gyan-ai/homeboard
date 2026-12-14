"""`estimate_groups` and `estimate_lines` (S2-006). Lines and groups of a **Draft** estimate are
really deleted (estimate versions are the history); Sent, Accepted and Superseded estimates are
locked, so their rows are never deleted. Money columns are NUMERIC and `Decimal` in Python.

Column classification for copies (versions, templates) lives in `lines/fields.py`; a test fails
when a column is added without classifying it there."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk
from app.core.money import MONEY_SQL
from app.core.numbers import PERCENT_SQL, QUANTITY_SQL
from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType

GROUP_NAME_MAX = 120
DESCRIPTION_MAX = 300
UNIT_MAX = 20
ALTERNATE_TO_MAX = 200
MAX_GROUPS = 100
MAX_LINES = 1000

_LINE_TYPES = ", ".join(f"'{t.value}'" for t in LineType)
_COST_TYPES = ", ".join(f"'{t.value}'" for t in CostType)


class EstimateGroup(UUIDPk, Timestamps, Base):
    __tablename__ = "estimate_groups"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        Index(
            "ix_estimate_groups_org_estimate_position", "organization_id", "estimate_id", "position"
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    estimate_id: Mapped[UUID] = mapped_column(ForeignKey("estimates.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(GROUP_NAME_MAX), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_code_id: Mapped[UUID | None] = mapped_column(ForeignKey("cost_codes.id"))


class EstimateLine(UUIDPk, Timestamps, Base):
    __tablename__ = "estimate_lines"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("description <> ''", name="description_not_empty"),
        CheckConstraint("unit <> ''", name="unit_not_empty"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_non_negative"),
        CheckConstraint("markup_pct BETWEEN 0 AND 999.99", name="markup_range"),
        CheckConstraint(f"line_type IN ({_LINE_TYPES})", name="line_type"),
        CheckConstraint(f"cost_type IS NULL OR cost_type IN ({_COST_TYPES})", name="cost_type"),
        Index(
            "ix_estimate_lines_org_estimate_group_position",
            "organization_id",
            "estimate_id",
            "group_id",
            "position",
        ),
        Index(
            "ix_estimate_lines_org_catalog_item",
            "organization_id",
            "catalog_item_id",
            postgresql_where=text("catalog_item_id IS NOT NULL"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    estimate_id: Mapped[UUID] = mapped_column(ForeignKey("estimates.id"), nullable=False)
    group_id: Mapped[UUID] = mapped_column(ForeignKey("estimate_groups.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(DESCRIPTION_MAX), nullable=False)
    cost_code_id: Mapped[UUID | None] = mapped_column(ForeignKey("cost_codes.id"))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY_SQL, nullable=False)
    unit: Mapped[str] = mapped_column(String(UNIT_MAX), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False)
    markup_pct: Mapped[Decimal | None] = mapped_column(PERCENT_SQL)
    line_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=LineType.STANDARD.value
    )
    is_included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_taxable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    alternate_to: Mapped[str | None] = mapped_column(String(ALTERNATE_TO_MAX))
    cost_type: Mapped[str | None] = mapped_column(String(20))
    catalog_item_id: Mapped[UUID | None] = mapped_column()  # no FK: items arrive in S2-004
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
