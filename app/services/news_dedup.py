"""Deterministic news article deduplication for Phase 5.

Two articles are treated as duplicates if they share ANY of:
  1. the same canonical URL (query string / fragment / scheme stripped)
  2. the same normalized title + publisher (re-crawled/re-fetched copy)
  3. the same normalized title + publication date (syndicated wire-service
     story reprinted verbatim by a different publisher on the same day)

Articles are kept in input order (assumed to be the search API's own
relevance/date ordering) - the first occurrence of any duplicate group is
kept. Two articles with merely SIMILAR (not identical-after-normalizing)
titles are never merged - only exact matches on the keys above count.
"""
import re
from urllib.parse import urlsplit

from app.schemas.news import NewsArticle

_PUNCTUATION_RE = re.compile(r"[^a-z0-9\s]")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_title(title: str) -> str:
    cleaned = title.lower()
    cleaned = _PUNCTUATION_RE.sub(" ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _canonical_url(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/")
    return f"{netloc}{path}"


def deduplicate_articles(articles: list[NewsArticle]) -> list[NewsArticle]:
    seen_urls: set[str] = set()
    seen_title_publisher: set[tuple[str, str]] = set()
    seen_title_date: set[tuple[str, str]] = set()

    result: list[NewsArticle] = []
    for article in articles:
        canonical = _canonical_url(article.url)
        title_norm = _normalize_title(article.title)
        publisher_norm = (article.publisher or "").strip().lower()
        date_only = (article.published_at or "")[:10]

        key_title_pub = (title_norm, publisher_norm) if publisher_norm else None
        key_title_date = (title_norm, date_only) if date_only else None

        is_duplicate = (
            canonical in seen_urls
            or (key_title_pub is not None and key_title_pub in seen_title_publisher)
            or (key_title_date is not None and key_title_date in seen_title_date)
        )
        if is_duplicate:
            continue

        seen_urls.add(canonical)
        if key_title_pub is not None:
            seen_title_publisher.add(key_title_pub)
        if key_title_date is not None:
            seen_title_date.add(key_title_date)
        result.append(article)

    return result
