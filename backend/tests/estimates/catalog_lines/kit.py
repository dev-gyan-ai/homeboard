"""Builders for the catalog-lines tests (S2-007)."""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.catalog.items import service as items
from app.modules.catalog.items.schemas import CatalogItemCreate
from tests.estimates.lines.kit import ESTIMATES, LINES, make_cost_code

FROM_CATALOG = "from-catalog"


def url(estimate_id: Any) -> str:
    return f"{ESTIMATES}/{estimate_id}/lines/{FROM_CATALOG}"


def sources_url(estimate_id: Any) -> str:
    return f"{ESTIMATES}/{estimate_id}/catalog-sources"


def apply_url(line_id: Any) -> str:
    return f"{LINES}/{line_id}/apply-catalog-price"


async def make_item(
    db: AsyncSession,
    ctx: TenantContext,
    code_id: UUID | None = None,
    *,
    name: str | None = None,
    cost_type: str = "material",
    unit: str = "ea",
    unit_cost: str = "3.50",
    default_markup_pct: str | None = None,
) -> UUID:
    code = code_id or await make_cost_code(db, ctx)
    payload: dict[str, Any] = {
        "name": name or f"Item {uuid4().hex[:8]}",
        "cost_code_id": str(code),
        "cost_type": cost_type,
        "unit": unit,
        "unit_cost": unit_cost,
    }
    if default_markup_pct is not None:
        payload["default_markup_pct"] = default_markup_pct
    out = await items.create_item(db, ctx, CatalogItemCreate.model_validate(payload))
    return out.id
