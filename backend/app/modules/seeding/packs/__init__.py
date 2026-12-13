"""Starter packs: static cost code, catalog item and estimate template definitions (S2-011).

Pure data: nothing here touches a database or an organization. Applying a pack is S2-012.
"""

from collections.abc import Mapping
from types import MappingProxyType

from . import home_builder, remodeler, specialty
from .schema import (
    PackCostCode,
    PackGroup,
    PackId,
    PackItem,
    PackLine,
    PackTemplate,
    StarterPack,
    validate_pack,
)

PACKS: Mapping[PackId, StarterPack] = MappingProxyType(
    {
        PackId.HOME_BUILDER: home_builder.PACK,
        PackId.REMODELER: remodeler.PACK,
        PackId.SPECIALTY: specialty.PACK,
    }
)


def get_pack(pack_id: PackId) -> StarterPack:
    return PACKS[pack_id]


__all__ = [
    "PACKS",
    "PackCostCode",
    "PackGroup",
    "PackId",
    "PackItem",
    "PackLine",
    "PackTemplate",
    "StarterPack",
    "get_pack",
    "validate_pack",
]
