"""Shared Phase 2-7 evidence assembly + bounded investigation loop.

Reused by both the `/investigate` (Phase 7) and `/final-assessment`
(Phase 8) FastAPI endpoints, which need the exact same "assemble
evidence, run the Evidence Critic, loop through allowlisted investigation
actions until the loop terminates" sequence the LangGraph
`evidence_critic -> retry_decision -> investigation_action` cycle already
runs. This module is the *one* place that control-flow glue is
duplicated outside the graph (the underlying decision/execution
functions - `select_investigation_action`/`execute_action` - are still
each defined in exactly one place and imported here, not reimplemented).

Returns a plain state dict shaped like the subset of LangGraph's
`AuraState` that Phase 6-8 need, rather than raising for a Critic
failure - callers decide how to report `critic_status: "unavailable"`.
"""
from typing import Any, Optional

from app.core.config import Settings
from app.core.errors import AuraError, OrganizationNotFoundError
from app.llm.provider import LLMProvider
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


def _critic_packet(state: dict[str, Any]) -> Any:
    return build_evidence_packet(
        organization=state.get("selected_organization"),
        selected_filing=state.get("selected_filing"),
        financial_evidence=state.get("financial_evidence"),
        financial_metrics=state.get("financial_metrics"),
        news_investigation=state.get("news_investigation"),
        news_evidence=state.get("news_evidence", []),
        source_verifications=state.get("mcp_source_verifications", []),
    )


def run_investigation(
    normalized_ein: str,
    settings: Settings,
    pp_client: ProPublicaClient,
    news_client: NewsSearchClient,
    llm_provider: LLMProvider,
) -> dict[str, Any]:
    """Assemble Phase 2-5 evidence and run the Phase 7 bounded loop.

    Raises OrganizationNotFoundError if the EIN has no ProPublica record
    (the only error this function lets propagate - everything after
    identity is verified is reported in the returned state instead).
    """
    max_retries = settings.aura_max_investigation_retries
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

    state: dict[str, Any] = {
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
        assessment = assess_evidence(_critic_packet(state), llm_provider)
        state["critic_assessment"] = assessment.model_dump()
        state["critic_status"] = "completed"
    except AuraError as exc:
        state["critic_assessment"] = None
        state["critic_status"] = "unavailable"
        state["critic_errors"] = [exc.user_message]
        state["retry_count"] = 0
        state["max_retries"] = max_retries
        state["retry_status"] = "stopped"
        state["retry_reason"] = "The evidence critic is unavailable, so no investigation could be safely decided."
        state["investigation_history"] = []
        state["investigation_complete"] = True
        return state

    history: list[dict] = []
    retry_count = 0
    retry_status = "not_started"
    retry_reason: Optional[str] = None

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

        result, updates = execute_action(action, state, retry_count + 1, pp_client, news_client)
        state.update(updates)
        history.append(result.model_dump())
        retry_count += 1

        try:
            assessment = assess_evidence(_critic_packet(state), llm_provider)
            state["critic_assessment"] = assessment.model_dump()
            state["critic_status"] = "completed"
        except AuraError as exc:
            state["critic_assessment"] = None
            state["critic_status"] = "unavailable"
            state["critic_errors"] = [exc.user_message]
            retry_status = "stopped"
            retry_reason = "The evidence critic became unavailable during investigation, so the loop stopped safely."
            break

    state["retry_count"] = retry_count
    state["max_retries"] = max_retries
    state["retry_status"] = retry_status
    state["retry_reason"] = retry_reason
    state["investigation_history"] = history
    state["investigation_complete"] = True
    return state
