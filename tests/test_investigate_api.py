"""Tests for POST /api/v1/charities/{ein}/investigate.

Every upstream service is faked at the route's import sites - no real
network, ProPublica, NewsAPI.org, or Anthropic calls happen in this suite.
Mirrors the tests/test_evidence_assessment_api.py pattern.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.investigate as route_module
import app.services.investigation_orchestrator as orchestrator_module
from app.core.config import get_settings
from app.core.errors import LLMAuthenticationError
from app.main import app
from app.schemas.charity import OrganizationCandidate
from app.schemas.critic import CriticAssessment
from app.schemas.filing import FilingSelectionResult
from app.schemas.investigation import InvestigationAction, InvestigationActionResult
from app.schemas.news import NewsInvestigationResult, SearchWindow

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross", city="Washington")

NO_FILING_SELECTION = FilingSelectionResult(status="no_filing", selection_reason="No filings were found.")

NO_NEWS_RESULT = NewsInvestigationResult(
    organization_name="American National Red Cross", ein="53-0196605", searched_at="2026-09-13T00:00:00Z",
    search_window=SearchWindow(from_date="2026-08-14", to_date="2026-09-13", lookback_days=30),
    query_used='"American National Red Cross"', status="no_results",
)

NEEDS_MORE_EVIDENCE = CriticAssessment(
    evidence_status="needs_more_evidence", confidence="medium", evidence_completeness="partial",
    source_quality="mixed", freshness_assessment="moderate", identity_consistency="strong",
    reasoning_summary="Financial and news evidence are limited.",
)

SUFFICIENT = CriticAssessment(
    evidence_status="sufficient", confidence="high", evidence_completeness="complete",
    source_quality="strong", freshness_assessment="current", identity_consistency="strong",
    reasoning_summary="Evidence is sufficient.",
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def _patch_common(monkeypatch, assessments=None, assessment_error=None):
    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(orchestrator_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(orchestrator_module, "select_filing", lambda filings: NO_FILING_SELECTION)
    monkeypatch.setattr(orchestrator_module, "investigate_news", lambda name, **kw: (NO_NEWS_RESULT, [], []))

    calls = {"n": 0}
    assessments = assessments if assessments is not None else [NEEDS_MORE_EVIDENCE]

    def fake_assess(packet, provider):
        if assessment_error:
            raise assessment_error
        index = min(calls["n"], len(assessments) - 1)
        calls["n"] += 1
        return assessments[index]

    monkeypatch.setattr(orchestrator_module, "assess_evidence", fake_assess)

    def fake_execute_action(action, state, attempt, pp_client, news_client):
        result = InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
            result_summary="No new evidence found.", executed_at="2026-09-13T00:00:00Z",
        )
        return result, {}

    monkeypatch.setattr(orchestrator_module, "execute_action", fake_execute_action)
    return calls


def test_investigate_stops_when_evidence_sufficient_immediately(monkeypatch, client):
    _patch_common(monkeypatch, assessments=[SUFFICIENT])

    response = client.post("/api/v1/charities/53-0196605/investigate")

    assert response.status_code == 200
    body = response.json()
    assert body["critic_status"] == "completed"
    assert body["retry_status"] == "completed"
    assert body["retry_count"] == 0
    assert body["investigation_history"] == []
    assert body["investigation_complete"] is True


def test_investigate_retries_and_hits_max_retries(monkeypatch, client):
    _patch_common(monkeypatch, assessments=[NEEDS_MORE_EVIDENCE])

    response = client.post("/api/v1/charities/53-0196605/investigate")

    assert response.status_code == 200
    body = response.json()
    assert body["retry_status"] == "max_retries_reached"
    assert body["retry_count"] == body["max_retries"]
    assert len(body["investigation_history"]) == body["max_retries"]


def test_investigate_critic_unavailable_returns_stopped(monkeypatch, client):
    _patch_common(monkeypatch, assessment_error=LLMAuthenticationError())

    response = client.post("/api/v1/charities/53-0196605/investigate")

    assert response.status_code == 200
    body = response.json()
    assert body["critic_status"] == "unavailable"
    assert body["retry_status"] == "stopped"
    assert body["investigation_history"] == []


def test_investigate_organization_not_found_returns_404(monkeypatch, client):
    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", lambda self, ein: None)

    response = client.post("/api/v1/charities/00-0000000/investigate")

    assert response.status_code == 404


def test_investigate_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/investigate")
    assert response.status_code == 400


def test_investigate_never_leaks_api_key(monkeypatch, client):
    _patch_common(monkeypatch, assessments=[NEEDS_MORE_EVIDENCE])

    response = client.post("/api/v1/charities/53-0196605/investigate")

    assert "sk-ant-test-key" not in response.text


def test_investigate_never_contains_donation_or_risk_language(monkeypatch, client):
    _patch_common(monkeypatch, assessments=[NEEDS_MORE_EVIDENCE])

    response = client.post("/api/v1/charities/53-0196605/investigate")

    body_lower = response.text.lower()
    for forbidden in ("safe to donate", "do not donate", "risk score", "overall score", "final verdict"):
        assert forbidden not in body_lower
