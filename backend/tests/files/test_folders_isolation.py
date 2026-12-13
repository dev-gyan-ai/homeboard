"""S1-012 AC10: another organization (or another project) can't reach these folders, and files
can't be moved across projects or organizations. Proofs for the tenancy registry
(`sections/files_folders.py`)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.files.models import FileFolder, ProjectFile
from tests.files.folder_helpers import create_folder, default_folder, list_folders, move
from tests.files.helpers import FilesOrg, make_project, make_ready_file


async def _folder_count(db: AsyncSession, project_id: UUID) -> int:
    count = await db.scalar(
        select(func.count()).select_from(FileFolder).where(FileFolder.project_id == project_id)
    )
    return int(count or 0)


async def test_create_folder_foreign_project_404(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    """A's user creating or listing folders in B's project gets 404 (not even the defaults are
    created there), B's ids are not echoed, and the body can't choose the organization."""
    before = await _folder_count(db_session, org_b.project_id)
    created = await org_a.client.post(
        f"/api/v1/projects/{org_b.project_id}/folders",
        json={"name": "Intruder", "organization_id": str(org_b.organization_id)},
    )
    assert created.status_code == 404
    assert str(org_b.project_id) not in created.text
    listed = await org_a.client.get(f"/api/v1/projects/{org_b.project_id}/folders")
    assert listed.status_code == 404
    assert await _folder_count(db_session, org_b.project_id) == before == 0

    own = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "Mine", "organization_id": str(org_b.organization_id)},
    )
    assert own.status_code == 201
    row = await db_session.get(FileFolder, UUID(own.json()["id"]))
    assert row is not None
    assert row.organization_id == org_a.organization_id


async def test_foreign_parent_404(org_a: FilesOrg, org_b: FilesOrg) -> None:
    """B's folder as the parent of a new folder in A's own project: 404."""
    b_folder = await create_folder(org_b.client, org_b.project_id, "B folder")
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "Child", "parent_id": b_folder["id"]},
    )
    assert response.status_code == 404
    assert b_folder["id"] not in response.text


async def test_folder_by_id_across_orgs_404_and_untouched(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    b_folder = await default_folder(org_b, "Plans")
    url = f"/api/v1/folders/{b_folder['id']}"
    for response in (
        await org_a.client.get(url),
        await org_a.client.patch(url, json={"name": "Hacked", "visible_to_client": True}),
        await org_a.client.delete(url),
        await org_a.client.get(f"{url}/share-impact"),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    after = await default_folder(org_b, "Plans")
    assert after == b_folder
    row = await db_session.get(FileFolder, UUID(b_folder["id"]), populate_existing=True)
    assert row is not None
    assert row.deleted_at is None


async def test_move_a_file_into_b_folder_404(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    a_file_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    b_folder = await create_folder(org_b.client, org_b.project_id, "B folder")
    response = await move(org_a.client, a_file_id, b_folder["id"])
    assert response.status_code == 404
    assert b_folder["id"] not in response.text
    row = await db_session.get(ProjectFile, a_file_id, populate_existing=True)
    assert row is not None
    assert row.folder_id is None


async def test_move_b_file_by_a_user_404_and_untouched(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    b_file_id = (await make_ready_file(db_session, org_b.ctx, org_b.project_id)).id
    a_folder = await create_folder(org_a.client, org_a.project_id, "A folder")
    assert (await move(org_a.client, b_file_id, a_folder["id"])).status_code == 404
    sharing = await org_a.client.patch(
        f"/api/v1/files/{b_file_id}/sharing", json={"visible_to_client": True}
    )
    assert sharing.status_code == 404
    row = await db_session.get(ProjectFile, b_file_id, populate_existing=True)
    assert row is not None
    assert (row.folder_id, row.visible_to_client) == (None, False)


async def test_move_into_another_project_folder_404(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    foreign = await create_folder(org_a.client, other, "Other project folder")
    a_file_id = (await make_ready_file(db_session, org_a.ctx, org_a.project_id)).id
    assert (await move(org_a.client, a_file_id, foreign["id"])).status_code == 404
    # and the file's own project folder works
    own = await default_folder(org_a)
    assert (await move(org_a.client, a_file_id, own["id"])).status_code == 200


async def test_upload_into_foreign_folder_404(org_a: FilesOrg, org_b: FilesOrg) -> None:
    b_folder = await create_folder(org_b.client, org_b.project_id, "B folder")
    for project_id in (org_a.project_id, org_b.project_id):
        response = await org_a.client.post(
            f"/api/v1/projects/{project_id}/files/uploads",
            json={
                "folder_id": b_folder["id"],
                "files": [{"name": "a.pdf", "size_bytes": 10, "declared_type": ""}],
            },
        )
        assert response.status_code == 404


async def test_mixed_parent_ids_are_404(org_a: FilesOrg, org_b: FilesOrg) -> None:
    """The nested create route with A's project and B's parent (and the reverse) is 404 and
    changes nothing."""
    a_folder = await create_folder(org_a.client, org_a.project_id, "A folder")
    b_folder = await create_folder(org_b.client, org_b.project_id, "B folder")
    mixes = [
        (org_a.client, org_a.project_id, b_folder["id"]),
        (org_b.client, org_b.project_id, a_folder["id"]),
    ]
    for client, project_id, parent_id in mixes:
        response = await client.post(
            f"/api/v1/projects/{project_id}/folders", json={"name": "X", "parent_id": parent_id}
        )
        assert response.status_code == 404
    for org in (org_a, org_b):
        names = {f["name"] for f in await list_folders(org.client, org.project_id)}
        assert "X" not in names


async def test_audit_rows_belong_to_the_acting_org(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    a_folder = await default_folder(org_a)
    await org_a.client.patch(f"/api/v1/folders/{a_folder['id']}", json={"visible_to_client": True})
    # B's user can't flip A's folder, so no audit row can name A's entity under B
    await org_b.client.patch(f"/api/v1/folders/{a_folder['id']}", json={"visible_to_client": False})
    rows = (
        await db_session.scalars(
            select(AuditLog).where(
                AuditLog.action == "files.sharing_changed",
                AuditLog.entity_id == UUID(a_folder["id"]),
            )
        )
    ).all()
    assert [r.organization_id for r in rows] == [org_a.organization_id]
