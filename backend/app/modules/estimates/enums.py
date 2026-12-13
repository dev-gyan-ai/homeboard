"""Estimate enums (S2-001, frozen: shared by parallel tickets and the starter-pack content)."""

from enum import StrEnum


class EstimateStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"


class LineType(StrEnum):
    STANDARD = "standard"
    ALLOWANCE = "allowance"
    OPTIONAL = "optional"
    ALTERNATE = "alternate"


class OwnerType(StrEnum):
    LEAD = "lead"
    PROJECT = "project"
