"""Tests for GET /health/mcp and GET /api/v1/mcp/tools (Phase 11).

Never exposes a server URL, transport detail, or credential - only
whether MCP tool integration is enabled and which tools are approved.
There is no arbitrary-tool-execution endpoint anywhere in this project;
these tests also confirm no such route exists.
"""
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.delenv("AURA_MCP_ENABLED", raising=False)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_mcp_health_disabled_by_default(client):
    response = client.get("/health/mcp")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["server_name"] == "aura-local-mcp-server"


def test_mcp_health_reports_enabled_when_configured(client, monkeypatch):
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    get_settings.cache_clear()
    response = client.get("/health/mcp")
    assert response.json()["enabled"] is True


def test_mcp_health_lists_approved_tools_regardless_of_enabled_state(client):
    response = client.get("/health/mcp")
    tools = response.json()["tools"]
    names = {t["name"] for t in tools}
    assert "verify_source_url" in names


def test_mcp_health_never_exposes_a_server_url_or_transport_detail(client):
    response = client.get("/health/mcp")
    forbidden_substrings = ["stdio", "subprocess", "localhost", "127.0.0.1", "://"]
    for substring in forbidden_substrings:
        assert substring not in response.text


def test_mcp_health_never_raises_on_missing_configuration(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        response = test_client.get("/health/mcp")
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    get_settings.cache_clear()


def test_list_mcp_tools_endpoint_returns_public_metadata_only(client):
    response = client.get("/api/v1/mcp/tools")
    assert response.status_code == 200
    tools = response.json()
    assert len(tools) == 2
    names = {t["name"] for t in tools}
    assert names == {"verify_source_url", "verify_profile_url"}
    for tool in tools:
        assert set(tool.keys()) == {"name", "description", "risk", "enabled"}
        assert tool["risk"] == "read_only"
        assert tool["enabled"] is True


def test_list_mcp_tools_endpoint_available_regardless_of_mcp_enabled_flag(client):
    """The tool metadata is safe, static, public information - listing
    the approved allowlist is not itself a tool execution and does not
    require MCP to be enabled."""
    response = client.get("/api/v1/mcp/tools")
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_no_arbitrary_tool_execution_endpoint_exists(client):
    """There must be no unauthenticated (or authenticated) endpoint that
    accepts a tool name/arguments and executes it directly - the only
    entry point is app/mcp/gateway.py::MCPGateway.execute(), called
    exclusively from the bounded investigation loop."""
    for path in ("/api/v1/mcp/execute", "/api/v1/mcp/tools/verify_source_url/execute", "/api/v1/mcp/call"):
        response = client.post(path, json={"tool_name": "verify_source_url", "arguments": {}})
        assert response.status_code == 404
