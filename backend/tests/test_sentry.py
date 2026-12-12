import json

import pytest

from app.core import sentry
from app.core.config import Settings
from app.core.logging import configure_logging


def test_no_dsn_disables_and_logs(
    test_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = test_settings.model_copy(update={"sentry_dsn": None})
    configure_logging(settings)
    assert sentry.init_sentry(settings) is False
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines() if line]
    assert "error_reporting_disabled" in events


def test_dsn_initialises_sentry(test_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(sentry.sentry_sdk, "init", lambda **kw: calls.append(kw))
    settings = test_settings.model_copy(update={"sentry_dsn": "https://k@o0.ingest.sentry.io/1"})
    assert sentry.init_sentry(settings) is True
    assert calls[0]["send_default_pii"] is False
    assert calls[0]["max_request_body_size"] == "never"
    assert calls[0]["environment"] == "test"
    assert calls[0]["include_local_variables"] is False
