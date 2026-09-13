"""Tests for POST /api/v1/charities/{ein}/final-assessment.

Every upstream service is faked at its actual call site - no real
network, ProPublica, NewsAPI.org, or Anthropic calls happen in this
suite. Mirrors the tests/test_investigate_api.py pattern: the shared
investigation loop lives in app.services.investigation_orchestrator, so
that module (not the route module) is what gets patched for
filings/news/critic/action calls.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.final_assessment as route_module
import app.services.investigation_orchestrator as orchestrator_module
from app.core.config import get_settings
from app.core.errors import LLMAuthenticationError
from app.main import app
from app.schemas.charity import OrganizationCandidate
from app.schemas.critic import CriticAssessment
from app.schemas.filing import FilingSelectionResult
from app.schemas.news import NewsInvestigationResult, SearchWindow

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross", city="Washington")

NO_FILING_SELECTION = FilingSelectionResult(status="no_filing", selection_reason="No filings were found.")

NO_NEWS_RESULT = NewsInvestigationResult(
    organization_name="American National Red Cross", ein="53-0196605", searched_at="2026-09-13T00:00:00Z",
    search_window=SearchWindow(from_date="2026-08-14", to_date="2026-09-13", lookback_days=30),
    query_used='"American National Red Cross"', status="no_results",
)

SUFFICIENT = CriticAssessment(
    evidence_status="sufficient", confidence="high", evidence_completeness="complete",
    source_quality="strong", freshness_assessment="current", identity_consistency="strong",
    reasoning_summary="Evidence is sufficient.",
)

VALID_VERDICT_PAYLOAD = {
    "verdict": "favorable", "confidence": "medium",
    "summary": "No significant concerns were found within the scope investigated.",
    "key_reasons": [], "positive_indicators": [], "concerns": [],
    "limitations": ["No recent news coverage was found either way."],
    "unresolved_questions": [], "evidence_coverage": "partial",
    "investigated_sources": [], "investigation_attempts": 0,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def _patch_common(monkeypatch, verdict_payload=None, final_assessment_error=None, critic_assessment=None):
    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(orchestrator_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(orchestrator_module, "select_filing", lambda filings: NO_FILING_SELECTION)
    monkeypatch.setattr(orchestrator_module, "investigate_news", lambda name, **kw: (NO_NEWS_RESULT, [], []))
    monkeypatch.setattr(orchestrator_module, "assess_evidence", lambda packet, provider: critic_assessment or SUFFICIENT)

    def fake_generate_final_assessment(packet, provider):
        if final_assessment_error:
            raise final_assessment_error
        from app.schemas.verdict import FinalVerdict
        return FinalVerdict(**(verdict_payload or VALID_VERDICT_PAYLOAD))

    monkeypatch.setattr(route_module, "generate_final_assessment", fake_generate_final_assessment)


def test_final_assessment_completed(monkeypatch, client):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    assert response.status_code == 200
    body = response.json()
    assert body["final_assessment_status"] == "completed"
    assert body["organization_name"] == "American National Red Cross"
    assert body["verdict"]["verdict"] == "favorable"
    assert body["retry_status"] == "completed"


def test_final_assessment_includes_evidence_catalog(monkeypatch, client):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    body = response.json()
    catalog_ids = {e["evidence_id"] for e in body["evidence_catalog"]}
    assert "ORG-001" in catalog_ids


def test_final_assessment_unavailable_on_claude_failure(monkeypatch, client):
    _patch_common(monkeypatch, final_assessment_error=LLMAuthenticationError())

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    # A final-assessment failure is still a well-formed 200 - the
    # assembled evidence remains valid even if the verdict itself failed.
    assert response.status_code == 200
    body = response.json()
    assert body["final_assessment_status"] == "unavailable"
    assert body["verdict"] is None
    assert body["errors"]


def test_final_assessment_organization_not_found_returns_404(monkeypatch, client):
    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", lambda self, ein: None)

    response = client.post("/api/v1/charities/00-0000000/final-assessment")

    assert response.status_code == 404


def test_final_assessment_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/final-assessment")
    assert response.status_code == 400


def test_final_assessment_never_leaks_api_key(monkeypatch, client):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    assert "sk-ant-test-key" not in response.text


def test_final_assessment_never_contains_numeric_score_language(monkeypatch, client):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    body_lower = response.text.lower()
    for forbidden in ("risk_score", "safety_score", "trust_score", "donation_score", "\"score\":"):
        assert forbidden not in body_lower


def test_final_assessment_never_guarantees_safety(monkeypatch, client):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/final-assessment")

    body_lower = response.text.lower()
    for forbidden in ("100% safe", "guaranteed", "definitely donate", "fraud-free", "zero risk"):
        assert forbidden not in body_lower
