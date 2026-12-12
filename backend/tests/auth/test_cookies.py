from fastapi import Response

from app.core.config import Settings
from app.modules.auth.cookies import clear_session_cookies, set_session_cookies
from app.modules.auth.service import create_session  # noqa: F401
from tests.auth.helpers import cookies_of


def _issued(settings: Settings):  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime
    from uuid import uuid4

    from app.modules.auth.cookies import IssuedSession

    now = datetime.now(UTC)
    return IssuedSession(uuid4(), uuid4(), "a", "r", "c", now, now)


def _headers(response: Response) -> list[str]:
    return [v.decode() for k, v in response.raw_headers if k == b"set-cookie"]


def test_secure_outside_local(settings: Settings) -> None:
    for env, secure in (
        ("staging", True),
        ("production", True),
        ("preview", True),
        ("local", False),
    ):
        conf = settings.model_copy(update={"app_env": env})
        response = Response()
        set_session_cookies(response, _issued(conf), conf)
        headers = _headers(response)
        assert len(headers) == 3
        assert all(("; Secure" in h) is secure for h in headers), (env, headers)
        assert all("SameSite=lax" in h for h in headers)
        assert all("Domain" not in h for h in headers)

        cleared = Response()
        clear_session_cookies(cleared, conf)
        gone = _headers(cleared)
        assert len(gone) == 3
        assert all("Max-Age=0" in h for h in gone)
        assert all(("; Secure" in h) is secure for h in gone)
        paths = sorted(h.split("Path=")[1].split(";")[0] for h in gone)
        assert paths == ["/", "/api", "/api/v1/auth"]


def test_only_csrf_cookie_is_readable_by_javascript(settings: Settings) -> None:
    response = Response()
    set_session_cookies(response, _issued(settings), settings)
    by_name = {h.split("=")[0]: h for h in _headers(response)}
    assert "HttpOnly" in by_name["access_token"]
    assert "HttpOnly" in by_name["refresh_token"]
    assert "HttpOnly" not in by_name["csrf_token"]
    assert cookies_of is not None
