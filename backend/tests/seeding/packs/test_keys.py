"""AC7: stable keys (global, prefixed, never changed once released)."""

import json
from pathlib import Path

import app.modules.seeding.packs as packs_module
from app.modules.seeding.packs import PACKS, StarterPack

RELEASED = json.loads((Path(packs_module.__file__).parent / "released_keys.json").read_text())


def _keys(pack: StarterPack) -> list[str]:
    return (
        [c.key for c in pack.cost_codes]
        + [i.key for i in pack.items]
        + [t.key for t in pack.templates]
    )


def test_keys_unique_and_prefixed() -> None:
    for pack in PACKS.values():
        keys = _keys(pack)
        assert len(set(keys)) == len(keys)
        assert all(c.key == f"code:{c.code}" for c in pack.cost_codes)
        assert all(i.key.startswith("item:") and len(i.key) > 5 for i in pack.items)
        assert all(t.key.startswith("template:") and len(t.key) > 9 for t in pack.templates)


def test_shared_keys_identical_across_packs() -> None:
    seen: dict[str, object] = {}
    for pack in PACKS.values():
        for entry in (*pack.cost_codes, *pack.items, *pack.templates):
            if entry.key in seen:
                assert seen[entry.key] == entry, entry.key
            seen[entry.key] = entry


def test_released_keys_still_present() -> None:
    assert set(RELEASED) == {p.value for p in PACKS}
    for pack_id, pack in PACKS.items():
        missing = set(RELEASED[pack_id.value]) - set(_keys(pack))
        assert not missing, f"released keys removed or renamed: {sorted(missing)}"


def test_version_is_positive_int() -> None:
    for pack in PACKS.values():
        assert type(pack.version) is int
        assert pack.version >= 1
