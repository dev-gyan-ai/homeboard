"""Catalog models aggregator (S2-001, frozen): imports each sub-package's models so
`app/models_registry.py` never changes again."""

from app.modules.catalog.cost_codes import models as cost_codes_models  # noqa: F401
from app.modules.catalog.items import models as items_models  # noqa: F401
