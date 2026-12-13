"""S1-013: thumbnails (job), viewer links and the photo gallery against real MinIO."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import Settings
from app.core.jobs import JobQueue
from app.core.permissions import Role
from app.modules.files import service_media
from app.modules.files.models import FileFolder, ProjectFile
from tests.factories import add_member, make_user
from tests.files.helpers import PDF_BYTES, FilesOrg, make_project, make_ready_file, upload_file
from tests.files.media_helpers import (
    CONTENT_TYPES,
    NOW,
    add_photos,
    fetch,
    fetch_image,
    ids,
    image_bytes,
)
from tests.helpers.auth import signed_in_client
from tests.leads.activity.kit import set_timezone


async def _row(db: AsyncSession, file_id: str | UUID) -> ProjectFile:
    await db.rollback()  # see what the request committed
    stmt = select(ProjectFile).where(ProjectFile.id == UUID(str(file_id)))
    return (await db.execute(stmt)).scalar_one()


# --- AC1: thumbnails ---------------------------------------------------------------------------


@pytest.mark.parametrize("ext", ["jpg", "png", "webp", "heic"])
async def test_jpeg_png_webp_heic_get_thumbnails(
    db_session: AsyncSession, org_a: FilesOrg, ext: str
) -> None:
    """AC1: the confirmed upload comes back with a ready thumbnail (a small JPEG)."""
    out = await upload_file(
        org_a.client,
        org_a.project_id,
        f"site.{ext}",
        image_bytes(ext, (1200, 800)),
        CONTENT_TYPES[ext],
    )
    assert out["media"]["status"] == "ready"
    image = await fetch_image(out["media"]["thumbnail_url"])
    assert max(image.size) == 400
    listed = (await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")).json()
    assert listed["items"][0]["media"]["thumbnail_url"]
    row = await _row(db_session, out["id"])
    assert row.thumb_key
    assert row.preview_key
    assert row.photo_date is not None


async def test_pending_until_the_job_runs(
    monkeypatch: pytest.MonkeyPatch, db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """AC1: until the job is done the file is listed and usable, with no thumbnail."""

    async def queued(self: JobQueue, name: str, payload: Any) -> None:
        return None

    monkeypatch.setattr(JobQueue, "enqueue", queued)
    out = await upload_file(org_a.client, org_a.project_id, "wait.jpg", image_bytes())
    assert out["media"] == {"status": "pending", "thumbnail_url": None, "photo_date": None}
    link = await org_a.client.get(f"/api/v1/files/{out['id']}/download-link")
    assert link.status_code == 200
    view = (await org_a.client.get(f"/api/v1/files/{out['id']}/view")).json()
    assert view["preview_url"]  # a JPEG original is shown as it is meanwhile
    # the job runs later (queue delivery), idempotently
    for _ in range(2):
        await service_media.process_media(
            db_session, organization_id=org_a.organization_id, file_id=UUID(out["id"])
        )
    assert (await _row(db_session, out["id"])).media_status == "ready"


async def test_corrupt_image_marks_failed_file_still_listed(
    db_session: AsyncSession, org_a: FilesOrg
) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "broken.jpg", b"definitely not a jpeg")
    assert out["media"]["status"] == "failed"
    assert out["media"]["thumbnail_url"] is None
    listed = (await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")).json()
    assert ids(listed["items"]) == [out["id"]]
    assert (await org_a.client.get(f"/api/v1/files/{out['id']}/download-link")).status_code == 200
    assert (await _row(db_session, out["id"])).media_attempts == 1


async def test_storage_error_retries_then_fails(
    monkeypatch: pytest.MonkeyPatch, db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """Storage errors are raised (the queue retries); the third attempt marks it failed."""

    async def down(key: str, *, max_bytes: int) -> Any:
        raise storage.StorageUnavailableError

    monkeypatch.setattr(storage, "download_to_temp", down)
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.jpg")
    organization_id = org_a.organization_id
    for _ in range(2):
        with pytest.raises(storage.StorageUnavailableError):
            await service_media.process_media(
                db_session, organization_id=organization_id, file_id=row.id
            )
        assert (await _row(db_session, row.id)).media_status == "none"
    await service_media.process_media(db_session, organization_id=organization_id, file_id=row.id)
    after = await _row(db_session, row.id)
    assert (after.media_status, after.media_attempts) == ("failed", 3)


async def test_enqueue_failure_marks_failed(
    monkeypatch: pytest.MonkeyPatch, org_a: FilesOrg
) -> None:
    async def broken(self: JobQueue, name: str, payload: Any) -> None:
        raise RuntimeError("queue down")

    monkeypatch.setattr(JobQueue, "enqueue", broken)
    out = await upload_file(org_a.client, org_a.project_id, "ok.jpg", image_bytes())
    assert out["media"]["status"] == "failed"
    listed = (await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")).json()
    assert ids(listed["items"]) == [out["id"]]


async def test_non_image_no_job(monkeypatch: pytest.MonkeyPatch, org_a: FilesOrg) -> None:
    calls: list[str] = []

    async def spy(self: JobQueue, name: str, payload: Any) -> None:
        calls.append(name)

    monkeypatch.setattr(JobQueue, "enqueue", spy)
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    assert calls == []
    assert out["media"]["status"] == "none"


async def test_job_skips_removed_and_non_images(db_session: AsyncSession, org_a: FilesOrg) -> None:
    pdf = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="a.pdf")
    gone = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="b.jpg")
    wanted = (pdf.id, gone.id)
    gone.deleted_at = datetime.now(UTC)
    await db_session.commit()
    organization_id = org_a.organization_id
    for file_id in wanted:
        await service_media.process_media(
            db_session, organization_id=organization_id, file_id=file_id
        )
        assert (await _row(db_session, file_id)).media_attempts == 0


async def test_oversized_image_is_failed_without_download(
    monkeypatch: pytest.MonkeyPatch, db_session: AsyncSession, org_a: FilesOrg
) -> None:
    async def never(key: str, *, max_bytes: int) -> Any:
        raise AssertionError("must not download")

    monkeypatch.setattr(storage, "download_to_temp", never)
    row = await make_ready_file(
        db_session, org_a.ctx, org_a.project_id, name="huge.jpg", size_bytes=41 * 1024 * 1024
    )
    await service_media.process_media(
        db_session, organization_id=org_a.organization_id, file_id=row.id
    )
    assert (await _row(db_session, row.id)).media_status == "failed"


# --- AC3: view links ---------------------------------------------------------------------------


async def test_view_links_image_pdf_other(db_session: AsyncSession, org_a: FilesOrg) -> None:
    c = org_a.client
    photo = await upload_file(c, org_a.project_id, "site.png", image_bytes("png"))
    view = (await c.get(f"/api/v1/files/{photo['id']}/view")).json()
    assert view["file"]["id"] == photo["id"]
    assert view["pdf_url"] is None
    assert (await fetch_image(view["preview_url"])).size[0] <= 2048
    assert "preview.jpg" in urlsplit(view["preview_url"]).path
    assert int(parse_qs(urlsplit(view["preview_url"]).query)["X-Amz-Expires"][0]) <= 300
    disposition = parse_qs(urlsplit(view["download_url"]).query)["response-content-disposition"]
    assert disposition[0].startswith("attachment")

    pdf = await upload_file(c, org_a.project_id, "plans.pdf", PDF_BYTES)
    view = (await c.get(f"/api/v1/files/{pdf['id']}/view")).json()
    query = parse_qs(urlsplit(view["pdf_url"]).query)
    assert query["response-content-type"] == ["application/pdf"]
    assert query["response-content-disposition"][0].startswith("inline")
    assert view["preview_url"] is None
    fetched = await fetch(view["pdf_url"])
    assert fetched.status_code == 200
    assert fetched.content == PDF_BYTES

    heic = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.heic")
    view = (await c.get(f"/api/v1/files/{heic.id}/view")).json()
    assert view["preview_url"] is None
    assert view["pdf_url"] is None
    assert view["download_url"]

    other = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.zip")
    view = (await c.get(f"/api/v1/files/{other.id}/view")).json()
    assert view["preview_url"] is None
    assert view["pdf_url"] is None
    assert view["download_url"]


async def test_view_of_removed_or_unknown_file_404(org_a: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "gone.jpg", image_bytes())
    assert (await org_a.client.delete(f"/api/v1/files/{out['id']}")).status_code == 204
    for file_id in (out["id"], uuid4()):
        assert (await org_a.client.get(f"/api/v1/files/{file_id}/view")).status_code == 404


# --- AC4, AC5: gallery -------------------------------------------------------------------------


async def test_photos_grouped_newest_first(db_session: AsyncSession, org_a: FilesOrg) -> None:
    """AC4, AC2: grouped by the day taken (else the org-local upload day), newest day first."""
    await set_timezone(db_session, org_a.organization_id, "America/Los_Angeles")
    await db_session.commit()
    taken = await add_photos(
        db_session, org_a, 2, start=NOW, photo_date=date(2026, 6, 1), name="taken"
    )
    # 02:00 UTC on Jun 12 is still Jun 11 in Los Angeles
    late = await add_photos(
        db_session, org_a, 1, start=datetime(2026, 6, 12, 2, 0, tzinfo=UTC), name="late"
    )
    pdf = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="not-a-photo.pdf")
    removed = (await add_photos(db_session, org_a, 1, start=NOW, name="gone"))[0]
    removed.deleted_at = datetime.now(UTC)
    await db_session.commit()

    response = await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/photos")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["next_cursor"] is None
    assert [i["group_date"] for i in body["items"]] == ["2026-06-11", "2026-06-01", "2026-06-01"]
    assert ids(body["items"]) == [str(late[0].id), str(taken[1].id), str(taken[0].id)]
    assert all(i["id"] == i["file"]["id"] for i in body["items"])
    assert str(pdf.id) not in ids(body["items"])
    assert str(removed.id) not in ids(body["items"])


async def test_folder_filter(db_session: AsyncSession, org_a: FilesOrg) -> None:
    folder_id = uuid4()
    db_session.add(
        FileFolder(
            id=folder_id,
            organization_id=org_a.organization_id,
            project_id=org_a.project_id,
            parent_id=None,
            path_ids=[folder_id],
            depth=1,
            name="Progress",
        )
    )
    await db_session.commit()
    inside = await add_photos(db_session, org_a, 2, start=NOW, folder_id=folder_id)
    await add_photos(db_session, org_a, 1, start=NOW, name="loose")
    url = f"/api/v1/projects/{org_a.project_id}/photos"
    body = (await org_a.client.get(url, params={"folder_id": str(folder_id)})).json()
    assert sorted(ids(body["items"])) == sorted(str(r.id) for r in inside)
    assert len((await org_a.client.get(url)).json()["items"]) == 3
    empty = (await org_a.client.get(url, params={"folder_id": str(uuid4())})).json()
    assert empty == {"items": [], "next_cursor": None}


async def test_photo_cursor_pagination_500(db_session: AsyncSession, org_a: FilesOrg) -> None:
    """AC5: 500 photos load in pages of 60 in a stable order with no duplicates or gaps."""
    rows = await add_photos(
        db_session, org_a, 500, start=NOW - timedelta(days=40), step=timedelta(hours=2)
    )
    url = f"/api/v1/projects/{org_a.project_id}/photos"
    seen: list[str] = []
    days: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 60}
        if cursor:
            params["cursor"] = cursor
        response = await org_a.client.get(url, params=params)
        assert response.status_code == 200, response.text
        body = response.json()
        pages += 1
        assert len(body["items"]) <= 60
        seen += ids(body["items"])
        days += [i["group_date"] for i in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert pages == 9
    assert len(seen) == 500 == len(set(seen))
    assert set(seen) == {str(r.id) for r in rows}
    assert days == sorted(days, reverse=True)
    expected = sorted(rows, key=lambda r: (r.uploaded_at, r.id), reverse=True)
    assert seen == [str(r.id) for r in expected]  # the day grows with the upload time here


@pytest.mark.parametrize(
    "cursor", ["!!", "e30", "W10", "WyJub3QtYS1kYXRlIiwieCIsInkiXQ", "W251bGwsbnVsbCxudWxsXQ"]
)
async def test_crafted_photo_cursor_is_422(org_a: FilesOrg, cursor: str) -> None:
    response = await org_a.client.get(
        f"/api/v1/projects/{org_a.project_id}/photos", params={"cursor": cursor}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_cursor"


async def test_thumbnail_link_ttl(org_a: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "t.jpg", image_bytes())
    body = (await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/photos")).json()
    url = body["items"][0]["file"]["media"]["thumbnail_url"]
    query = parse_qs(urlsplit(url).query)
    assert int(query["X-Amz-Expires"][0]) <= 900
    assert "X-Amz-Signature" in query
    assert body["items"][0]["id"] == out["id"]
    assert (await fetch(url)).status_code == 200
    # an unsigned address is never served
    assert (await fetch(url.split("?")[0])).status_code in (400, 403)


async def test_photo_group_date_uses_stored_taken_date(org_a: FilesOrg) -> None:
    out = await upload_file(
        org_a.client, org_a.project_id, "old.jpg", image_bytes(taken="2019:03:04 10:00:00")
    )
    assert out["media"]["photo_date"] == "2019-03-04"
    body = (await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/photos")).json()
    assert body["items"][0]["group_date"] == "2019-03-04"


# --- AC8: roles --------------------------------------------------------------------------------


async def _member(
    app: FastAPI, db: AsyncSession, settings: Settings, org: FilesOrg, role: Role
) -> Any:
    user = await make_user(db, settings, name=f"{role.value} person")
    await add_member(db, org.organization_id, user, role)
    return user.id, await signed_in_client(app, db, user.id, org_id=org.organization_id)


@pytest.mark.parametrize("role", [Role.PROJECT_MANAGER, Role.OFFICE])
async def test_builder_roles_see_photos(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "r.jpg", image_bytes())
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        listed = await client.get(f"/api/v1/projects/{org_a.project_id}/photos")
        assert ids(listed.json()["items"]) == [out["id"]]
        assert (await client.get(f"/api/v1/files/{out['id']}/view")).status_code == 200


async def test_field_only_on_team_projects(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg
) -> None:
    field_id, client = await _member(app, db_session, settings, org_a, Role.FIELD)
    team_project = await make_project(
        db_session, org_a.organization_id, org_a.owner_id, team=(field_id,)
    )
    other = (await add_photos(db_session, org_a, 1, start=NOW))[0]
    async with client:
        assert (await client.get(f"/api/v1/projects/{team_project}/photos")).status_code == 200
        for url in (
            f"/api/v1/projects/{org_a.project_id}/photos",
            f"/api/v1/files/{other.id}/view",
        ):
            response = await client.get(url)
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("role", [Role.CLIENT, Role.SUB])
async def test_client_and_sub_get_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings, org_a: FilesOrg, role: Role
) -> None:
    photo = (await add_photos(db_session, org_a, 1, start=NOW))[0]
    _, client = await _member(app, db_session, settings, org_a, role)
    async with client:
        for url in (
            f"/api/v1/projects/{org_a.project_id}/photos",
            f"/api/v1/files/{photo.id}/view",
        ):
            response = await client.get(url)
            assert response.status_code == 403, response.text
            assert response.json()["error"]["code"] == "permission_denied"
            assert "url" not in response.text


# --- AC9: tenancy ------------------------------------------------------------------------------


async def test_thumbnail_link_never_issued_cross_org(org_a: FilesOrg, org_b: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "secret.jpg", image_bytes())
    assert out["media"]["thumbnail_url"]
    mine = await upload_file(org_b.client, org_b.project_id, "mine.jpg", image_bytes())
    for response in (
        await org_b.client.get(f"/api/v1/files/{out['id']}/view"),
        await org_b.client.get(f"/api/v1/files/{out['id']}"),
        await org_b.client.get(f"/api/v1/projects/{org_a.project_id}/photos"),
    ):
        assert response.status_code == 404, response.text
        assert "X-Amz-Signature" not in response.text
        assert "secret.jpg" not in response.text
    own = (await org_b.client.get(f"/api/v1/projects/{org_b.project_id}/photos")).json()
    assert ids(own["items"]) == [mine["id"]]


async def test_job_filters_by_organization(
    db_session: AsyncSession, org_a: FilesOrg, org_b: FilesOrg
) -> None:
    """A job payload naming another organization's id does nothing."""
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.jpg")
    await service_media.process_media(
        db_session, organization_id=org_b.organization_id, file_id=row.id
    )
    assert (await _row(db_session, row.id)).media_attempts == 0


async def test_row_at_max_attempts_is_failed_without_download(
    monkeypatch: pytest.MonkeyPatch, db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """Earlier runs crashed or timed out (counted before the work): the redelivery gives up."""

    async def never(key: str, *, max_bytes: int) -> Any:
        pytest.fail("must not download")

    monkeypatch.setattr(storage, "download_to_temp", never)
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.jpg")
    row.media_attempts = 3
    await db_session.commit()
    await service_media.process_media(
        db_session, organization_id=org_a.organization_id, file_id=row.id
    )
    assert (await _row(db_session, row.id)).media_status == "failed"


async def test_unexpected_error_on_last_attempt_is_final(
    monkeypatch: pytest.MonkeyPatch, db_session: AsyncSession, org_a: FilesOrg
) -> None:
    async def boom(key: str, *, max_bytes: int) -> Any:
        raise RuntimeError("unexpected")

    monkeypatch.setattr(storage, "download_to_temp", boom)
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.jpg")
    organization_id = org_a.organization_id
    for _ in range(2):
        with pytest.raises(RuntimeError):
            await service_media.process_media(
                db_session, organization_id=organization_id, file_id=row.id
            )
        assert (await _row(db_session, row.id)).media_status == "none"
    await service_media.process_media(db_session, organization_id=organization_id, file_id=row.id)
    after = await _row(db_session, row.id)
    assert (after.media_status, after.media_attempts) == ("failed", 3)
