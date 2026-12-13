"""AC2, AC3, AC4, AC6: every pack is internally consistent (no database)."""

import time
from collections import Counter
from decimal import Decimal

import pytest

from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType
from app.modules.seeding.packs import PACKS, PackId, StarterPack, validate_pack
from app.modules.seeding.packs.schema import (
    PackCostCode,
    PackGroup,
    PackItem,
    PackLine,
    PackTemplate,
    default_taxable,
)

ALL = pytest.mark.parametrize("pack", list(PACKS.values()), ids=[p.value for p in PACKS])


def _all_lines(pack: StarterPack) -> list[PackLine]:
    return [line for t in pack.templates for g in t.groups for line in g.lines]


def _template(pack: StarterPack, name: str) -> PackTemplate:
    return next(t for t in pack.templates if t.name == name)


@ALL
def test_codes(pack: StarterPack) -> None:
    codes = pack.cost_codes
    assert len({c.key for c in codes}) == len(codes)
    assert len({c.code for c in codes}) == len(codes)
    by_key = {c.key: c for c in codes}
    top = [c for c in codes if c.parent_key is None]
    assert len(top) >= 12
    children = Counter(c.parent_key for c in codes if c.parent_key is not None)
    for division in top:
        assert children[division.key] >= 2, division.code
    for c in codes:
        assert len(c.code) <= 20
        assert 0 < len(c.name) <= 120
        if c.parent_key is not None:
            parent = by_key[c.parent_key]
            assert parent.parent_key is None  # two levels only
            assert c.code.startswith(parent.code + "-")


@pytest.mark.parametrize("pack_id", [PackId.HOME_BUILDER, PackId.REMODELER, PackId.SPECIALTY])
def test_items(pack_id: PackId) -> None:
    pack = PACKS[pack_id]
    minimum = 20 if pack_id == PackId.SPECIALTY else 30
    assert len(pack.items) >= minimum
    code_keys = {c.key for c in pack.cost_codes}
    assert {i.cost_type for i in pack.items} == set(CostType)
    seen: set[tuple[str, str]] = set()
    for i in pack.items:
        assert i.cost_code_key in code_keys
        assert i.unit_cost >= 0
        assert i.unit_cost.as_tuple().exponent >= -2
        if i.default_markup_pct is not None:
            assert Decimal("0.00") <= i.default_markup_pct <= Decimal("999.99")
            assert i.default_markup_pct.as_tuple().exponent >= -2
        assert (i.cost_code_key, i.name) not in seen
        seen.add((i.cost_code_key, i.name))


def test_templates() -> None:
    kitchen = _template(PACKS[PackId.REMODELER], "Kitchen remodel")
    new_home = _template(PACKS[PackId.HOME_BUILDER], "New home, single family")
    roof = _template(PACKS[PackId.SPECIALTY], "Roof replacement")
    minimums = [(kitchen, 8, 25), (new_home, 10, 30), (roof, 4, 10)]
    for template, groups, lines in minimums:
        assert len(template.groups) >= groups, template.name
        assert sum(len(g.lines) for g in template.groups) >= lines, template.name
        assert template.global_markup_pct > 0
        assert template.tax_rate_pct == Decimal("0.00")
    kitchen_lines = [line for g in kitchen.groups for line in g.lines]
    assert any(line.line_type == LineType.ALLOWANCE for line in kitchen_lines)
    assert any(line.line_type == LineType.OPTIONAL for line in kitchen_lines)
    allowances = {
        line.description for line in kitchen_lines if line.line_type == LineType.ALLOWANCE
    }
    assert {"Cabinet allowance", "Countertop allowance", "Appliance allowance"} <= allowances
    for pack in PACKS.values():
        code_keys = {c.key for c in pack.cost_codes}
        items = {i.key: i for i in pack.items}
        for line in _all_lines(pack):
            assert line.cost_code_key in code_keys
            if line.item_key is not None:
                assert line.item_key in items
                assert line.cost_type == items[line.item_key].cost_type
            assert line.is_taxable == default_taxable(line.cost_type)


@ALL
def test_number_limits(pack: StarterPack) -> None:
    def check(value: object, places: int, maximum: str) -> None:
        assert type(value) is Decimal
        assert value.is_finite()
        assert value >= 0
        assert value <= Decimal(maximum)
        assert value.as_tuple().exponent >= -places

    for i in pack.items:
        check(i.unit_cost, 2, "999999999999.99")
        if i.default_markup_pct is not None:
            check(i.default_markup_pct, 2, "999.99")
    for t in pack.templates:
        check(t.global_markup_pct, 2, "999.99")
        check(t.tax_rate_pct, 2, "999.99")
    for line in _all_lines(pack):
        check(line.quantity, 3, "999999999.999")
        check(line.unit_cost, 2, "999999999999.99")
        if line.markup_pct is not None:
            check(line.markup_pct, 2, "999.99")


@ALL
def test_group_names_non_empty(pack: StarterPack) -> None:
    for t in pack.templates:
        assert t.groups
        names = [g.name for g in t.groups]
        assert all(n.strip() for n in names)
        assert len(set(names)) == len(names)
        assert all(g.lines for g in t.groups)


def test_load_and_validate_under_1s() -> None:
    import importlib

    from app.modules.seeding.packs import _library, home_builder, remodeler, specialty

    started = time.perf_counter()
    for module in (_library, home_builder, remodeler, specialty):
        importlib.reload(module)
    for module in (home_builder, remodeler, specialty):
        assert validate_pack(module.PACK) == []
    assert time.perf_counter() - started < 1.0


def _broken(pack: StarterPack, **changes: object) -> list[str]:
    from dataclasses import replace

    return validate_pack(replace(pack, **changes))  # type: ignore[arg-type]


def test_validate_pack_detects_problems() -> None:
    pack = PACKS[PackId.REMODELER]
    first = pack.cost_codes[0]
    child = pack.cost_codes[1]
    item = pack.items[0]
    assert _broken(pack, cost_codes=(*pack.cost_codes, first))
    assert _broken(pack, cost_codes=(PackCostCode("code:x", "X", "Orphan", "code:missing"),))
    loop = (
        PackCostCode("code:a", "A", "A", "code:b"),
        PackCostCode("code:b", "B", "B", "code:a"),
    )
    assert any("circular" in p for p in _broken(pack, cost_codes=loop, items=(), templates=()))
    long_code = PackCostCode("code:long", "X" * 21, "Long", None)
    assert _broken(pack, cost_codes=(*pack.cost_codes, long_code))
    assert child.parent_key == first.key
    bad_item = PackItem(
        "item:bad", "Bad", "code:nope", CostType.LABOR, "hr", Decimal("1.001"), Decimal("1000.00")
    )
    assert len(_broken(pack, items=(*pack.items, bad_item))) >= 3
    float_item = PackItem(
        "item:f",
        "F",
        item.cost_code_key,
        CostType.LABOR,
        "hr",
        1.5,
        None,  # type: ignore[arg-type]
    )
    assert _broken(pack, items=(*pack.items, float_item))
    bad_line = PackLine("x", "code:nope", Decimal("-1"), "ea", Decimal("1.00"), is_taxable=False)
    bad_template = PackTemplate(
        "template:bad",
        "Bad",
        "d",
        Decimal("10.00"),
        Decimal("0.00"),
        (PackGroup(" ", (bad_line,)),),
    )
    assert len(_broken(pack, templates=(bad_template,))) >= 3
