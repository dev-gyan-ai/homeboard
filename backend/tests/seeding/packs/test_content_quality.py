"""AC8: plain builder language, common units, no brands, no quote or legal claims."""

import re

from app.modules.seeding.packs import PACKS, StarterPack

ALLOWED_UNITS = {"sq ft", "LF", "ea", "hr", "CY", "day"}
BANNED_WORDS = [
    "quote",
    "guarantee",
    "guaranteed",
    "tax advice",
    "legal advice",
    "binding",
    "warranty claim",
]
BRANDS = [
    "kohler", "moen", "delta", "home depot", "lowe", "trex", "andersen", "pella", "marvin",
    "sherwin", "behr", "owens", "gaf", "certainteed", "hardie", "whirlpool", "samsung", "bosch",
    "viking", "thermador", "carrier", "trane", "lennox", "rheem", "formica", "corian",
    "silestone", "caesarstone", "armstrong", "mohawk", "tyvek", "kitchenaid", "ge appliances",
]  # fmt: skip


def _texts(pack: StarterPack) -> list[str]:
    texts = [pack.name, pack.description]
    texts += [c.name for c in pack.cost_codes] + [i.name for i in pack.items]
    for t in pack.templates:
        texts += [t.name, t.description]
        for g in t.groups:
            texts.append(g.name)
            texts += [line.description for line in g.lines]
    return texts


def test_units_are_common() -> None:
    for pack in PACKS.values():
        units = {i.unit for i in pack.items}
        units |= {line.unit for t in pack.templates for g in t.groups for line in g.lines}
        assert units <= ALLOWED_UNITS, units - ALLOWED_UNITS


def test_no_banned_words_or_brands() -> None:
    for pack in PACKS.values():
        for text in _texts(pack):
            lowered = text.lower()
            for word in BANNED_WORDS:
                assert word not in lowered, f"{word!r} in {text!r}"
            for brand in BRANDS:
                assert re.search(rf"\b{re.escape(brand)}", lowered) is None, (
                    f"{brand!r} in {text!r}"
                )


def test_description_sentence_present() -> None:
    for pack in PACKS.values():
        assert "A starting point you can edit." in pack.description
