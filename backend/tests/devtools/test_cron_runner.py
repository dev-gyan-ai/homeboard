"""AC9: the cron schedule comes from vercel.json plus local-only extras."""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from devtools.cron_runner import CronEntry, due_entries, load_schedule


def _write(path: Path, crons: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps({"crons": crons}), encoding="utf-8")
    return path


def test_load_schedule_reads_vercel_json_and_merges_local_extras(tmp_path: Path) -> None:
    vercel = _write(
        tmp_path / "vercel.json", [{"path": "/api/cron/digest", "schedule": "0 7 * * *"}]
    )
    local = _write(
        tmp_path / "cron.local.json", [{"path": "/api/cron/_smoke", "schedule": "* * * * *"}]
    )
    assert load_schedule([vercel, local]) == [
        CronEntry("/api/cron/digest", "0 7 * * *"),
        CronEntry("/api/cron/_smoke", "* * * * *"),
    ]


def test_load_schedule_handles_empty_crons_and_missing_files(tmp_path: Path) -> None:
    vercel = _write(tmp_path / "vercel.json", [])
    assert load_schedule([vercel, tmp_path / "absent.json"]) == []


def test_load_schedule_rejects_invalid_schedule(tmp_path: Path) -> None:
    vercel = _write(tmp_path / "vercel.json", [{"path": "/x", "schedule": "not a cron"}])
    with pytest.raises(ValueError, match="invalid cron schedule"):
        load_schedule([vercel])


def test_every_minute_fires_once_per_minute() -> None:
    entries = [CronEntry("/api/cron/_smoke", "* * * * *")]
    t0 = datetime(2026, 12, 11, 10, 0, 30, tzinfo=UTC)
    fired = 0
    last = t0
    for second in range(1, 181):  # three minutes, one-second steps
        now = t0 + timedelta(seconds=second)
        fired += len(due_entries(entries, last, now))
        last = now
    assert fired == 3


def test_entry_not_due_is_skipped() -> None:
    entries = [CronEntry("/daily", "0 7 * * *"), CronEntry("/every-minute", "* * * * *")]
    last = datetime(2026, 12, 11, 10, 0, 10, tzinfo=UTC)
    now = datetime(2026, 12, 11, 10, 1, 5, tzinfo=UTC)
    assert due_entries(entries, last, now) == [CronEntry("/every-minute", "* * * * *")]


def test_schedules_are_evaluated_in_utc() -> None:
    entries = [CronEntry("/daily", "0 7 * * *")]
    plus_two = timezone(timedelta(hours=2))
    # 07:00 UTC is 09:00 at +02:00; passing local-offset datetimes must not shift the schedule.
    last = datetime(2026, 12, 11, 8, 59, 59, tzinfo=plus_two)
    now = datetime(2026, 12, 11, 9, 0, 1, tzinfo=plus_two)
    assert due_entries(entries, last, now) == entries
    # 07:00 in the +02:00 zone is 05:00 UTC and must not fire for a 07:00 UTC schedule.
    last = datetime(2026, 12, 11, 6, 59, 59, tzinfo=plus_two)
    now = datetime(2026, 12, 11, 7, 0, 1, tzinfo=plus_two)
    assert due_entries(entries, last, now) == []
