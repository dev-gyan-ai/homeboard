"""S2-012 AC1, AC2, AC3, AC4, AC6, AC9, AC12 through the real routes and services."""

import json
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.seed_origin import SeedOrigin
from app.modules.audit.models import AuditLog
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.models import CostCode
from app.modules.catalog.cost_codes.schemas import (
    CostCodeCreate,
    CostCodeSeedRow,
    CostCodeUpdate,
)
from app.modules.catalog.items import service as items
from app.modules.catalog.items.models import CatalogItem
from app.modules.catalog.items.schemas import CatalogItemUpdate
from app.modules.estimates.templates import service as templates
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from app.modules.estimates.templates.schemas import TemplateData, TemplateUpdate
from app.modules.seeding import service
from app.modules.seeding.models import AppliedStarterPack
from app.modules.seeding.packs import PACKS, PackId
from tests.estimates.header.kit import Crew
from tests.seeding.apply.kit import EMPTY, apply, counts
from tests.seeding.apply.kit import PACKS as URL

SEEDED_ACTIONS = {"cost_code.created", "catalog_item.created", "estimate_template.created"}


async def test_list_packs_with_counts(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        r = await c.get(URL)
    assert r.status_code == 200
    body = {p["id"]: p for p in r.json()}
    assert set(body) == {"home_builder", "remodeler", "specialty"}
    for pack_id, pack in PACKS.items():
        out = body[pack_id.value]
        assert out["name"] == pack.name
        assert out["description"] == pack.description
        assert out["version"] == pack.version
        assert out["counts"] == {
            "cost_codes": len(pack.cost_codes),
            "items": len(pack.items),
            "templates": len(pack.templates),
        }


async def test_list_packs_has_no_org_data(crew: Crew, other_crew: Crew) -> None:
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
    async with await other_crew.client("owner") as c:
        r = await c.get(URL)
    assert r.status_code == 200
    assert {k for p in r.json() for k in p} == {"id", "version", "name", "description", "counts"}


async def test_apply_returns_added_and_skipped(crew: Crew) -> None:
    pack = PACKS[PackId.REMODELER]
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    assert out["pack_id"] == "remodeler"
    assert out["pack_version"] == pack.version
    assert out["cost_codes"] == {"added": len(pack.cost_codes), "skipped": 0}
    assert out["items"] == {"added": len(pack.items), "skipped": 0}
    assert out["templates"] == {"added": len(pack.templates), "skipped": 0}
    assert out["skipped"] == []
    assert out["applied_pack_id"]


async def test_unknown_pack_is_422(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        r = await c.post(f"{URL}/nope/apply")
    assert r.status_code == 422
    assert await counts(crew.db, crew.org_id) == EMPTY


async def test_creates_tree_items_and_templates_linked(crew: Crew) -> None:
    pack = PACKS[PackId.REMODELER]
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
    db = crew.db
    codes = {
        c.seed_key: c
        for c in (
            await db.execute(select(CostCode).where(CostCode.organization_id == crew.org_id))
        ).scalars()
    }
    assert set(codes) == {c.key for c in pack.cost_codes}
    for pc in pack.cost_codes:  # the tree is preserved
        expected_parent = codes[pc.parent_key].id if pc.parent_key else None
        assert codes[pc.key].parent_id == expected_parent
    rows = {
        i.seed_key: i
        for i in (
            await db.execute(select(CatalogItem).where(CatalogItem.organization_id == crew.org_id))
        ).scalars()
    }
    for pi in pack.items:  # items point to the new codes
        assert rows[pi.key].cost_code_id == codes[pi.cost_code_key].id
        assert rows[pi.key].unit_cost == pi.unit_cost
    item_ids = {v.id for v in rows.values()}
    template = (
        await db.execute(
            select(EstimateTemplate).where(EstimateTemplate.organization_id == crew.org_id)
        )
    ).scalar_one()
    kitchen = pack.templates[0]
    assert template.seed_key == kitchen.key
    assert template.grand_total == Decimal("265170.00")
    lines = (
        (
            await db.execute(
                select(EstimateTemplateLine).where(EstimateTemplateLine.template_id == template.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(lines) == sum(len(g.lines) for g in kitchen.groups)
    code_ids = {c.id for c in codes.values()}
    assert all(line.cost_code_id in code_ids for line in lines)
    linked = [line for line in lines if line.catalog_item_id is not None]
    assert linked
    assert all(line.catalog_item_id in item_ids for line in linked)
    n_groups = await db.scalar(
        select(func.count())
        .select_from(EstimateTemplateGroup)
        .where(EstimateTemplateGroup.template_id == template.id)
    )
    assert n_groups == len(kitchen.groups)


async def test_all_or_nothing(crew: Crew, monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("template failure")

    monkeypatch.setattr(templates, "create_template_from_data", boom)
    async with await crew.client("owner") as c:
        r = await c.post(f"{URL}/remodeler/apply")
    assert r.status_code == 503
    assert "Nothing was changed" in r.json()["error"]["message"]
    crew.db.expire_all()
    assert await counts(crew.db, crew.org_id) == EMPTY


async def test_failure_with_commit_false_keeps_callers_earlier_work(
    crew: Crew, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = await crew.ctx("owner")
    mine = CostCodeSeedRow(key="mine:1", code="MINE", name="Mine")
    await cost_codes.import_cost_codes(  # flush only: uncommitted work of the caller
        crew.db, ctx, [mine], origin=SeedOrigin("caller", 1), commit=False
    )

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("template failure")

    monkeypatch.setattr(templates, "create_template_from_data", boom)
    with pytest.raises(RuntimeError):
        await service.apply_starter_pack(crew.db, ctx, PackId.REMODELER, commit=False)
    assert await counts(crew.db, crew.org_id) == {**EMPTY, "codes": 1}


async def test_second_apply_all_skipped(crew: Crew) -> None:
    pack = PACKS[PackId.REMODELER]
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
        before = await counts(crew.db, crew.org_id)
        again = await apply(c, "remodeler")
    assert again["cost_codes"] == {"added": 0, "skipped": len(pack.cost_codes)}
    assert again["items"] == {"added": 0, "skipped": len(pack.items)}
    assert again["templates"] == {"added": 0, "skipped": len(pack.templates)}
    assert {s["reason"] for s in again["skipped"]} == {"exists"}
    assert {s["kind"] for s in again["skipped"]} == {
        "cost_code",
        "catalog_item",
        "estimate_template",
    }
    after = await counts(crew.db, crew.org_id)
    assert after == {**before, "applied": before["applied"] + 1}  # the all-skipped run is recorded


async def test_edited_records_untouched(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    pack = PACKS[PackId.REMODELER]
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
    db = crew.db
    code_rows = list(
        (await db.execute(select(CostCode).where(CostCode.organization_id == crew.org_id)))
        .scalars()
        .all()
    )
    leaf = next(c for c in code_rows if c.parent_id is not None)
    archived = next(c for c in code_rows if c.id != leaf.id and c.parent_id is not None)
    leaf_id, leaf_key, archived_id, archived_key = (
        leaf.id,
        leaf.seed_key,
        archived.id,
        archived.seed_key,
    )
    item = (
        (await db.execute(select(CatalogItem).where(CatalogItem.organization_id == crew.org_id)))
        .scalars()
        .first()
    )
    assert item is not None
    item_id = item.id
    template_id = (
        await db.execute(
            select(EstimateTemplate.id).where(EstimateTemplate.organization_id == crew.org_id)
        )
    ).scalar_one()
    await cost_codes.update_cost_code(db, ctx, leaf_id, CostCodeUpdate(name="My renamed code"))
    await items.update_item(
        db, ctx, item_id, CatalogItemUpdate.model_validate({"unit_cost": "1.23"})
    )
    await cost_codes.archive_cost_code(db, ctx, archived_id)
    await templates.update_template(db, ctx, template_id, TemplateUpdate(name="Our kitchen"))
    before = await counts(db, crew.org_id)

    async with await crew.client("owner") as c:
        again = await apply(c, "remodeler")
    db.expire_all()
    after = await counts(db, crew.org_id)
    assert after == {**before, "applied": before["applied"] + 1}  # nothing re-created
    assert again["cost_codes"]["added"] == 0
    assert again["items"]["added"] == 0
    assert again["templates"]["added"] == 0
    reasons = {(s["kind"], s["key"]): s["reason"] for s in again["skipped"]}
    assert reasons[("cost_code", archived_key)] == "archived"
    assert reasons[("cost_code", leaf_key)] == "exists"
    assert reasons[("estimate_template", pack.templates[0].key)] == "exists"
    assert (await db.get(CostCode, leaf_id)).name == "My renamed code"  # type: ignore[union-attr]
    assert (await db.get(CostCode, archived_id)).deleted_at is not None  # type: ignore[union-attr]
    assert (await db.get(CatalogItem, item_id)).unit_cost == Decimal("1.23")  # type: ignore[union-attr]
    assert (await db.get(EstimateTemplate, template_id)).name == "Our kitchen"  # type: ignore[union-attr]


async def test_archived_template_not_recreated(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
        tid = (
            await crew.db.execute(
                select(EstimateTemplate.id).where(EstimateTemplate.organization_id == crew.org_id)
            )
        ).scalar_one()
        await templates.archive_template(crew.db, ctx, tid)
        again = await apply(c, "remodeler")
    assert again["templates"] == {"added": 0, "skipped": 1}


async def test_second_pack_adds_only_missing_shared_key_once(crew: Crew) -> None:
    first, second = PACKS[PackId.REMODELER], PACKS[PackId.HOME_BUILDER]
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
        out = await apply(c, "home_builder")
    shared_codes = {c.key for c in first.cost_codes} & {c.key for c in second.cost_codes}
    shared_items = {i.key for i in first.items} & {i.key for i in second.items}
    assert shared_codes
    assert shared_items
    assert out["cost_codes"]["skipped"] == len(shared_codes)
    assert out["cost_codes"]["added"] == len(second.cost_codes) - len(shared_codes)
    assert out["items"]["skipped"] == len(shared_items)
    assert out["items"]["added"] == len(second.items) - len(shared_items)
    seed_keys = (
        (
            await crew.db.execute(
                select(CostCode.seed_key).where(CostCode.organization_id == crew.org_id)
            )
        )
        .scalars()
        .all()
    )
    union = {c.key for c in first.cost_codes} | {c.key for c in second.cost_codes}
    assert len(seed_keys) == len(set(seed_keys)) == len(union)


async def test_applied_history_recorded(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    row = await crew.db.get(AppliedStarterPack, out["applied_pack_id"])
    assert row is not None
    assert row.organization_id == crew.org_id
    assert row.pack_id == "remodeler"
    assert row.pack_version == PACKS[PackId.REMODELER].version
    assert row.applied_by_user_id == crew.users["owner"].id
    assert row.applied_at is not None
    assert row.counts["cost_codes"]["added"] == out["cost_codes"]["added"]
    assert row.skipped == []


async def test_list_applied(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        assert (await c.get(f"{URL}/applied")).json() == []
        await apply(c, "remodeler")
        await apply(c, "specialty")
        rows = (await c.get(f"{URL}/applied")).json()
    assert [r["pack_id"] for r in rows] == ["specialty", "remodeler"]  # newest first
    assert rows[0]["applied_by"]["id"] == str(crew.users["owner"].id)
    assert rows[0]["applied_by"]["display_name"] == "Olive Owner"
    assert rows[1]["counts"]["templates"] == {"added": 1, "skipped": 0}
    assert set(rows[0]) == {"id", "pack_id", "pack_version", "applied_by", "applied_at", "counts"}


async def test_apply_leaves_other_org_untouched(crew: Crew, other_crew: Crew) -> None:
    async with await other_crew.client("owner") as c:
        await apply(c, "specialty")
    other_before = await counts(other_crew.db, other_crew.org_id)
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
        await apply(c, "remodeler")
    other_crew.db.expire_all()
    assert await counts(other_crew.db, other_crew.org_id) == other_before
    assert (await counts(crew.db, crew.org_id))["applied"] == 2


async def test_single_applied_audit_row_and_records_marked_seeded(crew: Crew) -> None:
    pack = PACKS[PackId.REMODELER]
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    rows = (
        (await crew.db.execute(select(AuditLog).where(AuditLog.organization_id == crew.org_id)))
        .scalars()
        .all()
    )
    applied = [r for r in rows if r.action == "starter_pack.applied"]
    assert len(applied) == 1
    a = applied[0]
    assert a.actor_user_id == crew.users["owner"].id
    assert str(a.entity_id) == out["applied_pack_id"]
    assert a.metadata_["pack_id"] == "remodeler"
    assert a.metadata_["pack_version"] == pack.version
    assert a.metadata_["source"] == "starter_pack"
    assert a.metadata_["counts"]["cost_codes"]["added"] == len(pack.cost_codes)
    seeded = [r for r in rows if r.action in SEEDED_ACTIONS]
    assert len(seeded) == len(pack.cost_codes) + len(pack.items) + len(pack.templates)
    assert all(r.metadata_["source"] == "starter_pack" for r in seeded)
    assert all(r.metadata_["pack_id"] == "remodeler" for r in seeded)


async def test_org_with_200_own_codes_collisions_skipped(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    pack = PACKS[PackId.REMODELER]
    clash = pack.cost_codes[0]
    await cost_codes.create_cost_code(crew.db, ctx, CostCodeCreate(code=clash.code, name="Mine"))
    for n in range(199):
        await cost_codes.create_cost_code(
            crew.db, ctx, CostCodeCreate(code=f"X{n:03d}", name=f"Own {n}")
        )
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    assert out["cost_codes"]["skipped"] == 1
    assert out["cost_codes"]["added"] == len(pack.cost_codes) - 1
    assert {"kind": "cost_code", "key": clash.key, "reason": "exists"} in out["skipped"]
    existing = (
        await crew.db.execute(
            select(CostCode).where(
                CostCode.code == clash.code, CostCode.organization_id == crew.org_id
            )
        )
    ).scalar_one()
    assert existing.name == "Mine"  # the existing one wins
    total = (await counts(crew.db, crew.org_id))["codes"]
    assert total == 200 + len(pack.cost_codes) - 1


async def test_archived_existing_code_not_restored_reason(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    pack = PACKS[PackId.REMODELER]
    target = next(c for c in pack.cost_codes if c.parent_key is None)
    made = await cost_codes.create_cost_code(
        crew.db, ctx, CostCodeCreate(code=target.code, name="Old")
    )
    await cost_codes.archive_cost_code(crew.db, ctx, made.id)
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    assert {"kind": "cost_code", "key": target.key, "reason": "archived"} in out["skipped"]
    row = await crew.db.get(CostCode, made.id)
    assert row is not None
    assert row.deleted_at is not None
    reasons = {s["reason"] for s in out["skipped"]}
    assert "parent_unavailable" in reasons or "cost_code_unavailable" in reasons
    assert "line_cost_code_unavailable" in reasons
    assert out["templates"]["added"] == 1  # the template is still created


async def test_template_name_taken_is_skipped(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    template = PACKS[PackId.REMODELER].templates[0]
    await templates.create_template_from_data(crew.db, ctx, TemplateData(name=template.name))
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    assert out["templates"] == {"added": 0, "skipped": 1}
    assert {"kind": "estimate_template", "key": template.key, "reason": "name_taken"} in out[
        "skipped"
    ]


async def test_skipped_stored_as_json(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        await apply(c, "remodeler")
        out = await apply(c, "remodeler")
    row = await crew.db.get(AppliedStarterPack, out["applied_pack_id"])
    assert row is not None
    assert json.dumps(row.skipped)
    assert len(row.skipped) == len(out["skipped"]) <= 500


async def test_template_name_race_is_a_skip(crew: Crew, monkeypatch: pytest.MonkeyPatch) -> None:
    """A manual create that wins the race between the name check and the insert is a
    `name_taken` skip, not a failed apply."""
    ctx = await crew.ctx("owner")
    template = PACKS[PackId.REMODELER].templates[0]
    await templates.create_template_from_data(crew.db, ctx, TemplateData(name=template.name))

    async def always_free(*args: Any, **kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(templates, "is_template_name_available", always_free)
    async with await crew.client("owner") as c:
        out = await apply(c, "remodeler")
    assert out["templates"] == {"added": 0, "skipped": 1}
    assert {"kind": "estimate_template", "key": template.key, "reason": "name_taken"} in out[
        "skipped"
    ]
    assert out["cost_codes"]["added"] > 0  # the rest of the pack is kept
