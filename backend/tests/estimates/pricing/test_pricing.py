"""S2-003 estimate money math: pure unit tests (no database)."""

import json
import random
import time
from decimal import ROUND_HALF_EVEN, Decimal

import pytest

from app.core.numbers import round_half_up
from app.modules.estimates import pricing as pricing_module
from app.modules.estimates.enums import LineType
from app.modules.estimates.pricing import (
    PricingError,
    PricingLine,
    PricingSettings,
    TotalTooLargeError,
    line_price,
    percent_of,
    price_estimate,
)
from app.modules.estimates.pricing_schemas import group_totals_out, totals_out

D = Decimal


def line(
    key: str = "a",
    qty: str = "1",
    cost: str = "1.00",
    pct: str | None = None,
    **kw: object,
) -> PricingLine:
    return PricingLine(
        key=key,
        group_key=kw.pop("group_key", None),  # type: ignore[arg-type]
        quantity=D(qty),
        unit_cost=D(cost),
        markup_pct=None if pct is None else D(pct),
        **kw,  # type: ignore[arg-type]
    )


def settings(markup: str = "0.00", tax: str = "0.00") -> PricingSettings:
    return PricingSettings(global_markup_pct=D(markup), tax_rate_pct=D(tax))


def run(lines: list[PricingLine], markup: str = "0.00", tax: str = "0.00"):  # type: ignore[no-untyped-def]
    return price_estimate(lines, settings(markup, tax))


# --- AC1, AC2 -------------------------------------------------------------------------------


def test_line_cost_rounds_once() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="0.00")])
    assert r.lines[0].cost == D("49.98")


def test_line_markup_example() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="15.00")])
    assert (r.lines[0].cost, r.lines[0].markup, r.lines[0].price) == (
        D("49.98"),
        D("7.50"),
        D("57.48"),
    )


def test_tiny_markup() -> None:
    r = run([line(qty="1", cost="0.05", pct="10.00")])
    assert (r.lines[0].markup, r.lines[0].price) == (D("0.01"), D("0.06"))


def test_zero_override_beats_global() -> None:
    r = run([line(cost="10.00", pct="0.00")], markup="20.00")
    assert r.lines[0].markup == D("0.00")
    assert r.lines[0].markup_pct_applied == D("0.00")


def test_none_inherits_global() -> None:
    r = run([line(cost="10.00", pct=None)], markup="20.00")
    assert r.lines[0].markup == D("2.00")
    assert r.lines[0].markup_pct_applied == D("20.00")


def test_line_price_function() -> None:
    a = line_price(D("3"), D("33.33"), D("10.00"))
    assert (a.cost, a.markup, a.price) == (D("99.99"), D("10.00"), D("109.99"))


def test_line_price_validates() -> None:
    with pytest.raises(PricingError):
        line_price(D("-1"), D("1.00"), D("0.00"))
    with pytest.raises(PricingError):
        line_price(D("1"), D("1.00"), 10.0)  # type: ignore[arg-type]


# --- AC3 ------------------------------------------------------------------------------------


def test_optional_excluded_default() -> None:
    r = run([line("s", cost="10.00"), line("o", cost="5.00", line_type=LineType.OPTIONAL)])
    assert r.totals.price_subtotal == D("10.00")
    assert r.totals.optional_total == D("5.00")
    assert not r.lines[1].counted


def test_optional_included_counts() -> None:
    r = run(
        [line("o", cost="5.00", line_type=LineType.OPTIONAL, is_included=True)],
    )
    assert r.totals.price_subtotal == D("5.00")
    assert r.totals.optional_total == D("0.00")
    assert r.lines[0].counted


def test_alternate_never_counts() -> None:
    r = run(
        [
            line("s", cost="10.00"),
            line("alt", cost="7.00", line_type=LineType.ALTERNATE, is_included=True),
        ],
        tax="10.00",
    )
    assert r.totals.price_subtotal == D("10.00")
    assert r.totals.alternates_total == D("7.00")
    assert r.totals.grand_total == D("11.00")


def test_allowance_counts_and_is_reported() -> None:
    r = run([line("s", cost="10.00"), line("al", cost="4.00", line_type=LineType.ALLOWANCE)])
    assert r.totals.price_subtotal == D("14.00")
    assert r.totals.allowance_subtotal == D("4.00")


def test_non_counted_lines_have_amounts() -> None:
    r = run(
        [line("o", qty="2", cost="5.00", pct="10.00", line_type=LineType.OPTIONAL)],
    )
    x = r.lines[0]
    assert (x.cost, x.markup, x.price, x.counted) == (D("10.00"), D("1.00"), D("11.00"), False)
    assert r.totals.cost_total == D("0.00")
    assert r.totals.markup_total == D("0.00")


# --- AC4 ------------------------------------------------------------------------------------


def test_totals_are_sums_of_rounded_lines() -> None:
    r = run([line(str(i), qty="0.333", cost="1.00") for i in range(3)])
    assert [x.cost for x in r.lines] == [D("0.33")] * 3
    assert r.totals.cost_total == D("0.99")


def test_group_totals_counted_only() -> None:
    r = run(
        [
            line("1", cost="10.00", pct="10.00", group_key="g1"),
            line("2", cost="5.00", pct="0.00", group_key="g2"),
            line("3", cost="9.00", group_key="g1", line_type=LineType.OPTIONAL),
            line("4", cost="3.00", group_key="g3", line_type=LineType.ALTERNATE),
        ]
    )
    g = {x.group_key: x for x in r.totals.groups}
    assert [x.group_key for x in r.totals.groups] == ["g1", "g2", "g3"]
    assert (g["g1"].cost, g["g1"].markup, g["g1"].price) == (D("10.00"), D("1.00"), D("11.00"))
    assert g["g3"].price == D("0.00")
    assert sum(x.price for x in r.totals.groups) == r.totals.price_subtotal


# --- AC5 ------------------------------------------------------------------------------------


def test_tax_examples() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="15.00")], tax="8.25")
    assert (r.totals.tax, r.totals.grand_total) == (D("4.74"), D("62.22"))
    r2 = run([line(cost="10.10", pct="0.00")], tax="5.00")
    assert r2.totals.tax == D("0.51")


def test_tax_at_total_not_per_line() -> None:
    r = run([line("a", cost="0.10", pct="0.00"), line("b", cost="0.10", pct="0.00")], tax="5.00")
    per_line = 2 * round_half_up(D("0.10") * D("5") / 100)
    assert per_line == D("0.02")
    assert r.totals.tax == D("0.01")


def test_non_taxable_excluded() -> None:
    r = run(
        [line("a", cost="10.00", is_taxable=False), line("b", cost="20.00")],
        tax="10.00",
    )
    assert r.totals.taxable_subtotal == D("20.00")
    assert r.totals.tax == D("2.00")
    assert r.totals.grand_total == D("32.00")


def test_taxable_ignores_uncounted_lines() -> None:
    r = run([line("o", cost="20.00", line_type=LineType.OPTIONAL)], tax="10.00")
    assert r.totals.taxable_subtotal == D("0.00")


# --- AC6 ------------------------------------------------------------------------------------


def test_percent_example() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="15.00")])
    assert (r.totals.markup_pct, r.totals.margin_pct) == (D("15.01"), D("13.05"))


def test_zero_denominators() -> None:
    r = run([])
    assert (r.totals.markup_pct, r.totals.margin_pct) == (D("0.00"), D("0.00"))
    r2 = run([line(cost="0.00")], markup="50.00")
    assert (r2.totals.markup_pct, r2.totals.margin_pct) == (D("0.00"), D("0.00"))
    assert percent_of(D("5.00"), D("0.00")) == D("0.00")


def test_margin_never_above_100() -> None:
    r = run([line(cost="0.01", pct="999.99")])
    assert r.totals.margin_pct <= D("100.00")
    assert r.totals.markup_pct == D("1000.00")
    r2 = run([line(cost="1000.00", pct="999.99")])
    assert r2.totals.margin_pct <= D("100.00")


# --- AC7 ------------------------------------------------------------------------------------


def _fields(exc: pytest.ExceptionInfo[PricingError]) -> list[str]:
    assert exc.value.details is not None
    return [str(d.field) for d in exc.value.details]


def test_rejects_negative_qty() -> None:
    with pytest.raises(PricingError) as exc:
        run([line("L1", qty="-1")])
    assert _fields(exc) == ["lines[L1].quantity"]


def test_rejects_4_decimal_qty() -> None:
    with pytest.raises(PricingError) as exc:
        run([line("L1", qty="1.0001")])
    assert _fields(exc) == ["lines[L1].quantity"]


def test_rejects_3_decimal_cost() -> None:
    with pytest.raises(PricingError) as exc:
        run([line("L1", cost="1.005")])
    assert _fields(exc) == ["lines[L1].unit_cost"]


def test_rejects_percent_1000() -> None:
    with pytest.raises(PricingError) as exc:
        run([line("L1", pct="1000.00")])
    assert _fields(exc) == ["lines[L1].markup_pct"]
    with pytest.raises(PricingError) as exc2:
        run([line("L1")], tax="1000.00")
    assert _fields(exc2) == ["settings.tax_rate_pct"]
    run([line("L1", pct="999.99")], markup="999.99", tax="999.99")  # boundary is fine


def test_rejects_nonfinite_and_negative_others() -> None:
    for bad in ("NaN", "Infinity", "-0.01"):
        with pytest.raises(PricingError):
            run([line("L1", cost=bad)])
    with pytest.raises(PricingError):
        run([line("L1", pct="-1.00")])
    with pytest.raises(PricingError):
        run([line("L1")], markup="-1.00")


def test_collects_all_errors_named_by_line() -> None:
    with pytest.raises(PricingError) as exc:
        run([line("A", qty="-1"), line("B"), line("C", cost="0.001", pct="2000")], tax="-1")
    fields = _fields(exc)
    assert fields == [
        "settings.tax_rate_pct",
        "lines[A].quantity",
        "lines[C].unit_cost",
        "lines[C].markup_pct",
    ]
    assert exc.value.status_code == 422
    assert exc.value.code == "pricing_invalid"


def test_exponent_notation_accepted_when_integral() -> None:
    r = run([line("a", qty="1E+2", cost="1.00")])
    assert r.lines[0].cost == D("100.00")


# --- AC8 ------------------------------------------------------------------------------------


def test_empty_estimate_zeros() -> None:
    t = run([]).totals
    out = json.loads(totals_out(t).model_dump_json())
    assert set(out.values()) == {"0.00"}
    assert t.groups == ()


def test_qty_zero() -> None:
    r = run([line(qty="0", cost="99.99", pct="50.00")])
    assert (r.lines[0].cost, r.lines[0].markup, r.lines[0].price) == (D("0.00"),) * 3


def test_max_total_ok() -> None:
    r = run([line(qty="1", cost="999999999999.99", pct="0.00")])
    assert r.totals.grand_total == D("999999999999.99")
    assert json.loads(totals_out(r.totals).model_dump_json())["grand_total"] == "999999999999.99"


def test_over_limit_rejected() -> None:
    with pytest.raises(TotalTooLargeError) as exc:
        run([line("a", cost="999999999999.99"), line("b", cost="0.01")])
    assert exc.value.code == "total_too_large"
    assert "999,999,999,999.99" in exc.value.message
    with pytest.raises(TotalTooLargeError):  # line price overflow via markup
        run([line("a", cost="999999999999.99", pct="10.00")])
    with pytest.raises(TotalTooLargeError):  # tax pushes the grand total over
        run([line("a", cost="999999999999.00")], tax="10.00")
    with pytest.raises(TotalTooLargeError):  # optional total on its own
        run(
            [
                line("a", cost="600000000000.00", line_type=LineType.OPTIONAL),
                line("b", cost="600000000000.00", line_type=LineType.OPTIONAL),
            ]
        )


def test_huge_quantity_rejected_not_crashing() -> None:
    with pytest.raises(PricingError):
        run([line(qty="1000000000")])
    with pytest.raises(TotalTooLargeError):
        run([line(qty="999999999.999", cost="999999999999.99")])


def test_1000_lines_under_200ms() -> None:
    rng = random.Random(1)  # noqa: S311
    lines = [
        line(
            str(i),
            qty=f"{rng.randint(0, 9999)}.{rng.randint(0, 999):03d}",
            cost=f"{rng.randint(0, 999)}.{rng.randint(0, 99):02d}",
            group_key=str(i % 10),
        )
        for i in range(1000)
    ]
    start = time.perf_counter()
    price_estimate(lines, settings("12.50", "8.25"))
    assert time.perf_counter() - start < 0.2


def test_order_independent() -> None:
    rng = random.Random(7)  # noqa: S311
    lines = [
        line(
            str(i),
            qty=f"{rng.randint(0, 99)}.{rng.randint(0, 999):03d}",
            cost=f"{rng.randint(0, 99)}.{rng.randint(0, 99):02d}",
            pct=rng.choice([None, "0.00", "7.50", "33.33"]),
            group_key=rng.choice(["x", "y", None]),
            line_type=rng.choice(list(LineType)),
            is_included=rng.random() < 0.5,
            is_taxable=rng.random() < 0.5,
        )
        for i in range(60)
    ]
    base = price_estimate(lines, settings("10.00", "8.25"))
    shuffled = lines[:]
    rng.shuffle(shuffled)
    other = price_estimate(shuffled, settings("10.00", "8.25"))
    key = lambda g: str(g.group_key)  # noqa: E731
    assert sorted(base.totals.groups, key=key) == sorted(other.totals.groups, key=key)
    assert {r.key: r for r in base.lines} == {r.key: r for r in other.lines}
    assert base.totals.groups
    assert base.totals.grand_total == other.totals.grand_total


# --- AC9 ------------------------------------------------------------------------------------


def test_rejects_floats_everywhere() -> None:
    good = line("L")
    for field, bad in (
        ("quantity", 1.5),
        ("unit_cost", 1.5),
        ("markup_pct", 1.5),
        ("quantity", 1),
        ("unit_cost", "1.00"),
        ("quantity", True),
    ):
        kw = {
            "key": "L",
            "group_key": None,
            "quantity": D("1"),
            "unit_cost": D("1.00"),
            "markup_pct": None,
        }
        kw[field] = bad  # type: ignore[assignment]
        with pytest.raises(PricingError) as exc:
            price_estimate([PricingLine(**kw)], settings())  # type: ignore[arg-type]
        assert _fields(exc) == [f"lines[L].{field}"]
    for bad_settings in (
        PricingSettings(1.5, D("0.00")),  # type: ignore[arg-type]
        PricingSettings(D("0.00"), 1.5),  # type: ignore[arg-type]
    ):
        with pytest.raises(PricingError):
            price_estimate([good], bad_settings)
    with pytest.raises(PricingError):
        line_price(1.5, D("1.00"), D("0.00"))  # type: ignore[arg-type]


def test_no_float_in_results() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="15.00")], tax="8.25")
    values = [*vars_of(r.totals), *vars_of(r.lines[0])]
    assert values
    assert all(not isinstance(v, float) for v in values)


def vars_of(obj: object) -> list[object]:
    return [getattr(obj, f) for f in obj.__slots__ if f != "groups"]  # type: ignore[attr-defined]


def test_output_strings() -> None:
    r = run([line(qty="2.500", cost="19.99", pct="15.00", group_key="g")], tax="8.25")
    out = json.loads(totals_out(r.totals).model_dump_json())
    assert out == {
        "cost_total": "49.98",
        "markup_total": "7.50",
        "markup_pct": "15.01",
        "margin_pct": "13.05",
        "price_subtotal": "57.48",
        "allowance_subtotal": "0.00",
        "optional_total": "0.00",
        "alternates_total": "0.00",
        "taxable_subtotal": "57.48",
        "tax": "4.74",
        "grand_total": "62.22",
    }
    g = json.loads(group_totals_out(r.totals.groups[0]).model_dump_json())
    assert g == {"cost": "49.98", "markup": "7.50", "price": "57.48"}


# --- AC10, AC11 -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "half_up", "bankers"),
    [("0.005", "0.01", "0.00"), ("0.015", "0.02", "0.02"), ("0.025", "0.03", "0.02")],
)
def test_half_up_vs_bankers(raw: str, half_up: str, bankers: str) -> None:
    assert D(raw).quantize(D("0.01"), rounding=ROUND_HALF_EVEN) == D(bankers)
    # quantity x cost: the engine rounds half-up at the line
    r = run([line(qty=raw, cost="1.00", pct="0.00")])
    assert r.lines[0].cost == D(half_up)
    # tax at total level
    t = run([line(cost="1.00", pct="0.00")], tax=f"{D(raw) * 100:.2f}")
    assert t.totals.tax == D(half_up)


def test_public_interface_importable() -> None:
    from app.modules.estimates.pricing import (  # noqa: F401
        PricingError,
        PricingLine,
        PricingSettings,
        line_price,
        price_estimate,
    )

    with open(pricing_module.__file__, encoding="utf-8") as f:
        source = f.read()
    assert "sqlalchemy" not in source
    assert "app.core.db" not in source
