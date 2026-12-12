"""S1-011 AC9: another organization can't reach these files, and storage keys are namespaced by
organization and project. Proofs for the tenancy registry (`sections/files_core.py`)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.files import service
from app.modules.files.models import ProjectFile
from tests.files.helpers import PDF_BYTES, FilesOrg, intent, make_ready_file, upload_file


async def _count_in_project(db: AsyncSession, project_id: UUID) -> int:
    count = await db.scalar(
        select(func.count()).select_from(ProjectFile).where(ProjectFile.project_id == project_id)
    )
    return int(count or 0)


async def test_upload_intent_foreign_project_404(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    """A's user asking for an upload into B's project gets 404, B's ids are not echoed and no
    row is created anywhere; the body can't choose the organization either."""
    before = await _count_in_project(db_session, org_b.project_id)
    response = await org_a.client.post(
        f"/api/v1/projects/{org_b.project_id}/files/uploads",
        json={"files": [intent("a.pdf", 10)], "organization_id": str(org_b.organization_id)},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert str(org_b.project_id) not in response.text
    assert str(org_b.organization_id) not in response.text
    assert await _count_in_project(db_session, org_b.project_id) == before

    # A's own project: the row belongs to A whatever the body says
    own = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/files/uploads",
        json={"files": [intent("a.pdf", 10)], "organization_id": str(org_b.organization_id)},
    )
    assert own.status_code == 201
    row = await db_session.get(ProjectFile, UUID(own.json()["uploads"][0]["file_id"]))
    assert row is not None
    assert row.organization_id == org_a.organization_id


async def test_download_link_never_issued_cross_org(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    """A signed link for B's file is never issued to A's user (API and service)."""
    b_file = await upload_file(org_b.client, org_b.project_id, "secret.pdf", PDF_BYTES)
    for inline in ("false", "true"):
        response = await org_a.client.get(
            f"/api/v1/files/{b_file['id']}/download-link", params={"inline": inline}
        )
        assert response.status_code == 404
        assert "url" not in response.json()
        assert "X-Amz" not in response.text
        assert "org/" not in response.text
    try:
        await service.get_download_link(db_session, org_a.ctx, UUID(b_file["id"]))
    except NotFoundError:
        pass
    else:
        raise AssertionError("a link for B's file was issued to A")
    # B itself still gets one
    own = await org_b.client.get(f"/api/v1/files/{b_file['id']}/download-link")
    assert own.status_code == 200


async def test_storage_key_has_org_and_project(org_a: FilesOrg, db_session: AsyncSession) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    row = await db_session.get(ProjectFile, UUID(out["id"]))
    assert row is not None
    assert row.storage_key == (
        f"org/{org_a.organization_id}/project/{org_a.project_id}/files/{row.id}/original"
    )


async def test_cross_org_ids_are_404_everywhere(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    """List, get, rename, remove and complete of B's files (ready or pending) from A: 404, and
    B's rows are untouched."""
    ready = await make_ready_file(db_session, org_b.ctx, org_b.project_id, name="b.pdf")
    pending = await make_ready_file(
        db_session, org_b.ctx, org_b.project_id, name="p.pdf", status="pending"
    )
    ready_id, pending_id = ready.id, pending.id
    c = org_a.client
    for response in (
        await c.get(f"/api/v1/projects/{org_b.project_id}/files"),
        await c.get(f"/api/v1/files/{ready_id}"),
        await c.patch(f"/api/v1/files/{ready_id}", json={"name": "pwned.pdf"}),
        await c.delete(f"/api/v1/files/{ready_id}"),
        await c.post(f"/api/v1/files/{ready_id}/complete"),
        await c.post(f"/api/v1/files/{pending_id}/complete"),
    ):
        assert response.status_code == 404, response.text
    for row in (ready, pending):
        await db_session.refresh(row)
        assert row.deleted_at is None
    assert ready.name == "b.pdf"
    assert pending.status == "pending"
    assert await service.get_files(db_session, org_a.ctx, [ready_id, pending_id]) == []
