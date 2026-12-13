"""AC5: the starter templates' totals are pinned by literals, so content edits can't change them
silently."""

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import app.modules.seeding.packs as packs_module
from app.modules.estimates import pricing
from app.modules.estimates.enums import LineType
from app.modules.seeding.packs import PACKS, PackId
from app.modules.seeding.packs.schema import PackTemplate

EXPECTED = json.loads((Path(packs_module.__file__).parent / "expected_totals.json").read_text())

# The values the Sprint 2 demo states. Change them only on purpose, together with the JSON file.
KITCHEN = {
    "cost_total": "220975.00",
    "markup_total": "44195.00",
    "price_subtotal": "265170.00",
    "tax": "0.00",
    "grand_total": "265170.00",
    "margin_pct": "16.67",
    "markup_pct": "20.00",
}


def _templates() -> list[PackTemplate]:
    return [t for p in PACKS.values() for t in p.templates]


def _reference(template: PackTemplate) -> dict[str, str]:
    """The S2-003 rules written out independently (half-up per line, optional not counted)."""

    def r(x: Decimal) -> Decimal:
        return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    cost = markup = price = taxable = Decimal("0.00")
    for group in template.groups:
        for line in group.lines:
            counted = line.line_type in (LineType.STANDARD, LineType.ALLOWANCE) or (
                line.line_type == LineType.OPTIONAL and line.is_included
            )
            c = r(line.quantity * line.unit_cost)
            pct = line.markup_pct if line.markup_pct is not None else template.global_markup_pct
            m = r(c * pct / 100)
            if counted:
                cost += c
                markup += m
                price += c + m
                taxable += (c + m) if line.is_taxable else 0
    tax = r(taxable * template.tax_rate_pct / 100)
    return {
        "cost_total": str(cost),
        "markup_total": str(markup),
        "price_subtotal": str(price),
        "tax": str(tax),
        "grand_total": str(price + tax),
        "margin_pct": str(r(markup * 100 / price) if price else Decimal("0.00")),
        "markup_pct": str(r(markup * 100 / cost) if cost else Decimal("0.00")),
    }


def _engine(template: PackTemplate) -> dict[str, str]:
    lines = [
        pricing.PricingLine(
            key=f"{gi}-{li}",
            group_key=group.name,
            quantity=line.quantity,
            unit_cost=line.unit_cost,
            markup_pct=line.markup_pct,
            line_type=line.line_type,
            is_included=line.is_included,
            is_taxable=line.is_taxable,
        )
        for gi, group in enumerate(template.groups)
        for li, line in enumerate(group.lines)
    ]
    settings = pricing.PricingSettings(
        global_markup_pct=template.global_markup_pct, tax_rate_pct=template.tax_rate_pct
    )
    totals = pricing.price_estimate(lines, settings).totals
    return {key: str(getattr(totals, key)) for key in KITCHEN}


def _kitchen() -> PackTemplate:
    return next(t for t in PACKS[PackId.REMODELER].templates if t.key == "template:kitchen-remodel")


def test_kitchen_literals_match_json_reference_and_bounds() -> None:
    assert EXPECTED["template:kitchen-remodel"] == KITCHEN
    assert _reference(_kitchen()) == KITCHEN
    assert Decimal("225000.00") <= Decimal(KITCHEN["grand_total"]) <= Decimal("275000.00")
    assert Decimal("15.00") <= Decimal(KITCHEN["margin_pct"]) <= Decimal("35.00")
    assert KITCHEN["tax"] == "0.00"


def test_every_template_matches_reference_and_json() -> None:
    assert set(EXPECTED) == {t.key for t in _templates()}
    for template in _templates():
        assert _reference(template) == EXPECTED[template.key], template.key


def test_kitchen_remodel_exact() -> None:
    assert _engine(_kitchen()) == KITCHEN


def test_every_template_matches_expected_totals_json() -> None:
    for template in _templates():
        assert _engine(template) == EXPECTED[template.key], template.key
