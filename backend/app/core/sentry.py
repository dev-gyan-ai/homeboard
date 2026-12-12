"""Sentry initialisation: only when a DSN is configured.

Auth code handles plaintext passwords and live tokens, so nothing from local variables or
request bodies may leave the process: `include_local_variables=False`, and a denylist scrubber
as a second line of defence.
"""

from collections.abc import Callable
from typing import Any

import sentry_sdk
import structlog
from sentry_sdk.scrubber import DEFAULT_DENYLIST, EventScrubber

from app.core.config import Settings

SENSITIVE_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "csrf",
    "api_key",
)
FILTERED = "[Filtered]"


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: FILTERED
            if isinstance(key, str) and any(f in key.lower() for f in SENSITIVE_FRAGMENTS)
            else _scrub(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


def _without_query(url: Any) -> Any:
    return url.split("?", 1)[0].split("#", 1)[0] if isinstance(url, str) else url


def _drop_query_strings(event: Any) -> None:
    """Query strings can carry one-time codes (the OIDC callback's `code` and `state`, emailed
    links), and the denylist above only matches key names, so they are dropped everywhere:
    from the request and from the URLs of HTTP breadcrumbs."""
    if not isinstance(event, dict):
        return
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("query_string", None)
        if "url" in request:
            request["url"] = _without_query(request["url"])
    breadcrumbs = event.get("breadcrumbs")
    values = breadcrumbs.get("values") if isinstance(breadcrumbs, dict) else breadcrumbs
    if isinstance(values, list):
        for crumb in values:
            data = crumb.get("data") if isinstance(crumb, dict) else None
            if isinstance(data, dict):
                data.pop("http.query", None)
                data.pop("http.fragment", None)
                if "url" in data:
                    data["url"] = _without_query(data["url"])


def scrub_event(event: Any, hint: Any) -> Any:
    """`before_send`: mask the value of any key that looks like a credential, and drop query
    strings."""
    scrubbed = _scrub(event)
    _drop_query_strings(scrubbed)
    return scrubbed


def init_sentry(settings: Settings, transport: Callable[..., Any] | Any = None) -> bool:
    if not settings.sentry_dsn:
        structlog.get_logger("app.sentry").info("error_reporting_disabled")
        return False
    extra: dict[str, Any] = {"transport": transport} if transport is not None else {}
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        release=settings.git_commit_sha,
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
        event_scrubber=EventScrubber(
            denylist=[*DEFAULT_DENYLIST, *SENSITIVE_FRAGMENTS, "new_password", "refresh_token"],
            recursive=True,
        ),
        before_send=scrub_event,
        before_send_transaction=scrub_event,  # performance events carry the request too
        traces_sample_rate=settings.sentry_traces_sample_rate,
        **extra,
    )
    return True
