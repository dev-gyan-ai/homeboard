"""Starter pack schemas (S2-012)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.modules.estimates.header.schemas import PersonRef
from app.modules.seeding.packs import PackId

SkipKind = Literal["cost_code", "catalog_item", "estimate_template"]
SkipReason = Literal[
    "exists",
    "archived",
    "parent_unavailable",
    "cost_code_unavailable",
    "name_taken",
    "line_cost_code_unavailable",
]


class PackCounts(BaseModel):
    cost_codes: int
    items: int
    templates: int


class StarterPackOut(BaseModel):
    id: PackId
    version: int
    name: str
    description: str
    counts: PackCounts


class KindResult(BaseModel):
    added: int
    skipped: int


class SkippedPackRow(BaseModel):
    """One thing a pack application left alone. `key` is the pack's stable key."""

    kind: SkipKind
    key: str
    reason: SkipReason


class PackApplyResult(BaseModel):
    applied_pack_id: UUID
    pack_id: PackId
    pack_version: int
    cost_codes: KindResult
    items: KindResult
    templates: KindResult
    skipped: list[SkippedPackRow]


class AppliedPackCounts(BaseModel):
    cost_codes: KindResult
    items: KindResult
    templates: KindResult


class AppliedPackOut(BaseModel):
    id: UUID
    pack_id: PackId
    pack_version: int
    applied_by: PersonRef | None
    applied_at: datetime
    counts: AppliedPackCounts
