"""S1-011 AC6: rename keeps the stored file; remove is a soft delete that keeps the object."""

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.modules.files import service
from app.modules.files.models import ProjectFile
from tests.files.helpers import PDF_BYTES, FilesOrg, upload_file


async def test_rename_keeps_object(org_a: FilesOrg, db_session: AsyncSession) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    row = await db_session.get(ProjectFile, UUID(out["id"]))
    assert row is not None
    key_before = row.storage_key

    response = await org_a.client.patch(
        f"/api/v1/files/{out['id']}", json={"name": "  Kitchen\u202e plans v2.pdf  "}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Kitchen plans v2.pdf"
    assert {k: v for k, v in body.items() if k != "name"} == {
        k: v for k, v in out.items() if k != "name"
    }
    await db_session.refresh(row)
    assert row.storage_key == key_before
    assert row.extension == "pdf"
    info = await storage.head_object(key_before)
    assert info is not None
    assert info.size == len(PDF_BYTES)


@pytest.mark.parametrize(
    "body",
    [{"name": ""}, {"name": "x" * 256}, {"name": None}, {"name": 12}, {}, {"name": "\x00\x01"}],
)
async def test_rename_rejects_bad_names(org_a: FilesOrg, body: dict[str, Any]) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    response = await org_a.client.patch(f"/api/v1/files/{out['id']}", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


async def test_remove_soft_deletes_object_kept(org_a: FilesOrg, db_session: AsyncSession) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    response = await org_a.client.delete(f"/api/v1/files/{out['id']}")
    assert response.status_code == 204
    assert response.content == b""

    row = await db_session.get(ProjectFile, UUID(out["id"]))
    assert row is not None  # never hard-deleted
    await db_session.refresh(row)
    assert row.deleted_at is not None
    assert row.deleted_by_user_id == org_a.owner_id
    assert await storage.head_object(row.storage_key) is not None  # kept for recovery

    listed = await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")
    assert listed.json()["items"] == []
    for again in (
        await org_a.client.get(f"/api/v1/files/{out['id']}"),
        await org_a.client.get(f"/api/v1/files/{out['id']}/download-link"),
        await org_a.client.delete(f"/api/v1/files/{out['id']}"),
        await org_a.client.patch(f"/api/v1/files/{out['id']}", json={"name": "x.pdf"}),
    ):
        assert again.status_code == 404
    assert await service.get_storage_usage_bytes(db_session, org_a.ctx) == 0


@pytest.mark.parametrize("name", ["​", "﻿", " ⁠‍ "])
async def test_rename_to_zero_width_only_is_422(org_a: FilesOrg, name: str) -> None:
    """A5: a rename can't leave a name that looks empty."""
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    response = await org_a.client.patch(f"/api/v1/files/{out['id']}", json={"name": name})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"][0]["code"] == "name_invalid"
    listed = await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")
    assert [item["name"] for item in listed.json()["items"]] == ["plans.pdf"]


async def test_rename_drops_zero_width_characters(org_a: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    response = await org_a.client.patch(f"/api/v1/files/{out['id']}", json={"name": "​Kitchen﻿ v2​"})
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Kitchen v2"
