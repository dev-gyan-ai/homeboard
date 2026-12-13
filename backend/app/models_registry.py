"""Imports every module's `models.py` so Alembic autogenerate sees all tables.

Frozen after S1-001: a module with several model files imports them from its own `models.py`.
"""

from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.catalog import models as catalog_models  # noqa: F401
from app.modules.contacts import models as contacts_models  # noqa: F401
from app.modules.dashboard import models as dashboard_models  # noqa: F401
from app.modules.estimates import models as estimates_models  # noqa: F401
from app.modules.files import models as files_models  # noqa: F401
from app.modules.leads import models as leads_models  # noqa: F401
from app.modules.orgs import models as orgs_models  # noqa: F401
from app.modules.projects import models as projects_models  # noqa: F401
from app.modules.seeding import models as seeding_models  # noqa: F401
