from decimal import Decimal

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.money import Money, quantize_money


class Line(BaseModel):
    amount: Money


def dump(value: object) -> str:
    return str(Line.model_validate({"amount": value}).model_dump(mode="json")["amount"])


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10.5", "10.50"),
        (Decimal("1.005"), "1.01"),
        ("-1.005", "-1.01"),
        (10, "10.00"),
        ("0.004", "0.00"),
        ("999999999999.99", "999999999999.99"),
    ],
)
def test_money_serializes_two_decimals_half_up(value: object, expected: str) -> None:
    assert dump(value) == expected


def test_serializer_rounds_unvalidated_decimal_half_up() -> None:
    line = Line.model_construct(amount=Decimal("1.005"))
    assert line.model_dump(mode="json")["amount"] == "1.01"


def test_float_rejected() -> None:
    with pytest.raises(ValidationError):
        Line.model_validate({"amount": 1.5})
    with pytest.raises(ValidationError):
        Line.model_validate_json('{"amount": 1.5}')


@pytest.mark.parametrize(
    "value", [10**12, "1000000000000.00", "-1000000000000", "abc", "NaN", True]
)
def test_invalid_or_out_of_range_rejected(value: object) -> None:
    with pytest.raises(ValidationError):
        Line.model_validate({"amount": value})


def test_json_schema_is_string() -> None:
    schema = TypeAdapter(Money).json_schema()
    assert schema["type"] == "string"
    assert schema["format"] == "decimal"


def test_quantize_money_half_up() -> None:
    assert quantize_money(Decimal("2.675")) == Decimal("2.68")
    assert quantize_money(Decimal("-2.675")) == Decimal("-2.68")


def test_python_dump_keeps_decimal() -> None:
    line = Line.model_validate({"amount": "1.005"})
    assert line.model_dump()["amount"] == Decimal("1.01")
    assert isinstance(line.model_dump()["amount"], Decimal)


@pytest.mark.parametrize("value", ["-0.001", "-0", "-0.00", Decimal("-0.004")])
def test_negative_zero_normalized(value: object) -> None:
    assert dump(value) == "0.00"
    assert str(Line.model_validate({"amount": value}).amount) == "0.00"


@pytest.mark.parametrize(
    "value",
    [
        "1e30",
        "1E+999999",
        "9" * 29,
        "1_000.5",
        "1e2",
        " 10 ",
        "+10",
        "+1",
        "10.",
        ".5",
        "1,000",
        "1,000.00",
        "",
        "1" * 13,
        Decimal("1E+999999"),
        Decimal("Infinity"),
        Decimal("NaN"),
        10**30,
    ],
)
def test_malformed_or_huge_input_is_validation_error(value: object) -> None:
    with pytest.raises(ValidationError):
        Line.model_validate({"amount": value})
    if isinstance(value, str):
        with pytest.raises(ValidationError):
            Line.model_validate_json(f'{{"amount": "{value}"}}')


@pytest.mark.parametrize(
    ("value", "expected"),
    [("10", "10.00"), ("10.5", "10.50"), ("-3", "-3.00"), ("0", "0.00"), ("12.345", "12.35")],
)
def test_integer_and_short_decimal_strings_accepted(value: str, expected: str) -> None:
    assert dump(value) == expected


_ARABIC_10 = chr(0x0661) + chr(0x0660)


@pytest.mark.parametrize(
    "value", [_ARABIC_10, "1" + chr(0x0660) + ".00", "10." + chr(0x0665), "1." + "1" * 11]
)
def test_non_ascii_digits_and_long_fractions_rejected(value: str) -> None:
    """Review S0-004 round 2, A1/A2: only ASCII digits, at most 10 decimal places."""
    with pytest.raises(ValidationError):
        Line.model_validate({"amount": value})


def test_ten_decimal_places_accepted() -> None:
    assert dump("1.0049999999") == "1.00"
