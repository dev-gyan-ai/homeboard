"""S1-012 under concurrency: the default folders are created once when two requests open the
Files tab at the same moment, sibling names stay unique, and removing a folder races safely
against creating a sub-folder in it or moving a file into it.

These tests commit for real (outside the per-test rollback) and clean up after themselves."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.files import service_folders
from app.modules.files.models import FileFolder, ProjectFile
from app.modules.files.schemas_folders import FolderCreate
from app.modules.files.service_folders import FolderNameTakenError, FolderNotEmptyError
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects.models import Project, ProjectNumberSequence
from tests.factories import make_org, make_user, tenant_context
from tests.files.helpers import make_project, make_ready_file


@dataclass
class Committed:
    organization_id: UUID
    user_id: UUID
    project_id: UUID


@pytest.fixture
async def committed(test_engine: AsyncEngine, test_settings: Settings) -> AsyncIterator[Committed]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        owner = await make_user(db, test_settings)
        org = await make_org(db, owner)
        project_id = await make_project(db, org.id, owner.id)
    try:
        yield Committed(org.id, owner.id, project_id)
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(delete(ProjectFile).where(ProjectFile.organization_id == org.id))
            for depth in (3, 2, 1):
                await db.execute(
                    delete(FileFolder).where(
                        FileFolder.organization_id == org.id, FileFolder.depth == depth
                    )
                )
            await db.execute(delete(Project).where(Project.organization_id == org.id))
            await db.execute(
                delete(ProjectNumberSequence).where(ProjectNumberSequence.organization_id == org.id)
            )
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()


async def _ctx(engine: AsyncEngine, world: Committed) -> TenantContext:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        return await tenant_context(db, world.user_id, world.organization_id)


async def test_defaults_concurrent(test_engine: AsyncEngine, committed: Committed) -> None:
    ctx = await _ctx(test_engine, committed)

    async def open_tab() -> int:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            return len(await service_folders.list_folders(db, ctx, committed.project_id))

    results = await asyncio.gather(*(open_tab() for _ in range(4)))
    assert results == [4, 4, 4, 4]
    async with AsyncSession(test_engine) as db:
        count = await db.scalar(
            select(func.count())
            .select_from(FileFolder)
            .where(FileFolder.project_id == committed.project_id)
        )
    assert count == 4


async def test_concurrent_same_name_creates_one_folder(
    test_engine: AsyncEngine, committed: Committed
) -> None:
    ctx = await _ctx(test_engine, committed)

    async def create(name: str) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service_folders.create_folder(
                    db, ctx, committed.project_id, FolderCreate(name=name)
                )
            except FolderNameTakenError:
                return "taken"
            return "ok"

    results = await asyncio.gather(create("Survey"), create("SURVEY"))
    assert sorted(results) == ["ok", "taken"]


async def test_remove_parent_races_create_child(
    test_engine: AsyncEngine, committed: Committed
) -> None:
    """Either the child is created and the remove is refused, or the remove wins and the create
    is a 404: never a live child under a removed folder."""
    ctx = await _ctx(test_engine, committed)
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        parent = await service_folders.create_folder(
            db, ctx, committed.project_id, FolderCreate(name="Parent")
        )

    async def remove() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service_folders.remove_folder(db, ctx, parent.id)
            except FolderNotEmptyError:
                return "refused"
            return "removed"

    async def add_child() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service_folders.create_folder(
                    db, ctx, committed.project_id, FolderCreate(name="Child", parent_id=parent.id)
                )
            except NotFoundError:
                return "not_found"
            return "created"

    results = await asyncio.gather(remove(), add_child())
    assert results in (["removed", "not_found"], ["refused", "created"])
    parent_row = aliased(FileFolder)
    async with AsyncSession(test_engine) as db:
        live_child_under_removed = await db.scalar(
            select(func.count())
            .select_from(FileFolder)
            .join(parent_row, FileFolder.parent_id == parent_row.id)
            .where(
                FileFolder.project_id == committed.project_id,
                FileFolder.deleted_at.is_(None),
                parent_row.deleted_at.is_not(None),
            )
        )
    assert live_child_under_removed == 0


async def test_remove_folder_races_move_into_it(
    test_engine: AsyncEngine, committed: Committed
) -> None:
    """Either the file lands in the folder and the remove is refused, or the folder is removed
    and the move is a 404: a file never sits in a removed folder."""
    ctx = await _ctx(test_engine, committed)
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        folder = await service_folders.create_folder(
            db, ctx, committed.project_id, FolderCreate(name="Target")
        )
        file_id = (await make_ready_file(db, ctx, committed.project_id, name="a.pdf")).id

    async def remove() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service_folders.remove_folder(db, ctx, folder.id)
            except FolderNotEmptyError:
                return "refused"
            return "removed"

    async def move_in() -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            try:
                await service_folders.move_file(db, ctx, file_id, folder.id)
            except NotFoundError:
                return "not_found"
            return "moved"

    results = await asyncio.gather(remove(), move_in())
    assert results in (["removed", "not_found"], ["refused", "moved"])
    async with AsyncSession(test_engine) as db:
        row = await db.get(ProjectFile, file_id)
        gone = await db.get(FileFolder, folder.id)
    assert row is not None
    assert gone is not None
    if gone.deleted_at is not None:
        assert row.folder_id is None
