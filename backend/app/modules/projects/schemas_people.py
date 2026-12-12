"""Project people schemas (S1-009): the team and client lists of one project.

Routes returning `ProjectPeopleOut` use `response_model_exclude_unset=True`. `ProjectClientOut`
leaves `email` and `company` unset (absent in JSON) for callers without `contacts.manage` (Field):
they see only a client's name and phone (AC7). Every other field is always set explicitly.
"""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.core.permissions import Role

MAX_TEAM_ADD = 50


def _unique(values: list[UUID]) -> list[UUID]:
    if len(set(values)) != len(values):
        raise PydanticCustomError("duplicate_ids", "Pick each person only once.")
    return values


class TeamMemberOnProject(BaseModel):
    user_id: UUID
    name: str
    role: Role | None = Field(
        description="The person's current role in the organization; null for a former member."
    )
    is_former_member: bool


class ProjectClientOut(BaseModel):
    contact_id: UUID
    display_name: str
    company: str | None = Field(
        default=None, description="Absent for callers without `contacts.manage`."
    )
    email: str | None = Field(
        default=None, description="Absent for callers without `contacts.manage`."
    )
    phone: str | None
    is_archived: bool


class ProjectPeopleOut(BaseModel):
    team: list[TeamMemberOnProject]
    clients: list[ProjectClientOut]


class AddTeamMembers(BaseModel):
    model_config = ConfigDict(extra="ignore")

    user_ids: Annotated[
        list[UUID], Field(min_length=1, max_length=MAX_TEAM_ADD), AfterValidator(_unique)
    ]


class AddClient(BaseModel):
    model_config = ConfigDict(extra="ignore")

    contact_id: UUID
