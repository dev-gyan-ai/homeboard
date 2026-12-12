"""Files routes. No router prefix: routes declare full paths (`/files/...`,
`/projects/{project_id}/files`).

Sub-routers (one file per ticket area) are included here, so their tickets never edit this file.
Route function names must be unique within the module (operation ids are `files_<name>`)."""

from fastapi import APIRouter

from app.modules.files import router_folders, router_media

router = APIRouter(tags=["files"])
router.include_router(router_folders.router)  # S1-012
router.include_router(router_media.router)  # S1-013
