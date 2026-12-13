"""Project overview schemas (S1-010): the job dashboard's single read.

`ProjectOverviewOut.project` is a `ProjectOut`: its `contract_value` stays unset (absent in JSON)
for callers without `financials.view`. The route uses `response_model_exclude_unset=True`.
"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from app.modules.projects.schemas import ProjectOut
from app.modules.projects.schemas_people import ProjectPeopleOut, TeamMemberOnProject


class TimelineState(StrEnum):
    NO_DATES = "no_dates"
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    OVERDUE = "overdue"
    CLOSED = "closed"


class ProjectTimelineOut(BaseModel):
    org_today: date = Field(description="Today's date in the organization's time zone.")
    state: TimelineState
    days_until_start: int | None = Field(description="Set only before the start date.")
    days_remaining: int | None = Field(
        description="Days to projected completion (0 on the day); null if none or overdue."
    )
    overdue_days: int | None = Field(description="Days past projected completion; else null.")


class ProjectOverviewOut(BaseModel):
    project: ProjectOut
    people: ProjectPeopleOut
    manager: TeamMemberOnProject | None = Field(
        description=(
            "The project's current Owner or Project Manager; falls back to an organization "
            "Owner when the team has none."
        )
    )
    timeline: ProjectTimelineOut
