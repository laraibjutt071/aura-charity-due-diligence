"""Tests for the FastAPI health endpoints."""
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


def test_health_returns_200(client):
    response = client.get("/health")
    assert response.status_code == 200


def test_health_response_structure(client):
    response = client.get("/health")
    body = response.json()
    assert body == {"status": "ok", "service": "aura-api"}


def test_health_llm_configured(client):
    response = client.get("/health/llm")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["model"] == "claude-opus-5"
    # No live call was requested, so no live fields should be populated.
    assert body["live_check"] is None


def test_health_llm_missing_key_reports_not_configured(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        response = test_client.get("/health/llm")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is False
    get_settings.cache_clear()


def test_health_llm_never_leaks_api_key(client):
    response = client.get("/health/llm")
    assert "sk-ant-test-key" not in response.text
