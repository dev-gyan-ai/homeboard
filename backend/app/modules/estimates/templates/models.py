"""Estimate templates (S2-010): `estimate_templates`, `estimate_template_groups` and
`estimate_template_lines`. A template is editable pricing content, not a financial record: its
groups and lines are really deleted when edited, and the template itself is only archived
(`deleted_at`). The tables carry no owner, status, version, client or lead columns.

The line columns mirror `estimate_lines` (every column in `lines/fields.py::LINE_VALUE_FIELDS`
with the same type, nullability and checks); a test fails when the two drift apart. `grand_total`
and `line_count` are stored and refreshed by the template service on every change."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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
from app.modules.estimates.lines.models import (
    ALTERNATE_TO_MAX,
    DESCRIPTION_MAX,
    GROUP_NAME_MAX,
    UNIT_MAX,
)

TEMPLATE_NAME_MAX = 120
TEMPLATE_DESCRIPTION_MAX = 500
SEED_KEY_MAX = 80

_LINE_TYPES = ", ".join(f"'{t.value}'" for t in LineType)
_COST_TYPES = ", ".join(f"'{t.value}'" for t in CostType)


class EstimateTemplate(UUIDPk, Timestamps, Base):
    __tablename__ = "estimate_templates"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("global_markup_pct BETWEEN 0 AND 999.99", name="markup_range"),
        CheckConstraint("tax_rate_pct BETWEEN 0 AND 999.99", name="tax_range"),
        Index(
            "uq_estimate_templates_org_name",
            "organization_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_estimate_templates_org_seed_key",
            "organization_id",
            "seed_key",
            unique=True,
            postgresql_where=text("seed_key IS NOT NULL"),
        ),
        Index(
            "ix_estimate_templates_org_name_id",
            "organization_id",
            text("lower(name)"),
            "id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(TEMPLATE_NAME_MAX), nullable=False)
    description: Mapped[str | None] = mapped_column(String(TEMPLATE_DESCRIPTION_MAX))
    global_markup_pct: Mapped[Decimal] = mapped_column(
        PERCENT_SQL, nullable=False, server_default="0"
    )
    tax_rate_pct: Mapped[Decimal] = mapped_column(PERCENT_SQL, nullable=False, server_default="0")
    line_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(MONEY_SQL, nullable=False, server_default="0")
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    seed_key: Mapped[str | None] = mapped_column(String(SEED_KEY_MAX))
    source_estimate_id: Mapped[UUID | None] = mapped_column()  # informational, no FK
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EstimateTemplateGroup(UUIDPk, Timestamps, Base):
    __tablename__ = "estimate_template_groups"
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy declarative)
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        Index(
            "ix_estimate_template_groups_org_template_position",
            "organization_id",
            "template_id",
            "position",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    template_id: Mapped[UUID] = mapped_column(ForeignKey("estimate_templates.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(GROUP_NAME_MAX), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_code_id: Mapped[UUID | None] = mapped_column(ForeignKey("cost_codes.id"))


class EstimateTemplateLine(UUIDPk, Timestamps, Base):
    __tablename__ = "estimate_template_lines"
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
            "ix_estimate_template_lines_org_template_group_position",
            "organization_id",
            "template_id",
            "group_id",
            "position",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    template_id: Mapped[UUID] = mapped_column(ForeignKey("estimate_templates.id"), nullable=False)
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("estimate_template_groups.id"), nullable=False
    )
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
    catalog_item_id: Mapped[UUID | None] = mapped_column()  # no FK, like estimate_lines
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
