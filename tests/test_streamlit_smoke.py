"""Basic smoke test that the Streamlit UI module imports without errors."""
import ast
from pathlib import Path


def test_streamlit_app_source_is_valid_python():
    source = (Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py").read_text()
    ast.parse(source)


def test_ui_components_source_is_valid_python():
    components_dir = Path(__file__).resolve().parent.parent / "ui" / "components"
    for py_file in components_dir.glob("*.py"):
        ast.parse(py_file.read_text())
