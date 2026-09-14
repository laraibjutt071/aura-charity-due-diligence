"""Phase 12 Logging & Audit Trail (category B/R).

Confirms the Phase 12 request-logging middleware produces a useful audit
trail line per request (method, path, status, duration, correlation ID)
while never logging a secret, header value, query parameter, or request
body - see app/core/middleware.py::RequestLoggingMiddleware.
"""
import logging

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


def test_request_produces_an_audit_log_line_with_method_path_status_duration(client, caplog):
    with caplog.at_level(logging.INFO, logger="aura.api.middleware"):
        client.get("/health")

    matching = [r for r in caplog.records if "path=/health" in r.getMessage()]
    assert matching, "expected one audit-trail log line for the request"
    message = matching[0].getMessage()
    assert "method=GET" in message
    assert "status=200" in message
    assert "duration_ms=" in message
    assert "request_id=" in message


def test_audit_log_never_includes_the_anthropic_api_key(client, caplog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-super-secret-log-test-value")
    get_settings.cache_clear()
    with caplog.at_level(logging.INFO):
        client.get("/health/llm")
    for record in caplog.records:
        assert "sk-ant-super-secret-log-test-value" not in record.getMessage()
    get_settings.cache_clear()


def test_audit_log_never_includes_a_submitted_charity_query(client, caplog, monkeypatch):
    """The audit trail logs method/path/status/duration only - never the
    request body, so a charity name entered by a user is never written
    to a shared, potentially-less-access-controlled log stream."""
    import app.api.routes.charities as charities_module

    class FakeGraph:
        def invoke(self, state):
            return {**state, "status": "identity_not_found", "identity_status": "not_found", "candidates": []}

    monkeypatch.setattr(charities_module, "get_graph", lambda: FakeGraph())

    secret_looking_query = "A Very Specific Donor-Identifying Charity Search Phrase"
    with caplog.at_level(logging.INFO):
        client.post("/api/v1/charities/identify", json={"query": secret_looking_query})

    for record in caplog.records:
        assert secret_looking_query not in record.getMessage()


def test_each_request_produces_exactly_one_audit_log_line(client, caplog):
    with caplog.at_level(logging.INFO, logger="aura.api.middleware"):
        client.get("/health")

    request_id_lines = [r for r in caplog.records if r.name == "aura.api.middleware"]
    assert len(request_id_lines) == 1


def test_response_carries_the_same_request_id_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="aura.api.middleware"):
        response = client.get("/health")

    logged_id = response.headers["X-Request-ID"]
    matching = [r for r in caplog.records if logged_id in r.getMessage()]
    assert matching
