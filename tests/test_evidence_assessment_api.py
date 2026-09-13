"""Tests for POST /api/v1/charities/{ein}/evidence-assessment.

Every upstream service is faked at the route's import sites - no real
network, ProPublica, NewsAPI.org, or Anthropic calls happen in this suite.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.evidence_assessment as route_module
from app.core.config import get_settings
from app.core.errors import LLMAuthenticationError, OrganizationNotFoundError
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

A_COMPLETED_ASSESSMENT = CriticAssessment(
    evidence_status="needs_more_evidence", confidence="medium", evidence_completeness="partial",
    source_quality="mixed", freshness_assessment="moderate", identity_consistency="strong",
    reasoning_summary="Identity is strongly verified but financial and news evidence are limited.",
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def _patch_common(monkeypatch, assessment_result=A_COMPLETED_ASSESSMENT, assessment_error=None):
    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(route_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(route_module, "select_filing", lambda filings: NO_FILING_SELECTION)
    monkeypatch.setattr(route_module, "investigate_news", lambda name, **kw: (NO_NEWS_RESULT, [], []))

    def fake_assess(packet, provider):
        if assessment_error:
            raise assessment_error
        return assessment_result

    monkeypatch.setattr(route_module, "assess_evidence", fake_assess)


def test_evidence_assessment_completed(client, monkeypatch):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/evidence-assessment")

    assert response.status_code == 200
    body = response.json()
    assert body["critic_status"] == "completed"
    assert body["organization_name"] == "American National Red Cross"
    assert body["assessment"]["evidence_status"] == "needs_more_evidence"


def test_evidence_assessment_unavailable_on_claude_failure(client, monkeypatch):
    _patch_common(monkeypatch, assessment_error=LLMAuthenticationError())

    response = client.post("/api/v1/charities/53-0196605/evidence-assessment")

    # A Critic failure is still a well-formed 200 - the assembled evidence
    # (identity/filing/news) is valid even if the assessment itself failed.
    assert response.status_code == 200
    body = response.json()
    assert body["critic_status"] == "unavailable"
    assert body["assessment"] is None
    assert body["errors"]


def test_evidence_assessment_organization_not_found_returns_404(client, monkeypatch):
    def raise_not_found(self, ein):
        return None

    monkeypatch.setattr(route_module.ProPublicaClient, "get_organization", raise_not_found)

    response = client.post("/api/v1/charities/00-0000000/evidence-assessment")

    assert response.status_code == 404


def test_evidence_assessment_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/evidence-assessment")
    assert response.status_code == 400


def test_evidence_assessment_never_leaks_api_key(client, monkeypatch):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/evidence-assessment")

    assert "sk-ant-test-key" not in response.text


def test_evidence_assessment_never_contains_donation_language(client, monkeypatch):
    _patch_common(monkeypatch)

    response = client.post("/api/v1/charities/53-0196605/evidence-assessment")

    body_lower = response.text.lower()
    for forbidden in ("safe to donate", "do not donate", "risk score", "overall score"):
        assert forbidden not in body_lower
