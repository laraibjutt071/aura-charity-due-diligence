"""Phase 7 agentic investigation endpoint.

Takes an EIN directly (same rationale as filings.py/metrics.py/news.py/
evidence_assessment.py). Delegates the actual evidence assembly + bounded
retry loop to app/services/investigation_orchestrator.py, which is also
used by the Phase 8 final-assessment endpoint - the loop's control-flow
glue lives in exactly one place outside the graph.

No final verdict, donation recommendation, or risk score is produced -
this endpoint stops exactly where the graph's Phase 7 loop stops.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import InvalidEINError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.schemas.charity import normalize_ein
from app.schemas.investigation import InvestigationLoopSummary
from app.services.investigation_orchestrator import run_investigation
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["investigation"])
logger = get_logger("api.investigate")


@router.post("/{ein}/investigate", response_model=InvestigationLoopSummary)
async def investigate(ein: str) -> InvestigationLoopSummary:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    settings = get_settings()
    pp_client = ProPublicaClient(timeout=settings.propublica_timeout)
    news_api_key = settings.news_api_key.get_secret_value() if settings.news_api_key else None
    news_client = NewsSearchClient(api_key=news_api_key, timeout=settings.news_timeout)
    llm_provider = AnthropicProvider(settings)

    state = run_investigation(normalized_ein, settings, pp_client, news_client, llm_provider)
    organization = state["selected_organization"]

    logger.info(
        "Investigation completed: ein=%s retry_count=%d retry_status=%s",
        normalized_ein, state["retry_count"], state["retry_status"],
    )

    return InvestigationLoopSummary(
        ein=normalized_ein,
        organization_name=organization.get("name"),
        critic_status=state["critic_status"],
        critic_assessment=state["critic_assessment"],
        retry_count=state["retry_count"],
        max_retries=state["max_retries"],
        retry_status=state["retry_status"],
        retry_reason=state["retry_reason"],
        investigation_history=state["investigation_history"],
        investigation_complete=state["investigation_complete"],
    )
