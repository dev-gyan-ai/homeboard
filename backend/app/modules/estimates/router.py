"""Estimates routes (S2-001, frozen). No router prefix: routes declare full paths
(`/estimates/...`, `/estimate-templates/...`).

Sub-routers are included here in this order, so their tickets never edit this file."""

from fastapi import APIRouter

from app.modules.estimates.catalog_lines import router as catalog_lines_router
from app.modules.estimates.header import router as header_router
from app.modules.estimates.lines import router as lines_router
from app.modules.estimates.listing import router as listing_router
from app.modules.estimates.templates import router as templates_router
from app.modules.estimates.versions import router as versions_router

router = APIRouter(tags=["estimates"])
router.include_router(header_router.router)  # S2-005
router.include_router(lines_router.router)  # S2-006
router.include_router(catalog_lines_router.router)  # S2-007
router.include_router(versions_router.router)  # S2-009
router.include_router(templates_router.router)  # S2-010
router.include_router(listing_router.router)  # S2-013
