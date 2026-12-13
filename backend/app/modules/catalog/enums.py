"""Catalog enums (S2-001, frozen: shared by parallel tickets and the starter-pack content)."""

from enum import StrEnum


class CostType(StrEnum):
    LABOR = "labor"
    MATERIAL = "material"
    SUBCONTRACTOR = "subcontractor"
    EQUIPMENT = "equipment"
    OTHER = "other"
