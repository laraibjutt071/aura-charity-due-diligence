"""News investigation orchestration for Phase 5.

Composes (in a fixed, non-agentic order): deterministic query construction
-> a single controlled search -> deduplication -> relevance scoring ->
claim/evidence-status classification -> a structured result. This is the
one function the LangGraph node and the FastAPI route both call - neither
touches the search client, dedup, or relevance logic directly.

No autonomous retry, alternate search strategy, or additional query
attempt lives here - that is explicitly Phase 7's job. A failed or empty
search here simply reports why; it does not try something else.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.core.errors import NewsError
from app.core.logging import get_logger
from app.schemas.news import (
    NewsArticle,
    NewsEvidence,
    NewsInvestigationResult,
    SearchWindow,
)
from app.services.news_classification import classify_claim, classify_evidence_status
from app.services.news_dedup import deduplicate_articles
from app.services.news_relevance import score_relevance
from app.services.news_search import NewsSearchClient

logger = get_logger("services.news_investigation")

_RELEVANT_MATCH_STATUSES = {"strong_match", "probable_match"}
_VERY_RECENT_MAX_AGE_DAYS = 7
_RECENT_MAX_AGE_DAYS = 30


def build_search_query(organization_name: str) -> str:
    """Deterministic query built only from the verified organization's name.

    Quoted for NewsAPI's exact-phrase matching. No LLM-invented terms, no
    added qualifiers ("charity", "nonprofit") that could exclude relevant
    coverage that happens not to use those exact words.
    """
    return f'"{organization_name}"'


def _compute_freshness(published_at: Optional[str], now: datetime) -> tuple[str, Optional[int]]:
    if not published_at:
        return "unknown", None
    try:
        published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return "unknown", None

    age_days = max((now - published).days, 0)
    if age_days <= _VERY_RECENT_MAX_AGE_DAYS:
        return "very_recent", age_days
    if age_days <= _RECENT_MAX_AGE_DAYS:
        return "recent", age_days
    return "older", age_days


def _build_evidence(article: NewsArticle, organization_name: str, city: Optional[str], now: datetime) -> Optional[NewsEvidence]:
    match_status, match_reasons = score_relevance(article, organization_name, city)
    if match_status not in _RELEVANT_MATCH_STATUSES:
        return None

    text = f"{article.title} {article.description or ''}"
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)
    freshness, age_days = _compute_freshness(article.published_at, now)

    return NewsEvidence(
        article=article,
        claim_type=claim_type,
        evidence_status=evidence_status,
        match_status=match_status,
        match_reasons=match_reasons,
        supporting_text=article.description or article.title,
        source=article.publisher or "Unknown publisher",
        source_url=article.url,
        published_at=article.published_at,
        freshness=freshness,
        age_days=age_days,
        evidence_notes=[
            "Claim type and evidence status were classified by deterministic keyword "
            "matching over the article's title/description - not a legal determination."
        ],
    )


def investigate_news(
    organization_name: str,
    *,
    ein: Optional[str],
    city: Optional[str],
    client: NewsSearchClient,
    lookback_days: int,
) -> tuple[NewsInvestigationResult, list[NewsArticle], list[NewsEvidence]]:
    """Run one controlled news investigation. Returns (result, articles, evidence).

    `articles` is every deduplicated article the search returned;
    `evidence` is the subset that scored as relevant to the verified
    organization, each annotated with a claim type and evidence status.
    """
    now = datetime.now(timezone.utc)
    from_date = (now - timedelta(days=lookback_days)).date().isoformat()
    to_date = now.date().isoformat()
    query = build_search_query(organization_name)
    search_window = SearchWindow(from_date=from_date, to_date=to_date, lookback_days=lookback_days)

    try:
        raw_articles = client.search(query, from_date=from_date, to_date=to_date)
    except NewsError as exc:
        logger.error("News investigation failed: %s", type(exc).__name__)
        result = NewsInvestigationResult(
            organization_name=organization_name,
            ein=ein,
            searched_at=now.isoformat(),
            search_window=search_window,
            query_used=query,
            articles_found=0,
            articles_relevant=0,
            status="failed",
            errors=[exc.user_message],
        )
        return result, [], []

    deduped = deduplicate_articles(raw_articles)

    evidence_list: list[NewsEvidence] = []
    article_errors: list[str] = []
    for article in deduped:
        try:
            evidence = _build_evidence(article, organization_name, city, now)
        except Exception as exc:  # a single malformed article must not sink the whole search
            logger.warning("Skipping one article during evidence construction: %s", exc)
            article_errors.append(str(exc))
            continue
        if evidence is not None:
            evidence_list.append(evidence)

    if evidence_list and article_errors:
        status = "partial"
    elif evidence_list:
        status = "completed"
    else:
        status = "no_results"

    logger.info(
        "News investigation: %d article(s) found, %d relevant, status=%s",
        len(deduped), len(evidence_list), status,
    )

    result = NewsInvestigationResult(
        organization_name=organization_name,
        ein=ein,
        searched_at=now.isoformat(),
        search_window=search_window,
        query_used=query,
        articles_found=len(deduped),
        articles_relevant=len(evidence_list),
        status=status,
        errors=article_errors,
    )
    return result, deduped, evidence_list
