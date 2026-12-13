"""AC1 and AC9: the three packs exist as plain data with no database or router imports."""

import ast
from pathlib import Path

import pytest

import app.modules.seeding.packs as packs_module
from app.modules.seeding.packs import PACKS, PackId, StarterPack, get_pack, validate_pack

PACKS_DIR = Path(packs_module.__file__).parent


def test_three_packs_with_ids_names_descriptions_content() -> None:
    assert {p.value for p in PackId} == {"home_builder", "remodeler", "specialty"}
    assert set(PACKS) == set(PackId)
    for pack_id, pack in PACKS.items():
        assert isinstance(pack, StarterPack)
        assert get_pack(pack_id) is pack
        assert pack.id == pack_id
        assert pack.name.strip()
        assert pack.description.strip()
        assert "\n" not in pack.description
        assert pack.cost_codes
        assert pack.items
        assert len(pack.templates) >= 1
        assert validate_pack(pack) == []


def test_each_pack_has_its_named_template() -> None:
    names = {pid: {t.name for t in p.templates} for pid, p in PACKS.items()}
    assert "Kitchen remodel" in names[PackId.REMODELER]
    assert "New home, single family" in names[PackId.HOME_BUILDER]
    assert "Roof replacement" in names[PackId.SPECIALTY]


def test_registry_is_read_only() -> None:
    with pytest.raises(TypeError):
        PACKS[PackId.SPECIALTY] = PACKS[PackId.REMODELER]  # type: ignore[index]


def test_no_db_or_router_imports() -> None:
    forbidden = ("sqlalchemy", "fastapi", "app.core.db", "app.modules.seeding.router")
    for path in PACKS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
                names = [node.module]
            for name in names:
                assert not name.startswith(forbidden), f"{path.name} imports {name}"
