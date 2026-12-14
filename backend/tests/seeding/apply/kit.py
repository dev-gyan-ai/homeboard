"""Helpers for the starter pack apply tests (S2-012)."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.items.models import CatalogItem
from app.modules.estimates.templates.models import EstimateTemplate
from app.modules.seeding.models import AppliedStarterPack

PACKS = "/api/v1/starter-packs"
EMPTY = {"codes": 0, "items": 0, "templates": 0, "applied": 0}


async def counts(db: AsyncSession, org_id: UUID) -> dict[str, int]:
    """Row counts per table for one organization (archived rows included)."""
    out: dict[str, int] = {}
    out["codes"] = (
        await db.scalar(
            select(func.count()).select_from(CostCode).where(CostCode.organization_id == org_id)
        )
        or 0
    )
    out["items"] = (
        await db.scalar(
            select(func.count())
            .select_from(CatalogItem)
            .where(CatalogItem.organization_id == org_id)
        )
        or 0
    )
    out["templates"] = (
        await db.scalar(
            select(func.count())
            .select_from(EstimateTemplate)
            .where(EstimateTemplate.organization_id == org_id)
        )
        or 0
    )
    out["applied"] = (
        await db.scalar(
            select(func.count())
            .select_from(AppliedStarterPack)
            .where(AppliedStarterPack.organization_id == org_id)
        )
        or 0
    )
    return out


async def apply(client: Any, pack_id: str) -> dict[str, Any]:
    r = await client.post(f"{PACKS}/{pack_id}/apply")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out
