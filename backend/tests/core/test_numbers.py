"""S2-001 AC8: shared percent and quantity types, half-up rounding and `SeedOrigin`."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ValidationError

from app.core.errors import register_exception_handlers
from app.core.numbers import (
    Percent,
    PercentInput,
    Quantity,
    QuantityInput,
    round_half_up,
)
from app.core.seed_origin import SeedOrigin
from tests.helpers.client import ApiClient


class PercentBody(BaseModel):
    value: PercentInput


class QuantityBody(BaseModel):
    value: QuantityInput


class Out(BaseModel):
    pct: Percent
    qty: Quantity


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0", "0.00"), ("12.5", "12.50"), ("999.99", "999.99"), ("007", "7.00"), ("0.01", "0.01")],
)
def test_percent_accepts_plain_strings(raw: str, expected: str) -> None:
    value = PercentBody.model_validate_json(f'{{"value": "{raw}"}}').value
    assert isinstance(value, Decimal)
    assert str(value) == expected


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ('"-1"', "Percent must be between 0 and 999.99"),
        ('"1000"', "Percent must be between 0 and 999.99"),
        ('"1000.5"', "Percent must be between 0 and 999.99"),
        ('"12.345"', "Use at most 2 decimal places"),
        ('"1e2"', "Enter a percent like 12.50"),
        ('" 5"', "Enter a percent like 12.50"),
        ('"+5"', "Enter a percent like 12.50"),
        ('""', "Enter a percent like 12.50"),
        ('"٣"', "Enter a percent like 12.50"),  # Arabic-Indic digit
        ('"5."', "Enter a percent like 12.50"),
        ("12.5", "Enter a percent like 12.50"),
        ("5", "Enter a percent like 12.50"),
        ("null", "Enter a percent like 12.50"),
        ("true", "Enter a percent like 12.50"),
    ],
)
def test_percent_rejects_with_message(raw: str, message: str) -> None:
    with pytest.raises(ValidationError) as caught:
        PercentBody.model_validate_json(f'{{"value": {raw}}}')
    assert message in str(caught.value)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2.5", "2.500"),
        ("0", "0.000"),
        ("999999999.999", "999999999.999"),
        ("3", "3.000"),
        ("0.001", "0.001"),
    ],
)
def test_quantity_accepts_plain_strings(raw: str, expected: str) -> None:
    value = QuantityBody.model_validate_json(f'{{"value": "{raw}"}}').value
    assert isinstance(value, Decimal)
    assert str(value) == expected


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ('"1.0001"', "Use at most 3 decimal places"),
        ('"-0.5"', "Quantity can't be negative"),
        ('"-3"', "Quantity can't be negative"),
        ('"1000000000"', "Quantity must be less than 1,000,000,000"),
        ('"1000000000.5"', "Quantity must be less than 1,000,000,000"),
        ('"1e3"', "Enter a quantity like 2.5"),
        ('"NaN"', "Enter a quantity like 2.5"),
        ('"Infinity"', "Enter a quantity like 2.5"),
        ('" 2"', "Enter a quantity like 2.5"),
        ('"٣"', "Enter a quantity like 2.5"),
        ("2", "Enter a quantity like 2.5"),
        ("2.5", "Enter a quantity like 2.5"),
    ],
)
def test_quantity_rejects_with_message(raw: str, message: str) -> None:
    with pytest.raises(ValidationError) as caught:
        QuantityBody.model_validate_json(f'{{"value": {raw}}}')
    assert message in str(caught.value)


def test_nothing_is_silently_rounded() -> None:
    with pytest.raises(ValidationError):
        PercentBody.model_validate_json('{"value": "12.505"}')
    with pytest.raises(ValidationError):
        QuantityBody.model_validate_json('{"value": "1.0005"}')


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.005", "0.01"),
        ("0.015", "0.02"),
        ("0.025", "0.03"),
        ("2.675", "2.68"),
        ("-1.005", "-1.01"),
        ("0.004", "0.00"),
        ("-0.004", "0.00"),
        ("10", "10.00"),
    ],
)
def test_round_half_up_is_not_bankers_rounding(raw: str, expected: str) -> None:
    assert str(round_half_up(Decimal(raw))) == expected


def test_round_half_up_places_and_types() -> None:
    assert round_half_up(Decimal("1.2345"), 3) == Decimal("1.235")
    assert round_half_up(Decimal("2.5"), 0) == Decimal("3")
    with pytest.raises(TypeError):
        round_half_up(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        round_half_up(2)  # type: ignore[arg-type]


def test_response_types_serialize_fixed_decimals() -> None:
    out = Out(pct=Decimal("12.5"), qty=Decimal("2.5"))
    assert out.model_dump(mode="json") == {"pct": "12.50", "qty": "2.500"}
    # Wider than the input: a computed markup can exceed 999.99.
    assert Out(pct=Decimal("12345.6"), qty=Decimal("1")).model_dump(mode="json")["pct"] == (
        "12345.60"
    )


def test_json_schema_documents_the_limits() -> None:
    props = PercentBody.model_json_schema()["properties"]["value"]
    assert props["pattern"] == r"^[0-9]{1,3}(\.[0-9]{1,2})?$"
    props = QuantityBody.model_json_schema(mode="serialization")["properties"]["value"]
    assert props["type"] == "string"
    out = Out.model_json_schema(mode="serialization")["properties"]
    assert out["pct"]["pattern"] == r"^[0-9]{1,7}\.[0-9]{2}$"
    assert out["qty"]["pattern"] == r"^[0-9]{1,9}\.[0-9]{3}$"


async def test_a_real_route_answers_422_never_500() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/percent")
    async def percent(body: PercentBody) -> dict[str, Any]:
        return {"value": f"{body.value:.2f}"}

    @app.post("/quantity")
    async def quantity(body: QuantityBody) -> dict[str, Any]:
        return {"value": f"{body.value:.3f}"}

    async with ApiClient(app, auto_csrf=False) as c:
        ok = await c.post("/percent", json={"value": "12.5"})
        assert ok.status_code == 200
        assert ok.json() == {"value": "12.50"}
        for url, payload in (
            ("/percent", {"value": 12.5}),
            ("/percent", {"value": "1e400"}),
            ("/percent", {"value": "9" * 5000}),
            ("/percent", {"value": "\u0000"}),
            ("/quantity", {"value": "-1"}),
            ("/quantity", {"value": "9" * 5000}),
            ("/quantity", {"value": ["1"]}),
            ("/quantity", {"value": 2}),
        ):
            response = await c.post(url, json=payload)
            assert response.status_code == 422, (url, payload)
        assert (await c.post("/quantity", json={"value": "2.5"})).json() == {"value": "2.500"}


def test_seed_origin_audit_metadata() -> None:
    origin = SeedOrigin(pack_id="home_builder", pack_version=3)
    assert origin.audit_metadata() == {
        "source": "starter_pack",
        "pack_id": "home_builder",
        "pack_version": 3,
    }
    with pytest.raises(AttributeError):
        origin.pack_id = "x"  # type: ignore[misc]


def test_response_serializers_round_half_up_not_half_even() -> None:
    out = Out(pct=Decimal("0.125"), qty=Decimal("0.0125"))
    assert out.model_dump(mode="json") == {"pct": "0.13", "qty": "0.013"}
    assert Out(pct=Decimal("12.125"), qty=Decimal("2.0005")).model_dump(mode="json") == {
        "pct": "12.13",
        "qty": "2.001",
    }
    assert PercentBody(value="1").model_dump(mode="json") == {"value": "1.00"}


def test_response_serializers_refuse_negative_values() -> None:
    for pct, qty in ((Decimal("-1.5"), Decimal("1")), (Decimal("1"), Decimal("-0.5"))):
        with pytest.raises(ValueError, match="negative"):
            Out(pct=pct, qty=qty).model_dump(mode="json")
    # A value that rounds to zero is not negative.
    assert Out(pct=Decimal("-0.001"), qty=Decimal("0")).model_dump(mode="json")["pct"] == "0.00"


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ('"0001"', "Enter a percent like 12.50"),
        ('"0001.234"', "Use at most 2 decimal places"),
        ('"0001000"', "Percent must be between 0 and 999.99"),
    ],
)
def test_percent_leading_zeros_get_an_honest_message(raw: str, message: str) -> None:
    with pytest.raises(ValidationError) as caught:
        PercentBody.model_validate_json(f'{{"value": {raw}}}')
    assert message in str(caught.value)


def test_quantity_leading_zeros_get_an_honest_message() -> None:
    with pytest.raises(ValidationError) as caught:
        QuantityBody.model_validate_json('{"value": "0000000001.5"}')
    assert "Enter a quantity like 2.5" in str(caught.value)
