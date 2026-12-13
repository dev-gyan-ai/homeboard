"""Estimate totals. Stub from S2-001; S2-006 implements it."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


async def refresh_totals(db: AsyncSession, *, organization_id: UUID, estimate_id: UUID) -> None:
    """Recompute and store the estimate's totals. No-op until S2-006."""
