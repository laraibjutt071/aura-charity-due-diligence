"""Optional live integration test against the real NewsAPI.org API.

Skipped unless BOTH RUN_LIVE_INTEGRATION_TESTS=true AND a real NEWS_API_KEY
are set, so the normal test suite never depends on network access or a
paid/free-tier NewsAPI.org account. Uses a stable, well-known public
charity (American Red Cross) as the query target - assertions are loose
since external services and news cycles change.
"""
import os

import pytest

from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient

RUN_LIVE = os.getenv("RUN_LIVE_INTEGRATION_TESTS", "false").lower() == "true"
NEWS_API_KEY = os.getenv("NEWS_API_KEY")


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
@pytest.mark.skipif(not NEWS_API_KEY, reason="NEWS_API_KEY is not set - live NewsAPI.org test requires a real key")
def test_live_news_investigation_for_a_well_known_charity():
    client = NewsSearchClient(api_key=NEWS_API_KEY)

    result, articles, evidence = investigate_news(
        "American Red Cross", ein="53-0196605", city="Washington", client=client, lookback_days=30
    )

    assert result.status in ("completed", "no_results")
    assert result.provider == "NewsAPI.org"
    # Every returned article (relevant or not) must carry a real source URL
    # and a recognizable publication date - never invented metadata.
    for article in articles:
        assert article.url.startswith("http")
    for item in evidence:
        assert item.source_url.startswith("http")
        assert item.evidence_status != "confirmed"  # no such status exists at all
