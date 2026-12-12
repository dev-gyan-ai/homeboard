"""Sentry initialisation: only when a DSN is configured."""

import sentry_sdk
import structlog

from app.core.config import Settings


def init_sentry(settings: Settings) -> bool:
    if not settings.sentry_dsn:
        structlog.get_logger("app.sentry").info("error_reporting_disabled")
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        release=settings.git_commit_sha,
        send_default_pii=False,
        max_request_body_size="never",
        traces_sample_rate=settings.sentry_traces_sample_rate,
    )
    return True
