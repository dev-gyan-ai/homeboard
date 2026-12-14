"""S2-012 AC8: a pack with 500 records applies in under 5 seconds."""

import time
from decimal import Decimal

import pytest

import app.modules.seeding.packs as packs_module
from app.modules.catalog.enums import CostType
from app.modules.seeding.packs import PackId, StarterPack
from app.modules.seeding.packs.schema import PackCostCode, PackItem
from tests.estimates.header.kit import Crew
from tests.seeding.apply.kit import PACKS as URL
from tests.seeding.apply.kit import apply, counts


def _big_pack() -> StarterPack:
    codes = tuple(
        PackCostCode(key=f"code:B{n:03d}", code=f"B{n:03d}", name=f"Code {n}", parent_key=None)
        for n in range(100)
    )
    items = tuple(
        PackItem(
            key=f"item:b-{n}",
            name=f"Item {n}",
            cost_code_key=f"code:B{n % 100:03d}",
            cost_type=CostType.MATERIAL,
            unit="ea",
            unit_cost=Decimal("1.50"),
            default_markup_pct=None,
        )
        for n in range(400)
    )
    return StarterPack(
        id=PackId.SPECIALTY,
        version=1,
        name="Big",
        description="Synthetic",
        cost_codes=codes,
        items=items,
        templates=(),
    )


async def test_apply_under_5s_with_500_records(crew: Crew, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(packs_module, "PACKS", {PackId.SPECIALTY: _big_pack()})
    async with await crew.client("owner") as c:
        started = time.perf_counter()
        out = await apply(c, "specialty")
        elapsed = time.perf_counter() - started
        again = await apply(c, "specialty")
        listed = (await c.get(URL)).json()
    assert out["cost_codes"]["added"] == 100
    assert out["items"]["added"] == 400
    assert elapsed < 5, elapsed
    assert again["cost_codes"]["added"] == 0
    assert again["items"]["added"] == 0
    assert len(again["skipped"]) == 500
    assert listed[0]["counts"] == {"cost_codes": 100, "items": 400, "templates": 0}
    now = await counts(crew.db, crew.org_id)
    assert now["codes"] == 100
    assert now["items"] == 400
