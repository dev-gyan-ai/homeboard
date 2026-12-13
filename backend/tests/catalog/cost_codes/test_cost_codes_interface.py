"""AC8: the interface other modules use (never the table)."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError, PermissionDeniedError
from app.core.seed_origin import SeedOrigin
from app.modules.audit.models import AuditLog
from app.modules.catalog.cost_codes import service
from app.modules.catalog.cost_codes.schemas import CostCodeCreate, CostCodeSeedRow
from tests.catalog.cost_codes.conftest import CodesWorld

ORIGIN = SeedOrigin(pack_id="home_builder", pack_version=1)


async def _make(db: AsyncSession, w: CodesWorld, code: str, parent=None, name: str = "N"):  # type: ignore[no-untyped-def]
    return await service.create_cost_code(
        db, w.ctxs["owner"], CostCodeCreate(code=code, name=name, parent_id=parent)
    )


async def test_require_active_cost_codes(
    db_session: AsyncSession, world: CodesWorld, other_world: CodesWorld
):
    ctx = world.ctxs["owner"]
    a = await _make(db_session, world, "A")
    b = await _make(db_session, world, "B")
    foreign = await service.create_cost_code(
        db_session, other_world.ctxs["owner"], CostCodeCreate(code="F", name="f")
    )
    got = await service.require_active_cost_codes(db_session, ctx, [a.id, b.id, a.id])
    assert set(got) == {a.id, b.id}
    assert await service.require_active_cost_codes(db_session, ctx, []) == {}
    with pytest.raises(NotFoundError):
        await service.require_active_cost_codes(db_session, ctx, [a.id, foreign.id])
    with pytest.raises(NotFoundError):
        await service.require_active_cost_codes(db_session, ctx, [uuid4()])
    await service.archive_cost_code(db_session, ctx, b.id)
    with pytest.raises(BusinessRuleError) as exc:
        await service.require_active_cost_codes(db_session, ctx, [a.id, b.id])
    assert exc.value.code == "cost_code_archived"
    assert exc.value.status_code == 422


async def test_get_cost_code_refs_includes_archived_and_omits_foreign(
    db_session: AsyncSession, world: CodesWorld, other_world: CodesWorld
):
    ctx = world.ctxs["owner"]
    parent = await _make(db_session, world, "P")
    child = await _make(db_session, world, "P1", parent.id)
    await service.archive_cost_code(db_session, ctx, child.id)
    foreign = await service.create_cost_code(
        db_session, other_world.ctxs["owner"], CostCodeCreate(code="F", name="f")
    )
    refs = await service.get_cost_code_refs(db_session, ctx, [child.id, foreign.id])
    assert set(refs) == {child.id}
    assert refs[child.id].archived is True
    assert refs[child.id].parent_id == parent.id


async def test_search_and_descendants(db_session: AsyncSession, world: CodesWorld):
    ctx = world.ctxs["owner"]
    a = await _make(db_session, world, "03", name="Concrete")
    b = await _make(db_session, world, "03-100", a.id, "Footings")
    c = await _make(db_session, world, "03-100.1", b.id, "100% rebar_x")
    d = await _make(db_session, world, "04", name="Masonry")
    await service.archive_cost_code(db_session, ctx, c.id)
    assert await service.search_cost_code_ids(db_session, ctx, "FOOT") == [b.id]
    assert await service.search_cost_code_ids(db_session, ctx, "03") == [a.id, b.id]
    assert await service.search_cost_code_ids(db_session, ctx, "100%") == []  # archived: hidden
    assert await service.search_cost_code_ids(db_session, ctx, "%") == []  # escaped, not a wildcard
    assert await service.search_cost_code_ids(db_session, ctx, "  ") == []
    with pytest.raises(BusinessRuleError):
        await service.search_cost_code_ids(db_session, ctx, "a\x00b")
    assert await service.descendant_ids(db_session, ctx, a.id) == {a.id, b.id, c.id}
    assert await service.descendant_ids(db_session, ctx, a.id, include_self=False) == {b.id, c.id}
    assert await service.descendant_ids(db_session, ctx, d.id) == {d.id}
    with pytest.raises(NotFoundError):
        await service.descendant_ids(db_session, ctx, uuid4())


async def test_interface_needs_read_permission(db_session: AsyncSession, world: CodesWorld):
    a = await _make(db_session, world, "A")
    assert a.id in await service.get_cost_code_refs(
        db_session, world.ctxs["project_manager"], [a.id]
    )
    with pytest.raises(PermissionDeniedError):
        await service.get_cost_code_refs(db_session, world.ctxs["field"], [a.id])


ROWS = [
    CostCodeSeedRow(key="b", code="03-100", name="Footings", parent_key="a"),  # before its parent
    CostCodeSeedRow(key="a", code="03", name="Concrete"),
    CostCodeSeedRow(key="c", code="03-200", name="Slabs", parent_key="a"),
]


async def test_import_cost_codes(db_session: AsyncSession, world: CodesWorld):
    ctx = world.ctxs["owner"]
    first = await service.import_cost_codes(db_session, ctx, ROWS, origin=ORIGIN)
    assert first.created == 3
    assert first.skipped == []
    assert set(first.ids_by_key) == {"a", "b", "c"}
    tree = await service.list_cost_codes(db_session, ctx)
    assert [(t.code, t.depth) for t in tree] == [("03", 1), ("03-100", 2), ("03-200", 2)]
    assert tree[1].parent_id == first.ids_by_key["a"]
    second = await service.import_cost_codes(db_session, ctx, ROWS, origin=ORIGIN)
    assert second.created == 0
    assert {(s.key, s.reason) for s in second.skipped} == {
        ("a", "exists"),
        ("b", "exists"),
        ("c", "exists"),
    }
    assert second.ids_by_key == first.ids_by_key
    audits = (
        (await db_session.execute(select(AuditLog).where(AuditLog.action == "cost_code.created")))
        .scalars()
        .all()
    )
    assert len(audits) == 3
    for row in audits:
        assert row.metadata_["source"] == "starter_pack"
        assert row.metadata_["pack_id"] == "home_builder"
        assert row.metadata_["pack_version"] == 1
        assert row.actor_user_id == ctx.user_id


async def test_import_skips_archived_and_unavailable_parents(
    db_session: AsyncSession, world: CodesWorld
):
    ctx = world.ctxs["owner"]
    old = await _make(db_session, world, "03")
    await service.archive_cost_code(db_session, ctx, old.id)
    rows = [
        CostCodeSeedRow(key="a", code="03", name="Concrete"),
        CostCodeSeedRow(key="b", code="03-100", name="Footings", parent_key="a"),
        CostCodeSeedRow(key="c", code="09", name="Orphan", parent_key="missing"),
        CostCodeSeedRow(key="d", code="X1", name="Loop 1", parent_key="e"),
        CostCodeSeedRow(key="e", code="X2", name="Loop 2", parent_key="d"),
        CostCodeSeedRow(key="f", code="x1", name="Same text in batch"),
    ]
    result = await service.import_cost_codes(db_session, ctx, rows, origin=ORIGIN)
    assert {s.key: s.reason for s in result.skipped} == {
        "a": "archived",
        "b": "parent_unavailable",
        "c": "parent_unavailable",
        "d": "parent_unavailable",
        "e": "parent_unavailable",
    }
    assert result.created == 1
    assert set(result.ids_by_key) == {"f"}
    after = await service.list_cost_codes(db_session, ctx, include_archived=True)
    assert [(c.code, c.archived) for c in after] == [("03", True), ("x1", False)]


async def test_import_without_commit_can_be_rolled_back(
    db_session: AsyncSession, world: CodesWorld
):
    ctx = world.ctxs["owner"]
    await service.import_cost_codes(db_session, ctx, ROWS, origin=ORIGIN)  # commit=False
    await db_session.rollback()
    assert await service.list_cost_codes(db_session, ctx) == []
    committed = await service.import_cost_codes(db_session, ctx, ROWS, origin=ORIGIN, commit=True)
    await db_session.rollback()
    assert len(await service.list_cost_codes(db_session, ctx)) == committed.created == 3


async def test_import_index_clash_is_code_taken_not_500(
    db_session: AsyncSession, world: CodesWorld, monkeypatch: pytest.MonkeyPatch
):
    """If the Python pre-check misses a clash the unique index sees, it is a 422, not a 500."""
    ctx = world.ctxs["owner"]
    await _make(db_session, world, "03")
    real = service._load_tree

    async def blind(db: AsyncSession, org):  # type: ignore[no-untyped-def]
        tree = await real(db, org)
        tree.by_code.clear()
        return tree

    monkeypatch.setattr(service, "_load_tree", blind)
    with pytest.raises(BusinessRuleError) as exc:
        await service.import_cost_codes(
            db_session, ctx, [CostCodeSeedRow(key="a", code="03", name="Dup")], origin=ORIGIN
        )
    assert exc.value.code == "code_taken"


async def test_sql_order_matches_tree_order(db_session: AsyncSession, world: CodesWorld):
    from sqlalchemy import text

    ctx = world.ctxs["owner"]
    for code in ("A-1", "A1", "a.2", "A_3", "03-100", "03-1000", "2", "10"):
        await _make(db_session, world, code)
    tree = [c.code for c in await service.list_cost_codes(db_session, ctx)]
    rows = await db_session.execute(
        text("SELECT code FROM cost_codes WHERE organization_id = :o ORDER BY sort_key, id"),
        {"o": ctx.organization_id},
    )
    assert [r[0] for r in rows] == tree
