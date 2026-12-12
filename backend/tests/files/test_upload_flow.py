"""S1-011 AC1, AC2, AC7: direct-to-storage upload (intent, PUT, complete) against real MinIO."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core import storage
from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.files import service, service_media
from app.modules.files.models import ProjectFile
from app.modules.files.schemas import CreateUploadsIn
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects.models import Project, ProjectTeamMember
from tests.factories import make_org, make_user, tenant_context
from tests.files.helpers import (
    PDF_BYTES,
    FilesOrg,
    intent,
    make_project,
    put_to_storage,
    upload_file,
)

URL = "/api/v1/projects/{project_id}/files"


async def _intents(org: FilesOrg, *files: dict[str, Any]) -> list[dict[str, Any]]:
    response = await org.client.post(
        f"/api/v1/projects/{org.project_id}/files/uploads", json={"files": list(files)}
    )
    assert response.status_code == 201, response.text
    uploads: list[dict[str, Any]] = response.json()["uploads"]
    return uploads


async def _listed_ids(org: FilesOrg) -> list[str]:
    response = await org.client.get(URL.format(project_id=org.project_id))
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


async def test_intent_put_complete_lists(org_a: FilesOrg) -> None:
    """AC1: intent, direct PUT to storage, complete: the file is listed with its facts and the
    stored object is exactly what the browser sent."""
    out = await upload_file(
        org_a.client, org_a.project_id, "Site plan.pdf", PDF_BYTES, "application/pdf"
    )
    assert out["name"] == "Site plan.pdf"
    assert out["extension"] == "pdf"
    assert out["kind"] == "document"
    assert out["mime_type"] == "application/pdf"
    assert out["size_bytes"] == len(PDF_BYTES)
    assert out["uploaded_by"] == {"id": str(org_a.owner_id), "name": "Org A Builders Owner"}
    assert out["project_id"] == str(org_a.project_id)
    assert out["folder_id"] is None
    assert out["media"] == {"status": "none", "thumbnail_url": None, "photo_date": None}
    # AC8: new files are never shared by default
    assert out["visible_to_client"] is False
    assert out["visible_to_subs"] is False

    assert await _listed_ids(org_a) == [out["id"]]
    key = service.storage_key(org_a.organization_id, org_a.project_id, UUID(out["id"]))
    info = await storage.head_object(key)
    assert info is not None
    assert info.size == len(PDF_BYTES)


async def test_upload_ticket_shape(org_a: FilesOrg) -> None:
    """The ticket the browser needs: a PUT URL to the bucket, the Content-Type header to send,
    an expiry about 15 minutes out; the length is signed."""
    (ticket,) = await _intents(org_a, intent("photo.JPG", 1000, "image/jpeg"))
    upload = ticket["upload"]
    assert ticket["name"] == "photo.JPG"
    assert upload["method"] == "PUT"
    assert upload["headers"] == {"Content-Type": "image/jpeg"}
    query = urlsplit(upload["url"]).query
    assert "X-Amz-Expires=900" in query
    assert "content-length" in query.lower()  # X-Amz-SignedHeaders includes content-length


async def test_pending_not_listed_or_gettable(org_a: FilesOrg) -> None:
    """AC2: an upload that was never confirmed is invisible everywhere."""
    (ticket,) = await _intents(org_a, intent("draft.pdf", 100))
    file_id = ticket["file_id"]
    assert await _listed_ids(org_a) == []
    c = org_a.client
    for response in (
        await c.get(f"/api/v1/files/{file_id}"),
        await c.get(f"/api/v1/files/{file_id}/download-link"),
        await c.patch(f"/api/v1/files/{file_id}", json={"name": "x.pdf"}),
        await c.delete(f"/api/v1/files/{file_id}"),
    ):
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "not_found"


async def test_complete_without_object_409(org_a: FilesOrg) -> None:
    """AC2: completing before the PUT landed is a 409; the file stays unlisted; once the PUT
    succeeds, completing works."""
    (ticket,) = await _intents(org_a, intent("plans.pdf", len(PDF_BYTES)))
    early = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "upload_incomplete"
    assert await _listed_ids(org_a) == []

    assert (await put_to_storage(ticket["upload"], PDF_BYTES)).status_code == 200
    done = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert done.status_code == 200
    assert await _listed_ids(org_a) == [ticket["file_id"]]


async def test_failed_file_does_not_affect_others(org_a: FilesOrg) -> None:
    """AC2: in one batch, a file whose upload failed is not listed; the others are."""
    failed, ok = await _intents(
        org_a, intent("broken.pdf", len(PDF_BYTES)), intent("fine.pdf", len(PDF_BYTES))
    )
    assert (await put_to_storage(ok["upload"], PDF_BYTES)).status_code == 200
    assert (await org_a.client.post(f"/api/v1/files/{ok['file_id']}/complete")).status_code == 200
    bad = await org_a.client.post(f"/api/v1/files/{failed['file_id']}/complete")
    assert bad.status_code == 409
    assert await _listed_ids(org_a) == [ok["file_id"]]


async def test_retry_is_a_new_intent(org_a: FilesOrg) -> None:
    """AC2: a retry asks for a new ticket; the abandoned one never shows up."""
    (abandoned,) = await _intents(org_a, intent("plans.pdf", len(PDF_BYTES)))
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    assert out["id"] != abandoned["file_id"]
    assert await _listed_ids(org_a) == [out["id"]]


async def test_same_name_both_kept(org_a: FilesOrg) -> None:
    """AC7: the same name twice keeps both files (different ids and objects), newest first."""
    first = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    second = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES + b"v2")
    assert first["id"] != second["id"]
    assert await _listed_ids(org_a) == [second["id"], first["id"]]
    for out in (first, second):
        key = service.storage_key(org_a.organization_id, org_a.project_id, UUID(out["id"]))
        assert await storage.head_object(key) is not None


async def test_complete_is_idempotent(org_a: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    again = await org_a.client.post(f"/api/v1/files/{out['id']}/complete")
    assert again.status_code == 200
    assert again.json() == out


async def test_presigned_put_is_bound_to_size_type_and_key(org_a: FilesOrg) -> None:
    """The upload URL works only for the announced length and type and for its own key."""
    (ticket,) = await _intents(org_a, intent("plans.pdf", len(PDF_BYTES), "application/pdf"))
    upload = ticket["upload"]
    assert (await put_to_storage(upload, PDF_BYTES + b"x")).status_code == 403
    assert (await put_to_storage(upload, PDF_BYTES[:-1])).status_code == 403
    html = {**upload, "headers": {"Content-Type": "text/html"}}
    assert (await put_to_storage(html, PDF_BYTES)).status_code == 403
    parts = urlsplit(upload["url"])
    other_key = urlunsplit(parts._replace(path=parts.path.replace("/original", "/other")))
    assert (await put_to_storage({**upload, "url": other_key}, PDF_BYTES)).status_code == 403
    # nothing landed, so the file can't be completed
    complete = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert complete.status_code == 409


# --- Races: two completes of the same upload --------------------------------------------------


@pytest.fixture
async def committed_pending_upload(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, UUID, UUID]]:
    """A committed org, project and pending upload whose object is in storage."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        org = await make_org(db, owner)
        project_id = await make_project(db, org.id, owner.id)
        ctx = await tenant_context(db, owner.id, org.id)
        out = await service.create_uploads(
            db,
            ctx,
            project_id,
            CreateUploadsIn.model_validate({"files": [intent("race.pdf", len(PDF_BYTES))]}),
        )
        ticket = out.uploads[0]
        assert (
            await put_to_storage(ticket.upload.model_dump(mode="json"), PDF_BYTES)
        ).status_code == 200
    try:
        yield org.id, owner.id, ticket.file_id
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(ProjectFile).where(ProjectFile.organization_id == org.id))
            await db.execute(
                delete(ProjectTeamMember).where(ProjectTeamMember.organization_id == org.id)
            )
            await db.execute(delete(Project).where(Project.organization_id == org.id))
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()


async def test_concurrent_completes_mark_ready_once(
    test_engine: AsyncEngine,
    committed_pending_upload: tuple[UUID, UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The row lock serializes completes: both succeed with the same file, and the post-upload
    hook (S1-013 queues previews there) runs exactly once."""
    org_id, owner_id, file_id = committed_pending_upload
    calls: list[UUID] = []
    real_hook = service_media.after_upload_committed

    async def counting_hook(db: AsyncSession, ctx: Any, fid: UUID) -> None:
        calls.append(fid)
        await real_hook(db, ctx, fid)

    monkeypatch.setattr(service_media, "after_upload_committed", counting_hook)

    async def complete() -> Any:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, owner_id, org_id)
            await db.commit()
            return await service.complete_upload(db, ctx, file_id)

    first, second = await asyncio.gather(complete(), complete())
    assert first == second
    assert calls == [file_id]
    async with AsyncSession(test_engine) as db:
        ready = await db.scalar(
            select(func.count()).where(ProjectFile.id == file_id, ProjectFile.status == "ready")
        )
    assert ready == 1


async def test_storage_outage_on_complete_is_503(
    org_a: FilesOrg, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A storage outage is an error response in the envelope (503), and the file stays pending."""
    (ticket,) = await _intents(org_a, intent("plans.pdf", len(PDF_BYTES)))

    async def broken(key: str) -> None:
        raise storage.StorageUnavailableError

    monkeypatch.setattr(storage, "head_object", broken)
    response = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "storage_unavailable"
    assert await _listed_ids(org_a) == []
