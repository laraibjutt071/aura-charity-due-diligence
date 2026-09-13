"""Phase 8 final assessment endpoint.

Takes an EIN directly (same rationale as filings.py/metrics.py/news.py/
evidence_assessment.py/investigate.py). Reuses
app/services/investigation_orchestrator.py (the same Phase 7 evidence
assembly + bounded retry loop the /investigate endpoint uses) to reach
the final evidence state, then runs exactly one Phase 8 final assessment
over it. A final-assessment failure (auth/timeout/parsing/validation) is
reported as a normal 200 with `final_assessment_status: "unavailable"` -
consistent with the LangGraph node's and the Phase 6 endpoint's own
behavior - rather than a 5xx, since the assembled evidence itself is
still valid and worth returning.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import AuraError, InvalidEINError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.schemas.charity import normalize_ein
from app.schemas.verdict import FinalAssessmentResponse
from app.services.final_assessment import build_final_evidence_packet, generate_final_assessment
from app.services.investigation_orchestrator import run_investigation
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["final-assessment"])
logger = get_logger("api.final_assessment")


@router.post("/{ein}/final-assessment", response_model=FinalAssessmentResponse)
async def get_final_assessment(ein: str) -> FinalAssessmentResponse:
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
    packet = build_final_evidence_packet(state)

    try:
        verdict = generate_final_assessment(packet, llm_provider)
    except AuraError as exc:
        logger.error("Final assessment unavailable: %s", type(exc).__name__)
        return FinalAssessmentResponse(
            ein=normalized_ein,
            organization_name=organization.get("name"),
            final_assessment_status="unavailable",
            verdict=None,
            evidence_catalog=packet.evidence_catalog,
            investigation_history=state["investigation_history"],
            retry_status=state["retry_status"],
            retry_reason=state["retry_reason"],
            errors=[exc.user_message],
        )

    logger.info("Final assessment completed: ein=%s verdict=%s", normalized_ein, verdict.verdict)

    return FinalAssessmentResponse(
        ein=normalized_ein,
        organization_name=organization.get("name"),
        final_assessment_status="completed",
        verdict=verdict,
        evidence_catalog=packet.evidence_catalog,
        investigation_history=state["investigation_history"],
        retry_status=state["retry_status"],
        retry_reason=state["retry_reason"],
        errors=[],
    )
