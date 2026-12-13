"""AC9: every change to a cost code writes an audit row with actor and old/new values."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate, CostCodeUpdate
from tests.catalog.cost_codes.conftest import CodesWorld


async def _rows(db: AsyncSession, entity_id: UUID) -> list[AuditLog]:
    return list(
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "cost_code", AuditLog.entity_id == entity_id)
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        ).scalars()
    )


async def test_each_change_writes_one_row(db_session: AsyncSession, world: CodesWorld):
    ctx = world.ctxs["owner"]
    parent = await service.create_cost_code(db_session, ctx, CostCodeCreate(code="P", name="p"))
    row = await service.create_cost_code(db_session, ctx, CostCodeCreate(code="C", name="Old"))
    await service.update_cost_code(db_session, ctx, row.id, CostCodeUpdate(name="New", code="C2"))
    await service.update_cost_code(db_session, ctx, row.id, CostCodeUpdate(parent_id=parent.id))
    await service.archive_cost_code(db_session, ctx, row.id)
    await service.restore_cost_code(db_session, ctx, row.id)
    rows = await _rows(db_session, row.id)
    assert [r.action for r in rows] == [
        "cost_code.created",
        "cost_code.updated",
        "cost_code.updated",
        "cost_code.archived",
        "cost_code.restored",
    ]
    assert all(
        r.actor_user_id == ctx.user_id and r.organization_id == ctx.organization_id for r in rows
    )
    assert rows[0].metadata_ == {"code": "C", "name": "Old", "parent_id": None}
    assert rows[1].metadata_["changes"] == {"name": ["Old", "New"], "code": ["C", "C2"]}
    assert rows[2].metadata_["changes"] == {"parent_id": [None, str(parent.id)]}


async def test_no_op_update_writes_nothing(db_session: AsyncSession, world: CodesWorld):
    ctx = world.ctxs["owner"]
    row = await service.create_cost_code(db_session, ctx, CostCodeCreate(code="C", name="Same"))
    await service.update_cost_code(db_session, ctx, row.id, CostCodeUpdate(name="Same", code="C"))
    await service.update_cost_code(db_session, ctx, row.id, CostCodeUpdate())
    await service.restore_cost_code(db_session, ctx, row.id)  # not archived: nothing to do
    assert [r.action for r in await _rows(db_session, row.id)] == ["cost_code.created"]
