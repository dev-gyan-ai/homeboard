"""S2-003 property test: the grand total equals the group prices plus tax (seeded, no library)."""

import random
from decimal import Decimal

from app.core.numbers import round_half_up
from app.modules.estimates.enums import LineType
from app.modules.estimates.pricing import PricingLine, PricingSettings, price_estimate


def test_grand_total_equals_groups_plus_tax() -> None:
    rng = random.Random(42)  # noqa: S311
    for _ in range(500):
        lines = [
            PricingLine(
                key=str(i),
                group_key=rng.choice(["a", "b", "c", None]),
                quantity=Decimal(f"{rng.randint(0, 5000)}.{rng.randint(0, 999):03d}"),
                unit_cost=Decimal(f"{rng.randint(0, 5000)}.{rng.randint(0, 99):02d}"),
                markup_pct=rng.choice(
                    [
                        None,
                        Decimal("0.00"),
                        Decimal(f"{rng.randint(0, 999)}.{rng.randint(0, 99):02d}"),
                    ]
                ),
                line_type=rng.choice(list(LineType)),
                is_included=rng.random() < 0.5,
                is_taxable=rng.random() < 0.7,
            )
            for i in range(rng.randint(0, 25))
        ]
        s = PricingSettings(
            global_markup_pct=Decimal(f"{rng.randint(0, 100)}.{rng.randint(0, 99):02d}"),
            tax_rate_pct=Decimal(f"{rng.randint(0, 20)}.{rng.randint(0, 99):02d}"),
        )
        t = price_estimate(lines, s).totals
        group_price = sum((g.price for g in t.groups), Decimal("0.00"))
        assert group_price == t.price_subtotal
        assert t.grand_total == group_price + t.tax
        assert t.tax == round_half_up(t.taxable_subtotal * s.tax_rate_pct / 100)
        assert t.cost_total + t.markup_total == t.price_subtotal
        assert t.margin_pct <= Decimal("100.00")
