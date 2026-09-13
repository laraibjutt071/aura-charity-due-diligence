"""Tests for the NewsAPI.org search client.

All HTTP is mocked via httpx.MockTransport - this suite never makes a
real network call and never requires a real NEWS_API_KEY.
"""
import httpx
import pytest

from app.core.errors import (
    NewsAPIAuthenticationError,
    NewsAPIConnectionError,
    NewsAPIHTTPError,
    NewsAPIRateLimitError,
    NewsAPITimeoutError,
    NewsMalformedResponseError,
    NewsNotConfiguredError,
)
from app.services.news_search import BASE_URL, NewsSearchClient

SAMPLE_ARTICLE = {
    "source": {"id": "example-news", "name": "Example News"},
    "author": "Jane Reporter",
    "title": "American National Red Cross expands disaster relief program",
    "description": "The organization announced an expansion of its services.",
    "url": "https://example.com/article-1",
    "urlToImage": "https://example.com/image.jpg",
    "publishedAt": "2026-09-01T12:00:00Z",
    "content": "Full content truncated...",
}


def make_client(handler, api_key="test-key") -> NewsSearchClient:
    transport = httpx.MockTransport(handler)
    httpx_client = httpx.Client(base_url=BASE_URL, transport=transport)
    return NewsSearchClient(api_key=api_key, client=httpx_client)


def test_search_success():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/everything")
        assert "apiKey" in str(request.url.params) or request.url.params.get("apiKey") == "test-key"
        return httpx.Response(200, json={"status": "ok", "totalResults": 1, "articles": [SAMPLE_ARTICLE]})

    client = make_client(handler)
    results = client.search('"American National Red Cross"', from_date="2026-08-01", to_date="2026-09-01")

    assert len(results) == 1
    assert results[0].title == SAMPLE_ARTICLE["title"]
    assert results[0].publisher == "Example News"
    assert results[0].url == SAMPLE_ARTICLE["url"]
    assert results[0].api_source == "NewsAPI.org"


def test_search_no_api_key_raises_not_configured():
    client = NewsSearchClient(api_key=None)
    with pytest.raises(NewsNotConfiguredError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_empty_results():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok", "totalResults": 0, "articles": []})

    client = make_client(handler)
    results = client.search("query", from_date="2026-08-01", to_date="2026-09-01")

    assert results == []


def test_search_drops_article_missing_title():
    def handler(request: httpx.Request) -> httpx.Response:
        articles = [{**SAMPLE_ARTICLE, "title": None}, SAMPLE_ARTICLE]
        return httpx.Response(200, json={"status": "ok", "articles": articles})

    client = make_client(handler)
    results = client.search("query", from_date="2026-08-01", to_date="2026-09-01")

    assert len(results) == 1


def test_search_drops_article_missing_url():
    def handler(request: httpx.Request) -> httpx.Response:
        articles = [{**SAMPLE_ARTICLE, "url": None}]
        return httpx.Response(200, json={"status": "ok", "articles": articles})

    client = make_client(handler)
    results = client.search("query", from_date="2026-08-01", to_date="2026-09-01")

    assert results == []


def test_search_drops_removed_placeholder_article():
    def handler(request: httpx.Request) -> httpx.Response:
        articles = [{**SAMPLE_ARTICLE, "title": "[Removed]"}]
        return httpx.Response(200, json={"status": "ok", "articles": articles})

    client = make_client(handler)
    results = client.search("query", from_date="2026-08-01", to_date="2026-09-01")

    assert results == []


def test_search_handles_missing_publication_date():
    def handler(request: httpx.Request) -> httpx.Response:
        articles = [{**SAMPLE_ARTICLE, "publishedAt": None}]
        return httpx.Response(200, json={"status": "ok", "articles": articles})

    client = make_client(handler)
    results = client.search("query", from_date="2026-08-01", to_date="2026-09-01")

    assert len(results) == 1
    assert results[0].published_at is None


def test_search_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    client = make_client(handler)
    with pytest.raises(NewsAPITimeoutError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client = make_client(handler)
    with pytest.raises(NewsAPIConnectionError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_http_400():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"status": "error", "code": "parametersMissing", "message": "bad request"})

    client = make_client(handler)
    with pytest.raises(NewsAPIHTTPError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_http_401():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"status": "error", "code": "apiKeyInvalid", "message": "bad key"})

    client = make_client(handler)
    with pytest.raises(NewsAPIAuthenticationError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_http_403():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"status": "error", "code": "apiKeyDisabled", "message": "disabled"})

    client = make_client(handler)
    with pytest.raises(NewsAPIHTTPError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_http_429():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"status": "error", "code": "rateLimited", "message": "slow down"})

    client = make_client(handler)
    with pytest.raises(NewsAPIRateLimitError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_http_500():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"status": "error", "code": "unexpectedError", "message": "oops"})

    client = make_client(handler)
    with pytest.raises(NewsAPIHTTPError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_malformed_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    client = make_client(handler)
    with pytest.raises(NewsMalformedResponseError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_status_error_in_200_body():
    # NewsAPI can return status:"error" with a 200-adjacent body in some cases.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "error", "code": "sourceDoesNotExist", "message": "bad source"})

    client = make_client(handler)
    with pytest.raises(NewsAPIHTTPError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_missing_articles_field():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok", "totalResults": 0})

    client = make_client(handler)
    with pytest.raises(NewsMalformedResponseError):
        client.search("query", from_date="2026-08-01", to_date="2026-09-01")


def test_search_sends_date_filter_and_query_params():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["params"] = dict(request.url.params)
        return httpx.Response(200, json={"status": "ok", "articles": []})

    client = make_client(handler)
    client.search('"Some Charity"', from_date="2026-08-01", to_date="2026-09-01", page_size=50)

    assert captured["params"]["from"] == "2026-08-01"
    assert captured["params"]["to"] == "2026-09-01"
    assert captured["params"]["q"] == '"Some Charity"'
    assert captured["params"]["pageSize"] == "50"
    assert captured["params"]["sortBy"] == "publishedAt"
