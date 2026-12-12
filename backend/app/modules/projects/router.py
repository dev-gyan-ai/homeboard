"""Projects routes. No router prefix: routes declare full paths (`/projects/...`).

Sub-routers (one file per ticket area) are included here, so their tickets never edit this file.
Route function names must be unique within the module (operation ids are `projects_<name>`)."""

from fastapi import APIRouter

from app.modules.projects import router_overview, router_people

router = APIRouter(tags=["projects"])
router.include_router(router_people.router)  # S1-009
router.include_router(router_overview.router)  # S1-010
