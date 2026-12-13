"""Shared strict cursor parsers (app.core.pagination) and text validators (app.core.text)."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import uuid4

import pytest
from pydantic import AfterValidator, BaseModel, ValidationError

from app.core.pagination import (
    InvalidCursorError,
    cursor_date,
    cursor_datetime,
    cursor_decimal,
    cursor_int,
    cursor_uuid,
)
from app.core.text import has_forbidden_characters, multi_line, single_line


def test_cursor_datetime_accepts_what_the_server_writes() -> None:
    for moment in (
        datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 12, 10, 0, 0, 123456, tzinfo=UTC),
        datetime(1, 1, 1, tzinfo=UTC),
        datetime(9999, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
    ):
        assert cursor_datetime(moment.isoformat()) == moment


@pytest.mark.parametrize(
    "value",
    [
        None,
        5,
        "",
        "2026-12-12T10:00:00",  # naive
        "2026-12-12T10:00:00Z",
        "2026-12-12T10:00:00+01:00",  # other offset
        "0001-01-01T00:00:00+14:00",  # overflows on conversion to UTC
        "9999-12-31T23:59:59+01:00",  # other offset (would overflow)
        "2026-12-12T10:00:00.5+00:00",  # not 6 fractional digits
        "2026-13-12T10:00:00+00:00",  # month 13
        "\u0662\u0660\u0662\u0666-12-12T10:00:00+00:00",  # non-ASCII digits
        "2026-W50-5T10:00:00+00:00",
        "infinity",
    ],
)
def test_cursor_datetime_rejects(value: object) -> None:
    with pytest.raises(InvalidCursorError):
        cursor_datetime(value)


def test_cursor_uuid() -> None:
    uid = uuid4()
    assert cursor_uuid(str(uid)) == uid
    for bad in (None, 1, "", str(uid).upper(), f"{{{uid}}}", f"urn:uuid:{uid}", uid.hex, "nope"):
        with pytest.raises(InvalidCursorError):
            cursor_uuid(bad)


def test_cursor_decimal_is_bounded_numeric_14_2() -> None:
    assert cursor_decimal("1250.00") == Decimal("1250.00")
    assert cursor_decimal("-1.50") == Decimal("-1.50")
    assert cursor_decimal("999999999999.99") == Decimal("999999999999.99")
    for bad in (
        None,
        1250,
        "",
        "1250",  # not 2 decimals
        "1250.5",
        "1250.000",
        "+1.00",
        "1e5",
        "1E+2",
        "NaN",
        "Infinity",
        "-Infinity",
        "1000000000000.00",  # 13 integer digits
        "\u0661\u0662\u0663.\u0660\u0660",  # non-ASCII digits
        " 1.00",
    ):
        with pytest.raises(InvalidCursorError):
            cursor_decimal(bad)


def test_cursor_int_is_bounded() -> None:
    assert cursor_int(5) == 5
    assert cursor_int("-7") == -7
    assert cursor_int(2**31 - 1) == 2**31 - 1
    assert cursor_int(10, minimum=0, maximum=10) == 10
    for bad in (True, None, 1.5, "1.5", "", "x", 2**31, -(2**31) - 1, 10**30, "9" * 30):
        with pytest.raises(InvalidCursorError):
            cursor_int(bad)
    with pytest.raises(InvalidCursorError):
        cursor_int(11, minimum=0, maximum=10)


def test_cursor_date_with_range() -> None:
    assert cursor_date("2027-04-01") == date(2027, 4, 1)
    assert cursor_date("0001-01-01") == date.min
    for bad in (
        None,
        3,
        "",
        "2027-4-1",
        "2027-02-30",
        "0000-01-01",
        "2027-04-01T00:00:00",
        "\u0662\u0660\u0662\u0667-\u0660\u0664-\u0660\u0661",
    ):
        with pytest.raises(InvalidCursorError):
            cursor_date(bad)
    with pytest.raises(InvalidCursorError):
        cursor_date("2027-04-01", maximum=date(2026, 1, 1))
    with pytest.raises(InvalidCursorError):
        cursor_date("2020-04-01", minimum=date(2021, 1, 1))


@pytest.mark.parametrize(
    "value", ["a\x00b", "a\x01b", "a\x7fb", "a\x85b", "a\x9fb", "a\tb", "a\nb", "a\ud800b"]
)
def test_single_line_rejects_controls_and_surrogates(value: str) -> None:
    assert has_forbidden_characters(value)
    with pytest.raises(Exception, match="Remove control characters"):
        single_line()(value)


def test_multi_line_allows_breaks_and_tabs_only() -> None:
    assert multi_line()("a\tb\r\nc") == "a\tb\r\nc"
    for bad in ("a\x00b", "a\x0bb", "a\x85b", "a\ud800b"):
        with pytest.raises(Exception, match="Remove control characters"):
            multi_line()(bad)


def test_bidi_is_opt_in() -> None:
    text = "abc\u202edef"
    assert single_line()(text) == text
    assert has_forbidden_characters("\u2066x\u2069", bidi=True)
    with pytest.raises(Exception, match="Remove control characters"):
        single_line(bidi=True)(text)


def test_validator_in_a_model_is_a_422_shaped_error_with_custom_code() -> None:
    class Body(BaseModel):
        title: Annotated[str, AfterValidator(single_line(code="bad", message="Nope."))]

    assert Body(title="fine \u00e9 \u4e2d").title == "fine \u00e9 \u4e2d"
    with pytest.raises(ValidationError) as caught:
        Body(title="x\x00")
    error = caught.value.errors()[0]
    assert error["type"] == "bad"
    assert error["msg"] == "Nope."
