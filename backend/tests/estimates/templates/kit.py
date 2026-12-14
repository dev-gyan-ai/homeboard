"""Shared builders for the template tests (S2-010)."""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.estimates.lines.fields import LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import EstimateLine
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code, make_estimate, new_group, new_line

TEMPLATES = "/api/v1/estimate-templates"
T_GROUPS = "/api/v1/estimate-template-groups"
T_LINES = "/api/v1/estimate-template-lines"
ESTIMATES = "/api/v1/estimates"


async def build_rich_estimate(db: AsyncSession, ctx: TenantContext) -> tuple[UUID, UUID]:
    """An estimate with 10% markup, 7.5% tax, two groups and lines that between them use a
    non-default value for every line field. Returns (estimate_id, cost_code_id)."""
    code = await make_cost_code(db, ctx)
    estimate_id = await make_estimate(db, ctx, global_markup="10.00", tax_rate="7.50")
    demo = await new_group(db, ctx, estimate_id, "Demolition")
    framing = await new_group(db, ctx, estimate_id, "Framing")
    await new_line(
        db,
        ctx,
        estimate_id,
        code,
        demo,
        description="Dumpster",
        quantity="2.500",
        unit="ea",
        unit_cost="333.33",
        markup_pct="15.25",
    )
    await new_line(
        db,
        ctx,
        estimate_id,
        code,
        demo,
        description="Allowance tile",
        line_type="allowance",
        quantity="100",
        unit="sf",
        unit_cost="4.10",
        is_taxable=False,
    )
    await new_line(
        db,
        ctx,
        estimate_id,
        code,
        framing,
        description="Optional deck",
        line_type="optional",
        is_included=True,
        quantity="1",
        unit="ls",
        unit_cost="2500.00",
    )
    await new_line(
        db,
        ctx,
        estimate_id,
        code,
        framing,
        description="Alt window",
        line_type="alternate",
        alternate_to="Standard window",
        quantity="3",
        unit="ea",
        unit_cost="410.10",
    )
    # `cost_type` and `catalog_item_id` have no API of their own until S2-007/S2-008.
    first = (
        (
            await db.execute(
                select(EstimateLine).where(EstimateLine.estimate_id == estimate_id).limit(2)
            )
        )
        .scalars()
        .all()
    )
    await db.execute(
        update(EstimateLine)
        .where(EstimateLine.id == first[0].id)
        .values(cost_type="material", catalog_item_id=uuid4())
    )
    await db.execute(
        update(EstimateLine).where(EstimateLine.id == first[1].id).values(cost_type="labor")
    )
    await db.commit()
    return estimate_id, code


def line_values(row: Any) -> dict[str, Any]:
    return {f: getattr(row, f) for f in LINE_VALUE_FIELDS}


async def save_template(
    crew: Crew, estimate_id: UUID, name: str = "Kitchen remodel", role: str = "owner", **extra: Any
) -> dict[str, Any]:
    async with await crew.client(role) as c:
        r = await c.post(
            f"{TEMPLATES}/from-estimate",
            json={"estimate_id": str(estimate_id), "name": name, **extra},
        )
    assert r.status_code == 201, r.text
    out: dict[str, Any] = r.json()
    return out


async def seeded_template(crew: Crew, name: str = "Kitchen remodel") -> tuple[dict[str, Any], UUID]:
    """A saved template made from the rich estimate. Returns (template json, cost_code_id)."""
    ctx = await crew.ctx("owner")
    estimate_id, code = await build_rich_estimate(crew.db, ctx)
    return await save_template(crew, estimate_id, name), code


async def archive_code(db: AsyncSession, ctx: TenantContext, code_id: UUID) -> None:
    await cost_codes.archive_cost_code(db, ctx, code_id)
