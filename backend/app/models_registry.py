"""Imports every module's `models.py` so Alembic autogenerate sees all tables.

Add one import per module that owns tables.
"""

from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.orgs import models as orgs_models  # noqa: F401
