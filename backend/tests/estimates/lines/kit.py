"""Shared builders for the sheet tests (S2-006)."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from app.modules.estimates.header import service as header
from app.modules.estimates.header.schemas import EstimateCreate, EstimateHeaderUpdate
from app.modules.estimates.lines import service
from app.modules.estimates.lines.schemas import EstimateSheetOut, GroupCreate, LineCreate
from tests.estimates.header.kit import make_lead

ESTIMATES = "/api/v1/estimates"
LINES = "/api/v1/estimate-lines"
GROUPS = "/api/v1/estimate-groups"


async def make_cost_code(db: AsyncSession, ctx: TenantContext, code: str | None = None) -> UUID:
    out = await cost_codes.create_cost_code(
        db, ctx, CostCodeCreate(code=code or f"T{uuid4().hex[:12]}", name="Test code")
    )
    return out.id


async def make_estimate(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    global_markup: str | None = None,
    tax_rate: str | None = None,
) -> UUID:
    lead_id = await make_lead(db, ctx, f"Sheet lead {uuid4().hex[:6]}")
    out = await header.create_estimate(db, ctx, EstimateCreate(lead_id=lead_id))
    if global_markup is not None or tax_rate is not None:
        await header.update_estimate_header(
            db,
            ctx,
            out.id,
            EstimateHeaderUpdate.model_validate(
                {
                    k: v
                    for k, v in {
                        "global_markup_pct": global_markup,
                        "tax_rate_pct": tax_rate,
                    }.items()
                    if v is not None
                }
            ),
        )
    return out.id


async def new_group(
    db: AsyncSession, ctx: TenantContext, estimate_id: UUID, name: str = "Demolition"
) -> UUID:
    sheet = await service.add_group(db, ctx, estimate_id, GroupCreate(name=name))
    return sheet.groups[-1].id


def line_in(cost_code_id: UUID, **over: Any) -> LineCreate:
    values: dict[str, Any] = {
        "description": "Demo",
        "cost_code_id": cost_code_id,
        "quantity": Decimal("1.000"),
        "unit": "ea",
        "unit_cost": Decimal("100.00"),
    }
    values.update(over)
    values = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in values.items()}
    return LineCreate.model_validate(values)


async def new_line(
    db: AsyncSession,
    ctx: TenantContext,
    estimate_id: UUID,
    cost_code_id: UUID,
    group_id: UUID | None = None,
    **over: Any,
) -> EstimateSheetOut:
    return await service.add_line(
        db, ctx, estimate_id, line_in(cost_code_id, group_id=group_id, **over)
    )


def body(cost_code_id: UUID | str, /, **over: Any) -> dict[str, Any]:
    """A valid JSON body for POST /estimates/{id}/lines."""
    values: dict[str, Any] = {
        "description": "Demo",
        "cost_code_id": str(cost_code_id),
        "quantity": "1",
        "unit": "ea",
        "unit_cost": "100.00",
    }
    values.update(over)
    return values
