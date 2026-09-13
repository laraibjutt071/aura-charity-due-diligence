"""Phase 7 agentic investigation endpoint.

Takes an EIN directly (same rationale as filings.py/metrics.py/news.py/
evidence_assessment.py). Assembles the same evidence those Phases 2-5
services would produce, then runs the same bounded, self-correcting loop
as the LangGraph `evidence_critic -> retry_decision -> investigation_action`
cycle in app/agents/graph.py - reusing the exact same decision function
(`select_investigation_action`) and execution function (`execute_action`)
the graph nodes use, so the *decision* and *execution* logic each live in
exactly one place. Only the loop control-flow glue is duplicated here,
since a plain EIN-based endpoint has no natural LangGraph entry point
(the graph always starts at `intake`, which requires a natural-language
`user_query`).

No final verdict, donation recommendation, or risk score is produced -
this endpoint stops exactly where the graph's loop stops.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import AuraError, InvalidEINError, OrganizationNotFoundError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.schemas.charity import normalize_ein
from app.schemas.investigation import InvestigationLoopSummary
from app.services.evidence_critic import assess_evidence, build_evidence_packet
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.investigation_actions import execute_action
from app.services.investigation_planner import select_investigation_action
from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["investigation"])
logger = get_logger("api.investigate")


def _build_packet(state: dict) -> dict:
    return build_evidence_packet(
        organization=state.get("selected_organization"),
        selected_filing=state.get("selected_filing"),
        financial_evidence=state.get("financial_evidence"),
        financial_metrics=state.get("financial_metrics"),
        news_investigation=state.get("news_investigation"),
        news_evidence=state.get("news_evidence", []),
    )


@router.post("/{ein}/investigate", response_model=InvestigationLoopSummary)
async def investigate(ein: str) -> InvestigationLoopSummary:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    settings = get_settings()
    max_retries = settings.aura_max_investigation_retries
    pp_client = ProPublicaClient(timeout=settings.propublica_timeout)
    news_api_key = settings.news_api_key.get_secret_value() if settings.news_api_key else None
    news_client = NewsSearchClient(api_key=news_api_key, timeout=settings.news_timeout)
    llm_provider = AnthropicProvider(settings)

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

    news_result, _articles, news_evidence = investigate_news(
        organization.name,
        ein=normalized_ein,
        city=organization.city,
        client=news_client,
        lookback_days=settings.news_lookback_days,
    )

    state: dict = {
        "selected_organization": organization.model_dump(),
        "filings": [f.model_dump() for f in filings],
        "selected_filing": selection.selected_filing.model_dump() if selection.selected_filing else None,
        "filing_status": selection.status,
        "financial_evidence": financial_evidence.model_dump() if financial_evidence else None,
        "financial_evidence_status": "available" if financial_evidence else "unavailable",
        "financial_metrics": financial_metrics.model_dump() if financial_metrics else None,
        "news_investigation": news_result.model_dump(),
        "news_status": news_result.status,
        "news_evidence": [e.model_dump() for e in news_evidence],
    }

    try:
        assessment = assess_evidence(_build_packet(state), llm_provider)
    except AuraError as exc:
        logger.error("Investigation: critic unavailable: %s", type(exc).__name__)
        return InvestigationLoopSummary(
            ein=normalized_ein,
            organization_name=organization.name,
            critic_status="unavailable",
            critic_assessment=None,
            retry_count=0,
            max_retries=max_retries,
            retry_status="stopped",
            retry_reason="The evidence critic is unavailable, so no investigation could be safely decided.",
            investigation_history=[],
            investigation_complete=True,
        )

    history: list[dict] = []
    retry_count = 0
    retry_status = "not_started"
    retry_reason: str | None = None

    while True:
        if assessment.evidence_status == "sufficient":
            retry_status = "completed"
            retry_reason = "The evidence critic assessed the evidence as sufficient."
            break

        if retry_count >= max_retries:
            retry_status = "max_retries_reached"
            retry_reason = f"Reached the maximum of {max_retries} investigation retries."
            break

        action = select_investigation_action(assessment, state, history)
        if action.action_type == "stop":
            retry_status = "stopped"
            retry_reason = action.reason
            break

        logger.info("Investigation: selected action=%s (attempt %d)", action.action_type, retry_count + 1)
        result, updates = execute_action(action, state, retry_count + 1, pp_client, news_client)
        state.update(updates)
        history.append(result.model_dump())
        retry_count += 1

        try:
            assessment = assess_evidence(_build_packet(state), llm_provider)
        except AuraError as exc:
            logger.error("Investigation: critic unavailable mid-loop: %s", type(exc).__name__)
            retry_status = "stopped"
            retry_reason = "The evidence critic became unavailable during investigation, so the loop stopped safely."
            break

    logger.info(
        "Investigation completed: ein=%s retry_count=%d retry_status=%s",
        normalized_ein, retry_count, retry_status,
    )

    return InvestigationLoopSummary(
        ein=normalized_ein,
        organization_name=organization.name,
        critic_status="completed",
        critic_assessment=assessment.model_dump(),
        retry_count=retry_count,
        max_retries=max_retries,
        retry_status=retry_status,
        retry_reason=retry_reason,
        investigation_history=history,
        investigation_complete=True,
    )
