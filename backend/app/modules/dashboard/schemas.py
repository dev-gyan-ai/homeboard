"""Dashboard response schemas (S1-014). Read-only summaries; no request bodies."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.money import Money
from app.modules.leads.activity.schemas import FollowUpOut
from app.modules.leads.schemas import MoneyTotal


class LeadsSummaryOut(BaseModel):
    new_count: int
    open_count: int = Field(description="Leads that are not Won or Lost.")
    open_value: MoneyTotal = Field(description="Estimated value of the open leads, 2 decimals.")


class FollowUpsDueOut(BaseModel):
    overdue_count: int
    due_today_count: int
    items: list[FollowUpOut] = Field(description="First five overdue or due-today follow-ups.")


class ActiveJobOut(BaseModel):
    id: UUID
    name: str
    number: str
    client_names: list[str]
    projected_completion_date: date | None
    contract_value: Money | None = Field(
        default=None,
        description="The key is absent for callers without `financials.view`.",
    )


class ActiveJobsOut(BaseModel):
    items: list[ActiveJobOut]


class GettingStartedOut(BaseModel):
    show: bool
