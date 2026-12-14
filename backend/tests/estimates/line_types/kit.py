"""Builders for the S2-008 acceptance tests: lines with a cost type go through `insert_lines`
(the helper S2-007 uses), everything else through the real routes."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.tenancy import TenantContext
from app.modules.estimates.lines import service
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code, make_estimate


async def seed_lines(
    crew: Crew,
    rows: list[dict[str, Any]],
    *,
    tax_rate: str | None = None,
    global_markup: str | None = None,
) -> tuple[UUID, list[str]]:
    """Create an estimate and insert `rows` (value-field overrides) in one group. Returns the
    estimate id and the line ids in order."""
    ctx: TenantContext = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, tax_rate=tax_rate, global_markup=global_markup)
    edit = await service.begin_sheet_edit(crew.db, ctx, estimate_id, base_version=None)
    group_id = await service.ensure_group(crew.db, ctx, edit, group_id=None, new_group_name="G")
    base: dict[str, Any] = {
        "description": "Line",
        "cost_code_id": code,
        "quantity": Decimal("1.000"),
        "unit": "ea",
        "unit_cost": Decimal("100.00"),
        "markup_pct": Decimal("0.00"),
    }
    ids = await service.insert_lines(
        crew.db, ctx, edit, group_id, [{**base, **row} for row in rows]
    )
    await service.finish_sheet_edit(crew.db, ctx, edit, op="line.add", details={})
    return estimate_id, [str(i) for i in ids]
