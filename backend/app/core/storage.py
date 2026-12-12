"""Object storage adapter (S3 API: MinIO locally, Cloudflare R2 when deployed). S1-011.

Files never pass through a backend function: the browser PUTs to a presigned URL and downloads
from a short-lived presigned GET. The backend only presigns, checks (`head_object`) and, for
small derivatives (S1-013), reads into the temp directory or writes back.

Keys are always built by the caller from server-side ids; nothing here accepts a client path.

Two boto3 clients are cached per process (a reusable connection pool, not request state):
- internal (`S3_ENDPOINT_URL`) for head/get/put/delete;
- public (`S3_PUBLIC_ENDPOINT_URL`) ONLY for presigning, so the signed Host header matches the
  host the browser uses.

The checksum settings stop newer botocore from adding CRC headers/parameters to presigned URLs,
which browsers can't send and R2/MinIO then reject.
"""

import asyncio
import os
import tempfile
import threading
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import boto3
import structlog
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError

log = structlog.get_logger(__name__)

# Types a browser may display inline. Everything else is forced to a download (attachment) with
# `application/octet-stream`, so a stored file can never run as a page on the storage origin.
INLINE_SAFE_TYPES: frozenset[str] = frozenset(
    {"application/pdf", "image/jpeg", "image/png", "image/gif", "image/webp"}
)
_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})
_CLIENT_LOCK = threading.Lock()


class StorageUnavailableError(ServiceUnavailableError):
    code = "storage_unavailable"
    default_message = "File storage is temporarily unavailable. Try again in a moment."


class ObjectTooLargeError(Exception):
    """`download_to_temp` refused an object larger than `max_bytes`."""


@dataclass(frozen=True)
class PresignedUpload:
    url: str
    method: Literal["PUT"]
    headers: dict[str, str]  # exactly what the browser must send (besides the body)
    expires_at: datetime


@dataclass(frozen=True)
class ObjectInfo:
    size: int
    content_type: str | None


def _config() -> Config:
    return Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        connect_timeout=5,
        read_timeout=30,
        retries={"max_attempts": 3, "mode": "standard"},
    )


@lru_cache(maxsize=4)
def _client(endpoint_url: str, region: str, access_key_id: str, secret_access_key: str) -> Any:
    # A fresh Session per client: boto3's default session is not thread-safe, and calls run in
    # worker threads (asyncio.to_thread).
    with _CLIENT_LOCK:
        session = boto3.session.Session()
        return session.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=_config(),
        )


def _internal() -> Any:
    s = get_settings()
    return _client(s.s3_endpoint_url, s.s3_region, s.s3_access_key_id, s.s3_secret_access_key)


def _public() -> Any:
    s = get_settings()
    return _client(
        s.s3_public_endpoint_url, s.s3_region, s.s3_access_key_id, s.s3_secret_access_key
    )


def _bucket() -> str:
    return get_settings().s3_bucket


def _unavailable(operation: str, exc: Exception) -> StorageUnavailableError:
    code = exc.response.get("Error", {}).get("Code") if isinstance(exc, ClientError) else None
    # Only the operation and the error code: never the URL, key material or the raw message.
    log.warning("storage_error", operation=operation, error=type(exc).__name__, code=code)
    return StorageUnavailableError()


# --- Presigning (local computation, no network) ------------------------------------------------


def presign_put(
    key: str, *, content_type: str, ttl_s: int, content_length: int | None = None
) -> PresignedUpload:
    """A PUT URL for exactly one key and one content type, valid `ttl_s` seconds. With
    `content_length`, the length is signed too, so the store rejects a body of any other size
    (the browser sets Content-Length itself; it is not in the returned headers)."""
    params: dict[str, Any] = {"Bucket": _bucket(), "Key": key, "ContentType": content_type}
    if content_length is not None:
        params["ContentLength"] = content_length
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_s)
    try:
        url = _public().generate_presigned_url(
            "put_object", Params=params, ExpiresIn=ttl_s, HttpMethod="PUT"
        )
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("presign_put", exc) from None
    return PresignedUpload(
        url=str(url), method="PUT", headers={"Content-Type": content_type}, expires_at=expires_at
    )


def _ascii_fallback(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(
        "_" if ch in '"\\;' else ch for ch in folded if ch.isprintable() and ch not in "\r\n"
    ).strip()
    return cleaned or "download"


def content_disposition(download_name: str | None, *, inline: bool) -> str:
    """`attachment|inline; filename="ascii"; filename*=UTF-8''percent-encoded` (RFC 6266/5987).
    No control characters or quotes can reach the header."""
    kind = "inline" if inline else "attachment"
    if not download_name:
        return kind
    printable = "".join(ch for ch in download_name if ch.isprintable())
    encoded = quote(printable, safe="!#$&+-.^_`|~")
    return f"{kind}; filename=\"{_ascii_fallback(printable)}\"; filename*=UTF-8''{encoded}"


def presign_get(
    key: str,
    *,
    ttl_s: int,
    download_name: str | None,
    inline: bool,
    content_type: str | None,
) -> str:
    """A GET URL valid `ttl_s` seconds. `inline` is honored only for PDFs and browser-safe
    images; anything else is an attachment served as `application/octet-stream`."""
    displayable = content_type is not None and content_type in INLINE_SAFE_TYPES
    safe = inline and displayable
    response_type = content_type if displayable and content_type else "application/octet-stream"
    params = {
        "Bucket": _bucket(),
        "Key": key,
        "ResponseContentDisposition": content_disposition(download_name, inline=safe),
        "ResponseContentType": response_type,
    }
    try:
        url = _public().generate_presigned_url(
            "get_object", Params=params, ExpiresIn=ttl_s, HttpMethod="GET"
        )
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("presign_get", exc) from None
    return str(url)


# --- Network calls (run in a worker thread) ---------------------------------------------------


async def head_object(key: str) -> ObjectInfo | None:
    """Size and type of a stored object, or None when it does not exist."""

    def _head() -> ObjectInfo | None:
        try:
            out = _internal().head_object(Bucket=_bucket(), Key=key)
        except ClientError as exc:
            if str(exc.response.get("Error", {}).get("Code")) in _NOT_FOUND_CODES:
                return None
            raise
        return ObjectInfo(size=int(out["ContentLength"]), content_type=out.get("ContentType"))

    try:
        return await asyncio.to_thread(_head)
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("head_object", exc) from None


async def download_to_temp(key: str, *, max_bytes: int) -> Path:
    """Stream an object into a new file under the temp directory; the caller deletes it.
    Raises `ObjectTooLargeError` (and leaves no file) when it is larger than `max_bytes`."""

    def _download() -> Path:
        out = _internal().get_object(Bucket=_bucket(), Key=key)
        if int(out.get("ContentLength") or 0) > max_bytes:
            out["Body"].close()
            raise ObjectTooLargeError
        fd, name = tempfile.mkstemp(dir=tempfile.gettempdir(), prefix="obj-")
        path = Path(name)
        total = 0
        try:
            with os.fdopen(fd, "wb") as handle:
                for chunk in out["Body"].iter_chunks(chunk_size=1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ObjectTooLargeError
                    handle.write(chunk)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path

    try:
        return await asyncio.to_thread(_download)
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("download_to_temp", exc) from None


async def put_object(key: str, data: bytes, *, content_type: str) -> None:
    def _put() -> None:
        _internal().put_object(Bucket=_bucket(), Key=key, Body=data, ContentType=content_type)

    try:
        await asyncio.to_thread(_put)
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("put_object", exc) from None


async def delete_object(key: str) -> None:
    """Delete an object (deleting a missing key is not an error)."""

    def _delete() -> None:
        _internal().delete_object(Bucket=_bucket(), Key=key)

    try:
        await asyncio.to_thread(_delete)
    except (BotoCoreError, ClientError) as exc:
        raise _unavailable("delete_object", exc) from None
