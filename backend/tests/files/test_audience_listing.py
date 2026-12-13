"""S1-012 AC8: the files service lists, and issues download links for, only the files shared with
an audience. Tests call the service directly (no client or sub endpoint exists yet)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.sharing import (
    Audience,
    get_download_link_for_audience,
    list_files_for_audience,
)
from tests.files.helpers import FilesOrg, make_project, make_ready_file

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


async def _file(
    db: AsyncSession,
    org: FilesOrg,
    name: str,
    audience: Audience,
    *,
    on: bool = True,
    **extra: object,
) -> ProjectFile:
    status = str(extra.pop("status", "ready"))
    row = await make_ready_file(db, org.ctx, org.project_id, name=name, status=status)
    setattr(row, _flag(audience), on)
    for key, value in extra.items():
        setattr(row, key, value)
    await db.flush()
    return row


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_only_shared_files_are_listed(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    flag = _flag(audience)
    on_folder = await _folder(db_session, org_a, "On", **{flag: True})
    off_folder = await _folder(db_session, org_a, "Off", **{flag: False})
    child_of_off = await _folder(db_session, org_a, "ChildOfOff", off_folder, **{flag: True})
    removed_folder = await _folder(db_session, org_a, "Removed", **{flag: True})
    removed_folder.deleted_at = datetime.now(UTC)

    visible_unfiled = await _file(db_session, org_a, "unfiled.pdf", audience)
    visible_in_folder = await _file(
        db_session, org_a, "in-on.pdf", audience, folder_id=on_folder.id
    )
    await _file(db_session, org_a, "flag-off.pdf", audience, on=False)
    await _file(db_session, org_a, "flag-off-in-on.pdf", audience, on=False, folder_id=on_folder.id)
    await _file(db_session, org_a, "folder-off.pdf", audience, folder_id=off_folder.id)
    await _file(db_session, org_a, "child-of-off.pdf", audience, folder_id=child_of_off.id)
    await _file(db_session, org_a, "in-removed-folder.pdf", audience, folder_id=removed_folder.id)
    await _file(db_session, org_a, "removed.pdf", audience, deleted_at=datetime.now(UTC))
    await _file(db_session, org_a, "pending.pdf", audience, status="pending")
    # the other audience's flag alone shares nothing with this one
    other = Audience.SUB if audience is Audience.CLIENT else Audience.CLIENT
    await _file(db_session, org_a, "other-audience.pdf", other)

    listed = await list_files_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, audience=audience
    )
    assert {f.name for f in listed} == {"unfiled.pdf", "in-on.pdf"}
    assert {f.id for f in listed} == {visible_unfiled.id, visible_in_folder.id}

    narrowed = await list_files_for_audience(
        db_session,
        org_a.ctx,
        project_id=org_a.project_id,
        audience=audience,
        folder_id=on_folder.id,
    )
    assert [f.id for f in narrowed] == [visible_in_folder.id]
    off = await list_files_for_audience(
        db_session,
        org_a.ctx,
        project_id=org_a.project_id,
        audience=audience,
        folder_id=off_folder.id,
    )
    assert off == []


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_download_link_only_for_shared_files(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    flag = _flag(audience)
    on_folder = await _folder(db_session, org_a, "On", **{flag: True})
    off_folder = await _folder(db_session, org_a, "Off", **{flag: False})
    removed_folder = await _folder(db_session, org_a, "Gone", **{flag: True})
    removed_folder.deleted_at = datetime.now(UTC)
    shared = await _file(db_session, org_a, "ok.pdf", audience, folder_id=on_folder.id)
    blocked = [
        await _file(db_session, org_a, "flag-off.pdf", audience, on=False),
        await _file(db_session, org_a, "folder-off.pdf", audience, folder_id=off_folder.id),
        await _file(db_session, org_a, "in-removed.pdf", audience, folder_id=removed_folder.id),
        await _file(db_session, org_a, "removed.pdf", audience, deleted_at=datetime.now(UTC)),
        await _file(db_session, org_a, "pending.pdf", audience, status="pending"),
    ]
    link = await get_download_link_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, file_id=shared.id, audience=audience
    )
    assert link.url.startswith("http")
    assert "ok.pdf" in link.url
    for row in [*blocked, None]:
        with pytest.raises(NotFoundError):
            await get_download_link_for_audience(
                db_session,
                org_a.ctx,
                project_id=org_a.project_id,
                file_id=row.id if row else uuid4(),
                audience=audience,
            )


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_other_projects_and_organizations_are_excluded(
    db_session: AsyncSession, org_a: FilesOrg, org_b: FilesOrg, audience: Audience
) -> None:
    mine = await _file(db_session, org_a, "mine.pdf", audience)
    theirs = await _file(db_session, org_b, "theirs.pdf", audience)
    other_project = await make_project(
        db_session, org_a.organization_id, org_a.owner_id, name="Other"
    )
    elsewhere = await make_ready_file(db_session, org_a.ctx, other_project, name="elsewhere.pdf")
    setattr(elsewhere, _flag(audience), True)
    await db_session.flush()

    listed = await list_files_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, audience=audience
    )
    assert [f.id for f in listed] == [mine.id]
    # org A's ctx never lists org B's project, nor links B's file
    cross = await list_files_for_audience(
        db_session, org_a.ctx, project_id=org_b.project_id, audience=audience
    )
    assert cross == []
    with pytest.raises(NotFoundError):
        await get_download_link_for_audience(
            db_session, org_a.ctx, project_id=org_b.project_id, file_id=theirs.id, audience=audience
        )
    # review A1: a shared file of another project of the same org is a 404 for this project
    with pytest.raises(NotFoundError):
        await get_download_link_for_audience(
            db_session,
            org_a.ctx,
            project_id=org_a.project_id,
            file_id=elsewhere.id,
            audience=audience,
        )
    link = await get_download_link_for_audience(
        db_session, org_a.ctx, project_id=other_project, file_id=elsewhere.id, audience=audience
    )
    assert "elsewhere.pdf" in link.url
    # a file of another project of the same org is listed only for its own project
    other_listed = await list_files_for_audience(
        db_session, org_a.ctx, project_id=other_project, audience=audience
    )
    assert [f.id for f in other_listed] == [elsewhere.id]


async def test_listing_carries_only_file_fields(db_session: AsyncSession, org_a: FilesOrg) -> None:
    await _file(db_session, org_a, "a.pdf", Audience.CLIENT)
    [item] = await list_files_for_audience(
        db_session, org_a.ctx, project_id=org_a.project_id, audience=Audience.CLIENT
    )
    keys = set(item.model_dump())
    assert keys == {
        "id",
        "project_id",
        "folder_id",
        "name",
        "extension",
        "kind",
        "mime_type",
        "size_bytes",
        "uploaded_by",
        "uploaded_at",
        "visible_to_client",
        "visible_to_subs",
        "media",
    }
