"""org timezone backfill: existing organizations get settings.timezone = America/New_York.

S1-001 AC10. No schema change: the zone lives in `organizations.settings["timezone"]` (IANA
name). New organizations store the browser's zone at creation; this data step gives every
organization created before that the default, so the stored value is always explicit.

Backward-compatible: older code ignores the key, and readers fall back to the same default when
it is missing. Downgrade is a no-op on purpose: it can't tell a backfilled default from a zone an
Owner chose, and leaving the key is harmless to older code.

Revision ID: 60fe6178a92d
Revises: 8a94a792477f
Create Date: 2026-12-12 19:04:17.874689
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "60fe6178a92d"
down_revision: str | None = "8a94a792477f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_ORG_TIMEZONE = "America/New_York"  # frozen copy of app.core.localtime's default

BACKFILL = sa.text(
    "UPDATE organizations "
    "SET settings = settings || jsonb_build_object('timezone', CAST(:zone AS text)) "
    "WHERE settings->>'timezone' IS NULL"
).bindparams(zone=DEFAULT_ORG_TIMEZONE)


def upgrade() -> None:
    op.execute(BACKFILL)


def downgrade() -> None:
    pass  # see the module docstring: the key is left in place
