"""S1-001 shared helper: `MoneyInput`, the strict request-only money type."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ValidationError

from app.core.errors import register_exception_handlers
from app.core.money import MoneyInput
from tests.helpers.client import ApiClient


class Body(BaseModel):
    amount: MoneyInput


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10", "10.00"),
        ("10.5", "10.50"),
        ("10.50", "10.50"),
        ("0", "0.00"),
        ("0.01", "0.01"),
        ("007", "7.00"),
        ("999999999999.99", "999999999999.99"),
    ],
)
def test_accepts_plain_strings(raw: str, expected: str) -> None:
    value = Body.model_validate_json(f'{{"amount": "{raw}"}}').amount
    assert isinstance(value, Decimal)
    assert value == Decimal(expected)
    assert str(value) == expected  # quantized to 2 places, no rounding needed
    assert Body(amount=raw).model_dump(mode="json") == {"amount": expected}


_GENERIC = "Enter an amount like 1250.00"


@pytest.mark.parametrize(
    ("json_value", "code", "message"),
    [
        ("10", "money_invalid", _GENERIC),  # JSON number
        ("10.5", "money_invalid", _GENERIC),  # JSON float
        ("true", "money_invalid", _GENERIC),
        ("null", "money_invalid", _GENERIC),
        ('["1"]', "money_invalid", _GENERIC),
        ('"-1"', "money_negative", "Amount can't be negative"),
        ('"-0.50"', "money_negative", "Amount can't be negative"),
        ('"1.005"', "money_too_precise", "Use at most 2 decimal places"),
        ('"1.000"', "money_too_precise", "Use at most 2 decimal places"),
        ('"1e3"', "money_invalid", _GENERIC),
        ('"1E3"', "money_invalid", _GENERIC),
        ('"1234567890123"', "money_invalid", _GENERIC),  # 13 integer digits
        ('""', "money_invalid", _GENERIC),
        ('" 10"', "money_invalid", _GENERIC),
        ('"+10"', "money_invalid", _GENERIC),
        ('"1_000"', "money_invalid", _GENERIC),
        ('"1,000.00"', "money_invalid", _GENERIC),
        ('"10."', "money_invalid", _GENERIC),
        ('".5"', "money_invalid", _GENERIC),
        ('"NaN"', "money_invalid", _GENERIC),
        ('"Infinity"', "money_invalid", _GENERIC),
        ('"\\u0661\\u0662"', "money_invalid", _GENERIC),  # Arabic-Indic digits
        ('"\\uff11\\uff10"', "money_invalid", _GENERIC),  # full-width digits
        ('"' + "9" * 5000 + '"', "money_invalid", _GENERIC),
    ],
)
def test_rejects_everything_else(json_value: str, code: str, message: str) -> None:
    with pytest.raises(ValidationError) as exc:
        Body.model_validate_json(f'{{"amount": {json_value}}}')
    error = exc.value.errors()[0]
    assert error["type"] == code
    assert error["msg"] == message


def test_python_decimal_is_rejected_too() -> None:
    """Request-only: even a Decimal must arrive as a string (responses use `Money`)."""
    with pytest.raises(ValidationError):
        Body(amount=Decimal("1.00"))  # type: ignore[arg-type]


def test_json_schema_is_a_string_pattern() -> None:
    schema = Body.model_json_schema()["properties"]["amount"]
    schema.pop("title", None)
    assert schema == {
        "type": "string",
        "format": "decimal",
        "pattern": r"^[0-9]{1,12}(\.[0-9]{1,2})?$",
    }


async def test_through_a_real_route_errors_are_422() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/amount")
    async def take(body: Body) -> dict[str, str]:
        return {"amount": f"{body.amount:.2f}"}

    async with ApiClient(app) as c:
        ok = await c.post("/amount", json={"amount": "1250.5"})
        bad: list[Any] = [
            await c.post("/amount", json={"amount": value})
            for value in (1250.5, "1e999", "9" * 100_000, "-3", "1.999")
        ]
    assert ok.status_code == 200
    assert ok.json() == {"amount": "1250.50"}
    for response in bad:
        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["field"] == "body.amount"
