"""Fixed-window rate limiting on Redis through the Upstash REST API.

Keys are `{prefix}:{app_env}:{name}:{sha256(identifier)[:32]}`, so raw emails and IPs never sit
in Redis. If Redis is unreachable the limiter logs an error, reports to Sentry and fails open
(availability over strictness; the platform firewall is the backstop).
"""

import hashlib
from typing import Annotated, Any

import httpx
import sentry_sdk
import structlog
from fastapi import Depends

from app.core.config import Settings, get_settings

_log = structlog.get_logger("app.ratelimit")


class RateLimiter:
    def __init__(
        self,
        url: str,
        token: str,
        prefix: str,
        app_env: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._prefix = prefix
        self._env = app_env
        self._http = http

    def key(self, name: str, identifier: str) -> str:
        digest = hashlib.sha256(identifier.encode()).hexdigest()[:32]
        return f"{self._prefix}:{self._env}:{name}:{digest}"

    async def _post(self, path: str, payload: Any) -> Any:
        async def _send(client: httpx.AsyncClient) -> Any:
            response = await client.post(
                f"{self._url}{path}", json=payload, headers=self._headers, timeout=3
            )
            response.raise_for_status()
            return response.json()

        if self._http is not None:
            return await _send(self._http)
        async with httpx.AsyncClient() as client:
            return await _send(client)

    def _unavailable(self, exc: Exception) -> None:
        _log.error("rate_limit_unavailable", error=type(exc).__name__)
        sentry_sdk.capture_exception(exc)

    async def count(self, name: str, identifier: str) -> int:
        """Current count in the window (0 when unknown or Redis is down)."""
        try:
            data = await self._post("", ["GET", self.key(name, identifier)])
            return int(data.get("result") or 0)
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            self._unavailable(exc)
            return 0

    async def hit(self, name: str, identifier: str, window_s: int) -> int:
        """Count one event; the window starts at the first hit. Returns the new count."""
        key = self.key(name, identifier)
        try:
            data = await self._post(
                "/pipeline", [["INCR", key], ["EXPIRE", key, str(window_s), "NX"]]
            )
            return int(data[0]["result"])
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            self._unavailable(exc)
            return 0

    async def decr(self, name: str, identifier: str) -> None:
        """Undo one `hit` (a reservation). Never leaves a negative counter. Fails open."""
        key = self.key(name, identifier)
        try:
            data = await self._post("/pipeline", [["DECR", key]])
            if int(data[0]["result"]) < 0:
                await self._post("", ["DEL", key])
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            self._unavailable(exc)

    async def ttl(self, name: str, identifier: str, default: int = 60) -> int:
        """Seconds until the window resets (`default` when unknown)."""
        try:
            data = await self._post("", ["TTL", self.key(name, identifier)])
            value = int(data.get("result", -1))
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            self._unavailable(exc)
            return default
        return value if value > 0 else default

    async def set_nx(self, name: str, identifier: str, ttl_s: int) -> bool:
        """Set a marker only if absent (one-time-use guards). Fails open (True) if Redis is down."""
        try:
            data = await self._post(
                "", ["SET", self.key(name, identifier), "1", "EX", str(ttl_s), "NX"]
            )
            return bool(data.get("result") == "OK")
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            self._unavailable(exc)
            return True


def get_rate_limiter(settings: Annotated[Settings, Depends(get_settings)]) -> RateLimiter:
    return RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )
