"""estimates.versions schemas. Money is a 2-decimal string in JSON (deltas are signed)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.money import Money
from app.modules.estimates.enums import EstimateStatus
from app.modules.estimates.header.schemas import BaseVersion, PersonRef


class TransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: BaseVersion | None = None


class EstimateVersionOut(BaseModel):
    id: UUID
    version: int
    status: EstimateStatus
    is_latest: bool
    grand_total: Money
    delta_from_previous: Money | None  # signed; None for the first version
    created_at: datetime
    created_by: PersonRef | None
    sent_at: datetime | None
    accepted_at: datetime | None


class EstimateStatusChangeOut(BaseModel):
    id: UUID
    estimate_id: UUID
    version: int
    from_status: EstimateStatus | None
    to_status: EstimateStatus
    actor_kind: str
    changed_by: PersonRef | None
    changed_at: datetime
