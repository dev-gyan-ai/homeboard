"""Keyset (cursor) pagination helpers shared by every list endpoint (S1-001).

Endpoints declare a named page model so OpenAPI names stay clean:

    class ProjectPage(CursorPage[ProjectOut]): ...

    async def list_projects(cursor: CursorParam = None, limit: LimitParam = DEFAULT_LIMIT): ...

A cursor is base64url(JSON array) of the sort-key values of the last item. It is opaque to the
client and never trusted: `decode_cursor` checks its shape, and the caller converts each value to
its column type (a conversion failure must raise `InvalidCursorError` too). No OFFSET paging.

Tenancy rule: cursors are unsigned, so a client can put any values in one, including another
organization's ids. That is safe only because cursor values are used purely as **sort bounds**
(`WHERE (sort_col, id) < (:v, :id)`) inside a query that is already scoped to
`ctx.organization_id` through `TenantContext`. Never use a cursor value as a lookup id
(`db.get(Model, cursor_id)`, `WHERE id = :cursor_id`, or a join on it), and never run a keyset
query without the organization filter.
"""

import base64
import binascii
import json
import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel

from app.core.errors import BusinessRuleError
from app.core.text import has_forbidden_characters

DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_CURSOR_LENGTH = 500

CursorValue = str | int | UUID | date | datetime | None


class InvalidCursorError(BusinessRuleError):
    code = "invalid_cursor"
    default_message = "This page link is no longer valid. Start from the first page."


class CursorPage[T](BaseModel):
    items: list[T]
    next_cursor: str | None


CursorParam = Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)]
LimitParam = Annotated[int, Query(ge=1, le=MAX_LIMIT)]


def _plain(value: CursorValue) -> str | int | None:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):  # bool is an int subclass; never a sort key
        raise TypeError("a cursor value can't be a bool")
    if isinstance(value, int):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    raise TypeError(f"unsupported cursor value type {type(value).__name__}")


def encode_cursor(values: Sequence[CursorValue]) -> str:
    raw = json.dumps([_plain(v) for v in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None, *, arity: int) -> list[Any] | None:
    """`None` for no cursor (first page); otherwise the `arity` JSON values (str, int or None).
    Anything else, including a cursor of the wrong length or a string value holding NUL, another
    control character (tab, newline and carriage return excepted) or a lone surrogate, raises
    `InvalidCursorError` (422)."""
    if cursor is None:
        return None
    if not cursor or len(cursor) > MAX_CURSOR_LENGTH or not cursor.isascii():
        raise InvalidCursorError
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        values = json.loads(raw.decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise InvalidCursorError from None
    if not isinstance(values, list) or len(values) != arity:
        raise InvalidCursorError
    for value in values:
        if value is not None and (isinstance(value, bool) or not isinstance(value, str | int)):
            raise InvalidCursorError
        # Tab, newline and carriage return stay allowed: a list may sort on multi-line text.
        if isinstance(value, str) and has_forbidden_characters(value, multiline=True):
            raise InvalidCursorError
    return values


# --- Strict cursor value parsers --------------------------------------------------------------
# `decode_cursor` only checks the shape. These convert one decoded value to its column type and
# accept only the exact text `encode_cursor` writes (ASCII digits, never `\d`), so every
# conversion the driver would do happens here, inside a `try`, and any failure is a 422
# `invalid_cursor` instead of a 500 raised later by asyncpg or Postgres.
_CURSOR_MOMENT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?\+00:00"
)
_CURSOR_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CURSOR_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_CURSOR_DECIMAL = re.compile(r"-?[0-9]{1,12}\.[0-9]{2}")  # NUMERIC(14,2): 12 integer digits
_CURSOR_INT = re.compile(r"-?[0-9]{1,18}")


def cursor_datetime(value: object) -> datetime:
    """An aware UTC datetime from `datetime.isoformat()` of a UTC value (`+00:00`, microseconds
    only when non-zero). Other offsets, `Z` and week dates are rejected."""
    if not isinstance(value, str) or not _CURSOR_MOMENT.fullmatch(value):
        raise InvalidCursorError
    try:
        moment = datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError):
        raise InvalidCursorError from None
    return moment


def cursor_uuid(value: object) -> UUID:
    """A UUID from its canonical lower-case hyphenated form (`str(UUID)`) only."""
    if not isinstance(value, str) or not _CURSOR_UUID.fullmatch(value):
        raise InvalidCursorError
    try:
        return UUID(value)
    except ValueError:
        raise InvalidCursorError from None


def cursor_decimal(value: object) -> Decimal:
    """A finite NUMERIC(14,2) value from `str(Decimal)`: exactly 2 decimals, at most 12 integer
    digits (no exponent, `NaN`, `Infinity`, `+` sign or non-ASCII digits)."""
    if not isinstance(value, str) or not _CURSOR_DECIMAL.fullmatch(value):
        raise InvalidCursorError
    try:
        return Decimal(value)
    except InvalidOperation:
        raise InvalidCursorError from None


def cursor_int(value: object, *, minimum: int = -(2**31), maximum: int = 2**31 - 1) -> int:
    """An int (JSON number or its decimal string) within `[minimum, maximum]`; never a bool."""
    if isinstance(value, str) and _CURSOR_INT.fullmatch(value):
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise InvalidCursorError
    return value


def cursor_date(value: object, *, minimum: date = date.min, maximum: date = date.max) -> date:
    """A date from `date.isoformat()` (`YYYY-MM-DD`) within `[minimum, maximum]`."""
    if not isinstance(value, str) or not _CURSOR_DATE.fullmatch(value):
        raise InvalidCursorError
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise InvalidCursorError from None
    if not minimum <= parsed <= maximum:
        raise InvalidCursorError
    return parsed
