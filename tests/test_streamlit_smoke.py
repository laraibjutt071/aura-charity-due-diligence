"""Smoke tests that the Streamlit UI actually imports and wires up cleanly."""
import ast
import importlib
import sys
from pathlib import Path

import pytest

from app.core.config import get_settings


def test_ui_components_source_is_valid_python():
    components_dir = Path(__file__).resolve().parent.parent / "ui" / "components"
    for py_file in components_dir.glob("*.py"):
        ast.parse(py_file.read_text(encoding="utf-8"))


@pytest.fixture
def anthropic_key_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_streamlit_app_imports_without_error(anthropic_key_set):
    # A real import (not just ast.parse) - catches missing imports, bad
    # module-level calls, and broken component wiring. Streamlit itself
    # tolerates running outside a ScriptRunContext (bare mode).
    sys.modules.pop("ui.streamlit_app", None)
    module = importlib.import_module("ui.streamlit_app")

    assert hasattr(module, "main")
    assert hasattr(module, "run_investigation")
    assert hasattr(module, "render_dashboard")
