"""Seeding models (S2-012): `applied_starter_packs`, an append-only record of every starter pack
application (including all-skipped ones). Rows are never updated or deleted."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPk

PACK_ID_MAX = 30
SKIPPED_STORE_MAX = 500


class AppliedStarterPack(UUIDPk, Base):
    __tablename__ = "applied_starter_packs"
    __table_args__ = (
        CheckConstraint(
            "pack_id IN ('home_builder', 'remodeler', 'specialty')", name="pack_id_known"
        ),
        CheckConstraint("pack_version >= 1", name="pack_version_positive"),
        Index(
            "ix_applied_starter_packs_org_applied_at", "organization_id", text("applied_at DESC")
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    pack_id: Mapped[str] = mapped_column(String(PACK_ID_MAX), nullable=False)
    pack_version: Mapped[int] = mapped_column(Integer, nullable=False)
    applied_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    skipped: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
