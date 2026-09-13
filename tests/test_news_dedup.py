"""Tests for deterministic news article deduplication."""
from app.schemas.news import NewsArticle
from app.services.news_dedup import deduplicate_articles


def article(title, url, publisher="Example News", published_at="2026-09-01T00:00:00Z") -> NewsArticle:
    return NewsArticle(
        title=title, url=url, publisher=publisher, published_at=published_at,
        retrieved_at="2026-09-13T00:00:00Z", search_query="q",
    )


def test_identical_url_is_deduplicated():
    a1 = article("Story A", "https://example.com/a?utm_source=twitter")
    a2 = article("Story A", "https://example.com/a?utm_source=facebook")
    result = deduplicate_articles([a1, a2])
    assert len(result) == 1


def test_same_title_and_publisher_is_deduplicated():
    a1 = article("Charity Opens New Center", "https://example.com/a")
    a2 = article("Charity Opens New Center", "https://example.com/a-updated", publisher="Example News")
    result = deduplicate_articles([a1, a2])
    assert len(result) == 1


def test_same_story_different_url_and_publisher_but_same_title_and_date_is_deduplicated():
    # Simulates a syndicated wire story reprinted by a different outlet.
    a1 = article("Wire Service Reports Charity Investigation", "https://apnews.example.com/story", publisher="AP")
    a2 = article("Wire Service Reports Charity Investigation", "https://localpaper.example.com/story", publisher="Local Paper")
    result = deduplicate_articles([a1, a2])
    assert len(result) == 1


def test_different_articles_with_similar_but_not_identical_titles_are_kept():
    a1 = article("Charity Faces New Scrutiny Over Spending", "https://example.com/a")
    a2 = article("Charity Faces Renewed Scrutiny Over Spending Practices", "https://example.com/b")
    result = deduplicate_articles([a1, a2])
    assert len(result) == 2


def test_genuinely_distinct_articles_are_all_kept():
    a1 = article("Charity Opens New Shelter", "https://example.com/a")
    a2 = article("Charity Reports Record Fundraising Year", "https://example.com/b")
    a3 = article("Charity Announces New Board Chair", "https://example.com/c")
    result = deduplicate_articles([a1, a2, a3])
    assert len(result) == 3


def test_first_occurrence_is_kept():
    a1 = article("Story A", "https://example.com/a")
    a2 = article("Story A", "https://example.com/a")
    result = deduplicate_articles([a1, a2])
    assert result[0].url == "https://example.com/a"


def test_empty_list_returns_empty():
    assert deduplicate_articles([]) == []


def test_title_case_and_punctuation_differences_still_dedupe_by_url():
    a1 = article("Charity Opens New Center!", "https://example.com/a")
    a2 = article("charity opens new center", "https://example.com/a")
    result = deduplicate_articles([a1, a2])
    assert len(result) == 1
