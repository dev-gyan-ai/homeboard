"""Catalog routes (S2-001, frozen). No router prefix: routes declare full paths (`/catalog/...`).

Sub-routers are included here in this order, so their tickets never edit this file."""

from fastapi import APIRouter

from app.modules.catalog.cost_codes import router as cost_codes_router
from app.modules.catalog.items import router as items_router

router = APIRouter(tags=["catalog"])
router.include_router(cost_codes_router.router)  # S2-002
router.include_router(items_router.router)  # S2-004
