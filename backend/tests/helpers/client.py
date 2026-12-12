from typing import Any

import httpx
from fastapi import FastAPI

IP_HEADER = "x-test-client-ip"
_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_COOKIE_NAMES = ("csrf_token", "__Host-csrf_token")


class ApiClient(httpx.AsyncClient):
    """In-process client that behaves like the SPA: echoes the CSRF cookie (`csrf_token`, or
    `__Host-csrf_token` in Secure environments) into the `X-CSRF-Token` header on unsafe
    requests, unless the test sets that header itself."""

    def __init__(
        self,
        app: FastAPI,
        *,
        auto_csrf: bool = True,
        base_url: str = "http://test",
        **kwargs: Any,
    ) -> None:
        super().__init__(transport=httpx.ASGITransport(app=app), base_url=base_url, **kwargs)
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
        domain = next(
            (c.domain for c in self.cookies.jar if c.name in CSRF_COOKIE_NAMES), "test.local"
        )
        self.cookies.set(name, value, domain=domain, path=path)

    def cookie(self, name: str) -> str | None:
        return next((c.value for c in self.cookies.jar if c.name == name), None)

    def csrf_cookie(self) -> str | None:
        """Whichever CSRF cookie name is present: the contract the SPA follows."""
        return next((v for v in map(self.cookie, CSRF_COOKIE_NAMES) if v), None)

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        if self.auto_csrf and request.method in _UNSAFE and "x-csrf-token" not in request.headers:
            token = self.csrf_cookie()
            if token:
                request.headers["x-csrf-token"] = token
        return await super().send(request, **kwargs)


def ip(address: str) -> dict[str, str]:
    """Per-request client IP (the test settings read it from `x-test-client-ip`)."""
    return {IP_HEADER: address}
