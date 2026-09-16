"""Session-wide pytest fixtures.

The FastAPI `app` singleton (app/main.py) is imported fresh by many test
files across this suite, and Phase 12's `RateLimitMiddleware` keeps its
hit-tracking state on that singleton's `app.state` - so without a reset,
one test file's rapid-fire requests could cause an unrelated, later test
to see a spurious 429. This fixture makes every test start from a clean
rate-limit slate, which is also exactly what a real deployment gets on
each fresh process start.
"""
import os

import pytest

from app.core.config import Settings
from ui import chat_persistence


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    from app.core.middleware import reset_rate_limit_state
    from app.main import app

    reset_rate_limit_state(app)
    yield
    reset_rate_limit_state(app)


@pytest.fixture(autouse=True)
def _isolate_chat_history_store(tmp_path, monkeypatch):
    """`ui/chat_persistence.py` reads/writes a real file on disk
    (`.aura_data/chat_history.json`) so a developer's own local chat
    history survives a page refresh. Left unpatched, any test that
    drives the real `ui/streamlit_app.py` (the refresh-safety / dashboard
    / prompt-library AppTest suites) would silently load whatever a
    contributor happens to have saved from actually using the app - the
    exact same class of leak `.env` caused before
    `_isolate_settings_from_the_real_env_file` was added. Every test gets
    its own throwaway path instead, regardless of what's on disk."""
    monkeypatch.setattr(chat_persistence, "_STORE_PATH", tmp_path / "chat_history.json")


@pytest.fixture(autouse=True, scope="session")
def _default_anthropic_api_key_for_tests_that_dont_manage_it():
    """A number of tests (e.g. `test_graph.py`, most of
    `test_investigation_loop.py`) build a graph with a fully faked
    `llm_provider` and never call Claude for real, but the graph's
    tracing wrapper (`app/observability/tracing.py`) still calls
    `get_settings()` on every node - which requires SOME
    `ANTHROPIC_API_KEY` to be present, purely for config validation, not
    because it is ever used to make a real call in those tests. These
    tests never set the key themselves, so before `.env` was excluded
    from test runs (see `_isolate_settings_from_the_real_env_file`
    below) they were incidentally relying on a real developer's local
    `.env` to supply one. This session-wide default restores that
    always-present behavior with an obviously-fake key instead, so the
    suite's correctness no longer depends on what happens to exist in a
    contributor's `.env`. Tests that specifically exercise the
    missing-key path (`test_missing_api_key_raises_clear_error`) still
    work: `monkeypatch.delenv(...)` removes it for that one test and
    monkeypatch's own teardown restores this default afterwards."""
    os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-default-key")
    yield
    os.environ.pop("ANTHROPIC_API_KEY", None)


@pytest.fixture(autouse=True, scope="session")
def _isolate_settings_from_the_real_env_file():
    """Every test in this suite constructs `Settings` expecting it to
    reflect ONLY the process environment variables that test itself set
    up via `monkeypatch.setenv()`/`delenv()` - never whatever real
    `.env` file happens to exist in a developer's checkout for actually
    running the app. `Settings.model_config["env_file"]` defaults to
    `.env` (`app/core/config.py`), and `pydantic-settings` reads that
    file unconditionally at construction time regardless of what
    `monkeypatch.delenv()` did to the process environment - so a real,
    populated `.env` (entirely reasonable and expected for local
    development/deployment) would otherwise silently leak real
    configuration (a real `AURA_MCP_ENABLED=true`, a real
    `LANGCHAIN_API_KEY`, etc.) into tests that assert the disabled/
    default behavior. Disabling file-based loading for the whole test
    session makes the suite's isolation guarantee actually hold,
    independent of any developer's local `.env`."""
    original_env_file = Settings.model_config.get("env_file")
    Settings.model_config["env_file"] = None
    yield
    Settings.model_config["env_file"] = original_env_file
