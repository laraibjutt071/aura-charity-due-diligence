"""Tests for deterministic organization-relevance scoring.

Proves AURA does not blindly attach every search result to the verified
charity - a key trust requirement for Phase 5.
"""
from app.schemas.news import NewsArticle
from app.services.news_relevance import score_relevance


def article(title="", description="") -> NewsArticle:
    return NewsArticle(
        title=title, description=description, url="https://example.com/a",
        retrieved_at="2026-09-13T00:00:00Z", search_query="q",
    )


def test_exact_name_in_title_is_strong_match():
    a = article(title="American National Red Cross opens new shelter")
    status, reasons = score_relevance(a, "American National Red Cross")
    assert status == "strong_match"
    assert any("title" in r.lower() for r in reasons)


def test_exact_name_in_description_with_location_is_strong_match():
    a = article(title="Local charity opens shelter", description="American National Red Cross announced the shelter in Washington.")
    status, _ = score_relevance(a, "American National Red Cross", city="Washington")
    assert status == "strong_match"


def test_exact_name_in_description_alone_is_probable_match():
    a = article(title="Local charity opens shelter", description="American National Red Cross announced the shelter.")
    status, _ = score_relevance(a, "American National Red Cross")
    assert status == "probable_match"


def test_high_token_overlap_without_exact_phrase_is_probable_match():
    a = article(title="Red Cross American National chapter opens new center")
    status, _ = score_relevance(a, "American National Red Cross")
    assert status == "probable_match"


def test_partial_token_overlap_is_weak_match():
    # A different, real organization ("Red Cross of Central Ohio") that
    # merely shares two of four name words with the verified org.
    a = article(title="Red Cross of Central Ohio opens new center", description="A local chapter announcement.")
    status, _ = score_relevance(a, "American National Red Cross")
    assert status == "weak_match"


def test_unrelated_organization_with_similar_generic_word_is_unrelated():
    a = article(title="City council approves new crossing signal", description="Unrelated local news.")
    status, _ = score_relevance(a, "American National Red Cross")
    assert status == "unrelated"


def test_clearly_unrelated_article_is_unrelated():
    a = article(title="Stock market rises amid tech rally", description="Financial markets news.")
    status, _ = score_relevance(a, "American National Red Cross")
    assert status == "unrelated"


def test_location_match_alone_without_name_does_not_force_strong_match():
    a = article(title="Washington hosts annual parade", description="A city celebration.")
    status, _ = score_relevance(a, "American National Red Cross", city="Washington")
    assert status == "unrelated"


def test_reasons_are_always_explainable_strings():
    a = article(title="American National Red Cross opens new shelter")
    _, reasons = score_relevance(a, "American National Red Cross")
    assert all(isinstance(r, str) and r for r in reasons)
