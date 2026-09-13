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

Phase 7+ (agentic retry, final verdict) is NOT implemented here.
"""
from functools import lru_cache
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.intake import parse_charity_query
from app.core.config import get_settings
from app.core.errors import AuraError, ConfigurationError, CriticError, FilingNotFoundError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.provider import LLMProvider
from app.schemas.charity import CharitySearchQuery, OrganizationCandidate
from app.schemas.filing import FilingRecord, FinancialEvidence
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.evidence_critic import assess_evidence, build_evidence_packet
from app.services.identity_resolution import resolve_identity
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
    `evidence`, `confidence`, `retry_count`, `final_verdict`) are
    preserved unchanged and reserved for later phases. Phase 2 added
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
    adds `critic_assessment`, `critic_status`, and `critic_errors`.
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
    retry_count: int
    final_verdict: Optional[str]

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


def _route_after_intake(state: AuraState) -> str:
    return "lookup" if state.get("status") == "intake_complete" else "end"


def _route_after_lookup(state: AuraState) -> str:
    return "resolve" if state.get("status") == "lookup_complete" else "end"


def _route_after_resolve(state: AuraState) -> str:
    identity_status = state.get("identity_status") or "not_found"
    return "filing_fetch" if identity_status == "verified" else "end"


def _route_after_filing_fetch(state: AuraState) -> str:
    return "end" if state.get("status") == "filing_fetch_error" else "select"


def build_graph(
    llm_provider: Optional[LLMProvider] = None,
    propublica_client: Optional[ProPublicaClient] = None,
    news_client: Optional[NewsSearchClient] = None,
):
    """Construct and compile the Phase 6 LangGraph.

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
                                                                   END

    `llm_provider` / `propublica_client` / `news_client` can be injected
    (e.g. in tests) to avoid depending on real credentials or the network;
    when omitted, the graph lazily builds real ones from application
    settings the first time a node actually runs (never at compile time).
    The identification nodes (Phase 2) and the filing nodes (Phase 3)
    share the same injected `propublica_client`, since both ultimately
    call the same ProPublica API. `financial_health` (Phase 4) needs
    neither - it is pure arithmetic over already-fetched state.
    `news_investigation` (Phase 5) only ever runs after a verified
    identity has already produced (or failed to produce) filing/metrics
    data - it never runs for an ambiguous or not-found identity.
    `evidence_critic` (Phase 6) reuses `llm_provider` - the same Claude
    provider `intake` used - since both ultimately call the same
    AnthropicProvider; it always runs after `news_investigation` (no new
    conditional needed, since that branch is already verified-only).
    """
    graph = StateGraph(AuraState)
    graph.add_node("intake", _make_intake_node(llm_provider))
    graph.add_node("charity_lookup", _make_lookup_node(propublica_client))
    graph.add_node("resolve_identity", _resolve_node)
    graph.add_node("filing_fetch", _make_filing_fetch_node(propublica_client))
    graph.add_node("filing_select", _filing_select_node)
    graph.add_node("filing_parse", _filing_parse_node)
    graph.add_node("financial_health", _financial_health_node)
    graph.add_node("news_investigation", _make_news_node(news_client))
    graph.add_node("evidence_critic", _make_critic_node(llm_provider))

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
    graph.add_edge("evidence_critic", END)
    return graph.compile()


@lru_cache
def get_graph():
    """Return a cached, compiled instance of the production graph.

    Uses real Anthropic Claude and ProPublica clients (lazily constructed
    from settings on first node execution).
    """
    return build_graph()
