"""Tests for POST /api/v1/charities/identify.

The LangGraph workflow is faked at the route's `get_graph` import site -
no real Claude or ProPublica calls happen in this suite.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.charities as charities_module
from app.core.config import get_settings
from app.main import app


class FakeGraph:
    def __init__(self, result: dict):
        self._result = result

    def invoke(self, state):
        return {**state, **self._result}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_identify_verified_result(client, monkeypatch):
    fake_result = {
        "status": "identity_verified",
        "identity_status": "verified",
        "identity_confidence": "HIGH",
        "identity_reasons": ["Exact name match"],
        "selected_organization": {
            "ein": "53-0196605",
            "name": "American National Red Cross",
            "state": "DC",
            "city": "Washington",
            "classification": "501(c)(3)",
            "source": "ProPublica Nonprofit Explorer",
        },
        "candidates": [],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "Check American Red Cross"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "verified"
    assert body["organization"]["ein"] == "53-0196605"
    assert body["confidence"] == "HIGH"


def test_identify_ambiguous_result(client, monkeypatch):
    fake_result = {
        "status": "identity_ambiguous",
        "identity_status": "ambiguous",
        "identity_confidence": None,
        "identity_reasons": [],
        "selected_organization": None,
        "candidates": [
            {
                "organization": {
                    "ein": "53-0196605",
                    "name": "American National Red Cross",
                    "source": "ProPublica Nonprofit Explorer",
                },
                "confidence": "MEDIUM",
                "score": 0.7,
                "reasons": ["Partial name match"],
            }
        ],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "Check Red Cross"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ambiguous"
    assert body["organization"] is None
    assert len(body["candidates"]) == 1


def test_identify_not_found_result(client, monkeypatch):
    fake_result = {
        "status": "identity_not_found",
        "identity_status": "not_found",
        "identity_confidence": None,
        "identity_reasons": [],
        "selected_organization": None,
        "candidates": [],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "Some fictional charity"})

    assert response.status_code == 200
    assert response.json()["status"] == "not_found"


def test_identify_empty_query_returns_400(client):
    response = client.post("/api/v1/charities/identify", json={"query": "   "})
    assert response.status_code == 400


def test_identify_missing_query_field_returns_422(client):
    response = client.post("/api/v1/charities/identify", json={})
    assert response.status_code == 422


def test_identify_intake_error_returns_400(client, monkeypatch):
    fake_result = {
        "status": "intake_error",
        "errors": ["AURA could not understand that request. Please rephrase it."],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "asdkjhaskjdh"})

    assert response.status_code == 400


def test_identify_lookup_error_returns_400(client, monkeypatch):
    fake_result = {
        "status": "lookup_error",
        "errors": ["Charity registry is temporarily unavailable. Please try again."],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "Check Red Cross"})

    assert response.status_code == 400


def test_identify_never_leaks_api_key(client, monkeypatch):
    fake_result = {
        "status": "identity_not_found",
        "identity_status": "not_found",
        "identity_confidence": None,
        "identity_reasons": [],
        "selected_organization": None,
        "candidates": [],
    }
    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph(fake_result))

    response = client.post("/api/v1/charities/identify", json={"query": "Check Red Cross"})

    assert "sk-ant-test-key" not in response.text
