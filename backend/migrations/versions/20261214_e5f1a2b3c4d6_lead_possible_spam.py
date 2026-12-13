"""leads.possible_spam (S1-007: honeypot hits are kept as flagged leads)

Revision ID: e5f1a2b3c4d6
Revises: 9399e3bd9b27
Create Date: 2026-12-14 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f1a2b3c4d6"
down_revision: str | None = "9399e3bd9b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add-only and backward compatible: existing rows are not spam (server default false).
    op.add_column(
        "leads",
        sa.Column("possible_spam", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("leads", "possible_spam")
