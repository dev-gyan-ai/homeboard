"""AC10: the interface other modules use (never the table)."""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDeniedError
from app.core.seed_origin import SeedOrigin
from app.modules.audit.models import AuditLog
from app.modules.catalog.cost_codes import service as codes
from app.modules.catalog.cost_codes.schemas import CostCodeCreate
from app.modules.catalog.enums import CostType
from app.modules.catalog.items import service
from app.modules.catalog.items.models import CatalogItem
from app.modules.catalog.items.schemas import CatalogItemCreate, ItemFilters, ItemSeedRow
from tests.catalog.items.conftest import World

ORIGIN = SeedOrigin(pack_id="home_builder", pack_version=1)


async def _code(db: AsyncSession, w: World, code: str):  # type: ignore[no-untyped-def]
    return await codes.create_cost_code(db, w.ctxs["owner"], CostCodeCreate(code=code, name=code))


def _create(code_id, name: str = "Stud", **kw):  # type: ignore[no-untyped-def]
    return CatalogItemCreate.model_validate(
        {
            "name": name,
            "cost_code_id": code_id,
            "cost_type": CostType.MATERIAL,
            "unit": "ea",
            "unit_cost": "2.50",
            **kw,
        }
    )


async def test_search_and_get(db_session: AsyncSession, world: World) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    item = await service.create_item(db_session, ctx, _create(a.id, "Stud", default_markup_pct="8"))
    page = await service.search_items(db_session, ctx, ItemFilters(q="stu", cost_code_id=a.id))
    assert [i.id for i in page.items] == [item.id]
    assert page.total_count == 1
    got = await service.get_item(db_session, ctx, item.id)
    assert (got.name, got.cost_code.code, got.cost_type, got.unit) == (
        "Stud",
        "A",
        "material",
        "ea",
    )
    assert got.unit_cost == Decimal("2.50")
    assert got.default_markup_pct == Decimal("8.00")


async def test_snapshots_and_refs(
    db_session: AsyncSession, world: World, other_world: World
) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    live = await service.create_item(db_session, ctx, _create(a.id, "Live"))
    dead = await service.create_item(db_session, ctx, _create(a.id, "Dead"))
    await service.archive_item(db_session, ctx, dead.id)
    oa = await codes.create_cost_code(
        db_session, other_world.ctxs["owner"], CostCodeCreate(code="F", name="f")
    )
    foreign = await service.create_item(db_session, other_world.ctxs["owner"], _create(oa.id))
    ids = [live.id, dead.id, foreign.id, uuid4()]
    snaps = await service.get_item_snapshots(db_session, ctx, ids)
    assert set(snaps) == {live.id}
    s = snaps[live.id]
    assert (s.name, s.cost_code_id, s.cost_type, s.unit) == ("Live", a.id, CostType.MATERIAL, "ea")
    assert s.unit_cost == Decimal("2.50")
    assert s.default_markup_pct is None
    refs = await service.get_item_refs(db_session, ctx, ids)
    assert set(refs) == {live.id, dead.id}
    assert refs[dead.id].archived is True
    assert refs[live.id].archived is False
    assert refs[dead.id].name == "Dead"
    assert refs[live.id].unit_cost == Decimal("2.50")
    assert await service.get_item_snapshots(db_session, ctx, []) == {}
    assert await service.get_item_refs(db_session, ctx, []) == {}


async def test_refs_follow_price_edits(db_session: AsyncSession, world: World) -> None:
    from app.modules.catalog.items.schemas import CatalogItemUpdate

    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    item = await service.create_item(db_session, ctx, _create(a.id))
    await service.update_item(
        db_session, ctx, item.id, CatalogItemUpdate.model_validate({"unit_cost": "9"})
    )
    assert (await service.get_item_refs(db_session, ctx, [item.id]))[item.id].unit_cost == Decimal(
        "9.00"
    )


def _rows() -> list[ItemSeedRow]:
    return [
        ItemSeedRow(
            key="i1",
            name="Stud",
            cost_code_key="c1",
            cost_type=CostType.MATERIAL,
            unit="ea",
            unit_cost=Decimal("2.5"),
        ),
        ItemSeedRow(
            key="i2",
            name="Pour",
            cost_code_key="c1",
            cost_type=CostType.LABOR,
            unit="hr",
            unit_cost=Decimal("40"),
            default_markup_pct=Decimal("10"),
        ),
        ItemSeedRow(
            key="i3",
            name="Nowhere",
            cost_code_key="missing",
            cost_type=CostType.OTHER,
            unit="ea",
            unit_cost=Decimal("1"),
        ),
    ]


async def test_import_items_idempotent(db_session: AsyncSession, world: World) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    res = await service.import_items(
        db_session, ctx, _rows(), cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN, commit=True
    )
    assert res.created == 2
    assert set(res.ids_by_key) == {"i1", "i2"}
    assert [(s.key, s.reason) for s in res.skipped] == [("i3", "cost_code_unavailable")]
    again = await service.import_items(
        db_session, ctx, _rows(), cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN, commit=True
    )
    assert again.created == 0
    assert sorted((s.key, s.reason) for s in again.skipped) == [
        ("i1", "exists"),
        ("i2", "exists"),
        ("i3", "cost_code_unavailable"),
    ]
    assert again.ids_by_key == res.ids_by_key
    count = await db_session.scalar(select(func.count()).select_from(CatalogItem))
    assert count == 2
    audit = list(
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.action == "catalog_item.created")
            )
        ).scalars()
    )
    assert len(audit) == 2
    assert all(
        r.metadata_["source"] == "starter_pack" and r.metadata_["pack_id"] == "home_builder"
        for r in audit
    )
    assert all(r.metadata_["pack_version"] == 1 for r in audit)


async def test_import_skips_archived_and_name_taken(db_session: AsyncSession, world: World) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    await service.create_item(db_session, ctx, _create(a.id, "stud"))  # same name, hand made
    res = await service.import_items(
        db_session, ctx, _rows()[:2], cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN, commit=True
    )
    assert [(s.key, s.reason) for s in res.skipped] == [("i1", "name_taken")]
    assert res.created == 1
    await service.archive_item(db_session, ctx, res.ids_by_key["i2"])
    res2 = await service.import_items(
        db_session, ctx, _rows()[:2], cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN, commit=True
    )
    assert sorted((s.key, s.reason) for s in res2.skipped) == [
        ("i1", "name_taken"),
        ("i2", "archived"),
    ]
    assert res2.created == 0


async def test_import_rejects_archived_or_foreign_code(
    db_session: AsyncSession, world: World, other_world: World
) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    await codes.archive_cost_code(db_session, ctx, a.id)
    foreign = await codes.create_cost_code(
        db_session, other_world.ctxs["owner"], CostCodeCreate(code="F", name="f")
    )
    res = await service.import_items(
        db_session,
        ctx,
        _rows()[:2],
        cost_code_ids_by_key={"c1": foreign.id},
        origin=ORIGIN,
        commit=True,
    )
    assert res.created == 0
    assert {s.reason for s in res.skipped} == {"cost_code_unavailable"}
    res = await service.import_items(
        db_session, ctx, _rows()[:2], cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN, commit=True
    )
    assert res.created == 0
    assert {s.reason for s in res.skipped} == {"cost_code_unavailable"}


async def test_import_commit_false_rolls_back(db_session: AsyncSession, world: World) -> None:
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    res = await service.import_items(
        db_session, ctx, _rows()[:2], cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN
    )
    assert res.created == 2
    await db_session.rollback()
    assert await db_session.scalar(select(func.count()).select_from(CatalogItem)) == 0


async def test_import_needs_manage(db_session: AsyncSession, world: World) -> None:
    with pytest.raises(PermissionDeniedError):
        await service.import_items(
            db_session,
            world.ctxs["project_manager"],
            _rows(),
            cost_code_ids_by_key={},
            origin=ORIGIN,
        )


async def test_import_name_clash_race_is_skipped_not_fatal(
    db_session: AsyncSession, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A manual create sneaking in after the pre-read must skip the row, keep the caller's
    transaction usable and keep the other rows."""
    ctx = world.ctxs["owner"]
    a = await _code(db_session, world, "A")
    real = service.CatalogItem
    calls = {"n": 0}

    class Racing(real):  # type: ignore[valid-type, misc]
        pass

    orig_add = db_session.add

    def add(obj):  # type: ignore[no-untyped-def]
        if isinstance(obj, real) and obj.name == "Stud" and calls["n"] == 0:
            calls["n"] += 1
            # same name/code already inserted by "another request"
            orig_add(
                real(
                    organization_id=ctx.organization_id,
                    cost_code_id=a.id,
                    name="Stud",
                    cost_type="other",
                    unit="ea",
                    unit_cost=Decimal("1"),
                )
            )
        orig_add(obj)

    monkeypatch.setattr(db_session, "add", add)
    res = await service.import_items(
        db_session, ctx, _rows()[:2], cost_code_ids_by_key={"c1": a.id}, origin=ORIGIN
    )
    assert [(s.key, s.reason) for s in res.skipped] == [("i1", "name_taken")]
    assert res.created == 1
    assert set(res.ids_by_key) == {"i2"}
    # the caller's transaction is still usable and the other row survived
    assert (
        await db_session.scalar(select(CatalogItem.name).where(CatalogItem.seed_key == "i2"))
        == "Pour"
    )


def test_seed_row_validates_money() -> None:
    from pydantic import ValidationError

    base = {"key": "k", "name": "n", "cost_code_key": "c", "cost_type": "other", "unit": "ea"}
    for bad in [
        {"unit_cost": "-1"},
        {"unit_cost": "1.005"},
        {"unit_cost": "1e12"},
        {"unit_cost": "1", "default_markup_pct": "1000"},
        {"unit_cost": "1", "default_markup_pct": "1.234"},
    ]:
        with pytest.raises(ValidationError):
            ItemSeedRow.model_validate(base | bad)
    assert ItemSeedRow.model_validate(base | {"unit_cost": "2.50", "default_markup_pct": "999.99"})
