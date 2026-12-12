"""Lead activity and follow-up schemas (S1-005).

Text is trimmed. Control characters, lone surrogates and bidi embedding/override/isolate controls
are rejected with a 422 (Postgres can't store NUL; bidi controls can make stored text display as
something else). Activity bodies may contain newlines and tabs; follow-up notes are one line.
"""

import unicodedata
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.modules.leads.activity.models import ACTIVITY_BODY_MAX, FOLLOW_UP_NOTE_MAX
from app.modules.leads.options import LeadOrigin, LeadStatus
from app.modules.leads.schemas import PersonRef

ActivityKind = Literal["note", "call", "email"]  # what a user may create
StoredActivityKind = Literal["note", "call", "email", "follow_up_completed"]
TimelineType = Literal[
    "note", "call", "email", "follow_up_completed", "status_change", "created", "removed"
]
FollowUpBucket = Literal["overdue", "today", "upcoming", "later"]
FollowUpStatusOut = Literal["open", "done", "cleared", "replaced"]
FollowUpScope = Literal["mine", "all"]

# Accepted range for a logged time: wide enough for any real entry, narrow enough that converting
# it to UTC (and encoding it for Postgres) can never overflow into a 500.
_EARLIEST = datetime(1900, 1, 1, tzinfo=UTC)
_LATEST = datetime(2100, 1, 1, tzinfo=UTC)

_FORBIDDEN = frozenset({"Cc", "Cs"})  # control characters and lone surrogates
_MULTILINE_OK = frozenset("\n\r\t")
_BIDI_CONTROLS = frozenset(chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))


def _bad_char(c: str, *, multiline: bool) -> bool:
    if c in _BIDI_CONTROLS:
        return True
    if multiline and c in _MULTILINE_OK:
        return False
    return unicodedata.category(c) in _FORBIDDEN


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _check_body(value: str) -> str:
    if not value:
        raise PydanticCustomError("body_required", "Write something first.")
    if len(value) > ACTIVITY_BODY_MAX:
        raise PydanticCustomError("body_too_long", "Use at most 2000 characters.")
    if any(_bad_char(c, multiline=True) for c in value):
        raise PydanticCustomError("text_invalid", "Remove control characters from this text.")
    return value


def _check_note(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > FOLLOW_UP_NOTE_MAX:
        raise PydanticCustomError("note_too_long", "Use at most 200 characters.")
    if any(_bad_char(c, multiline=False) for c in value):
        raise PydanticCustomError("text_invalid", "Remove control characters from this text.")
    return value


def _check_moment(value: datetime) -> datetime:
    try:
        moment = value.astimezone(UTC)
    except (OverflowError, ValueError):
        raise PydanticCustomError("datetime_out_of_range", "Pick a real date and time.") from None
    if not _EARLIEST <= moment < _LATEST:
        raise PydanticCustomError("datetime_out_of_range", "Pick a real date and time.")
    return moment


ActivityBody = Annotated[str, BeforeValidator(_strip), AfterValidator(_check_body)]
OccurredAt = Annotated[AwareDatetime, AfterValidator(_check_moment)]
FollowUpNote = Annotated[str | None, BeforeValidator(_blank_to_none), AfterValidator(_check_note)]


class ActivityCreate(BaseModel):
    kind: ActivityKind
    body: ActivityBody
    occurred_at: OccurredAt | None = None  # default: now


class ActivityUpdate(BaseModel):
    """Only sent fields change. None of them may be null."""

    kind: ActivityKind | None = None
    body: ActivityBody | None = None
    occurred_at: OccurredAt | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> "ActivityUpdate":
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise PydanticCustomError("value_required", f"{name} can't be empty.")
        return self


class ActivityOut(BaseModel):
    id: UUID
    lead_id: UUID
    kind: StoredActivityKind
    body: str
    occurred_at: datetime
    author: PersonRef
    edited_at: datetime | None
    can_edit: bool


class TimelineEntry(BaseModel):
    """One timeline row, newest first. `created` and `status_change` come from the lead's status
    history (`author` null with `origin = public_form` is the website form); `removed` is the
    tombstone of a deleted manual entry (`author` is who removed it, `occurred_at` when,
    `removed_kind` what it was, `body` null). System entries always have `can_edit = false`."""

    id: UUID
    type: TimelineType
    body: str | None
    occurred_at: datetime
    author: PersonRef | None
    origin: LeadOrigin
    from_status: LeadStatus | None
    to_status: LeadStatus | None
    lost_reason: str | None
    removed_kind: ActivityKind | None
    edited_at: datetime | None
    can_edit: bool


class FollowUpSet(BaseModel):
    due_on: date
    note: FollowUpNote = None
    assignee_user_id: UUID | None = None  # default: the lead's salesperson, else the caller


class FollowUpOut(BaseModel):
    id: UUID
    lead_id: UUID
    lead_title: str
    lead_status: LeadStatus
    due_on: date
    note: str | None
    assignee: PersonRef
    bucket: FollowUpBucket  # against the organization's today
    status: FollowUpStatusOut


class LeadFollowUpState(BaseModel):
    """The lead's open follow-up (or null) and the organization's today (the date picker's min)."""

    follow_up: FollowUpOut | None
    org_today: date


class FollowUpCounts(BaseModel):
    """Open follow-ups on non-archived leads that are overdue or due today (org time zone)."""

    overdue: int
    due_today: int
