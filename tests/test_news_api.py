"""Tests for POST /api/v1/charities/{ein}/news.

The ProPublica client and news investigation are faked at the route's
import sites - no real network or API calls happen in this suite.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.news as news_module
from app.core.config import get_settings
from app.main import app
from app.schemas.charity import OrganizationCandidate
from app.schemas.news import NewsEvidence, NewsInvestigationResult, SearchWindow

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross", city="Washington")

A_RESULT = NewsInvestigationResult(
    organization_name="American National Red Cross",
    ein="53-0196605",
    searched_at="2026-09-13T00:00:00Z",
    search_window=SearchWindow(from_date="2026-08-14", to_date="2026-09-13", lookback_days=30),
    query_used='"American National Red Cross"',
    articles_found=1,
    articles_relevant=1,
    status="completed",
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_news_completed_with_evidence(client, monkeypatch):
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(
        news_module, "investigate_news", lambda name, **kw: (A_RESULT, [], [])
    )

    response = client.post("/api/v1/charities/53-0196605/news")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["organization_name"] == "American National Red Cross"
    assert body["articles_found"] == 1


def test_news_no_results(client, monkeypatch):
    no_results = A_RESULT.model_copy(update={"status": "no_results", "articles_relevant": 0})
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(news_module, "investigate_news", lambda name, **kw: (no_results, [], []))

    response = client.post("/api/v1/charities/53-0196605/news")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_results"
    assert body["evidence"] == []


def test_news_search_failed_is_not_reported_as_no_results(client, monkeypatch):
    failed = A_RESULT.model_copy(update={"status": "failed", "articles_found": 0, "articles_relevant": 0, "errors": ["News search is not configured."]})
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(news_module, "investigate_news", lambda name, **kw: (failed, [], []))

    response = client.post("/api/v1/charities/53-0196605/news")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["status"] != "no_results"
    assert body["errors"]


def test_news_organization_not_found_returns_404(client, monkeypatch):
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: None)

    response = client.post("/api/v1/charities/00-0000000/news")

    assert response.status_code == 404


def test_news_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/news")
    assert response.status_code == 400


def test_news_response_never_leaks_api_key(client, monkeypatch):
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(news_module, "investigate_news", lambda name, **kw: (A_RESULT, [], []))

    response = client.post("/api/v1/charities/53-0196605/news")

    assert "sk-ant-test-key" not in response.text


def test_news_evidence_includes_allegation_status_not_confirmed(client, monkeypatch):
    from app.schemas.news import NewsArticle

    article = NewsArticle(
        title="Charity accused of financial misconduct", url="https://example.com/a",
        retrieved_at="2026-09-13T00:00:00Z", search_query="q",
    )
    ev = NewsEvidence(
        article=article, claim_type="financial_misconduct", evidence_status="reported_allegation",
        match_status="strong_match", source="Example News", source_url="https://example.com/a",
    )
    monkeypatch.setattr(news_module.ProPublicaClient, "get_organization", lambda self, ein: RED_CROSS)
    monkeypatch.setattr(news_module, "investigate_news", lambda name, **kw: (A_RESULT, [], [ev]))

    response = client.post("/api/v1/charities/53-0196605/news")

    body = response.json()
    assert body["evidence"][0]["evidence_status"] == "reported_allegation"
    assert "confirmed" not in response.text.lower()
