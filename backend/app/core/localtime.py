"""Organization-local dates (S1-001, DR-0004).

Zone data comes from stdlib `zoneinfo`, backed by the `tzdata` package, so it is the same in
Docker, CI and on Vercel. Never compute "today" from the server clock's zone or the browser's:
use `orgs.service.org_today`, which calls `local_date` with the organization's zone.
"""

from datetime import date, datetime
from functools import lru_cache
from typing import TypeGuard
from zoneinfo import ZoneInfo, available_timezones

DEFAULT_ORG_TIMEZONE = "America/New_York"
TIMEZONE_MAX_LENGTH = 64

# Entries of the zone database that are not zones a person would pick.
_NOT_ZONES = frozenset({"Factory", "localtime", "posixrules"})


@lru_cache(maxsize=1)
def valid_timezones() -> frozenset[str]:
    """Every IANA zone name accepted from users (canonical names and the standard aliases)."""
    return frozenset(
        name
        for name in available_timezones()
        if name not in _NOT_ZONES and not name.startswith(("posix/", "right/"))
    )


def is_valid_timezone(name: object) -> TypeGuard[str]:
    """True for a known IANA name. Pure set lookup: user input never reaches the file system."""
    return (
        isinstance(name, str) and 0 < len(name) <= TIMEZONE_MAX_LENGTH and name in valid_timezones()
    )


def zone(name: str | None) -> ZoneInfo:
    """The zone for a stored name, or `DEFAULT_ORG_TIMEZONE` when it is missing or unknown."""
    return ZoneInfo(name if is_valid_timezone(name) else DEFAULT_ORG_TIMEZONE)


def local_date(at: datetime, tz: ZoneInfo) -> date:
    """The calendar date of the instant `at` in `tz`. `at` must be timezone-aware."""
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("local_date needs a timezone-aware datetime")
    return at.astimezone(tz).date()
