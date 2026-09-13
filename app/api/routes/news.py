"""Phase 5 recent news investigation endpoint.

Takes an EIN directly (same rationale as filings.py/metrics.py). Looks up
the organization's verified name via the existing ProPublica identity
lookup (Phase 2) - never invents a name to search for - then runs the
same investigate_news() orchestration the LangGraph's news_investigation
node calls.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import InvalidEINError, OrganizationNotFoundError
from app.core.logging import get_logger
from app.schemas.charity import normalize_ein
from app.schemas.news import NewsInvestigationResponse
from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["news"])
logger = get_logger("api.news")


@router.post("/{ein}/news", response_model=NewsInvestigationResponse)
async def get_charity_news(ein: str) -> NewsInvestigationResponse:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    settings = get_settings()
    pp_client = ProPublicaClient(timeout=settings.propublica_timeout)
    organization = pp_client.get_organization(normalized_ein)
    if organization is None:
        raise OrganizationNotFoundError()

    news_api_key = settings.news_api_key.get_secret_value() if settings.news_api_key else None
    news_client = NewsSearchClient(api_key=news_api_key, timeout=settings.news_timeout)

    result, _articles, evidence = investigate_news(
        organization.name,
        ein=normalized_ein,
        city=organization.city,
        client=news_client,
        lookback_days=settings.news_lookback_days,
    )

    logger.info("News investigation result: ein=%s status=%s", normalized_ein, result.status)

    return NewsInvestigationResponse(
        ein=normalized_ein,
        organization_name=organization.name,
        status=result.status,
        search_window=result.search_window,
        query_used=result.query_used,
        provider=result.provider,
        articles_found=result.articles_found,
        articles_relevant=result.articles_relevant,
        evidence=evidence,
        errors=result.errors,
    )
