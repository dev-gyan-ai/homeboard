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
import unicodedata
from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel

from app.core.errors import BusinessRuleError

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
        if isinstance(value, str) and _has_forbidden_characters(value):
            raise InvalidCursorError
    return values


# Control characters (Cc, including NUL) and lone surrogates (Cs). NUL makes Postgres fail with
# "invalid byte sequence" and a lone surrogate can't be encoded as UTF-8, so either would be a 500
# if it reached a query. Tab, newline and carriage return stay allowed: they are harmless in SQL
# and a list may legitimately sort on multi-line text, whose cursors must keep working.
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})
_ALLOWED_CONTROLS = frozenset({"\t", "\n", "\r"})


def _has_forbidden_characters(value: str) -> bool:
    return any(
        unicodedata.category(char) in _FORBIDDEN_CATEGORIES and char not in _ALLOWED_CONTROLS
        for char in value
    )
