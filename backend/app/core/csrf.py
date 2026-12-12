"""CSRF double-submit: unsafe /api/v1 requests must echo the CSRF cookie in a header.

Cookie-name contract (the SPA reads whichever of the two is present):
- Secure environments (anything but local and test): `__Host-csrf_token`. The `__Host-` prefix
  makes browsers accept it only with `Secure`, `Path=/` and no `Domain`, so a sibling subdomain
  can't plant a known value (cookie tossing).
- local and test (plain http): `csrf_token`.
The header is always `X-CSRF-Token`. The check reads only the name for the current environment.
"""

import hmac
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import CsrfError

CSRF_COOKIE = "csrf_token"
CSRF_COOKIE_SECURE = "__Host-csrf_token"
CSRF_HEADER = "X-CSRF-Token"
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# (method, path) pairs that cannot carry the header, e.g. the OIDC form_post callback (S0-008).
CSRF_EXEMPT: frozenset[tuple[str, str]] = frozenset()


def csrf_cookie_name(settings: Settings) -> str:
    return CSRF_COOKIE_SECURE if settings.cookie_secure else CSRF_COOKIE


async def verify_csrf(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> None:
    if request.method not in _UNSAFE or (request.method, request.url.path) in CSRF_EXEMPT:
        return
    cookie = request.cookies.get(csrf_cookie_name(settings), "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie.encode(), header.encode()):
        raise CsrfError
