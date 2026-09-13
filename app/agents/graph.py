"""LangGraph foundation for AURA.

Phase 1 proved the graph infrastructure compiles and executes. Phase 2
added the charity-identification workflow. Phase 3 added Form 990 filing
retrieval and parsing. Phase 4 added deterministic financial ratio
calculation. Phase 5 adds recent external news investigation:

    START -> intake -> charity_lookup -> resolve_identity
                                              |
                              (verified) -----+----- (ambiguous/not_found)
                                    |                        |
                              filing_fetch                  END
                                    |
                              filing_select
                                    |
                              filing_parse
                                    |
                              financial_health
                                    |
                              news_investigation
                                    |
                                   END

`intake` converts the user's natural-language request into a structured
CharitySearchQuery via the Claude-backed intake agent. `charity_lookup`
calls the real ProPublica Nonprofit Explorer API. `resolve_identity`
deterministically decides whether the result is verified, ambiguous, or
not_found - only `verified` proceeds past identification. `filing_fetch`
retrieves every Form 990-family filing on record for the verified EIN;
`filing_select` deterministically picks the best usable one (and records
why); `filing_parse` deterministically extracts traceable financial facts
from it; `financial_health` deterministically computes ratios/metrics from
those facts, reporting `not_calculable` (never a fabricated value) for any
metric whose required fields the source filing didn't report.
`news_investigation` runs one controlled search against the real
NewsAPI.org for the verified organization's name, filters results to ones
that actually appear to be about that organization, deduplicates them, and
classifies each as a claim type + evidence status - preserving whether the
source reports an allegation, an official finding, or a plain event; it
never upgrades an allegation into a confirmed fact. None of these nodes
use Claude or invent a number/fact - see app/services/identity_resolution.py,
filing_selection.py, form990_parser.py, financial_metrics.py, and
news_investigation.py (+ news_search.py, news_relevance.py,
news_classification.py, news_dedup.py) for the deterministic logic.

`evidence_critic` (Phase 6) is the first node since `intake` to call
Claude again: it hands a compact, evidence-only packet (see
app/services/evidence_critic.py) to the same AnthropicProvider and asks it
to judge whether the assembled evidence is sufficient/fresh/consistent
enough for a later decision - never a donation recommendation or a risk
score, and never a re-interpretation of a missing figure as zero or an
allegation as a proven fact. The response is schema-validated and scanned
for hallucinated URLs/EINs before being trusted at all.

Phase 7 turns the pipeline from a straight line into a bounded,
self-correcting loop:

    evidence_critic -> retry_decision -> investigation_action -> evidence_critic -> ...
                              |
                              +-> END (sufficient / max retries / no safe action / critic unavailable)

`retry_decision` reads only `critic_assessment`'s *structured* fields
(never free text as an instruction) and deterministically decides whether
another investigation action is justified - Claude never controls graph
routing. `investigation_action` executes exactly one allowlisted action
(see app/schemas/investigation.py and app/services/investigation_planner.py
/investigation_actions.py) by reusing the existing Phase 3/5 filing/news
services - no second ProPublica or NewsAPI.org client, no arbitrary URL or
command execution. Every action's result is verified (new evidence found
vs. `no_new_evidence` vs. `failed`) before the loop continues, the retry
count is hard-bounded by `AURA_MAX_INVESTIGATION_RETRIES`, and each action
type may run at most once per investigation - both guarantee the loop
terminates.

Phase 8 adds exactly one more node, run exactly once, only after the
Phase 7 loop terminates (never inside it):

    retry_decision --(sufficient / max retries / no safe action / critic unavailable)--> final_assessment --> END
    retry_decision --(action_selected)--> investigation_action --> evidence_critic (loop, unchanged)

`final_assessment` (see app/services/final_assessment.py) synthesizes the
*final* evidence state - including the Phase 7 investigation history and
retry outcome - into a `FinalVerdict`: one of `favorable` / `caution` /
`significant_concerns` / `insufficient_evidence`, plus a `confidence`
(in the assessment itself, never in the organization), source-linked
reasons/concerns/positive-indicators, limitations, and unresolved
questions. Every citation must reference an `evidence_id` from a
deterministic, Python-built catalog (app/services/evidence_catalog.py) -
Claude cannot invent a source, URL, EIN, or fact. If the Evidence Critic
never completed, Claude is never asked for a final assessment at all - a
safe `insufficient_evidence` verdict is produced in pure Python instead.
There is no field anywhere in this schema for a donation recommendation
or a numeric risk/trust/safety score - this remains true through Phase 8.
"""
from functools import lru_cache
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.intake import parse_charity_query
from app.core.config import get_settings
from app.core.errors import AuraError, ConfigurationError, CriticError, FilingNotFoundError, FinalAssessmentError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.provider import LLMProvider
from app.observability import traceable_node
from app.schemas.charity import CharitySearchQuery, OrganizationCandidate
from app.schemas.critic import CriticAssessment
from app.schemas.filing import FilingRecord, FinancialEvidence
from app.schemas.investigation import InvestigationAction
from app.services.evidence_critic import assess_evidence, build_evidence_packet
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.final_assessment import build_final_evidence_packet, generate_final_assessment
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.identity_resolution import resolve_identity
from app.services.investigation_actions import execute_action
from app.services.investigation_planner import select_investigation_action
from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

logger = get_logger("agents.graph")

# Fallback used only when a news_client is injected directly (tests) and
# application settings are deliberately not touched. Matches Settings'
# own default (see app/core/config.py) so behavior stays consistent.
_DEFAULT_NEWS_LOOKBACK_DAYS = 30


class AuraState(TypedDict, total=False):
    """Evolving state passed between AURA agent nodes.

    Fields from Phase 1 (`charity_name`, `ein`, `organization`,
    `evidence`, `confidence`, `final_verdict`) are preserved unchanged and
    reserved for later phases. `retry_count` was also reserved since
    Phase 1 and is now genuinely used - see Phase 7 below. Phase 2 added
    `charity_query`, `candidates`, `selected_organization`,
    `identity_status`, `identity_confidence`, `identity_reasons`, and
    `errors`. Phase 3 populated the previously reserved `filings` field
    and added `selected_filing`, `filing_status`,
    `filing_selection_reason`, `financial_evidence`,
    `financial_evidence_status`, `filing_errors`, and `evidence_source`.
    Phase 4 populated the previously reserved `financial_metrics` field
    and added `financial_metrics_status`. Phase 5 populated the
    previously reserved `news_items` field (holding raw, deduplicated
    articles) and added `news_evidence`, `news_investigation`,
    `news_status`, `news_errors`, and `news_search_metadata`. Phase 6
    added `critic_assessment`, `critic_status`, and `critic_errors`.
    Phase 7 genuinely populates the previously reserved `retry_count`
    field and adds `max_retries`, `retry_status`, `retry_reason`,
    `selected_action`, `investigation_history`, `last_action_result`,
    `retry_errors`, and `investigation_complete`. Phase 8 genuinely
    populates the previously reserved `final_verdict` field (now a dict
    matching `FinalVerdict`, not the original placeholder's `str`) and
    adds `final_assessment_status`, `final_assessment_errors`, and
    `evidence_catalog`.
    """

    user_query: str
    status: str
    errors: list[str]

    # Reserved for later phases - intentionally left unpopulated here.
    charity_name: Optional[str]
    ein: Optional[str]
    organization: Optional[dict[str, Any]]
    evidence: Optional[dict[str, Any]]
    confidence: Optional[float]

    # Phase 2 - charity identification.
    charity_query: Optional[dict[str, Any]]
    candidates: list[dict[str, Any]]
    selected_organization: Optional[dict[str, Any]]
    identity_status: Optional[str]
    identity_confidence: Optional[str]
    identity_reasons: list[str]

    # Phase 3 - Form 990 filing intelligence.
    filings: list[dict[str, Any]]
    selected_filing: Optional[dict[str, Any]]
    filing_status: Optional[str]
    filing_selection_reason: Optional[str]
    financial_evidence: Optional[dict[str, Any]]
    financial_evidence_status: Optional[str]
    filing_errors: list[str]
    evidence_source: Optional[str]

    # Phase 4 - financial health engine.
    financial_metrics: Optional[dict[str, Any]]
    financial_metrics_status: Optional[str]

    # Phase 5 - recent news & external evidence investigation.
    news_items: list[dict[str, Any]]
    news_evidence: list[dict[str, Any]]
    news_investigation: Optional[dict[str, Any]]
    news_status: Optional[str]
    news_errors: list[str]
    news_search_metadata: Optional[dict[str, Any]]

    # Phase 6 - evidence critic agent.
    critic_assessment: Optional[dict[str, Any]]
    critic_status: Optional[str]
    critic_errors: list[str]

    # Phase 7 - agentic investigation & self-correction loop.
    retry_count: int
    max_retries: int
    retry_status: Optional[str]
    retry_reason: Optional[str]
    selected_action: Optional[dict[str, Any]]
    investigation_history: list[dict[str, Any]]
    last_action_result: Optional[dict[str, Any]]
    retry_errors: list[str]
    investigation_complete: bool

    # Phase 8 - final verdict & explainability.
    final_verdict: Optional[dict[str, Any]]
    final_assessment_status: Optional[str]
    final_assessment_errors: list[str]
    evidence_catalog: list[dict[str, Any]]

    # Phase 11 - controlled MCP tool integration. Populated only when
    # the `verify_source_authenticity` investigation action has run
    # (itself only ever selected when AURA_MCP_ENABLED=true - see
    # app/services/investigation_planner.py). Never populated by any
    # other node; flows into the same evidence catalog every other
    # evidence type uses (app/services/evidence_catalog.py).
    mcp_source_verifications: list[dict[str, Any]]


def _default_provider() -> LLMProvider:
    return AnthropicProvider(get_settings())


def _default_client() -> ProPublicaClient:
    return ProPublicaClient(timeout=get_settings().propublica_timeout)


def _default_news_client() -> NewsSearchClient:
    settings = get_settings()
    api_key = settings.news_api_key.get_secret_value() if settings.news_api_key else None
    return NewsSearchClient(api_key=api_key, timeout=settings.news_timeout)


def _make_intake_node(llm_provider: Optional[LLMProvider]) -> Callable[[AuraState], AuraState]:
    def intake_node(state: AuraState) -> AuraState:
        query = state.get("user_query", "")
        if not query.strip():
            logger.info("Intake: empty query")
            return {**state, "status": "intake_empty_query", "retry_count": state.get("retry_count", 0)}

        try:
            provider = llm_provider or _default_provider()
            parsed = parse_charity_query(query, provider)
        except RuntimeError as exc:
            logger.error("Intake failed: AURA is not configured")
            return {
                **state,
                "status": "intake_error",
                "errors": [*state.get("errors", []), ConfigurationError().user_message],
                "retry_count": state.get("retry_count", 0),
            }
        except AuraError as exc:
            logger.error("Intake failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "intake_error",
                "errors": [*state.get("errors", []), exc.user_message],
                "retry_count": state.get("retry_count", 0),
            }

        logger.info("Intake complete")
        return {
            **state,
            "charity_query": parsed.model_dump(),
            "status": "intake_complete",
            "retry_count": state.get("retry_count", 0),
        }

    return intake_node


def _make_lookup_node(client: Optional[ProPublicaClient]) -> Callable[[AuraState], AuraState]:
    def lookup_node(state: AuraState) -> AuraState:
        query_dict = state.get("charity_query")
        if not query_dict:
            return {**state, "status": "lookup_error", "errors": [*state.get("errors", []), "No structured query available."]}

        query = CharitySearchQuery(**query_dict)

        try:
            pp_client = client or _default_client()
            if query.ein:
                org = pp_client.get_organization(query.ein)
                candidates = [org] if org else []
            elif query.charity_name:
                candidates = pp_client.search_organizations(query.charity_name, state=query.state)
            else:
                candidates = []
        except RuntimeError as exc:
            logger.error("Charity lookup failed: AURA is not configured")
            return {
                **state,
                "status": "lookup_error",
                "errors": [*state.get("errors", []), ConfigurationError().user_message],
            }
        except AuraError as exc:
            logger.error("Charity lookup failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "lookup_error",
                "errors": [*state.get("errors", []), exc.user_message],
            }

        logger.info("Charity lookup: %d candidate(s) found", len(candidates))
        return {
            **state,
            "candidates": [c.model_dump() for c in candidates],
            "status": "lookup_complete",
        }

    return lookup_node


def _resolve_node(state: AuraState) -> AuraState:
    query_dict = state.get("charity_query")
    if not query_dict:
        return {**state, "status": "identity_not_found", "identity_status": "not_found"}

    query = CharitySearchQuery(**query_dict)
    candidates = [OrganizationCandidate(**c) for c in state.get("candidates", [])]

    result = resolve_identity(query, candidates)
    logger.info("Identity resolution: status=%s", result.status)

    return {
        **state,
        "identity_status": result.status,
        "identity_confidence": result.confidence,
        "identity_reasons": result.reasons,
        "selected_organization": result.organization.model_dump() if result.organization else None,
        "candidates": [ic.model_dump() for ic in result.candidates],
        "status": f"identity_{result.status}",
    }


def _make_filing_fetch_node(client: Optional[ProPublicaClient]) -> Callable[[AuraState], AuraState]:
    def filing_fetch_node(state: AuraState) -> AuraState:
        org = state.get("selected_organization")
        ein = org.get("ein") if org else None
        if not ein:
            # Should be unreachable (a "verified" identity always carries a
            # real EIN), but never guess a filing lookup without one.
            logger.error("Filing fetch: no verified EIN available")
            return {
                **state,
                "status": "filing_fetch_error",
                "filing_status": "insufficient_evidence",
                "filing_errors": [*state.get("filing_errors", []), "No verified EIN available."],
            }

        try:
            pp_client = client or _default_client()
            _organization, filings = fetch_filings(ein, pp_client)
        except RuntimeError:
            logger.error("Filing fetch failed: AURA is not configured")
            return {
                **state,
                "status": "filing_fetch_error",
                "filing_errors": [*state.get("filing_errors", []), ConfigurationError().user_message],
            }
        except FilingNotFoundError:
            # A legitimate outcome, not a system failure - let filing_select
            # turn an empty filing list into a "no_filing" status.
            logger.info("Filing fetch: no filings on record for EIN")
            return {**state, "filings": [], "status": "filing_fetch_complete"}
        except AuraError as exc:
            logger.error("Filing fetch failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "filing_fetch_error",
                "filing_errors": [*state.get("filing_errors", []), exc.user_message],
            }

        logger.info("Filing fetch: %d filing(s) retrieved", len(filings))
        return {
            **state,
            "filings": [f.model_dump() for f in filings],
            "status": "filing_fetch_complete",
        }

    return filing_fetch_node


def _filing_select_node(state: AuraState) -> AuraState:
    filings = [FilingRecord(**f) for f in state.get("filings", [])]
    result = select_filing(filings)
    logger.info("Filing selection: status=%s", result.status)

    return {
        **state,
        "filing_status": result.status,
        "filing_selection_reason": result.selection_reason,
        "selected_filing": result.selected_filing.model_dump() if result.selected_filing else None,
        "status": f"filing_{result.status}",
    }


def _filing_parse_node(state: AuraState) -> AuraState:
    selected_filing_dict = state.get("selected_filing")
    if state.get("filing_status") != "selected" or not selected_filing_dict:
        logger.info("Filing parse: no selected filing to parse")
        return {
            **state,
            "financial_evidence": None,
            "financial_evidence_status": "unavailable",
            "evidence_source": None,
            "status": "evidence_unavailable",
        }

    try:
        filing = FilingRecord(**selected_filing_dict)
        evidence = parse_financial_evidence(filing)
    except AuraError as exc:
        logger.error("Filing parse failed: %s", type(exc).__name__)
        return {
            **state,
            "financial_evidence": None,
            "financial_evidence_status": "error",
            "evidence_source": None,
            "filing_errors": [*state.get("filing_errors", []), exc.user_message],
            "status": "evidence_error",
        }

    logger.info("Filing parse: financial evidence ready")
    return {
        **state,
        "financial_evidence": evidence.model_dump(),
        "financial_evidence_status": "available",
        "evidence_source": evidence.source,
        "status": "evidence_ready",
    }


def _financial_health_node(state: AuraState) -> AuraState:
    evidence_dict = state.get("financial_evidence")
    if state.get("financial_evidence_status") != "available" or not evidence_dict:
        logger.info("Financial health: no evidence available to compute metrics from")
        return {
            **state,
            "financial_metrics": None,
            "financial_metrics_status": "unavailable",
            "status": "metrics_unavailable",
        }

    evidence = FinancialEvidence(**evidence_dict)
    filing_dict = state.get("selected_filing")
    filing = FilingRecord(**filing_dict) if filing_dict else None

    result = compute_financial_metrics(evidence, filing)
    logger.info("Financial health: metrics_status=%s", result.metrics_status)

    return {
        **state,
        "financial_metrics": result.model_dump(),
        "financial_metrics_status": result.metrics_status,
        "status": f"metrics_{result.metrics_status}",
    }


def _make_news_node(news_client: Optional[NewsSearchClient]) -> Callable[[AuraState], AuraState]:
    def news_node(state: AuraState) -> AuraState:
        org = state.get("selected_organization") or {}
        org_name = org.get("name")
        if not org_name:
            # Unreachable via normal routing (only verified identities with
            # a real name reach here), but never search for an empty name.
            logger.error("News investigation: no verified organization name available")
            return {
                **state,
                "status": "news_failed",
                "news_status": "failed",
                "news_errors": [*state.get("news_errors", []), "No verified organization name available."],
            }

        try:
            if news_client is not None:
                # Injected (e.g. tests) - never touch application settings.
                client = news_client
                lookback_days = _DEFAULT_NEWS_LOOKBACK_DAYS
            else:
                client = _default_news_client()
                lookback_days = get_settings().news_lookback_days

            result, articles, evidence = investigate_news(
                org_name,
                ein=org.get("ein"),
                city=org.get("city"),
                client=client,
                lookback_days=lookback_days,
            )
        except RuntimeError:
            logger.error("News investigation failed: AURA is not configured")
            return {
                **state,
                "status": "news_failed",
                "news_status": "failed",
                "news_errors": [*state.get("news_errors", []), ConfigurationError().user_message],
            }

        logger.info("News investigation: status=%s", result.status)
        return {
            **state,
            "news_items": [a.model_dump() for a in articles],
            "news_evidence": [e.model_dump() for e in evidence],
            "news_investigation": result.model_dump(),
            "news_status": result.status,
            "news_errors": result.errors,
            "news_search_metadata": {
                "query_used": result.query_used,
                "search_window": result.search_window.model_dump(),
                "provider": result.provider,
            },
            "status": f"news_{result.status}",
        }

    return news_node


def _make_critic_node(llm_provider: Optional[LLMProvider]) -> Callable[[AuraState], AuraState]:
    def critic_node(state: AuraState) -> AuraState:
        packet = build_evidence_packet(
            organization=state.get("selected_organization"),
            selected_filing=state.get("selected_filing"),
            financial_evidence=state.get("financial_evidence"),
            financial_metrics=state.get("financial_metrics"),
            news_investigation=state.get("news_investigation"),
            news_evidence=state.get("news_evidence"),
            source_verifications=state.get("mcp_source_verifications"),
        )

        try:
            provider = llm_provider or _default_provider()
            assessment = assess_evidence(packet, provider)
        except RuntimeError:
            logger.error("Evidence critic failed: AURA is not configured")
            return {
                **state,
                "status": "critic_unavailable",
                "critic_status": "unavailable",
                "critic_assessment": None,
                "critic_errors": [*state.get("critic_errors", []), ConfigurationError().user_message],
            }
        except CriticError as exc:
            logger.error("Evidence critic failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "critic_unavailable",
                "critic_status": "unavailable",
                "critic_assessment": None,
                "critic_errors": [*state.get("critic_errors", []), exc.user_message],
            }
        except AuraError as exc:
            # Covers the reused LLM* errors (auth/timeout/rate limit/connection).
            logger.error("Evidence critic failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "critic_unavailable",
                "critic_status": "unavailable",
                "critic_assessment": None,
                "critic_errors": [*state.get("critic_errors", []), exc.user_message],
            }

        logger.info("Evidence critic: assessment completed")
        return {
            **state,
            "critic_assessment": assessment.model_dump(),
            "critic_status": "completed",
            "status": "critic_completed",
        }

    return critic_node


def _make_retry_decision_node(max_retries: Optional[int]) -> Callable[[AuraState], AuraState]:
    def retry_decision_node(state: AuraState) -> AuraState:
        effective_max_retries = max_retries if max_retries is not None else get_settings().aura_max_investigation_retries
        retry_count = state.get("retry_count", 0)
        history = state.get("investigation_history", [])
        base_updates = {
            "retry_count": retry_count,
            "investigation_history": history,
            "retry_errors": state.get("retry_errors", []),
            "max_retries": effective_max_retries,
        }

        if state.get("critic_status") != "completed":
            logger.info("Retry decision: evidence critic unavailable; stopping safely")
            return {
                **state,
                **base_updates,
                "retry_status": "stopped",
                "retry_reason": "The evidence critic is unavailable, so no further investigation can be safely decided.",
                "investigation_complete": True,
                "status": "investigation_stopped",
            }

        assessment = CriticAssessment(**state["critic_assessment"])

        if assessment.evidence_status == "sufficient":
            logger.info("Retry decision: evidence is sufficient")
            return {
                **state,
                **base_updates,
                "retry_status": "completed",
                "retry_reason": "The evidence critic assessed the evidence as sufficient.",
                "investigation_complete": True,
                "status": "investigation_completed",
            }

        if retry_count >= effective_max_retries:
            logger.info("Retry decision: max retries reached (%d)", effective_max_retries)
            return {
                **state,
                **base_updates,
                "retry_status": "max_retries_reached",
                "retry_reason": f"Reached the maximum of {effective_max_retries} investigation retries.",
                "investigation_complete": True,
                "status": "investigation_max_retries_reached",
            }

        action = select_investigation_action(assessment, dict(state), history)

        if action.action_type == "stop":
            logger.info("Retry decision: no safe action available")
            return {
                **state,
                **base_updates,
                "retry_status": "stopped",
                "retry_reason": action.reason,
                "investigation_complete": True,
                "status": "investigation_stopped",
            }

        logger.info("Retry decision: selected action=%s", action.action_type)
        return {
            **state,
            **base_updates,
            "retry_status": "action_selected",
            "retry_reason": action.reason,
            "selected_action": action.model_dump(),
            "investigation_complete": False,
            "status": "investigation_action_selected",
        }

    return retry_decision_node


def _make_investigation_action_node(
    propublica_client: Optional[ProPublicaClient], news_client: Optional[NewsSearchClient]
) -> Callable[[AuraState], AuraState]:
    def investigation_action_node(state: AuraState) -> AuraState:
        action = InvestigationAction(**state["selected_action"])
        attempt = state.get("retry_count", 0) + 1

        try:
            pp_client = propublica_client or _default_client()
            n_client = news_client or _default_news_client()
            result, updates = execute_action(action, dict(state), attempt, pp_client, n_client)
        except RuntimeError:
            logger.error("Investigation action failed: AURA is not configured")
            return {
                **state,
                "retry_count": attempt,
                "retry_errors": [*state.get("retry_errors", []), ConfigurationError().user_message],
                "status": "investigation_action_failed",
            }
        except AuraError as exc:
            logger.error("Investigation action failed: %s", type(exc).__name__)
            return {
                **state,
                "retry_count": attempt,
                "retry_errors": [*state.get("retry_errors", []), exc.user_message],
                "status": "investigation_action_failed",
            }

        logger.info("Investigation action: attempt=%d status=%s", attempt, result.status)
        return {
            **state,
            **updates,
            "retry_count": attempt,
            "investigation_history": [*state.get("investigation_history", []), result.model_dump()],
            "last_action_result": result.model_dump(),
            "status": f"investigation_action_{result.status}",
        }

    return investigation_action_node


def _make_final_assessment_node(llm_provider: Optional[LLMProvider]) -> Callable[[AuraState], AuraState]:
    def final_assessment_node(state: AuraState) -> AuraState:
        packet = build_final_evidence_packet(dict(state))

        try:
            provider = llm_provider or _default_provider()
            verdict = generate_final_assessment(packet, provider)
        except RuntimeError:
            logger.error("Final assessment failed: AURA is not configured")
            return {
                **state,
                "status": "final_assessment_unavailable",
                "final_assessment_status": "unavailable",
                "final_verdict": None,
                "evidence_catalog": [e.model_dump() for e in packet.evidence_catalog],
                "final_assessment_errors": [*state.get("final_assessment_errors", []), ConfigurationError().user_message],
            }
        except FinalAssessmentError as exc:
            logger.error("Final assessment failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "final_assessment_unavailable",
                "final_assessment_status": "unavailable",
                "final_verdict": None,
                "evidence_catalog": [e.model_dump() for e in packet.evidence_catalog],
                "final_assessment_errors": [*state.get("final_assessment_errors", []), exc.user_message],
            }
        except AuraError as exc:
            # Covers the reused LLM* errors (auth/timeout/rate limit/connection).
            logger.error("Final assessment failed: %s", type(exc).__name__)
            return {
                **state,
                "status": "final_assessment_unavailable",
                "final_assessment_status": "unavailable",
                "final_verdict": None,
                "evidence_catalog": [e.model_dump() for e in packet.evidence_catalog],
                "final_assessment_errors": [*state.get("final_assessment_errors", []), exc.user_message],
            }

        logger.info("Final assessment: completed, verdict=%s", verdict.verdict)
        return {
            **state,
            "final_verdict": verdict.model_dump(),
            "final_assessment_status": "completed",
            "evidence_catalog": [e.model_dump() for e in packet.evidence_catalog],
            "status": "final_assessment_completed",
        }

    return final_assessment_node


def _route_after_intake(state: AuraState) -> str:
    return "lookup" if state.get("status") == "intake_complete" else "end"


def _route_after_lookup(state: AuraState) -> str:
    return "resolve" if state.get("status") == "lookup_complete" else "end"


def _route_after_resolve(state: AuraState) -> str:
    identity_status = state.get("identity_status") or "not_found"
    return "filing_fetch" if identity_status == "verified" else "end"


def _route_after_filing_fetch(state: AuraState) -> str:
    return "end" if state.get("status") == "filing_fetch_error" else "select"


def _route_after_retry_decision(state: AuraState) -> str:
    return "execute" if state.get("retry_status") == "action_selected" else "end"


def build_graph(
    llm_provider: Optional[LLMProvider] = None,
    propublica_client: Optional[ProPublicaClient] = None,
    news_client: Optional[NewsSearchClient] = None,
    max_investigation_retries: Optional[int] = None,
):
    """Construct and compile the Phase 8 LangGraph.

    START -> intake -> charity_lookup -> resolve_identity
                                              |
                              (verified) -----+----- (ambiguous/not_found)
                                    |                        |
                              filing_fetch                  END
                                    |
                              filing_select -> filing_parse -> financial_health
                                                                    |
                                                             news_investigation
                                                                    |
                                                              evidence_critic
                                                                    |
                                                             retry_decision
                                                              /          \
                                                    (action_selected)   (else)
                                                            |              \
                                                  investigation_action  final_assessment
                                                            |              |
                                                     evidence_critic      END
                                                        (loop)

    `llm_provider` / `propublica_client` / `news_client` can be injected
    (e.g. in tests) to avoid depending on real credentials or the network;
    when omitted, the graph lazily builds real ones from application
    settings the first time a node actually runs (never at compile time).
    The identification nodes (Phase 2), the filing nodes (Phase 3), and
    the Phase 7 investigation action node all share the same injected
    `propublica_client`/`news_client`, since they ultimately call the same
    ProPublica/NewsAPI.org clients. `financial_health` (Phase 4) needs
    neither - it is pure arithmetic over already-fetched state.
    `evidence_critic` (Phase 6) and `final_assessment` (Phase 8) both
    reuse `llm_provider`.

    `retry_decision` (Phase 7) makes a purely deterministic Python
    decision from `critic_assessment`'s structured fields - Claude never
    controls graph routing. It loops back to `evidence_critic` only after
    `investigation_action` has executed one allowlisted action; the loop
    is bounded by `max_investigation_retries` (defaults to
    `AURA_MAX_INVESTIGATION_RETRIES`) and by each action type being
    attempted at most once, both of which guarantee termination.
    `final_assessment` (Phase 8) runs exactly once, only after
    `retry_decision` decides the loop is over (sufficient evidence, max
    retries, no safe action, or critic unavailable) - never inside the
    loop itself.
    """
    # Phase 10: every node is wrapped with `traceable_node(name)`, which is
    # a transparent passthrough decorator - it calls the exact same
    # function, with the exact same argument, exactly once, and returns
    # its exact return value. When LangSmith tracing is disabled (the
    # default) or unavailable, this line has zero effect on behavior; see
    # app/observability/tracing.py and PHASE_10_REPORT.md.
    graph = StateGraph(AuraState)
    graph.add_node("intake", traceable_node("intake")(_make_intake_node(llm_provider)))
    graph.add_node("charity_lookup", traceable_node("charity_lookup")(_make_lookup_node(propublica_client)))
    graph.add_node("resolve_identity", traceable_node("resolve_identity")(_resolve_node))
    graph.add_node(
        "filing_fetch", traceable_node("filing_fetch")(_make_filing_fetch_node(propublica_client))
    )
    graph.add_node("filing_select", traceable_node("filing_select")(_filing_select_node))
    graph.add_node("filing_parse", traceable_node("filing_parse")(_filing_parse_node))
    graph.add_node("financial_health", traceable_node("financial_health")(_financial_health_node))
    graph.add_node(
        "news_investigation", traceable_node("news_investigation")(_make_news_node(news_client))
    )
    graph.add_node("evidence_critic", traceable_node("evidence_critic")(_make_critic_node(llm_provider)))
    graph.add_node(
        "retry_decision",
        traceable_node("retry_decision")(_make_retry_decision_node(max_investigation_retries)),
    )
    graph.add_node(
        "investigation_action",
        traceable_node("investigation_action")(
            _make_investigation_action_node(propublica_client, news_client)
        ),
    )
    graph.add_node(
        "final_assessment", traceable_node("final_assessment")(_make_final_assessment_node(llm_provider))
    )

    graph.add_edge(START, "intake")
    graph.add_conditional_edges(
        "intake", _route_after_intake, {"lookup": "charity_lookup", "end": END}
    )
    graph.add_conditional_edges(
        "charity_lookup", _route_after_lookup, {"resolve": "resolve_identity", "end": END}
    )
    graph.add_conditional_edges(
        "resolve_identity",
        _route_after_resolve,
        {"filing_fetch": "filing_fetch", "end": END},
    )
    graph.add_conditional_edges(
        "filing_fetch", _route_after_filing_fetch, {"select": "filing_select", "end": END}
    )
    graph.add_edge("filing_select", "filing_parse")
    graph.add_edge("filing_parse", "financial_health")
    graph.add_edge("financial_health", "news_investigation")
    graph.add_edge("news_investigation", "evidence_critic")
    graph.add_edge("evidence_critic", "retry_decision")
    graph.add_conditional_edges(
        "retry_decision",
        _route_after_retry_decision,
        {"execute": "investigation_action", "end": "final_assessment"},
    )
    graph.add_edge("investigation_action", "evidence_critic")
    graph.add_edge("final_assessment", END)
    return graph.compile()


@lru_cache
def get_graph():
    """Return a cached, compiled instance of the production graph.

    Uses real Anthropic Claude, ProPublica, and NewsAPI.org clients
    (lazily constructed from settings on first node execution).
    """
    return build_graph()
