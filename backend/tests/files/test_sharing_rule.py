"""S1-012 AC6: the sharing rule. A file is visible to an audience only if its own flag and every
folder above it have that audience's flag on. The pure `is_visible` and the SQL predicate
`visible_to_audience` (and `folder_visible_to_audience`) agree on every combination."""

import itertools
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.sharing import (
    Audience,
    folder_visible_to_audience,
    is_visible,
    visible_to_audience,
)
from tests.files.helpers import FilesOrg, make_project, make_ready_file

AUDIENCES = [Audience.CLIENT, Audience.SUB]


def test_is_visible_truth_table() -> None:
    # unfiled: only the file's own flag
    assert is_visible(True, []) is True
    assert is_visible(False, []) is False
    # one to three folders above: every flag must be on
    for depth in (1, 2, 3):
        for flags in itertools.product([False, True], repeat=depth):
            assert is_visible(True, flags) is all(flags)
            assert is_visible(False, flags) is False


async def _chain(
    db: AsyncSession, org: FilesOrg, flags: Sequence[bool], subs: Sequence[bool], label: str
) -> list[FileFolder]:
    """A folder chain (one folder per flag) with the given client and subs flags."""
    folders: list[FileFolder] = []
    parent: FileFolder | None = None
    for level, (client_flag, subs_flag) in enumerate(zip(flags, subs, strict=True), start=1):
        folder_id = uuid4()
        folder = FileFolder(
            id=folder_id,
            organization_id=org.organization_id,
            project_id=org.project_id,
            parent_id=parent.id if parent else None,
            path_ids=[*(parent.path_ids if parent else []), folder_id],
            depth=level,
            name=f"{label}-{level}",
            visible_to_client=client_flag,
            visible_to_subs=subs_flag,
        )
        db.add(folder)
        await db.flush()
        folders.append(folder)
        parent = folder
    return folders


async def test_sql_predicate_matches_the_pure_rule(
    db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """Every flag combination for a file at depth 0 to 3 (2^(d+1) each, 30 in all), client and
    subs flags independent (subs are the opposite of client), against both audiences."""
    expected: dict[Audience, set[UUID]] = {Audience.CLIENT: set(), Audience.SUB: set()}
    all_ids: set[UUID] = set()
    case = 0
    for depth in range(4):
        for client_flags in itertools.product([False, True], repeat=depth + 1):
            file_client, *folder_client = client_flags
            file_subs = not file_client
            folder_subs = [not flag for flag in folder_client]
            case += 1
            folders = await _chain(db_session, org_a, folder_client, folder_subs, f"c{case}")
            row = await make_ready_file(
                db_session, org_a.ctx, org_a.project_id, name=f"f{case}.pdf"
            )
            row.folder_id = folders[-1].id if folders else None
            row.visible_to_client = file_client
            row.visible_to_subs = file_subs
            await db_session.flush()
            all_ids.add(row.id)
            if is_visible(file_client, folder_client):
                expected[Audience.CLIENT].add(row.id)
            if is_visible(file_subs, folder_subs):
                expected[Audience.SUB].add(row.id)
    assert case == 30
    for audience in AUDIENCES:
        found = set(
            (
                await db_session.scalars(
                    select(ProjectFile.id).where(
                        ProjectFile.id.in_(all_ids), visible_to_audience(audience)
                    )
                )
            ).all()
        )
        assert found == expected[audience], audience
    # sanity: the sets are non-trivial and differ, so the test can fail
    assert expected[Audience.CLIENT]
    assert expected[Audience.SUB]
    assert expected[Audience.CLIENT] != expected[Audience.SUB]


async def test_folder_predicate_matches_the_rule(db_session: AsyncSession, org_a: FilesOrg) -> None:
    """A folder is visible when it and every folder above it are on."""
    wanted: dict[UUID, bool] = {}
    for case, flags in enumerate(itertools.product([False, True], repeat=3)):
        folders = await _chain(db_session, org_a, flags, [True] * 3, f"fp{case}")
        for level, folder in enumerate(folders, start=1):
            wanted[folder.id] = all(flags[:level])
    visible = set(
        (
            await db_session.scalars(
                select(FileFolder.id).where(
                    FileFolder.id.in_(wanted), folder_visible_to_audience(Audience.CLIENT)
                )
            )
        ).all()
    )
    assert visible == {folder_id for folder_id, ok in wanted.items() if ok}
    # subs are all on in this setup: everything is visible to subs
    subs_visible = set(
        (
            await db_session.scalars(
                select(FileFolder.id).where(
                    FileFolder.id.in_(wanted), folder_visible_to_audience(Audience.SUB)
                )
            )
        ).all()
    )
    assert subs_visible == set(wanted)


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_turning_a_folder_off_hides_its_files_without_changing_their_flags(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    [top, mid] = await _chain(db_session, org_a, [True, True], [True, True], "t")
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="deep.pdf")
    row.folder_id = mid.id
    row.visible_to_client = True
    row.visible_to_subs = True
    await db_session.flush()

    async def visible() -> bool:
        found = await db_session.scalar(
            select(ProjectFile.id).where(ProjectFile.id == row.id, visible_to_audience(audience))
        )
        return found is not None

    assert await visible()
    if audience is Audience.CLIENT:
        top.visible_to_client = False
    else:
        top.visible_to_subs = False
    await db_session.flush()
    assert not await visible()
    await db_session.refresh(row)
    assert row.visible_to_client is True
    assert row.visible_to_subs is True  # the file's own flags were not touched
    # the other audience is unaffected
    other = Audience.SUB if audience is Audience.CLIENT else Audience.CLIENT
    still = await db_session.scalar(
        select(ProjectFile.id).where(ProjectFile.id == row.id, visible_to_audience(other))
    )
    assert still == row.id


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_removed_ancestor_hides_files(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    [top, mid] = await _chain(db_session, org_a, [True, True], [True, True], "r")
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.pdf")
    row.folder_id = mid.id
    row.visible_to_client = row.visible_to_subs = True
    top.deleted_at = datetime.now(UTC)
    await db_session.flush()
    found = await db_session.scalar(
        select(ProjectFile.id).where(ProjectFile.id == row.id, visible_to_audience(audience))
    )
    assert found is None


async def test_independent_client_and_subs_flags_on_a_chain(
    db_session: AsyncSession, org_a: FilesOrg
) -> None:
    """Review A5: client and subs flags vary independently (file plus two folders, 64 cases), so
    each audience is judged on its own flags only."""
    expected: dict[Audience, set[UUID]] = {Audience.CLIENT: set(), Audience.SUB: set()}
    all_ids: set[UUID] = set()
    for case, (client_flags, subs_flags) in enumerate(
        itertools.product(
            itertools.product([False, True], repeat=3), itertools.product([False, True], repeat=3)
        )
    ):
        folders = await _chain(db_session, org_a, client_flags[1:], subs_flags[1:], f"i{case}")
        row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name=f"i{case}.pdf")
        row.folder_id = folders[-1].id
        row.visible_to_client = client_flags[0]
        row.visible_to_subs = subs_flags[0]
        await db_session.flush()
        all_ids.add(row.id)
        if is_visible(client_flags[0], client_flags[1:]):
            expected[Audience.CLIENT].add(row.id)
        if is_visible(subs_flags[0], subs_flags[1:]):
            expected[Audience.SUB].add(row.id)
    for audience in AUDIENCES:
        found = set(
            (
                await db_session.scalars(
                    select(ProjectFile.id).where(
                        ProjectFile.id.in_(all_ids), visible_to_audience(audience)
                    )
                )
            ).all()
        )
        assert found == expected[audience], audience


@pytest.mark.parametrize("audience", AUDIENCES)
async def test_file_in_a_folder_of_another_project_is_hidden(
    db_session: AsyncSession, org_a: FilesOrg, audience: Audience
) -> None:
    """Review A2: the rule fails closed if the folder is not the file's own project's folder."""
    other_project = await make_project(
        db_session, org_a.organization_id, org_a.owner_id, name="Elsewhere"
    )
    folder_id = uuid4()
    foreign = FileFolder(
        id=folder_id,
        organization_id=org_a.organization_id,
        project_id=other_project,
        parent_id=None,
        path_ids=[folder_id],
        depth=1,
        name="Foreign",
        visible_to_client=True,
        visible_to_subs=True,
    )
    db_session.add(foreign)
    await db_session.flush()
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="x.pdf")
    row.folder_id = folder_id
    row.visible_to_client = row.visible_to_subs = True
    await db_session.flush()
    found = await db_session.scalar(
        select(ProjectFile.id).where(ProjectFile.id == row.id, visible_to_audience(audience))
    )
    assert found is None
