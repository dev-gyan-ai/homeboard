"""Starter-pack data definitions and their consistency check (S2-011).

Pure data: no database, no router, no file access. All money, percent and quantity values are
`Decimal` built from string literals. `validate_pack` returns a list of problems (empty = valid).
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType


class PackId(StrEnum):
    HOME_BUILDER = "home_builder"
    REMODELER = "remodeler"
    SPECIALTY = "specialty"


@dataclass(frozen=True)
class PackCostCode:
    key: str
    code: str
    name: str
    parent_key: str | None


@dataclass(frozen=True)
class PackItem:
    key: str
    name: str
    cost_code_key: str
    cost_type: CostType
    unit: str
    unit_cost: Decimal
    default_markup_pct: Decimal | None


@dataclass(frozen=True)
class PackLine:
    description: str
    cost_code_key: str
    quantity: Decimal
    unit: str
    unit_cost: Decimal
    markup_pct: Decimal | None = None
    line_type: LineType = LineType.STANDARD
    is_included: bool = False
    is_taxable: bool = True
    item_key: str | None = None
    cost_type: CostType | None = None


@dataclass(frozen=True)
class PackGroup:
    name: str
    lines: tuple[PackLine, ...]
    cost_code_key: str | None = None


@dataclass(frozen=True)
class PackTemplate:
    key: str
    name: str
    description: str
    global_markup_pct: Decimal
    tax_rate_pct: Decimal
    groups: tuple[PackGroup, ...]


@dataclass(frozen=True)
class StarterPack:
    id: PackId
    version: int
    name: str
    description: str
    cost_codes: tuple[PackCostCode, ...]
    items: tuple[PackItem, ...]
    templates: tuple[PackTemplate, ...]


MAX_CODE_LEN = 20
MAX_NAME_LEN = 120
MAX_DESCRIPTION_LEN = 300
MAX_UNIT_LEN = 20
MAX_MONEY = Decimal("999999999999.99")
MAX_PERCENT = Decimal("999.99")
MAX_QUANTITY = Decimal("999999999.999")
UNTAXED_COST_TYPES = frozenset({CostType.LABOR, CostType.SUBCONTRACTOR})


def default_taxable(cost_type: CostType | None) -> bool:
    """The rule S2-006 applies to new lines: labor and subcontractor work is not taxed."""
    return cost_type not in UNTAXED_COST_TYPES


def _decimal_problem(what: str, value: object, places: int, maximum: Decimal) -> str | None:
    if type(value) is not Decimal:
        return f"{what}: not a Decimal"
    if not value.is_finite():
        return f"{what}: not finite"
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -places:
        return f"{what}: more than {places} decimal places"
    if value < 0:
        return f"{what}: negative"
    if value > maximum:
        return f"{what}: above {maximum}"
    return None


def _ancestry_problems(codes: tuple[PackCostCode, ...]) -> list[str]:
    problems: list[str] = []
    by_key = {c.key: c for c in codes}
    for code in codes:
        seen = {code.key}
        parent = code.parent_key
        while parent is not None:
            if parent not in by_key:
                problems.append(f"cost code {code.key}: parent {parent} missing")
                break
            if parent in seen:
                problems.append(f"cost code {code.key}: circular parent chain")
                break
            seen.add(parent)
            parent = by_key[parent].parent_key
    return problems


def _template_problems(
    pack: StarterPack, template: PackTemplate, code_keys: set[str], items: dict[str, PackItem]
) -> list[str]:
    problems: list[str] = []
    where = f"template {template.key}"
    if not template.name.strip() or len(template.name) > MAX_NAME_LEN:
        problems.append(f"{where}: bad name")
    for what, value in (
        ("global_markup_pct", template.global_markup_pct),
        ("tax_rate_pct", template.tax_rate_pct),
    ):
        if (p := _decimal_problem(f"{where} {what}", value, 2, MAX_PERCENT)) is not None:
            problems.append(p)
    for group in template.groups:
        if not group.name.strip() or len(group.name) > MAX_NAME_LEN:
            problems.append(f"{where}: group name empty or too long")
        if group.cost_code_key is not None and group.cost_code_key not in code_keys:
            problems.append(f"{where} group {group.name!r}: unknown cost code")
        for line in group.lines:
            problems.extend(
                _line_problems(f"{where} line {line.description!r}", line, code_keys, items)
            )
    return problems


def _line_problems(
    where: str, line: PackLine, code_keys: set[str], items: dict[str, PackItem]
) -> list[str]:
    problems: list[str] = []
    if not line.description.strip() or len(line.description) > MAX_DESCRIPTION_LEN:
        problems.append(f"{where}: bad description")
    if line.cost_code_key not in code_keys:
        problems.append(f"{where}: unknown cost code {line.cost_code_key}")
    if not line.unit.strip() or len(line.unit) > MAX_UNIT_LEN:
        problems.append(f"{where}: bad unit")
    checks = [
        ("quantity", line.quantity, 3, MAX_QUANTITY),
        ("unit_cost", line.unit_cost, 2, MAX_MONEY),
    ]
    if line.markup_pct is not None:
        checks.append(("markup_pct", line.markup_pct, 2, MAX_PERCENT))
    for what, value, places, maximum in checks:
        if (p := _decimal_problem(f"{where} {what}", value, places, maximum)) is not None:
            problems.append(p)
    if line.is_taxable != default_taxable(line.cost_type):
        problems.append(f"{where}: is_taxable does not match the default rule")
    if line.item_key is not None:
        item = items.get(line.item_key)
        if item is None:
            problems.append(f"{where}: unknown item {line.item_key}")
        elif line.cost_type != item.cost_type:
            problems.append(f"{where}: cost_type differs from item")
    return problems


def validate_pack(pack: StarterPack) -> list[str]:
    """Return every consistency problem found in `pack` (empty list = valid)."""
    problems: list[str] = []
    if type(pack.version) is not int or pack.version < 1:
        problems.append("version must be a positive int")
    keys = [c.key for c in pack.cost_codes]
    codes = [c.code for c in pack.cost_codes]
    if len(set(keys)) != len(keys):
        problems.append("duplicate cost code keys")
    if len(set(codes)) != len(codes):
        problems.append("duplicate cost codes")
    for c in pack.cost_codes:
        if not c.code or len(c.code) > MAX_CODE_LEN:
            problems.append(f"cost code {c.key}: code empty or longer than {MAX_CODE_LEN}")
        if not c.name.strip() or len(c.name) > MAX_NAME_LEN:
            problems.append(f"cost code {c.key}: name empty or longer than {MAX_NAME_LEN}")
    problems.extend(_ancestry_problems(pack.cost_codes))
    code_keys = set(keys)

    items = {i.key: i for i in pack.items}
    if len(items) != len(pack.items):
        problems.append("duplicate item keys")
    seen_names: set[tuple[str, str]] = set()
    for i in pack.items:
        if i.cost_code_key not in code_keys:
            problems.append(f"item {i.key}: unknown cost code {i.cost_code_key}")
        if not i.name.strip() or len(i.name) > MAX_NAME_LEN:
            problems.append(f"item {i.key}: bad name")
        if (i.cost_code_key, i.name) in seen_names:
            problems.append(f"item {i.key}: name repeated within its cost code")
        seen_names.add((i.cost_code_key, i.name))
        if not i.unit.strip() or len(i.unit) > MAX_UNIT_LEN:
            problems.append(f"item {i.key}: bad unit")
        if (
            p := _decimal_problem(f"item {i.key} unit_cost", i.unit_cost, 2, MAX_MONEY)
        ) is not None:
            problems.append(p)
        if i.default_markup_pct is not None and (
            p := _decimal_problem(f"item {i.key} markup", i.default_markup_pct, 2, MAX_PERCENT)
        ):
            problems.append(p)

    template_keys = [t.key for t in pack.templates]
    if len(set(template_keys)) != len(template_keys):
        problems.append("duplicate template keys")
    for t in pack.templates:
        problems.extend(_template_problems(pack, t, code_keys, items))
    return problems
