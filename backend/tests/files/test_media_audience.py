"""S1-013 AC7: photos for the client and sub portals follow the S1-012 sharing rule; thumbnails
and previews of unshared photos are never signed. Tests call the service directly (no portal
endpoint exists yet)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.files import service_media
from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.sharing import Audience
from tests.files.helpers import FilesOrg, make_project
from tests.files.media_helpers import NOW, add_photos

AUDIENCES = [Audience.CLIENT, Audience.SUB]


def _flag(audience: Audience) -> str:
    return "visible_to_client" if audience is Audience.CLIENT else "visible_to_subs"


async def _folder(
    db: AsyncSession, org: FilesOrg, name: str, parent: FileFolder | None = None, **flags: bool
) -> FileFolder:
    folder_id = uuid4()
    folder = FileFolder(
        id=folder_id,
        organization_id=org.organization_id,
        project_id=org.project_id,
        parent_id=parent.id if parent else None,
        path_ids=[*(parent.path_ids if parent else []), folder_id],
        depth=(parent.depth if parent else 0) + 1,
        name=name,
        **flags,
    )
    db.add(folder)
    await db.flush()
    return folder


async def _ready_photo(
    db: AsyncSession, org: FilesOrg, name: str, audience: Audience, **extra: object
) -> ProjectFile:
    """A shared image with derivatives (keys only; links are just signed)."""
    row = (await add_photos(db, org, 1, start=NOW, name=name))[0]
    row.media_status = "ready"
    row.thumb_key = f"org/{org.organization_id}/project/{org.project_id}/files/{row.id}/thumb.jpg"
    row.preview_key = row.thumb_key.replace("thumb", "preview")
    setattr(row, _flag(audience), True)
    for key, value in extra.items():
        setattr(row, key, value)
    await db.flush()
    return row


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_only_shared_photos_are_listed_and_signed(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    flag = _flag(audience)
    shared = await _ready_photo(db_session, org_a, "shared", audience)
    unshared = await _ready_photo(db_session, org_a, "unshared", audience, **{flag: False})
    off_folder = await _folder(db_session, org_a, "Off", **{flag: False})
    in_off_folder = await _ready_photo(
        db_session, org_a, "inoff", audience, folder_id=off_folder.id
    )
    on_folder = await _folder(db_session, org_a, "On", **{flag: True})
    in_on_folder = await _ready_photo(db_session, org_a, "inon", audience, folder_id=on_folder.id)
    removed = await _ready_photo(
        db_session, org_a, "removed", audience, deleted_at=datetime.now(UTC)
    )
    other_project = await _ready_photo(db_session, org_a, "other", audience)
    other_project.project_id = await make_project(db_session, org_a.organization_id, org_a.owner_id)
    await db_session.commit()

    page = await service_media.list_photos_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, audience=audience
    )
    got = {item.id for item in page.items}
    assert got == {shared.id, in_on_folder.id}
    assert all(item.file.media.thumbnail_url is not None for item in page.items)
    dump = page.model_dump_json()
    for row in (unshared, in_off_folder, removed, other_project):
        assert str(row.id) not in dump
        assert row.thumb_key is not None
        assert row.thumb_key not in dump

    only_on = await service_media.list_photos_for_audience(
        db_session,
        org_a.ctx,
        project_id=org_a.project_id,
        audience=audience,
        folder_id=on_folder.id,
    )
    assert [i.id for i in only_on.items] == [in_on_folder.id]


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_view_links_for_audience_404_unless_shared(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    flag = _flag(audience)
    shared = await _ready_photo(db_session, org_a, "shared", audience)
    unshared = await _ready_photo(db_session, org_a, "unshared", audience, **{flag: False})
    off_folder = await _folder(db_session, org_a, "Off", **{flag: False})
    filed = await _ready_photo(db_session, org_a, "filed", audience, folder_id=off_folder.id)
    removed = await _ready_photo(
        db_session, org_a, "removed", audience, deleted_at=datetime.now(UTC)
    )
    await db_session.commit()

    view = await service_media.get_view_links_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, file_id=shared.id, audience=audience
    )
    assert view.preview_url
    assert view.download_url
    for row in (unshared, filed, removed):
        with pytest.raises(NotFoundError):
            await service_media.get_view_links_for_audience(
                db_session,
                org_a.ctx,
                project_id=org_a.project_id,
                file_id=row.id,
                audience=audience,
            )
    with pytest.raises(NotFoundError):  # wrong project id
        await service_media.get_view_links_for_audience(
            db_session, org_a.ctx, project_id=uuid4(), file_id=shared.id, audience=audience
        )


async def test_audience_never_sees_another_organizations_photos(
    db_session: AsyncSession, org_a: FilesOrg, org_b: FilesOrg
) -> None:
    mine = await _ready_photo(db_session, org_a, "mine", Audience.CLIENT)
    await db_session.commit()
    page = await service_media.list_photos_for_audience(
        db_session, org_b.ctx, project_id=org_a.project_id, audience=Audience.CLIENT
    )
    assert page.items == []
    with pytest.raises(NotFoundError):
        await service_media.get_view_links_for_audience(
            db_session,
            org_b.ctx,
            project_id=org_a.project_id,
            file_id=mine.id,
            audience=Audience.CLIENT,
        )
