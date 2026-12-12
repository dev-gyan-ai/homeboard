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


def scrub_event(event: Any, hint: Any) -> Any:
    """`before_send`: mask the value of any key that looks like a credential."""
    return _scrub(event)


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
        traces_sample_rate=settings.sentry_traces_sample_rate,
        **extra,
    )
    return True
