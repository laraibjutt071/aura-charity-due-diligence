"""LangGraph foundation for AURA.

Phase 1 proved the graph infrastructure compiles and executes. Phase 2
adds the real charity-identification workflow:

    START -> intake -> charity_lookup -> resolve_identity -> END

`intake` converts the user's natural-language request into a structured
CharitySearchQuery via the Claude-backed intake agent. `charity_lookup`
calls the real ProPublica Nonprofit Explorer API. `resolve_identity`
deterministically decides whether the result is verified, ambiguous, or
not_found. Conditional routing after `resolve_identity` is wired per
identity status so later phases can redirect a "verified" charity into a
new node (e.g. filing_fetch) without restructuring the graph.

Phase 3+ (filing retrieval, financial metrics, news search, critic, retry,
verdict) is NOT implemented here.
"""
from functools import lru_cache
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.intake import parse_charity_query
from app.core.config import get_settings
from app.core.errors import AuraError, ConfigurationError
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.provider import LLMProvider
from app.schemas.charity import CharitySearchQuery, OrganizationCandidate
from app.services.identity_resolution import resolve_identity
from app.services.propublica_client import ProPublicaClient

logger = get_logger("agents.graph")


class AuraState(TypedDict, total=False):
    """Evolving state passed between AURA agent nodes.

    Fields from Phase 1 (`charity_name`, `ein`, `organization`, `filings`,
    `financial_metrics`, `news_items`, `evidence`, `confidence`,
    `retry_count`, `final_verdict`) are preserved unchanged and reserved
    for later phases. Phase 2 adds `charity_query`, `candidates`,
    `selected_organization`, `identity_status`, `identity_confidence`,
    `identity_reasons`, and `errors`.
    """

    user_query: str
    status: str
    errors: list[str]

    # Reserved for later phases - intentionally left unpopulated here.
    charity_name: Optional[str]
    ein: Optional[str]
    organization: Optional[dict[str, Any]]
    filings: Optional[list[dict[str, Any]]]
    financial_metrics: Optional[dict[str, Any]]
    news_items: Optional[list[dict[str, Any]]]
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


def _default_provider() -> LLMProvider:
    return AnthropicProvider(get_settings())


def _default_client() -> ProPublicaClient:
    return ProPublicaClient(timeout=get_settings().propublica_timeout)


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


def _route_after_intake(state: AuraState) -> str:
    return "lookup" if state.get("status") == "intake_complete" else "end"


def _route_after_lookup(state: AuraState) -> str:
    return "resolve" if state.get("status") == "lookup_complete" else "end"


def _route_after_resolve(state: AuraState) -> str:
    return state.get("identity_status") or "not_found"


def build_graph(
    llm_provider: Optional[LLMProvider] = None,
    propublica_client: Optional[ProPublicaClient] = None,
):
    """Construct and compile the Phase 2 LangGraph.

    START -> intake -> charity_lookup -> resolve_identity -> END

    `llm_provider` / `propublica_client` can be injected (e.g. in tests) to
    avoid depending on real credentials or the network; when omitted, the
    graph lazily builds real ones from application settings the first time
    a node actually runs (never at compile time).
    """
    graph = StateGraph(AuraState)
    graph.add_node("intake", _make_intake_node(llm_provider))
    graph.add_node("charity_lookup", _make_lookup_node(propublica_client))
    graph.add_node("resolve_identity", _resolve_node)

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
        {"verified": END, "ambiguous": END, "not_found": END},
    )
    return graph.compile()


@lru_cache
def get_graph():
    """Return a cached, compiled instance of the production graph.

    Uses real Anthropic Claude and ProPublica clients (lazily constructed
    from settings on first node execution).
    """
    return build_graph()
