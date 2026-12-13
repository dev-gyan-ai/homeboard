"""Estimate money math (S2-003): the single place estimate and change-order money is computed.

Pure functions: no database, no I/O, no tenant context. Everything is exact `Decimal` arithmetic
with half-up rounding to 2 places (`round_half_up`); no float is accepted anywhere. Rounding
happens once per line (cost, markup) and once for tax; totals are sums of rounded line values.
"""

import decimal
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.core.errors import BusinessRuleError, ErrorDetail
from app.core.numbers import round_half_up
from app.modules.estimates.enums import LineType

MONEY_LIMIT = Decimal("1000000000000")  # totals must be < 10^12 (NUMERIC(14,2))
_QUANTITY_MAX = Decimal("999999999.999")  # NUMERIC(12,3)
_MONEY_MAX = Decimal("999999999999.99")
_PERCENT_MAX = Decimal("999.99")
_ZERO = Decimal("0.00")
_HUNDRED = Decimal(100)
_PREC = 50
_TOO_LARGE = "This estimate is larger than 999,999,999,999.99; split it into smaller estimates."

_COUNTED_TYPES = frozenset({LineType.STANDARD, LineType.ALLOWANCE})


class PricingError(BusinessRuleError):
    code = "pricing_invalid"
    default_message = "Some estimate numbers are not valid."


class TotalTooLargeError(PricingError):
    code = "total_too_large"
    default_message = _TOO_LARGE


@dataclass(frozen=True, slots=True)
class PricingLine:
    key: str  # caller's stable id (line UUID as str); used in errors and results
    group_key: str | None
    quantity: Decimal  # >= 0, <= 3 places
    unit_cost: Decimal  # >= 0, <= 2 places
    markup_pct: Decimal | None  # None = inherit the global markup; 0.00 is a real override
    line_type: LineType = LineType.STANDARD
    is_included: bool = False  # only meaningful for OPTIONAL
    is_taxable: bool = True


@dataclass(frozen=True, slots=True)
class PricingSettings:
    global_markup_pct: Decimal
    tax_rate_pct: Decimal


@dataclass(frozen=True, slots=True)
class LineAmounts:
    cost: Decimal
    markup: Decimal
    price: Decimal


@dataclass(frozen=True, slots=True)
class LineResult:
    key: str
    markup_pct_applied: Decimal
    cost: Decimal
    markup: Decimal
    price: Decimal
    counted: bool


@dataclass(frozen=True, slots=True)
class GroupTotals:
    group_key: str | None
    cost: Decimal
    markup: Decimal
    price: Decimal  # counted lines only


@dataclass(frozen=True, slots=True)
class EstimateTotals:
    cost_total: Decimal
    markup_total: Decimal
    price_subtotal: Decimal
    allowance_subtotal: Decimal
    optional_total: Decimal
    alternates_total: Decimal
    taxable_subtotal: Decimal
    tax: Decimal
    grand_total: Decimal
    markup_pct: Decimal
    margin_pct: Decimal
    groups: tuple[GroupTotals, ...]  # ordered by first appearance of group_key in the input


@dataclass(frozen=True, slots=True)
class PricingResult:
    lines: tuple[LineResult, ...]
    totals: EstimateTotals


# --- Validation -----------------------------------------------------------------------------


def _check_decimal(
    value: Any, field: str, places: int, upper: Decimal | None, errors: list[ErrorDetail]
) -> bool:
    """Append one error if `value` is not a valid non-negative Decimal; return True when valid."""

    def fail(message: str, code: str) -> bool:
        errors.append(ErrorDetail(field=field, message=message, code=code))
        return False

    if type(value) is not Decimal:  # floats, ints, strings and bool are all rejected
        return fail("Must be a Decimal number", "invalid_type")
    if not value.is_finite():
        return fail("Must be a finite number", "invalid_number")
    if value < 0:
        return fail("Can't be negative", "negative")
    exponent = value.as_tuple().exponent

    if isinstance(exponent, int) and exponent < -places:
        return fail(f"Use at most {places} decimal places", "too_precise")
    if upper is not None and value > upper:
        return fail(f"Must be at most {upper}", "out_of_range")
    return True


def _validate(lines: Sequence[PricingLine], settings: PricingSettings) -> None:
    errors: list[ErrorDetail] = []
    _check_decimal(
        settings.global_markup_pct, "settings.global_markup_pct", 2, _PERCENT_MAX, errors
    )
    _check_decimal(settings.tax_rate_pct, "settings.tax_rate_pct", 2, _PERCENT_MAX, errors)
    for line in lines:
        prefix = f"lines[{line.key}]"
        _check_decimal(line.quantity, f"{prefix}.quantity", 3, _QUANTITY_MAX, errors)
        _check_decimal(line.unit_cost, f"{prefix}.unit_cost", 2, _MONEY_MAX, errors)
        if line.markup_pct is not None:
            _check_decimal(line.markup_pct, f"{prefix}.markup_pct", 2, _PERCENT_MAX, errors)
        if not isinstance(line.line_type, LineType):
            errors.append(
                ErrorDetail(
                    field=f"{prefix}.line_type", message="Unknown line type", code="invalid_type"
                )
            )
        for flag in ("is_included", "is_taxable"):
            if type(getattr(line, flag)) is not bool:
                errors.append(
                    ErrorDetail(
                        field=f"{prefix}.{flag}",
                        message="Must be true or false",
                        code="invalid_type",
                    )
                )
    if errors:
        raise PricingError("Some estimate numbers are not valid.", details=errors)


def _too_large(field: str) -> TotalTooLargeError:
    return TotalTooLargeError(
        _TOO_LARGE, details=[ErrorDetail(field=field, message=_TOO_LARGE, code="total_too_large")]
    )


def _limit(value: Decimal, field: str) -> Decimal:
    if value >= MONEY_LIMIT:
        raise _too_large(field)
    return value


# --- Rules ----------------------------------------------------------------------------------


def percent_of(numerator: Decimal, denominator: Decimal) -> Decimal:
    """`numerator / denominator x 100`, half-up to 2 places; `0.00` when the denominator is 0."""
    if denominator == 0:
        return _ZERO
    with decimal.localcontext() as ctx:
        ctx.prec = _PREC
        return round_half_up(numerator * _HUNDRED / denominator)


def _amounts(quantity: Decimal, unit_cost: Decimal, markup_pct: Decimal) -> LineAmounts:
    with decimal.localcontext() as ctx:
        ctx.prec = _PREC
        cost = round_half_up(quantity * unit_cost)
        markup = round_half_up(cost * markup_pct / _HUNDRED)
        return LineAmounts(cost=cost, markup=markup, price=cost + markup)


def line_price(quantity: Decimal, unit_cost: Decimal, markup_pct: Decimal) -> LineAmounts:
    """One line: cost rounded once, markup rounded once, price = cost + markup."""
    errors: list[ErrorDetail] = []
    _check_decimal(quantity, "quantity", 3, _QUANTITY_MAX, errors)
    _check_decimal(unit_cost, "unit_cost", 2, _MONEY_MAX, errors)
    _check_decimal(markup_pct, "markup_pct", 2, _PERCENT_MAX, errors)
    if errors:
        raise PricingError("Some estimate numbers are not valid.", details=errors)
    amounts = _amounts(quantity, unit_cost, markup_pct)
    _limit(amounts.price, "price")
    return amounts


def _is_counted(line: PricingLine) -> bool:
    return line.line_type in _COUNTED_TYPES or (
        line.line_type == LineType.OPTIONAL and line.is_included
    )


def price_estimate(lines: Sequence[PricingLine], settings: PricingSettings) -> PricingResult:
    """Price every line and total the estimate. Raises `PricingError`, never a partial result."""
    _validate(lines, settings)
    results: list[LineResult] = []
    with decimal.localcontext() as ctx:
        ctx.prec = _PREC
        cost_total = markup_total = price_subtotal = _ZERO
        allowance = optional = alternates = taxable = _ZERO
        groups: dict[str | None, list[Decimal]] = {}
        for line in lines:
            pct = line.markup_pct if line.markup_pct is not None else settings.global_markup_pct
            amounts = _amounts(line.quantity, line.unit_cost, pct)
            _limit(amounts.price, f"lines[{line.key}].price")
            counted = _is_counted(line)
            results.append(
                LineResult(
                    key=line.key,
                    markup_pct_applied=pct,
                    cost=amounts.cost,
                    markup=amounts.markup,
                    price=amounts.price,
                    counted=counted,
                )
            )
            group = groups.setdefault(line.group_key, [_ZERO, _ZERO, _ZERO])
            if counted:
                cost_total += amounts.cost
                markup_total += amounts.markup
                price_subtotal += amounts.price
                group[0] += amounts.cost
                group[1] += amounts.markup
                group[2] += amounts.price
                if line.is_taxable:
                    taxable += amounts.price
                if line.line_type == LineType.ALLOWANCE:
                    allowance += amounts.price
            elif line.line_type == LineType.OPTIONAL:
                optional += amounts.price
            elif line.line_type == LineType.ALTERNATE:
                alternates += amounts.price

        tax = round_half_up(taxable * settings.tax_rate_pct / _HUNDRED)
        grand_total = price_subtotal + tax
        for name, value in (
            ("cost_total", cost_total),
            ("markup_total", markup_total),
            ("price_subtotal", price_subtotal),
            ("allowance_subtotal", allowance),
            ("optional_total", optional),
            ("alternates_total", alternates),
            ("taxable_subtotal", taxable),
            ("tax", tax),
            ("grand_total", grand_total),
        ):
            _limit(value, name)

    markup_pct = percent_of(markup_total, cost_total)
    margin_pct = percent_of(markup_total, price_subtotal)
    if margin_pct > Decimal("100.00"):  # markup is never negative, so this is a bug
        raise RuntimeError("margin above 100%")
    totals = EstimateTotals(
        cost_total=cost_total,
        markup_total=markup_total,
        price_subtotal=price_subtotal,
        allowance_subtotal=allowance,
        optional_total=optional,
        alternates_total=alternates,
        taxable_subtotal=taxable,
        tax=tax,
        grand_total=grand_total,
        markup_pct=markup_pct,
        margin_pct=margin_pct,
        groups=tuple(GroupTotals(k, v[0], v[1], v[2]) for k, v in groups.items()),
    )
    return PricingResult(lines=tuple(results), totals=totals)
