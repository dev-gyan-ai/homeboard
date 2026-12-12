from typing import Any

import httpx
from fastapi import FastAPI

IP_HEADER = "x-test-client-ip"
_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class ApiClient(httpx.AsyncClient):
    """In-process client that behaves like the SPA: echoes the `csrf_token` cookie into the
    `X-CSRF-Token` header on unsafe requests, unless the test sets that header itself."""

    def __init__(self, app: FastAPI, *, auto_csrf: bool = True, **kwargs: Any) -> None:
        super().__init__(transport=httpx.ASGITransport(app=app), base_url="http://test", **kwargs)
        self.auto_csrf = auto_csrf
        self._entered = False

    async def __aenter__(self) -> "ApiClient":
        """Idempotent, so helpers can open the client and tests can still use `async with`."""
        if not self._entered:
            self._entered = True
            await super().__aenter__()
        return self

    def put_cookie(self, name: str, value: str, path: str = "/") -> None:
        """Set a cookie with the same domain the server-set cookies get (host `test`)."""
        domain = next((c.domain for c in self.cookies.jar if c.name == "csrf_token"), "test.local")
        self.cookies.set(name, value, domain=domain, path=path)

    def cookie(self, name: str) -> str | None:
        return next((c.value for c in self.cookies.jar if c.name == name), None)

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        if self.auto_csrf and request.method in _UNSAFE and "x-csrf-token" not in request.headers:
            token = self.cookies.get("csrf_token")
            if token:
                request.headers["x-csrf-token"] = token
        return await super().send(request, **kwargs)


def ip(address: str) -> dict[str, str]:
    """Per-request client IP (the test settings read it from `x-test-client-ip`)."""
    return {IP_HEADER: address}
