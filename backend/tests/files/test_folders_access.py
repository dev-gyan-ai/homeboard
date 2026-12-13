"""S1-012 AC9: who may manage folders and sharing. Owner, PM, Office and Field (`files.manage`)
on projects they can see; Client and Sub get 403 on every builder endpoint."""

from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Perm, Role
from app.core.tenancy import TenantContext
from app.modules.files import service_folders
from app.modules.files.schemas_folders import FileSharingUpdate, FolderCreate, FolderUpdate
from app.modules.files.sharing import Audience
from tests.factories import add_member, make_user
from tests.files.folder_helpers import create_folder, list_folders
from tests.files.helpers import FilesOrg, make_project, make_ready_file
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def _member(
    app: FastAPI, db: AsyncSession, settings: Settings, org: FilesOrg, role: Role
) -> tuple[UUID, ApiClient]:
    user = await make_user(db, settings, name=f"{role.value} person")
    await add_member(db, org.organization_id, user, role)
    return user.id, await signed_in_client(app, db, user.id, org_id=org.organization_id)


async def _exercise(client: ApiClient, project_id: UUID, file_id: UUID) -> None:
    """Every folder and sharing route works."""
    folders = await list_folders(client, project_id)
    assert len(folders) >= 4
    created = await create_folder(client, project_id, f"Mine {uuid4().hex[:6]}")
    assert (await client.get(f"/api/v1/folders/{created['id']}")).status_code == 200
    renamed = await client.patch(f"/api/v1/folders/{created['id']}", json={"name": uuid4().hex[:8]})
    assert renamed.status_code == 200
    flags = await client.patch(f"/api/v1/folders/{created['id']}", json={"visible_to_client": True})
    assert flags.status_code == 200
    impact = await client.get(f"/api/v1/folders/{created['id']}/share-impact")
    assert impact.status_code == 200
    moved = await client.post(f"/api/v1/files/{file_id}/move", json={"folder_id": created["id"]})
    assert moved.status_code == 200
    shared = await client.patch(f"/api/v1/files/{file_id}/sharing", json={"visible_to_subs": True})
    assert shared.status_code == 200
    back = await client.post(f"/api/v1/files/{file_id}/move", json={"folder_id": None})
    assert back.status_code == 200
    assert (await client.delete(f"/api/v1/folders/{created['id']}")).status_code == 204


@pytest.mark.parametrize("role", [Role.PROJECT_MANAGER, Role.OFFICE])
async def test_builder_roles_can_manage_folders(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    row_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        await _exercise(client, org_a.project_id, row_id)


async def test_owner_can_manage_folders(db_session: AsyncSession, org_a: FilesOrg) -> None:
    row_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    await _exercise(org_a.client, org_a.project_id, row_id)


async def test_field_only_on_team_projects(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg
) -> None:
    field_id, client = await _member(app, db_session, settings, org_a, Role.FIELD)
    team_project = await make_project(
        db_session, org_a.organization_id, org_a.owner_id, team=(field_id,)
    )
    own_file_id = (await make_ready_file(db_session, org_a.ctx, team_project)).id
    hidden_file_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    hidden_folder = await create_folder(org_a.client, org_a.project_id, "Hidden")
    async with client:
        await _exercise(client, team_project, own_file_id)
        # a project the Field user is not on: 404, never 403
        for response in (
            await client.get(f"/api/v1/projects/{org_a.project_id}/folders"),
            await client.post(
                f"/api/v1/projects/{org_a.project_id}/folders", json={"name": "Sneaky"}
            ),
            await client.get(f"/api/v1/folders/{hidden_folder['id']}"),
            await client.patch(f"/api/v1/folders/{hidden_folder['id']}", json={"name": "x"}),
            await client.delete(f"/api/v1/folders/{hidden_folder['id']}"),
            await client.get(f"/api/v1/folders/{hidden_folder['id']}/share-impact"),
            await client.post(
                f"/api/v1/files/{hidden_file_id}/move", json={"folder_id": hidden_folder["id"]}
            ),
            await client.patch(
                f"/api/v1/files/{hidden_file_id}/sharing", json={"visible_to_client": True}
            ),
        ):
            assert response.status_code == 404, response.text
            assert response.json()["error"]["code"] == "not_found"
    # nothing changed for the project the Field user cannot see
    names = [f["name"] for f in await list_folders(org_a.client, org_a.project_id)]
    assert "Sneaky" not in names
    assert "Hidden" in names


@pytest.mark.parametrize("role", [Role.CLIENT, Role.SUB])
async def test_client_and_sub_get_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    row_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    folder = await create_folder(org_a.client, org_a.project_id, "Mine")
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        for response in (
            await client.get(f"/api/v1/projects/{org_a.project_id}/folders"),
            await client.post(f"/api/v1/projects/{org_a.project_id}/folders", json={"name": "X"}),
            await client.get(f"/api/v1/folders/{folder['id']}"),
            await client.patch(f"/api/v1/folders/{folder['id']}", json={"name": "x"}),
            await client.patch(f"/api/v1/folders/{folder['id']}", json={"visible_to_client": True}),
            await client.delete(f"/api/v1/folders/{folder['id']}"),
            await client.get(f"/api/v1/folders/{folder['id']}/share-impact"),
            await client.post(f"/api/v1/files/{row_id}/move", json={"folder_id": folder["id"]}),
            await client.patch(f"/api/v1/files/{row_id}/sharing", json={"visible_to_client": True}),
        ):
            assert response.status_code == 403, response.text
            assert response.json()["error"]["code"] == "permission_denied"
    still = await org_a.client.get(f"/api/v1/files/{row_id}")
    assert still.json()["visible_to_client"] is False
    assert still.json()["folder_id"] is None


async def test_unauthenticated_is_401(app: FastAPI, org_a: FilesOrg) -> None:
    async with ApiClient(app) as anonymous:
        response = await anonymous.get(f"/api/v1/projects/{org_a.project_id}/folders")
    assert response.status_code == 401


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
    row_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    ctx = _without_files_manage(org_a.ctx)
    pid = org_a.project_id
    calls: list[Callable[[], Awaitable[object]]] = [
        lambda: service_folders.list_folders(db_session, ctx, pid),
        lambda: service_folders.get_folder(db_session, ctx, uuid4()),
        lambda: service_folders.create_folder(db_session, ctx, pid, FolderCreate(name="x")),
        lambda: service_folders.update_folder(db_session, ctx, uuid4(), FolderUpdate(name="x")),
        lambda: service_folders.remove_folder(db_session, ctx, uuid4()),
        lambda: service_folders.share_impact(db_session, ctx, uuid4(), Audience.CLIENT),
        lambda: service_folders.move_file(db_session, ctx, row_id, None),
        lambda: service_folders.set_file_sharing(
            db_session, ctx, row_id, FileSharingUpdate(visible_to_client=True)
        ),
    ]
    for call in calls:
        with pytest.raises(PermissionDeniedError):
            await call()
