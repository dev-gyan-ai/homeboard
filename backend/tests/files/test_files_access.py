"""S1-011 AC8: who may use files. Owner, PM, Office and Field (`files.manage`) on projects they
can see (Field only on its team's projects); Client and Sub get 403."""

from collections.abc import Awaitable, Callable
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError, PermissionDeniedError
from app.core.permissions import Perm, Role
from app.core.tenancy import TenantContext
from app.modules.files import service
from app.modules.files.models import ProjectFile
from app.modules.files.schemas import CreateUploadsIn
from tests.factories import add_member, make_user, tenant_context
from tests.files.helpers import (
    PDF_BYTES,
    FilesOrg,
    intent,
    make_project,
    make_ready_file,
    upload_file,
)
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def _member(
    app: FastAPI, db: AsyncSession, settings: Settings, org: FilesOrg, role: Role
) -> tuple[UUID, ApiClient]:
    user = await make_user(db, settings, name=f"{role.value} person")
    await add_member(db, org.organization_id, user, role)
    return user.id, await signed_in_client(app, db, user.id, org_id=org.organization_id)


async def _exercise_everything(client: ApiClient, project_id: UUID) -> None:
    """Upload, list, get, link, rename, remove: every route works."""
    out = await upload_file(client, project_id, "plans.pdf", PDF_BYTES)
    listed = await client.get(f"/api/v1/projects/{project_id}/files")
    assert listed.status_code == 200
    assert [i["id"] for i in listed.json()["items"]] == [out["id"]]
    assert (await client.get(f"/api/v1/files/{out['id']}")).status_code == 200
    assert (await client.get(f"/api/v1/files/{out['id']}/download-link")).status_code == 200
    renamed = await client.patch(f"/api/v1/files/{out['id']}", json={"name": "b.pdf"})
    assert renamed.status_code == 200
    assert (await client.delete(f"/api/v1/files/{out['id']}")).status_code == 204


@pytest.mark.parametrize("role", [Role.PROJECT_MANAGER, Role.OFFICE])
async def test_builder_roles_can_use_files(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        await _exercise_everything(client, org_a.project_id)


async def test_owner_can_use_files(org_a: FilesOrg) -> None:
    await _exercise_everything(org_a.client, org_a.project_id)


async def test_field_only_on_team_projects(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg
) -> None:
    field_id, client = await _member(app, db_session, settings, org_a, Role.FIELD)
    team_project = await make_project(
        db_session, org_a.organization_id, org_a.owner_id, team=(field_id,)
    )
    other = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    async with client:
        await _exercise_everything(client, team_project)
        # the org's other project (Field is not on its team) is invisible: 404, never 403
        for response in (
            await client.get(f"/api/v1/projects/{org_a.project_id}/files"),
            await client.post(
                f"/api/v1/projects/{org_a.project_id}/files/uploads",
                json={"files": [intent("a.pdf", 10)]},
            ),
            await client.get(f"/api/v1/files/{other}"),
            await client.get(f"/api/v1/files/{other}/download-link"),
            await client.patch(f"/api/v1/files/{other}", json={"name": "x.pdf"}),
            await client.delete(f"/api/v1/files/{other}"),
            await client.post(f"/api/v1/files/{other}/complete"),
        ):
            assert response.status_code == 404, response.text
            assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("role", [Role.CLIENT, Role.SUB])
async def test_client_and_sub_get_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    file_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        for response in (
            await client.get(f"/api/v1/projects/{org_a.project_id}/files"),
            await client.post(
                f"/api/v1/projects/{org_a.project_id}/files/uploads",
                json={"files": [intent("a.pdf", 10)]},
            ),
            await client.get(f"/api/v1/files/{file_id}"),
            await client.get(f"/api/v1/files/{file_id}/download-link"),
            await client.patch(f"/api/v1/files/{file_id}", json={"name": "x.pdf"}),
            await client.delete(f"/api/v1/files/{file_id}"),
            await client.post(f"/api/v1/files/{file_id}/complete"),
        ):
            assert response.status_code == 403, response.text
            assert response.json()["error"]["code"] == "permission_denied"
            assert "url" not in response.text


def _without_files_manage(ctx: TenantContext) -> TenantContext:
    return TenantContext(
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        session_id=ctx.session_id,
        membership_id=ctx.membership_id,
        role=ctx.role,
        permissions=ctx.permissions - {Perm.FILES_MANAGE.value},
    )


async def test_services_check_the_permission_too(db_session: AsyncSession, org_a: FilesOrg) -> None:
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id)
    ctx = _without_files_manage(org_a.ctx)
    calls: list[Callable[[], Awaitable[object]]] = [
        lambda: service.create_uploads(
            db_session,
            ctx,
            org_a.project_id,
            CreateUploadsIn.model_validate({"files": [intent("a.pdf", 1)]}),
        ),
        lambda: service.complete_upload(db_session, ctx, row.id),
        lambda: service.list_files(db_session, ctx, org_a.project_id),
        lambda: service.get_file(db_session, ctx, row.id),
        lambda: service.get_files(db_session, ctx, [row.id]),
        lambda: service.get_download_link(db_session, ctx, row.id),
        lambda: service.rename_file(db_session, ctx, row.id, "x.pdf"),
        lambda: service.remove_file(db_session, ctx, row.id),
        lambda: service.get_storage_usage_bytes(db_session, ctx),
    ]
    for call in calls:
        with pytest.raises(PermissionDeniedError):
            await call()


async def test_new_files_are_not_shared(org_a: FilesOrg, db_session: AsyncSession) -> None:
    """AC8: both visibility flags are stored and default to false; no endpoint sets them."""
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/files/uploads",
        json={
            "files": [{**intent("a.pdf", 10), "visible_to_client": True, "visible_to_subs": True}]
        },
    )
    assert response.status_code == 201
    row = await db_session.get(ProjectFile, UUID(response.json()["uploads"][0]["file_id"]))
    assert row is not None
    assert (row.visible_to_client, row.visible_to_subs) == (False, False)


async def test_archived_project_files_are_hidden(db_session: AsyncSession, org_a: FilesOrg) -> None:
    archived = await make_project(db_session, org_a.organization_id, org_a.owner_id, archived=True)
    file_id = (await make_ready_file(db_session, org_a.ctx, archived)).id
    assert (await org_a.client.get(f"/api/v1/projects/{archived}/files")).status_code == 404
    assert (await org_a.client.get(f"/api/v1/files/{file_id}")).status_code == 404


async def test_anonymous_401_and_csrf_required(app: FastAPI, org_a: FilesOrg) -> None:
    async with ApiClient(app) as anon:
        response = await anon.get(f"/api/v1/projects/{org_a.project_id}/files")
    assert response.status_code == 401
    org_a.client.auto_csrf = False
    try:
        response = await org_a.client.post(
            f"/api/v1/projects/{org_a.project_id}/files/uploads",
            json={"files": [intent("a.pdf", 10)]},
        )
    finally:
        org_a.client.auto_csrf = True
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_service_level_field_ctx(
    db_session: AsyncSession, settings: Settings, org_a: FilesOrg
) -> None:
    """Service interface with a Field context: only team projects."""
    field = await make_user(db_session, settings)
    await add_member(db_session, org_a.organization_id, field, Role.FIELD)
    ctx = await tenant_context(db_session, field.id, org_a.organization_id)
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id)
    assert await service.get_files(db_session, ctx, [row.id]) == []
    with pytest.raises(NotFoundError):
        await service.get_file(db_session, ctx, row.id)
