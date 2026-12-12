"""CSRF double-submit: unsafe /api/v1 requests must echo the `csrf_token` cookie in a header."""

import hmac

from fastapi import Request

from app.core.errors import CsrfError

CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# (method, path) pairs that cannot carry the header, e.g. the OIDC form_post callback (S0-008).
CSRF_EXEMPT: frozenset[tuple[str, str]] = frozenset()


async def verify_csrf(request: Request) -> None:
    if request.method not in _UNSAFE or (request.method, request.url.path) in CSRF_EXEMPT:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie.encode(), header.encode()):
        raise CsrfError
