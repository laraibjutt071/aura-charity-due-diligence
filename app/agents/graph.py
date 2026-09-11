"""LangGraph foundation for AURA.

Phase 1 proves the graph infrastructure compiles and executes correctly.
It does NOT implement the real charity due-diligence workflow - that is
Phase 2 onward. The typed state below is shaped so later phases can add
nodes (charity lookup, filing fetch, financial calculator, news search,
critic, evidence check, retry, verification, verdict) without changing
the state contract.
"""
from functools import lru_cache
from typing import Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph


class AuraState(TypedDict, total=False):
    """Evolving state passed between AURA agent nodes.

    Only `user_query` and `status` are populated in Phase 1. The remaining
    fields are reserved for future phases and intentionally left unused
    here - no fake/placeholder charity data is ever written into them.
    """

    user_query: str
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
    status: str


def _intake_node(state: AuraState) -> AuraState:
    """Minimal placeholder node: validates the graph runs end to end."""
    query = state.get("user_query", "")
    return {
        **state,
        "status": "intake_complete" if query else "intake_empty_query",
        "retry_count": state.get("retry_count", 0),
    }


def build_graph():
    """Construct and compile the Phase 1 LangGraph foundation.

    START -> intake -> END

    Future phases will insert charity_lookup, filing_fetch,
    financial_calculator, news_search, critic, evidence_check, retry,
    verification, and final_verdict nodes between intake and END.
    """
    graph = StateGraph(AuraState)
    graph.add_node("intake", _intake_node)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", END)
    return graph.compile()


@lru_cache
def get_graph():
    """Return a cached, compiled instance of the Phase 1 graph."""
    return build_graph()
