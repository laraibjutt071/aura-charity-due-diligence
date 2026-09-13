"""Phase 11 refresh-safety proof, extended for MCP (category N).

Re-verifies Phase 9's mandatory rule - a bare Streamlit rerun must never
re-invoke the graph - specifically with `AURA_MCP_ENABLED=true` and a
scenario engineered so the investigation loop actually selects and
executes the `verify_source_authenticity` MCP action. Proves MCP tool
calls are bounded by "Start Investigation" exactly like every other piece
of the investigation, and never fire again on tab switches/expander
toggles/other implicit reruns.

Uses the REAL compiled graph (mirrors
tests/test_observability_tracing.py::test_refresh_safety_holds_with_tracing_enabled),
not the counting-fake-graph used by tests/test_streamlit_refresh_safety.py,
specifically so the real planner/gateway code path is exercised end to end.
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app.agents.graph as graph_module
import app.mcp.gateway as gateway_module
from app.agents.graph import build_graph
from app.core.config import get_settings
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.news import NewsArticle

_APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"

RED_CROSS = {"ein": "53-0196605", "name": "American National Red Cross", "state": "DC", "city": "Washington", "classification": "501(c)(3)"}
USABLE_FILING = {
    "filing_id": "53-0196605-202306", "ein": "53-0196605", "tax_period": "202306", "filing_year": 2023,
    "form_type": "990", "form_type_code": 0, "document_url": "https://example.org/filing.pdf",
    "available": True, "freshness_status": "recent",
    "raw_metadata": {"totrevenue": 100, "totfuncexpns": 90, "totassetsend": 50, "totliabend": 10, "totnetassetend": 40, "totcntrbgfts": 20},
}
INTAKE_PAYLOAD = {"charity_name": "American National Red Cross", "state": "DC", "ein": None}

RELEVANT_ARTICLE = NewsArticle(
    title="American National Red Cross announces new disaster relief program",
    description="A routine announcement.",
    publisher="Example News",
    published_at="2026-09-01T00:00:00Z",
    url="https://example.com/red-cross-announcement",
    retrieved_at="2026-09-13T00:00:00Z",
    search_query='"American National Red Cross"',
)


def _weak_source_critic_payload():
    return {
        "evidence_status": "needs_more_evidence", "confidence": "medium", "evidence_completeness": "partial",
        "source_quality": "weak", "freshness_assessment": "current", "identity_consistency": "strong",
        "conflicting_evidence": [], "key_findings": [], "evidence_gaps": ["Filing document source could not be independently verified."],
        "reasoning_summary": "Source quality is weak.", "recommended_next_investigation": [],
    }


def _sufficient_critic_payload():
    return {
        "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
        "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
        "conflicting_evidence": [], "key_findings": [], "evidence_gaps": [],
        "reasoning_summary": "Sufficient after source verification.", "recommended_next_investigation": [],
    }


def _final_verdict_payload():
    return {
        "verdict": "favorable", "confidence": "medium", "summary": "Test summary.",
        "key_reasons": [], "positive_indicators": [], "concerns": [], "limitations": [],
        "unresolved_questions": [], "evidence_coverage": "partial", "investigated_sources": [],
        "investigation_attempts": 0,
    }


class ScenarioProvider(LLMProvider):
    """Returns a weak-source-quality critic assessment once, then
    sufficient - engineered so the loop selects verify_source_authenticity
    exactly once, then terminates."""

    def __init__(self):
        self.critic_call_count = 0

    def invoke(self, prompt, *, system=None):
        if system and "Final Assessment agent" in system:
            return LLMResponse(text=json.dumps(_final_verdict_payload()), model="fake-model")
        if system and "Evidence Critic" in system:
            self.critic_call_count += 1
            payload = _weak_source_critic_payload() if self.critic_call_count == 1 else _sufficient_critic_payload()
            return LLMResponse(text=json.dumps(payload), model="fake-model")
        return LLMResponse(text=json.dumps(INTAKE_PAYLOAD), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClientPP:
    def search_organizations(self, query, *, state=None, page=0):
        from app.schemas.charity import OrganizationCandidate
        return [OrganizationCandidate(**RED_CROSS)]

    def get_organization(self, ein):
        from app.schemas.charity import OrganizationCandidate
        return OrganizationCandidate(**RED_CROSS)

    def get_organization_filings(self, ein):
        from app.schemas.charity import OrganizationCandidate
        from app.schemas.filing import FilingRecord
        return OrganizationCandidate(**RED_CROSS), [FilingRecord(**USABLE_FILING)]


class FakeNewsClient:
    def search(self, query, *, from_date, to_date, page_size=20):
        return [RELEVANT_ARTICLE]


@pytest.fixture
def mcp_enabled_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_mcp_action_is_actually_selected_in_this_scenario(mcp_enabled_settings):
    """Sanity check the scenario before trusting the refresh-safety
    assertion built on top of it: one real graph.invoke() must select and
    execute verify_source_authenticity exactly once."""
    from langsmith.run_helpers import tracing_context

    provider = ScenarioProvider()
    graph = build_graph(
        llm_provider=provider, propublica_client=FakeClientPP(), news_client=FakeNewsClient(),
        max_investigation_retries=1,
    )
    with tracing_context(enabled=False):
        result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    action_types = [entry["action_type"] for entry in result.get("investigation_history", [])]
    assert "verify_source_authenticity" in action_types
    assert len(result.get("mcp_source_verifications", [])) == 1


def test_refresh_safety_holds_with_mcp_enabled(mcp_enabled_settings, monkeypatch):
    mcp_call_count = {"n": 0}
    real_execute = gateway_module.MCPGateway.execute

    @staticmethod
    def _counting_execute(tool_name, raw_input, settings=None):
        mcp_call_count["n"] += 1
        return real_execute(tool_name, raw_input, settings=settings)

    monkeypatch.setattr(gateway_module.MCPGateway, "execute", _counting_execute)

    provider = ScenarioProvider()
    real_graph = build_graph(
        llm_provider=provider, propublica_client=FakeClientPP(), news_client=FakeNewsClient(),
        max_investigation_retries=1,
    )
    monkeypatch.setattr(graph_module, "get_graph", lambda: real_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("Check American Red Cross in DC")
    at.button(key="aura_start_investigation").click().run(timeout=30)

    assert not at.exception
    assert mcp_call_count["n"] == 1, "the engineered scenario must trigger exactly one MCP tool call"

    for _ in range(3):
        at.run(timeout=30)
        assert not at.exception
        assert mcp_call_count["n"] == 1, "a bare rerun must never re-invoke the MCP gateway"


def test_mcp_never_executes_before_start_investigation_is_clicked(mcp_enabled_settings, monkeypatch):
    mcp_call_count = {"n": 0}
    real_execute = gateway_module.MCPGateway.execute

    @staticmethod
    def _counting_execute(tool_name, raw_input, settings=None):
        mcp_call_count["n"] += 1
        return real_execute(tool_name, raw_input, settings=settings)

    monkeypatch.setattr(gateway_module.MCPGateway, "execute", _counting_execute)

    provider = ScenarioProvider()
    real_graph = build_graph(
        llm_provider=provider, propublica_client=FakeClientPP(), news_client=FakeNewsClient(),
        max_investigation_retries=1,
    )
    monkeypatch.setattr(graph_module, "get_graph", lambda: real_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    for _ in range(3):
        at.run(timeout=30)

    assert mcp_call_count["n"] == 0, "MCP must never execute before an explicit Start Investigation click"
