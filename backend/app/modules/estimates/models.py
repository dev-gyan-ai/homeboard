"""Estimates models aggregator (S2-001, frozen): imports each sub-package's models so
`app/models_registry.py` never changes again."""

from app.modules.estimates.header import models as header_models  # noqa: F401
from app.modules.estimates.lines import models as lines_models  # noqa: F401
from app.modules.estimates.templates import models as templates_models  # noqa: F401
from app.modules.estimates.versions import models as versions_models  # noqa: F401
