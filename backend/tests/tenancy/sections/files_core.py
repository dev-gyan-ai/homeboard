"""S1-011 project files: `project_files`, its routes and the files service interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.files import service as files
from tests.files.helpers import make_project, make_ready_file
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def create_project_file(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    """A ready file (no stored object needed: links are only signed) on a new project of the
    org, uploaded by its owner."""
    project_id = await make_project(session, org.organization_id, org.owner_user_id)
    row = await make_ready_file(session, org.ctx, project_id, name="isolation.pdf")
    return RecordRef(row.id, {"project_id": project_id})


async def _get(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await files.get_file(db, ctx, file_id)


async def _rename(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await files.rename_file(db, ctx, file_id, "renamed.pdf")


async def _remove(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await files.remove_file(db, ctx, file_id)


async def _download_link(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await files.get_download_link(db, ctx, file_id)


async def _complete(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    return await files.complete_upload(db, ctx, file_id)  # idempotent on a ready file


async def _get_files_one(ctx: TenantContext, db: AsyncSession, file_id: UUID) -> Any:
    outs = await files.get_files(db, ctx, [file_id])
    if not outs:  # get_files skips invisible ids; the harness expects "not found"
        from app.core.errors import NotFoundError

        raise NotFoundError
    return outs


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="project_file",
        table="project_files",
        create=create_project_file,
        service=ServiceOps(
            get=_get,
            update=_rename,
            delete=_remove,
            actions=(_download_link, _complete, _get_files_one),
        ),
        api=ApiOps(
            list="GET /api/v1/projects/{project_id}/files",
            get="GET /api/v1/files/{id}",
            update=("PATCH /api/v1/files/{id}", lambda: {"name": "x.pdf"}),
            delete="DELETE /api/v1/files/{id}",
            actions=(
                ApiAction("GET /api/v1/files/{id}/download-link"),
                ApiAction("POST /api/v1/files/{id}/complete"),
            ),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}

GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/projects/{project_id}/files/uploads",
        "tests/files/test_files_isolation.py::test_upload_intent_foreign_project_404",
    ),
]
