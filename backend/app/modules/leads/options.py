"""Fixed option lists for leads (MVP spec M2). Values are stored as-is and checked by the
database (CHECK constraints in the leads migration) and by the request schemas."""

from enum import StrEnum


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    ESTIMATING = "estimating"
    PROPOSAL_SENT = "proposal_sent"
    WON = "won"
    LOST = "lost"


class LeadSource(StrEnum):
    WEBSITE_FORM = "website_form"
    REFERRAL = "referral"
    REPEAT_CLIENT = "repeat_client"
    HOME_SHOW = "home_show"
    ONLINE_AD = "online_ad"
    YARD_SIGN = "yard_sign"
    OTHER = "other"


class ProjectType(StrEnum):
    NEW_BUILD = "new_build"
    REMODEL = "remodel"
    ADDITION = "addition"
    KITCHEN = "kitchen"
    BATH = "bath"
    ROOFING = "roofing"
    OTHER = "other"


class LeadOrigin(StrEnum):
    USER = "user"
    PUBLIC_FORM = "public_form"


OPEN_STATUSES: frozenset[LeadStatus] = frozenset(
    {LeadStatus.NEW, LeadStatus.CONTACTED, LeadStatus.ESTIMATING, LeadStatus.PROPOSAL_SENT}
)


def sql_in(values: type[StrEnum]) -> str:
    """`'a', 'b', ...` for a CHECK constraint."""
    return ", ".join(f"'{v.value}'" for v in values)
