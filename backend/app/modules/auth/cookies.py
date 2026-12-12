"""Session cookies. Tokens only ever travel in cookies, never in a response body.

| cookie        | HttpOnly | SameSite | Path          | Max-Age         |
| access_token  | yes      | Lax      | /api          | access TTL      |
| refresh_token | yes      | Lax      | /api/v1/auth  | refresh TTL     |
| csrf_token    | no (JS)  | Lax      | /             | refresh TTL     |

`Secure` is set outside local and test; no `Domain` attribute (host-only cookies).
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import Request, Response

from app.core.config import Settings
from app.core.csrf import CSRF_COOKIE
from app.core.security import new_token

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
ACCESS_PATH = "/api"
REFRESH_PATH = "/api/v1/auth"


@dataclass(frozen=True, slots=True)
class IssuedSession:
    session_id: UUID
    user_id: UUID
    access_token: str
    refresh_token: str
    csrf_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


def set_session_cookies(response: Response, issued: IssuedSession, settings: Settings) -> None:
    secure = settings.cookie_secure
    response.set_cookie(
        ACCESS_COOKIE,
        issued.access_token,
        max_age=settings.access_token_ttl_seconds,
        path=ACCESS_PATH,
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        path=REFRESH_PATH,
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    _set_csrf(response, issued.csrf_token, settings)


def _set_csrf(response: Response, value: str, settings: Settings) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        value,
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/",
        httponly=False,  # the SPA echoes it in the X-CSRF-Token header
        secure=settings.cookie_secure,
        samesite="lax",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    secure = settings.cookie_secure
    response.delete_cookie(
        ACCESS_COOKIE, path=ACCESS_PATH, httponly=True, secure=secure, samesite="lax"
    )
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_PATH, httponly=True, secure=secure, samesite="lax"
    )
    response.delete_cookie(CSRF_COOKIE, path="/", httponly=False, secure=secure, samesite="lax")


def ensure_csrf_cookie(request: Request, response: Response, settings: Settings) -> None:
    """Set a CSRF cookie if the browser has none."""
    if not request.cookies.get(CSRF_COOKIE):
        _set_csrf(response, new_token(), settings)
