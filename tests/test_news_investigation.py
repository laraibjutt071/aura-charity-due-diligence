"""Tests for the news investigation orchestration layer.

Covers the trust-critical status semantics: `no_results` (search
succeeded, nothing relevant) must never be confused with `failed` (search
could not be completed), and neither implies anything about whether
controversy exists.
"""
from app.core.errors import NewsAPIConnectionError, NewsNotConfiguredError
from app.schemas.news import NewsArticle
from app.services.news_investigation import build_search_query, investigate_news


class FakeNewsClient:
    def __init__(self, articles=None, raise_error=None):
        self._articles = articles or []
        self._raise_error = raise_error
        self.last_call = None

    def search(self, query, *, from_date, to_date, page_size=20):
        self.last_call = {"query": query, "from_date": from_date, "to_date": to_date}
        if self._raise_error:
            raise self._raise_error
        return self._articles


def article(title, description="", url="https://example.com/a", published_at="2026-09-01T00:00:00Z") -> NewsArticle:
    return NewsArticle(
        title=title, description=description, url=url, published_at=published_at,
        publisher="Example News", retrieved_at="2026-09-13T00:00:00Z", search_query="q",
    )


def test_build_search_query_uses_only_verified_name():
    assert build_search_query("American National Red Cross") == '"American National Red Cross"'


def test_investigation_with_relevant_article_is_completed():
    client = FakeNewsClient(articles=[article("American National Red Cross opens shelter")])
    result, articles, evidence = investigate_news(
        "American National Red Cross", ein="53-0196605", city="Washington", client=client, lookback_days=30
    )

    assert result.status == "completed"
    assert result.articles_found == 1
    assert result.articles_relevant == 1
    assert len(evidence) == 1


def test_investigation_with_no_relevant_articles_is_no_results_not_clean():
    client = FakeNewsClient(articles=[article("Unrelated local news story")])
    result, articles, evidence = investigate_news(
        "American National Red Cross", ein="53-0196605", city="Washington", client=client, lookback_days=30
    )

    assert result.status == "no_results"
    assert result.articles_relevant == 0
    assert evidence == []


def test_investigation_with_zero_articles_is_no_results():
    client = FakeNewsClient(articles=[])
    result, articles, evidence = investigate_news(
        "American National Red Cross", ein=None, city=None, client=client, lookback_days=30
    )
    assert result.status == "no_results"


def test_investigation_search_failure_is_failed_not_no_results():
    client = FakeNewsClient(raise_error=NewsAPIConnectionError())
    result, articles, evidence = investigate_news(
        "American National Red Cross", ein=None, city=None, client=client, lookback_days=30
    )

    assert result.status == "failed"
    assert result.status != "no_results"
    assert result.errors
    assert articles == []
    assert evidence == []


def test_investigation_not_configured_is_failed():
    client = FakeNewsClient(raise_error=NewsNotConfiguredError())
    result, _, _ = investigate_news("Some Charity", ein=None, city=None, client=client, lookback_days=30)

    assert result.status == "failed"
    assert "not configured" in result.errors[0].lower()


def test_search_window_reflects_lookback_days():
    client = FakeNewsClient(articles=[])
    result, _, _ = investigate_news("Some Charity", ein=None, city=None, client=client, lookback_days=14)

    assert result.search_window.lookback_days == 14
    assert result.search_window.from_date < result.search_window.to_date


def test_unrelated_article_never_becomes_evidence():
    client = FakeNewsClient(articles=[article("Completely unrelated weather report", "Sunny skies expected.")])
    _, _, evidence = investigate_news("American National Red Cross", ein=None, city=None, client=client, lookback_days=30)
    assert evidence == []


def test_mixed_relevant_and_irrelevant_articles_only_relevant_become_evidence():
    client = FakeNewsClient(
        articles=[
            article("American National Red Cross expands shelter program", url="https://example.com/relevant"),
            article("Local weather update for the weekend", url="https://example.com/irrelevant"),
        ]
    )
    result, articles, evidence = investigate_news(
        "American National Red Cross", ein=None, city=None, client=client, lookback_days=30
    )

    assert result.articles_found == 2
    assert result.articles_relevant == 1
    assert len(evidence) == 1


def test_query_used_is_recorded_in_result():
    client = FakeNewsClient(articles=[])
    result, _, _ = investigate_news("American National Red Cross", ein=None, city=None, client=client, lookback_days=30)
    assert result.query_used == '"American National Red Cross"'
    assert client.last_call["query"] == '"American National Red Cross"'
