"""S1-010 AC3, AC10: the pure day-count rules."""

from datetime import date

import pytest

from app.modules.projects.models import ProjectStatus
from app.modules.projects.schemas_overview import TimelineState
from app.modules.projects.service_overview import compute_timeline

D = date.fromisoformat
S = ProjectStatus


@pytest.mark.parametrize(
    ("today", "start", "end", "status", "state", "until", "remaining", "overdue"),
    [
        ("2027-01-10", None, None, S.IN_PROGRESS, TimelineState.NO_DATES, None, None, None),
        (
            "2027-01-10",
            "2027-01-20",
            None,
            S.PRE_CONSTRUCTION,
            TimelineState.NOT_STARTED,
            10,
            None,
            None,
        ),
        (
            "2027-01-10",
            "2027-01-20",
            "2027-03-01",
            S.PRE_CONSTRUCTION,
            TimelineState.NOT_STARTED,
            10,
            50,
            None,
        ),
        (
            "2027-01-10",
            "2027-01-01",
            "2027-01-31",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            21,
            None,
        ),
        (
            "2027-01-10",
            None,
            "2027-01-31",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            21,
            None,
        ),
        (
            "2027-01-31",
            "2027-01-01",
            "2027-03-01",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            29,
            None,
        ),
        (
            "2028-01-31",
            "2028-01-01",
            "2028-03-01",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            30,
            None,
        ),
        (
            "2027-12-31",
            "2027-01-01",
            "2028-01-01",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            1,
            None,
        ),
        (
            "2028-02-28",
            "2028-01-01",
            "2028-03-01",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            2,
            None,
        ),
        (
            "2027-01-10",
            "2027-01-01",
            "2027-01-10",
            S.IN_PROGRESS,
            TimelineState.IN_PROGRESS,
            None,
            0,
            None,
        ),
        (
            "2027-03-01",
            "2027-01-01",
            "2027-01-31",
            S.IN_PROGRESS,
            TimelineState.OVERDUE,
            None,
            None,
            29,
        ),
        (
            "2028-01-01",
            "2027-01-01",
            "2027-12-31",
            S.WARRANTY,
            TimelineState.OVERDUE,
            None,
            None,
            1,
        ),
        (
            "2027-01-10",
            "2027-01-20",
            "2027-01-05",
            S.PRE_CONSTRUCTION,
            TimelineState.OVERDUE,
            10,
            None,
            5,
        ),
        (
            "2027-03-01",
            "2027-01-01",
            "2027-01-31",
            S.CLOSED,
            TimelineState.CLOSED,
            None,
            None,
            None,
        ),
        ("2027-01-10", None, None, S.CLOSED, TimelineState.CLOSED, None, None, None),
    ],
)
def test_compute_timeline(
    today: str,
    start: str | None,
    end: str | None,
    status: ProjectStatus,
    state: TimelineState,
    until: int | None,
    remaining: int | None,
    overdue: int | None,
) -> None:
    out = compute_timeline(D(today), D(start) if start else None, D(end) if end else None, status)
    assert out.org_today == D(today)
    assert (out.state, out.days_until_start, out.days_remaining, out.overdue_days) == (
        state,
        until,
        remaining,
        overdue,
    )
