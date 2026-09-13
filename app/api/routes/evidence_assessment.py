"""Phase 6 evidence assessment endpoint.

Takes an EIN directly (same rationale as filings.py/metrics.py/news.py).
Assembles the same evidence Phases 2-5 would produce by calling their
existing services directly (never re-implementing them), then runs
exactly one Critic call. A Critic failure is reported as a normal 200
response with `critic_status: "unavailable"` - consistent with the
LangGraph node's behavior - rather than a 5xx, since the assembled
evidence itself is still valid and worth returning.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import AuraError, InvalidEINError, OrganizationNotFoundError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.schemas.charity import normalize_ein
from app.schemas.critic import EvidenceAssessmentResponse
from app.services.evidence_critic import assess_evidence, build_evidence_packet
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["evidence-assessment"])
logger = get_logger("api.evidence_assessment")


@router.post("/{ein}/evidence-assessment", response_model=EvidenceAssessmentResponse)
async def get_evidence_assessment(ein: str) -> EvidenceAssessmentResponse:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    settings = get_settings()
    pp_client = ProPublicaClient(timeout=settings.propublica_timeout)
    organization = pp_client.get_organization(normalized_ein)
    if organization is None:
        raise OrganizationNotFoundError()

    _org, filings = fetch_filings(normalized_ein, pp_client)
    selection = select_filing(filings)
    financial_evidence = None
    financial_metrics = None
    if selection.status == "selected" and selection.selected_filing:
        financial_evidence = parse_financial_evidence(selection.selected_filing)
        financial_metrics = compute_financial_metrics(financial_evidence, selection.selected_filing)

    news_api_key = settings.news_api_key.get_secret_value() if settings.news_api_key else None
    news_client = NewsSearchClient(api_key=news_api_key, timeout=settings.news_timeout)
    news_result, _articles, news_evidence = investigate_news(
        organization.name,
        ein=normalized_ein,
        city=organization.city,
        client=news_client,
        lookback_days=settings.news_lookback_days,
    )

    packet = build_evidence_packet(
        organization=organization.model_dump(),
        selected_filing=selection.selected_filing.model_dump() if selection.selected_filing else None,
        financial_evidence=financial_evidence.model_dump() if financial_evidence else None,
        financial_metrics=financial_metrics.model_dump() if financial_metrics else None,
        news_investigation=news_result.model_dump(),
        news_evidence=[e.model_dump() for e in news_evidence],
    )

    provider = AnthropicProvider(settings)
    try:
        assessment = assess_evidence(packet, provider)
    except AuraError as exc:
        logger.error("Evidence assessment unavailable: %s", type(exc).__name__)
        return EvidenceAssessmentResponse(
            ein=normalized_ein,
            organization_name=organization.name,
            critic_status="unavailable",
            assessment=None,
            errors=[exc.user_message],
        )

    logger.info("Evidence assessment completed: ein=%s evidence_status=%s", normalized_ein, assessment.evidence_status)

    return EvidenceAssessmentResponse(
        ein=normalized_ein,
        organization_name=organization.name,
        critic_status="completed",
        assessment=assessment,
        errors=[],
    )
