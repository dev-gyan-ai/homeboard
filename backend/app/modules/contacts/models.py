"""Contacts models: one tenant-owned `contacts` table (clients, subs, vendors).

Archive is a soft delete (`deleted_at`); rows are never hard-deleted so leads and projects that
reference a contact keep showing its name. `sort_name` and `search_text` are generated columns
(Postgres computes them), so the app never writes them.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Computed, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk

CONTACT_TYPES = ("client", "sub", "vendor")

SORT_NAME_SQL = "lower(coalesce(nullif(btrim(name), ''), company))"
SEARCH_TEXT_SQL = (
    "lower(coalesce(name, '') || ' ' || coalesce(company, '') || ' ' || coalesce(email, '') "
    "|| ' ' || coalesce(phone, '') || ' ' || regexp_replace(coalesce(phone, ''), '\\D', '', 'g'))"
)


class Contact(UUIDPk, Timestamps, Base):
    __tablename__ = "contacts"
    __table_args__ = (
        CheckConstraint("type IN ('client', 'sub', 'vendor')", name="type"),
        CheckConstraint(
            "coalesce(btrim(name), '') <> '' OR coalesce(btrim(company), '') <> ''",
            name="name_or_company",
        ),
        Index(
            "ix_contacts_org_sort",
            "organization_id",
            "sort_name",
            "id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_contacts_org_email", "organization_id", "email"),
        Index(
            "ix_contacts_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str | None] = mapped_column(String(120))
    company: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(320))  # stored strip().lower()
    phone: Mapped[str | None] = mapped_column(String(40))
    trade: Mapped[str | None] = mapped_column(String(80))  # NULL for clients
    address: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(String(2000))
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sort_name: Mapped[str] = mapped_column(String, Computed(SORT_NAME_SQL, persisted=True))
    search_text: Mapped[str] = mapped_column(String, Computed(SEARCH_TEXT_SQL, persisted=True))
