"""Local stand-in for Vercel Cron Jobs (AC9).

Reads `crons` from /srv/vercel.json (the single source of truth shared with Vercel) plus
local-only extras from cron.local.json, evaluates the schedules in UTC and calls the
api the way Vercel does. Local only: this module is not part of `app/`.
"""

import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from croniter import croniter

VERCEL_JSON = Path(os.environ.get("CRON_VERCEL_JSON", "/srv/vercel.json"))
LOCAL_JSON = Path(__file__).with_name("cron.local.json")
HEARTBEAT = Path(os.environ.get("CRON_HEARTBEAT", "/tmp/cron-heartbeat"))  # noqa: S108
TICK_SECONDS = 5


@dataclass(frozen=True)
class CronEntry:
    path: str
    schedule: str


def load_schedule(paths: list[Path]) -> list[CronEntry]:
    """Merge the `crons` arrays of the given JSON files; missing files are skipped."""
    entries: list[CronEntry] = []
    for file in paths:
        if not file.exists():
            continue
        data = json.loads(file.read_text(encoding="utf-8"))
        for item in data.get("crons", []):
            entry = CronEntry(path=item["path"], schedule=item["schedule"])
            if not croniter.is_valid(entry.schedule):
                raise ValueError(f"invalid cron schedule {entry.schedule!r} for {entry.path}")
            if entry not in entries:
                entries.append(entry)
    return entries


def due_entries(entries: list[CronEntry], last: datetime, now: datetime) -> list[CronEntry]:
    """Entries with a scheduled UTC time in the half-open interval (last, now]."""
    last_utc = last.astimezone(UTC)
    now_utc = now.astimezone(UTC)
    return [e for e in entries if croniter(e.schedule, last_utc).get_next(datetime) <= now_utc]


def _log(**fields: Any) -> None:
    print(json.dumps({"ts": datetime.now(UTC).isoformat(), **fields}), flush=True)


def _fire(entry: CronEntry) -> None:
    url = os.environ.get("CRON_TARGET_URL", "http://api:8000") + entry.path
    headers = {
        "Authorization": f"Bearer {os.environ.get('CRON_SECRET', '')}",
        "User-Agent": "vercel-cron/1.0",
    }
    try:
        status = httpx.get(url, headers=headers, timeout=15).status_code
        _log(event="cron", path=entry.path, schedule=entry.schedule, status=status)
    except httpx.HTTPError as err:
        _log(event="cron", path=entry.path, schedule=entry.schedule, error=str(err))


def _mtimes() -> tuple[float, ...]:
    return tuple(p.stat().st_mtime if p.exists() else 0.0 for p in (VERCEL_JSON, LOCAL_JSON))


def main() -> None:
    sources = [VERCEL_JSON, LOCAL_JSON]
    seen = _mtimes()
    entries = load_schedule(sources)
    _log(event="start", entries=[e.path for e in entries])
    last = datetime.now(UTC)
    while True:
        HEARTBEAT.touch()
        time.sleep(TICK_SECONDS)
        if (current := _mtimes()) != seen:
            seen = current
            try:
                entries = load_schedule(sources)
                _log(event="reload", entries=[e.path for e in entries])
            except (ValueError, KeyError, json.JSONDecodeError) as err:
                _log(event="reload-failed", error=str(err))
        now = datetime.now(UTC)
        for entry in due_entries(entries, last, now):
            _fire(entry)
        last = now


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
