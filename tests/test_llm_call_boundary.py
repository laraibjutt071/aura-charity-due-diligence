"""Phase 12 LLM Call Boundary Audit (category N).

Complements the existing exactly-once-per-investigation proofs
(tests/test_streamlit_refresh_safety.py, tests/test_mcp_refresh_safety.py,
tests/test_observability_tracing.py::test_no_duplicate_claude_calls_with_tracing_enabled)
with the specific, narrower claim the Phase 12 spec calls out: endpoints
and code paths that have NOTHING to do with running an investigation
must make ZERO Claude calls, ever - not "as many as expected", zero.

`AnthropicProvider.invoke`/`check_connection` are patched at the class
level to a call-counting stub so a real network call is structurally
impossible in this file, regardless of what any code path under test
does internally.
"""
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider
from app.main import app


@pytest.fixture
def counting_llm(monkeypatch):
    calls = {"invoke": 0, "check_connection": 0}

    def _fake_invoke(self, prompt, *, system=None):
        calls["invoke"] += 1
        raise AssertionError("AnthropicProvider.invoke() must not be called by this code path")

    def _fake_check_connection(self):
        calls["check_connection"] += 1
        from app.llm.provider import LLMConnectionStatus
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="stubbed, not real")

    monkeypatch.setattr(AnthropicProvider, "invoke", _fake_invoke)
    monkeypatch.setattr(AnthropicProvider, "check_connection", _fake_check_connection)
    return calls


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_health_endpoint_makes_zero_llm_calls(client, counting_llm):
    response = client.get("/health")
    assert response.status_code == 200
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 0


def test_health_llm_config_only_check_makes_zero_llm_calls(client, counting_llm):
    """`?live=true` is the ONLY thing allowed to make a real call - the
    default (no query param) must be a pure configuration check."""
    response = client.get("/health/llm")
    assert response.status_code == 200
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 0


def test_health_llm_live_check_calls_check_connection_not_invoke(client, counting_llm):
    """The live connectivity check legitimately calls `check_connection()`
    once - it must never go through the general-purpose `invoke()` path
    (which would consume more tokens than a minimal reachability probe)."""
    response = client.get("/health/llm?live=true")
    assert response.status_code == 200
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 1


def test_health_observability_makes_zero_llm_calls(client, counting_llm):
    client.get("/health/observability")
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 0


def test_health_mcp_makes_zero_llm_calls(client, counting_llm):
    client.get("/health/mcp")
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 0


def test_mcp_tools_listing_makes_zero_llm_calls(client, counting_llm):
    client.get("/api/v1/mcp/tools")
    assert counting_llm["invoke"] == 0
    assert counting_llm["check_connection"] == 0


def test_invalid_ein_rejection_makes_zero_llm_calls(client, counting_llm):
    """A structurally invalid EIN is rejected before any service (let
    alone Claude) is ever invoked."""
    response = client.post("/api/v1/charities/not-an-ein/filings")
    assert response.status_code == 400
    assert counting_llm["invoke"] == 0


def test_rate_limited_request_makes_zero_llm_calls(client, counting_llm):
    """A request rejected by the Phase 12 rate limiter must never reach
    any code path that could call Claude."""
    from app.core.middleware import DEFAULT_RATE_LIMIT_REQUESTS

    for _ in range(DEFAULT_RATE_LIMIT_REQUESTS + 3):
        client.get("/api/v1/mcp/tools")
    assert counting_llm["invoke"] == 0


def test_oversized_request_makes_zero_llm_calls(client, counting_llm):
    huge_query = "x" * (300 * 1024)
    response = client.post("/api/v1/charities/identify", json={"query": huge_query})
    assert response.status_code == 413
    assert counting_llm["invoke"] == 0
