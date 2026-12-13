"""Shared percent and quantity types and half-up rounding (S2-001).

Request types (`PercentInput`, `QuantityInput`) accept only a JSON string, like `MoneyInput`:
no JSON numbers, signs, exponents, whitespace or non-ASCII digits, and extra decimals are
rejected, never rounded. Response types (`Percent`, `Quantity`) serialize to fixed-decimal
strings. The browser shows the same messages (`src/lib/numbers.ts`).

- percent: `^[0-9]{1,3}(\\.[0-9]{1,2})?$`, 0 to 999.99, NUMERIC(5,2)
- quantity: `^[0-9]{1,9}(\\.[0-9]{1,3})?$`, not negative, NUMERIC(12,3)
"""

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import PlainSerializer, PlainValidator, WithJsonSchema
from pydantic_core import PydanticCustomError
from sqlalchemy import Numeric

PERCENT_SQL = Numeric(5, 2, asdecimal=True)  # 0.00 .. 999.99
QUANTITY_SQL = Numeric(12, 3, asdecimal=True)  # 0.000 .. 999,999,999.999

PERCENT_INVALID = "Enter a percent like 12.50"
PERCENT_RANGE = "Percent must be between 0 and 999.99"
PERCENT_PRECISION = "Use at most 2 decimal places"
QUANTITY_INVALID = "Enter a quantity like 2.5"
QUANTITY_NEGATIVE = "Quantity can't be negative"
QUANTITY_PRECISION = "Use at most 3 decimal places"
QUANTITY_RANGE = "Quantity must be less than 1,000,000,000"

PERCENT_INPUT_PATTERN = r"^[0-9]{1,3}(\.[0-9]{1,2})?$"
QUANTITY_INPUT_PATTERN = r"^[0-9]{1,9}(\.[0-9]{1,3})?$"

_PERCENT_OK = re.compile(r"[0-9]{1,3}(\.[0-9]{1,2})?")
_QUANTITY_OK = re.compile(r"[0-9]{1,9}(\.[0-9]{1,3})?")
_UNSIGNED_DECIMAL = re.compile(r"([0-9]+)(?:\.([0-9]+))?")  # ASCII digits only (never `\d`)
_NEGATIVE_DECIMAL = re.compile(r"-[0-9]+(\.[0-9]+)?")


def round_half_up(value: Decimal, places: int = 2) -> Decimal:
    """Round half away from zero (0.005 becomes 0.01, never banker's rounding). Negative zero
    becomes 0. Only a `Decimal` is accepted: a float already lost the cent."""
    if not isinstance(value, Decimal):
        raise TypeError("round_half_up needs a Decimal")
    result = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return abs(result) if result == 0 else result


def _fixed(value: Decimal, places: int, what: str) -> str:
    # Half-up, never the `format()` default (half-even). Computed values are never negative
    # (S2-003 and S2-006 inputs and markup are all >= 0), so a negative is a bug, not data.
    rounded = round_half_up(value, places)
    if rounded < 0:
        raise ValueError(f"{what} can't be negative")
    return f"{rounded:.{places}f}"


def _percent_out(value: Decimal) -> str:
    return _fixed(value, 2, "Percent")


def _quantity_out(value: Decimal) -> str:
    return _fixed(value, 3, "Quantity")


def _percent(value: Any) -> Decimal:
    if not isinstance(value, str):
        raise PydanticCustomError("percent_invalid", PERCENT_INVALID)
    if _PERCENT_OK.fullmatch(value):
        return Decimal(value).quantize(Decimal("0.01"))
    if _NEGATIVE_DECIMAL.fullmatch(value):
        raise PydanticCustomError("percent_range", PERCENT_RANGE)
    match = _UNSIGNED_DECIMAL.fullmatch(value)
    if match is not None:
        if len(match.group(1).lstrip("0")) > 3:
            raise PydanticCustomError("percent_range", PERCENT_RANGE)
        if len(match.group(2) or "") > 2:
            raise PydanticCustomError("percent_too_precise", PERCENT_PRECISION)
        raise PydanticCustomError("percent_invalid", PERCENT_INVALID)  # too many leading zeros
    raise PydanticCustomError("percent_invalid", PERCENT_INVALID)


def _quantity(value: Any) -> Decimal:
    if not isinstance(value, str):
        raise PydanticCustomError("quantity_invalid", QUANTITY_INVALID)
    if _QUANTITY_OK.fullmatch(value):
        return Decimal(value).quantize(Decimal("0.001"))
    if _NEGATIVE_DECIMAL.fullmatch(value):
        raise PydanticCustomError("quantity_negative", QUANTITY_NEGATIVE)
    match = _UNSIGNED_DECIMAL.fullmatch(value)
    if match is not None:
        if len(match.group(1).lstrip("0")) > 9:
            raise PydanticCustomError("quantity_range", QUANTITY_RANGE)
        if len(match.group(2) or "") > 3:
            raise PydanticCustomError("quantity_too_precise", QUANTITY_PRECISION)
        raise PydanticCustomError("quantity_invalid", QUANTITY_INVALID)  # too many leading zeros
    raise PydanticCustomError("quantity_invalid", QUANTITY_INVALID)


PercentInput = Annotated[
    Decimal,
    PlainValidator(_percent),
    PlainSerializer(_percent_out, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": PERCENT_INPUT_PATTERN}),
]
"""Strict percent for request bodies: a JSON string, 0 to 999.99, at most 2 decimals."""

QuantityInput = Annotated[
    Decimal,
    PlainValidator(_quantity),
    PlainSerializer(_quantity_out, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": QUANTITY_INPUT_PATTERN}),
]
"""Strict quantity for request bodies: a JSON string, not negative, at most 3 decimals."""

Percent = Annotated[
    Decimal,
    PlainSerializer(_percent_out, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": r"^[0-9]{1,7}\.[0-9]{2}$"}),
]
"""Response percent, always 2 decimals. Wider than the input: a computed markup % on a tiny cost
can exceed 999.99 (S2-003)."""

Quantity = Annotated[
    Decimal,
    PlainSerializer(_quantity_out, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": r"^[0-9]{1,9}\.[0-9]{3}$"}),
]
"""Response quantity, always 3 decimals."""
