"""Shared money type: Decimal in Python, 2-decimal string in JSON, NUMERIC(14,2) in SQL.

Input contract: a Decimal, an int, or a plain decimal string matching
`-?<1-12 ASCII digits>[.<1-10 digits>]`
(so "10", "10.5" and "1.005" are accepted; no exponent, underscores, "+" sign or whitespace).
Extra decimals are rounded half up at the cent. Floats are rejected. Output is always a string
with exactly two decimals.
"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BeforeValidator,
    PlainSerializer,
    PlainValidator,
    WithJsonSchema,
)
from pydantic_core import PydanticCustomError
from sqlalchemy import Numeric

CENT = Decimal("0.01")
_LIMIT = Decimal(10) ** 12  # NUMERIC(14,2): 12 integer digits
_INPUT_RE = re.compile(r"-?[0-9]{1,12}(\.[0-9]{1,10})?")  # ASCII digits only

MONEY_SQL = Numeric(14, 2, asdecimal=True)


def quantize_money(value: Decimal) -> Decimal:
    """Round half away from zero to the cent (negative zero becomes 0.00)."""
    result = value.quantize(CENT, rounding=ROUND_HALF_UP)
    return Decimal("0.00") if result == 0 else result


def _coerce(value: Any) -> Decimal:
    if isinstance(value, float | bool):
        raise ValueError("Money must be sent as a string")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        if not _INPUT_RE.fullmatch(value):
            raise ValueError("Money must be a plain decimal number such as 10.50")
        result = Decimal(value)
    else:
        raise ValueError("Money must be sent as a string")
    if not result.is_finite():
        raise ValueError("Money must be a finite number")
    return result


def _quantize_and_bound(value: Decimal) -> Decimal:
    # Range check on the unrounded value first: quantize() overflows on huge exponents.
    if abs(value) >= _LIMIT:
        raise ValueError("Money amount is out of range")
    try:
        result = quantize_money(value)
    except InvalidOperation:
        raise ValueError("Money amount is out of range") from None
    if abs(result) >= _LIMIT:
        raise ValueError("Money amount is out of range")
    return result


Money = Annotated[
    Decimal,
    BeforeValidator(_coerce),
    AfterValidator(_quantize_and_bound),
    PlainSerializer(lambda d: f"{quantize_money(d):.2f}", return_type=str, when_used="json"),
    WithJsonSchema(
        {"type": "string", "format": "decimal", "pattern": r"^-?[0-9]{1,12}(\.[0-9]{1,10})?$"}
    ),
]


# --- Request-only strict input (S1-001) ---------------------------------------------------------

_STRICT_RE = re.compile(r"[0-9]{1,12}(\.[0-9]{1,2})?")  # ASCII digits only (never `\d`)
_NEGATIVE_RE = re.compile(r"-[0-9]{1,12}(\.[0-9]+)?")
_TOO_PRECISE_RE = re.compile(r"[0-9]{1,12}\.[0-9]{3,}")
MONEY_INPUT_PATTERN = r"^[0-9]{1,12}(\.[0-9]{1,2})?$"


def _strict_money(value: Any) -> Decimal:
    """Only a JSON string such as "1250" or "1250.50": no numbers, signs, exponents or a third
    decimal, and no rounding. Returns the amount quantized to 2 places."""
    if not isinstance(value, str):
        raise PydanticCustomError("money_invalid", "Enter an amount like 1250.00")
    if _STRICT_RE.fullmatch(value):
        return Decimal(value).quantize(CENT)
    if _NEGATIVE_RE.fullmatch(value):
        raise PydanticCustomError("money_negative", "Amount can't be negative")
    if _TOO_PRECISE_RE.fullmatch(value):
        raise PydanticCustomError("money_too_precise", "Use at most 2 decimal places")
    raise PydanticCustomError("money_invalid", "Enter an amount like 1250.00")


MoneyInput = Annotated[
    Decimal,
    PlainValidator(_strict_money),
    PlainSerializer(lambda d: f"{quantize_money(d):.2f}", return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "format": "decimal", "pattern": MONEY_INPUT_PATTERN}),
]
"""Strict non-negative amount for request bodies (S1-001). Responses keep using `Money`."""
