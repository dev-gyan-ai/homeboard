import importlib.util
from pathlib import Path

import app.main


def test_api_index_exposes_same_app() -> None:
    path = Path(__file__).parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("vercel_index", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.app is app.main.app
