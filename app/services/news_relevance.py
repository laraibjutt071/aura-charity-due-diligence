"""Deterministic organization-relevance scoring for Phase 5.

News search results can include articles about a differently-named
organization that merely shares a word or two (e.g. a search for
"American National Red Cross" can surface a story about "Red Cross of
Central Ohio" - a real, distinct organization). This module decides how
strongly an article actually relates to the *verified* organization from
Phase 2, using only deterministic name/location matching - no LLM, no
guessing. Only `strong_match`/`probable_match` articles are promoted to
evidence; `weak_match`/`unrelated` ones are counted but never attached as
if they were about the verified charity.
"""
import re

from app.schemas.news import MatchStatus, NewsArticle

_PUNCTUATION_RE = re.compile(r"[^a-z0-9\s]")
_WHITESPACE_RE = re.compile(r"\s+")
_STOPWORDS = {"the", "of", "and", "a", "an", "inc", "for"}

STRONG_TOKEN_OVERLAP = 0.8
WEAK_TOKEN_OVERLAP = 0.4


def _normalize(text: str) -> str:
    cleaned = text.lower()
    cleaned = _PUNCTUATION_RE.sub(" ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _tokens(text: str) -> set[str]:
    return {w for w in _normalize(text).split() if w not in _STOPWORDS and len(w) > 1}


def score_relevance(
    article: NewsArticle, organization_name: str, city: str | None = None
) -> tuple[MatchStatus, list[str]]:
    """Return (match_status, reasons) for how strongly `article` relates to `organization_name`.

    City is used as a secondary corroborating signal only - a 2-letter
    state code is deliberately NOT text-matched (too many false positives
    from common short words), so state isn't accepted as a parameter here.
    """
    title = article.title or ""
    description = article.description or ""
    combined = f"{title} {description}"

    norm_org = _normalize(organization_name)
    norm_title = _normalize(title)
    norm_desc = _normalize(description)
    norm_combined = _normalize(combined)

    exact_in_title = bool(norm_org) and norm_org in norm_title
    exact_in_desc = bool(norm_org) and norm_org in norm_desc

    org_tokens = _tokens(organization_name)
    combined_tokens = _tokens(combined)
    token_overlap = len(org_tokens & combined_tokens) / len(org_tokens) if org_tokens else 0.0

    location_match = bool(city) and _normalize(city) in norm_combined

    reasons: list[str] = []
    if location_match:
        reasons.append("Organization's city appears in the article")

    if exact_in_title:
        reasons.insert(0, "Organization name appears in the article title")
        return "strong_match", reasons

    # Note: an exact phrase match trivially implies 100% token overlap, so
    # `location_match` - not token_overlap - is what meaningfully
    # corroborates a description-only match into a strong one.
    if exact_in_desc and location_match:
        reasons.insert(0, "Organization name appears in the article description")
        return "strong_match", reasons

    if exact_in_desc:
        reasons.insert(0, "Organization name appears in the article description")
        return "probable_match", reasons

    if token_overlap >= STRONG_TOKEN_OVERLAP:
        reasons.insert(0, f"{token_overlap:.0%} of the organization's name words appear in the article")
        return "probable_match", reasons

    if token_overlap >= WEAK_TOKEN_OVERLAP:
        reasons.insert(0, f"Only {token_overlap:.0%} of the organization's name words appear in the article")
        return "weak_match", reasons

    return "unrelated", ["Organization name not found in the article title or description"]
