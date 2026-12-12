"""S1-011: the object storage adapter (`app/core/storage.py`) against the local MinIO."""

import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from botocore.exceptions import EndpointConnectionError

from app.core import storage
from app.core.config import get_settings


def _key() -> str:
    return f"test/{uuid4()}/original"


def _temp_objects() -> set[Path]:
    return set(Path(tempfile.gettempdir()).glob("obj-*"))


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def test_put_head_delete_round_trip() -> None:
    key = _key()
    assert await storage.head_object(key) is None
    await storage.put_object(key, b"hello", content_type="text/plain")
    info = await storage.head_object(key)
    assert info == storage.ObjectInfo(size=5, content_type="text/plain")
    await storage.delete_object(key)
    assert await storage.head_object(key) is None
    await storage.delete_object(key)  # deleting a missing key is fine


async def test_download_to_temp_respects_max_bytes() -> None:
    key = _key()
    await storage.put_object(key, b"x" * 2048, content_type="image/jpeg")
    path = await storage.download_to_temp(key, max_bytes=4096)
    try:
        assert path.parent == Path(tempfile.gettempdir())
        assert path.read_bytes() == b"x" * 2048
    finally:
        path.unlink()
    before = _temp_objects()
    with pytest.raises(storage.ObjectTooLargeError):
        await storage.download_to_temp(key, max_bytes=1000)
    assert _temp_objects() == before
    await storage.delete_object(key)


def test_presign_put_signs_key_type_and_length() -> None:
    signed = storage.presign_put(
        "a/b/original", content_type="image/png", ttl_s=900, content_length=7
    )
    q = _query(signed.url)
    assert signed.method == "PUT"
    assert signed.headers == {"Content-Type": "image/png"}
    assert q["X-Amz-Expires"] == "900"
    assert q["X-Amz-SignedHeaders"] == "content-length;content-type;host"
    assert "x-amz-checksum" not in signed.url.lower()  # browsers can't send CRC headers
    assert urlsplit(signed.url).netloc == urlsplit(get_settings().s3_public_endpoint_url).netloc


@pytest.mark.parametrize(
    ("content_type", "inline", "disposition", "served_as"),
    [
        ("application/pdf", True, "inline", "application/pdf"),
        ("image/png", True, "inline", "image/png"),
        ("image/webp", False, "attachment", "image/webp"),
        ("image/heic", True, "attachment", "application/octet-stream"),
        ("text/plain", True, "attachment", "application/octet-stream"),
        ("text/html", True, "attachment", "application/octet-stream"),
        ("image/svg+xml", True, "attachment", "application/octet-stream"),
        (None, True, "attachment", "application/octet-stream"),
    ],
)
def test_presign_get_inline_only_for_safe_types(
    content_type: str | None, inline: bool, disposition: str, served_as: str
) -> None:
    url = storage.presign_get(
        "a/b/original", ttl_s=300, download_name="f.x", inline=inline, content_type=content_type
    )
    q = _query(url)
    assert q["response-content-disposition"].split(";")[0] == disposition
    assert q["response-content-type"] == served_as
    assert q["X-Amz-Expires"] == "300"


class _BrokenClient:
    def head_object(self, **_: Any) -> Any:
        raise EndpointConnectionError(endpoint_url="http://storage.invalid")


async def test_storage_outage_is_503_not_500(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage, "_internal", lambda: _BrokenClient())
    with pytest.raises(storage.StorageUnavailableError) as info:
        await storage.head_object("a/b/original")
    assert info.value.status_code == 503
    assert info.value.code == "storage_unavailable"
    assert "storage.invalid" not in info.value.message
