"""S1-011 AC10 (files service interface for other modules) and AC13 (storage use)."""

from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.modules.files import service
from app.modules.files.types import FileKind
from tests.files.helpers import PDF_BYTES, FilesOrg, make_project, make_ready_file, upload_file


async def test_get_file(org_a: FilesOrg, db_session: AsyncSession) -> None:
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="plan.pdf")
    out = await service.get_file(db_session, org_a.ctx, row.id)
    assert out.id == row.id
    assert out.name == "plan.pdf"
    assert out.kind is FileKind.DOCUMENT
    assert out.uploaded_by.id == org_a.owner_id
    with pytest.raises(NotFoundError):
        await service.get_file(db_session, org_a.ctx, UUID(int=1))


async def test_get_files_keeps_order_and_skips_invisible(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    first = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="1.pdf")
    second = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="2.jpg")
    other_project = await make_project(db_session, org_a.organization_id, org_a.owner_id)
    third = await make_ready_file(db_session, org_a.ctx, other_project, name="3.zip")
    pending = await make_ready_file(
        db_session, org_a.ctx, org_a.project_id, name="p.pdf", status="pending"
    )
    foreign = await make_ready_file(db_session, org_b.ctx, org_b.project_id, name="b.pdf")

    outs = await service.get_files(
        db_session,
        org_a.ctx,
        [third.id, foreign.id, first.id, pending.id, UUID(int=7), second.id, first.id],
    )
    assert [o.id for o in outs] == [third.id, first.id, second.id]
    assert await service.get_files(db_session, org_a.ctx, []) == []
    with pytest.raises(BusinessRuleError):
        await service.get_files(db_session, org_a.ctx, [UUID(int=i) for i in range(501)])


async def test_get_download_link(org_a: FilesOrg, db_session: AsyncSession) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "plan.pdf", PDF_BYTES)
    link = await service.get_download_link(db_session, org_a.ctx, UUID(out["id"]), inline=True)
    assert "X-Amz-Signature=" in link.url
    assert "response-content-disposition=inline" in link.url
    with pytest.raises(NotFoundError):
        await service.get_download_link(db_session, org_a.ctx, UUID(int=3))


async def test_storage_usage_excludes_removed_and_pending(
    org_a: FilesOrg, org_b: FilesOrg, db_session: AsyncSession
) -> None:
    """AC13: SUM of ready, not-removed files of this organization only."""
    assert await service.get_storage_usage_bytes(db_session, org_a.ctx) == 0
    await make_ready_file(db_session, org_a.ctx, org_a.project_id, size_bytes=1000)
    other_project = await make_project(db_session, org_a.organization_id, org_a.owner_id)
    await make_ready_file(db_session, org_a.ctx, other_project, size_bytes=104857600)
    await make_ready_file(db_session, org_a.ctx, org_a.project_id, size_bytes=50, status="pending")
    removed = await make_ready_file(db_session, org_a.ctx, org_a.project_id, size_bytes=7)
    await service.remove_file(db_session, org_a.ctx, removed.id)
    await make_ready_file(db_session, org_b.ctx, org_b.project_id, size_bytes=999)

    assert await service.get_storage_usage_bytes(db_session, org_a.ctx) == 104858600
    assert await service.get_storage_usage_bytes(db_session, org_b.ctx) == 999
