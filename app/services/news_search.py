"""Client for the real NewsAPI.org `/v2/everything` search endpoint.

API reference (verified against live documentation before writing this
file, not assumed from memory):
  https://newsapi.org/docs/endpoints/everything
  https://newsapi.org/docs/errors
  Base URL: https://newsapi.org/v2
  GET /everything?q=...&from=...&to=...&sortBy=publishedAt&language=en&pageSize=...
  Auth: apiKey query param.
  Free "Developer" plan: 100 requests/day, articles searchable up to one
  month old, development/testing use only (see PHASE_5_REPORT.md).

All HTTP details are isolated here so the LangGraph node and the
orchestration layer (news_investigation.py) never touch raw HTTP.
"""
from datetime import datetime, timezone
from typing import Optional

import httpx

from app.core.errors import (
    NewsAPIAuthenticationError,
    NewsAPIConnectionError,
    NewsAPIHTTPError,
    NewsAPIRateLimitError,
    NewsAPITimeoutError,
    NewsMalformedResponseError,
    NewsNotConfiguredError,
)
from app.core.logging import get_logger
from app.schemas.news import NewsArticle

logger = get_logger("services.news_search")

BASE_URL = "https://newsapi.org/v2"


def _normalize_article(raw: dict, *, query: str, retrieved_at: str) -> Optional[NewsArticle]:
    """Convert one raw NewsAPI article object into our schema.

    Returns None if the record is missing the fields required to show or
    link to it at all (title, url) - such a record cannot be used and is
    dropped rather than displayed with fabricated placeholders. Also
    drops the `"[Removed]"` placeholder NewsAPI is documented to return
    for content it has taken down.
    """
    title = raw.get("title")
    url = raw.get("url")
    if not title or not url or title == "[Removed]":
        return None

    source = raw.get("source") or {}
    return NewsArticle(
        title=title,
        description=raw.get("description") or None,
        publisher=source.get("name") or None,
        author=raw.get("author") or None,
        published_at=raw.get("publishedAt") or None,
        url=url,
        image_url=raw.get("urlToImage") or None,
        api_source="NewsAPI.org",
        retrieved_at=retrieved_at,
        search_query=query,
    )


class NewsSearchClient:
    """Thin, testable wrapper around NewsAPI.org's `/v2/everything` endpoint."""

    def __init__(
        self,
        api_key: Optional[str],
        timeout: float = 10.0,
        client: Optional[httpx.Client] = None,
    ):
        self._api_key = api_key
        self._client = client or httpx.Client(base_url=BASE_URL, timeout=timeout)

    def search(
        self, query: str, *, from_date: str, to_date: str, page_size: int = 20
    ) -> list[NewsArticle]:
        """Search for articles matching `query` published within [from_date, to_date].

        Dates are ISO 8601 (YYYY-MM-DD). Raises NewsNotConfiguredError if
        no API key was provided - callers should treat this as a clean,
        expected "investigation failed" outcome, not a crash.
        """
        if not self._api_key:
            raise NewsNotConfiguredError()

        params = {
            "q": query,
            "from": from_date,
            "to": to_date,
            "sortBy": "publishedAt",
            "language": "en",
            "pageSize": page_size,
            "apiKey": self._api_key,
        }

        logger.info("News search: from=%s to=%s pageSize=%s", from_date, to_date, page_size)
        try:
            response = self._client.get("/everything", params=params)
        except httpx.TimeoutException as exc:
            logger.error("News search timed out")
            raise NewsAPITimeoutError(log_detail=str(exc)) from exc
        except httpx.RequestError as exc:
            logger.error("News search connection error")
            raise NewsAPIConnectionError(log_detail=str(exc)) from exc

        if response.status_code == 401:
            logger.error("News search authentication failed")
            raise NewsAPIAuthenticationError(log_detail=f"HTTP {response.status_code}")
        if response.status_code == 429:
            logger.error("News search rate limited")
            raise NewsAPIRateLimitError(log_detail=f"HTTP {response.status_code}")

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.error("News search HTTP error status=%s", response.status_code)
            raise NewsAPIHTTPError(log_detail=str(exc)) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("News search returned malformed JSON")
            raise NewsMalformedResponseError(log_detail=str(exc)) from exc

        if payload.get("status") != "ok":
            logger.error("News search returned an error payload")
            raise NewsAPIHTTPError(log_detail=str(payload.get("code") or payload.get("message") or "unknown"))

        raw_articles = payload.get("articles")
        if not isinstance(raw_articles, list):
            logger.error("News search response missing 'articles' list")
            raise NewsMalformedResponseError(log_detail="'articles' field missing or not a list")

        retrieved_at = datetime.now(timezone.utc).isoformat()
        articles = [
            article
            for raw in raw_articles
            if (article := _normalize_article(raw, query=query, retrieved_at=retrieved_at)) is not None
        ]
        logger.info("News search returned %d usable article(s)", len(articles))
        return articles

    def close(self) -> None:
        self._client.close()
