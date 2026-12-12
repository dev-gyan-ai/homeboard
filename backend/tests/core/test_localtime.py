"""S1-001 shared helper: organization-local dates and IANA zone validation (DR-0004)."""

from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.localtime import (
    DEFAULT_ORG_TIMEZONE,
    is_valid_timezone,
    local_date,
    valid_timezones,
    zone,
)


def test_local_date_differs_by_zone() -> None:
    at = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
    assert local_date(at, ZoneInfo("America/Los_Angeles")) == date(2026, 12, 11)
    assert local_date(at, ZoneInfo("Pacific/Auckland")) == date(2026, 12, 12)
    assert local_date(at, ZoneInfo("Pacific/Kiritimati")) == date(2026, 12, 12)


def test_local_date_handles_dst_and_offset_inputs() -> None:
    # 2026-03-08 is the US spring-forward day: 06:59Z is 01:59 EST, 07:00Z is 03:00 EDT.
    ny = ZoneInfo("America/New_York")
    assert local_date(datetime(2026, 3, 9, 3, 59, tzinfo=UTC), ny) == date(2026, 3, 8)
    assert local_date(datetime(2026, 3, 9, 4, 0, tzinfo=UTC), ny) == date(2026, 3, 9)
    plus_14 = datetime(2026, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=14)))
    assert local_date(plus_14, ZoneInfo("UTC")) == date(2025, 12, 31)


def test_local_date_rejects_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        local_date(datetime(2026, 12, 12, 6, 0), ZoneInfo("UTC"))


def test_zone_data_is_bundled() -> None:
    """`tzdata` (DR-0004) supplies the database, so common zones always resolve."""
    names = valid_timezones()
    assert len(names) > 400
    assert {"America/New_York", "America/Chicago", "Europe/London", "UTC"} <= names
    assert not any(n.startswith(("posix/", "right/")) for n in names)
    assert "Factory" not in names
    assert "localtime" not in names


@pytest.mark.parametrize(
    "name", ["America/New_York", "America/Indiana/Indianapolis", "UTC", "Asia/Kolkata"]
)
def test_valid_names(name: str) -> None:
    assert is_valid_timezone(name)
    assert zone(name) == ZoneInfo(name)


@pytest.mark.parametrize(
    "name",
    [
        None,
        "",
        " UTC",
        "utc",
        "Nowhere/Land",
        "../etc/passwd",
        "/etc/localtime",
        "x" * 65,
        5,
        "Factory",
        "posix/UTC",
    ],
)
def test_invalid_names_fall_back(name: object) -> None:
    assert not is_valid_timezone(name)
    assert zone(name if isinstance(name, str) else None) == ZoneInfo(DEFAULT_ORG_TIMEZONE)
