"""Tests for GET /health/observability (Phase 10).

Never exposes the API key value; reports enabled/disabled + a safe reason.
"""
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_observability_health_disabled_by_default(client):
    response = client.get("/health/observability")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["reason"] == "tracing_disabled"
    assert body["project"] == "aura"


def test_observability_health_missing_api_key_reason(client, monkeypatch):
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    get_settings.cache_clear()
    response = client.get("/health/observability")
    body = response.json()
    assert body["enabled"] is False
    assert body["reason"] == "missing_api_key"


def test_observability_health_enabled_when_fully_configured(client, monkeypatch):
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_pt_fake_test_key")
    get_settings.cache_clear()
    response = client.get("/health/observability")
    body = response.json()
    assert body["enabled"] is True
    assert body["reason"] is None


def test_observability_health_never_leaks_the_api_key(client, monkeypatch):
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_pt_super_secret_value_12345")
    get_settings.cache_clear()
    response = client.get("/health/observability")
    assert "lsv2_pt_super_secret_value_12345" not in response.text


def test_observability_health_reports_custom_project_name(client, monkeypatch):
    monkeypatch.setenv("LANGCHAIN_PROJECT", "my-custom-project")
    get_settings.cache_clear()
    response = client.get("/health/observability")
    assert response.json()["project"] == "my-custom-project"


def test_health_endpoint_unaffected_by_observability_config(client, monkeypatch):
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_pt_fake")
    get_settings.cache_clear()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "aura-api"}
