"""S1-001 shared helper: keyset cursor pagination."""

import base64
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.core.errors import register_exception_handlers
from app.core.pagination import (
    DEFAULT_LIMIT,
    CursorPage,
    CursorParam,
    InvalidCursorError,
    LimitParam,
    decode_cursor,
    encode_cursor,
)
from tests.helpers.client import ApiClient


def test_round_trip() -> None:
    uid = uuid4()
    values = ["Name", 42, uid, date(2026, 12, 12), datetime(2026, 12, 12, 6, tzinfo=UTC), None]
    cursor = encode_cursor(values)
    assert not set(cursor) & {"=", "+", "/"}
    assert decode_cursor(cursor, arity=6) == [
        "Name",
        42,
        str(uid),
        "2026-12-12",
        "2026-12-12T06:00:00+00:00",
        None,
    ]
    assert UUID(decode_cursor(cursor, arity=6)[2]) == uid  # type: ignore[index]


def test_no_cursor_is_first_page() -> None:
    assert decode_cursor(None, arity=2) is None


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "!!!",
        "not base64 at all",
        _b64(b"not json"),
        _b64(b'{"a": 1}'),  # not a list
        _b64(b'["one"]'),  # wrong arity
        _b64(b'["a", "b", "c"]'),
        _b64(b'[1.5, "x"]'),  # float
        _b64(b'[true, "x"]'),  # bool
        _b64(b'[["nested"], "x"]'),
        _b64(b'[1e999, "x"]'),  # inf
        _b64(b"\xff\xfe"),  # not UTF-8
        "é" * 10,  # non-ASCII
        "A" * 501,
    ],
)
def test_bad_cursor_is_invalid(cursor: str) -> None:
    with pytest.raises(InvalidCursorError) as exc:
        decode_cursor(cursor, arity=2)
    assert exc.value.status_code == 422
    assert exc.value.code == "invalid_cursor"


@pytest.mark.parametrize(
    "value",
    [
        "a\u0000",  # NUL: Postgres rejects it ("invalid byte sequence"), a 500 otherwise
        "\u0000",
        "a\u0007b",  # BEL
        "\u001b[0m",  # ESC
        "a\u007f",  # DEL
        "a\u0085",  # C1 control (NEL)
        "a\ud800",  # lone high surrogate: can't be encoded as UTF-8
        "\udc00b",  # lone low surrogate
    ],
)
@pytest.mark.parametrize("position", [0, 1])
def test_control_characters_or_surrogates_in_a_value_are_invalid(value: str, position: int) -> None:
    values: list[str] = ["ok", str(uuid4())]
    values[position] = value
    cursor = encode_cursor(values)
    with pytest.raises(InvalidCursorError) as exc:
        decode_cursor(cursor, arity=2)
    assert exc.value.code == "invalid_cursor"


def test_raw_escaped_nul_in_json_is_invalid() -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(_b64(b'["a\\u0000", 1]'), arity=2)


@pytest.mark.parametrize("value", ["line one\nline two", "a\tb", "a\r\nb", "Zoë 名前 ✓"])
def test_tab_newline_and_non_ascii_text_still_round_trip(value: str) -> None:
    assert decode_cursor(encode_cursor([value, 7]), arity=2) == [value, 7]


async def test_nul_cursor_is_422_through_a_real_route() -> None:
    async with ApiClient(_app()) as client:
        r = await client.get("/items", params={"cursor": encode_cursor(["x\u0000"])})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_cursor"


def test_encode_rejects_unsupported_values() -> None:
    with pytest.raises(TypeError):
        encode_cursor([True])
    with pytest.raises(TypeError):
        encode_cursor([1.5])  # type: ignore[list-item]


class Item(BaseModel):
    id: int


class ItemPage(CursorPage[Item]):
    pass


def _app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/items")
    async def list_items(cursor: CursorParam = None, limit: LimitParam = DEFAULT_LIMIT) -> ItemPage:
        after = decode_cursor(cursor, arity=1)
        start = int(after[0]) + 1 if after else 0
        ids = list(range(start, min(start + limit, 7)))
        nxt = encode_cursor([ids[-1]]) if ids and ids[-1] < 6 else None
        return ItemPage(items=[Item(id=i) for i in ids], next_cursor=nxt)

    return app


async def test_pages_through_a_real_route() -> None:
    async with ApiClient(_app()) as c:
        first = (await c.get("/items", params={"limit": 4})).json()
        second = (await c.get("/items", params={"limit": 4, "cursor": first["next_cursor"]})).json()
    assert [i["id"] for i in first["items"]] == [0, 1, 2, 3]
    assert [i["id"] for i in second["items"]] == [4, 5, 6]
    assert second["next_cursor"] is None


@pytest.mark.parametrize(
    "params",
    [
        {"cursor": "garbage!"},
        {"cursor": "A" * 501},
        {"limit": 0},
        {"limit": 101},
        {"limit": "ten"},
        {"limit": "1e2"},
        {"limit": 10**30},
    ],
)
async def test_bad_cursor_or_limit_is_422(params: dict[str, object]) -> None:
    async with ApiClient(_app()) as c:
        response = await c.get("/items", params=params)  # type: ignore[arg-type]
    assert response.status_code == 422


async def test_bad_cursor_error_code() -> None:
    async with ApiClient(_app()) as c:
        response = await c.get("/items", params={"cursor": "garbage!"})
    assert response.json()["error"]["code"] == "invalid_cursor"


def test_openapi_name_of_named_page() -> None:
    schemas = _app().openapi()["components"]["schemas"]
    assert "ItemPage" in schemas
    assert set(schemas["ItemPage"]["properties"]) == {"items", "next_cursor"}
