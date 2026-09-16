"""Phase 13 comprehensive refresh-safety proof (category R), covering
the exact scenario the Phase 13 spec's section 31 describes end to end,
against the REAL compiled graph (mirrors
tests/test_mcp_refresh_safety.py's pattern) with only the LLM/
ProPublica/NewsAPI.org clients faked.

Scenario: open the app, start one investigation, let it complete, then
exercise every new Phase 13 surface (prompt search, category filter,
tab switching, bare reruns standing in for "scrolling" - Streamlit has
no server-side scroll event at all, so a bare rerun is the strictest
available proxy for it) and confirm NONE of it re-invokes the graph,
calls Claude again, or produces a second investigation.
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app.agents.graph import build_graph
from app.core.config import get_settings
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord

_APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"

RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)
USABLE_FILING = FilingRecord(
    filing_id="53-0196605-202306", ein="53-0196605", tax_period="202306", filing_year=2023,
    form_type="990", available=True, freshness_status="recent",
    raw_metadata={"totrevenue": 100, "totfuncexpns": 90},
)

SUFFICIENT = {
    "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
    "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
    "conflicting_evidence": [], "key_findings": [], "evidence_gaps": [],
    "reasoning_summary": "Evidence is sufficient.", "recommended_next_investigation": [],
}
FINAL_VERDICT_PAYLOAD = {
    "verdict": "favorable", "confidence": "medium", "summary": "No significant concerns found.",
    "key_reasons": [], "positive_indicators": [], "concerns": [], "limitations": [],
    "unresolved_questions": [], "evidence_coverage": "partial", "investigated_sources": [],
    "investigation_attempts": 0,
}
INTAKE_PAYLOAD = {"charity_name": "American National Red Cross", "state": "DC", "ein": None}


class CountingProvider(LLMProvider):
    def __init__(self):
        self.call_count = 0

    def invoke(self, prompt, *, system=None):
        self.call_count += 1
        if system and "Final Assessment agent" in system:
            return LLMResponse(text=json.dumps(FINAL_VERDICT_PAYLOAD), model="fake-model")
        if system and "Evidence Critic" in system:
            return LLMResponse(text=json.dumps(SUFFICIENT), model="fake-model")
        return LLMResponse(text=json.dumps(INTAKE_PAYLOAD), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClientPP:
    def search_organizations(self, query, *, state=None, page=0):
        return [RED_CROSS]

    def get_organization(self, ein):
        return RED_CROSS

    def get_organization_filings(self, ein):
        return RED_CROSS, [USABLE_FILING]


class FakeNewsClient:
    def search(self, query, *, from_date, to_date, page_size=20):
        return []


@pytest.fixture
def anthropic_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_full_premium_ui_scenario_never_re_invokes_the_graph(anthropic_key, monkeypatch):
    import app.agents.graph as graph_module

    provider = CountingProvider()
    real_graph = build_graph(llm_provider=provider, propublica_client=FakeClientPP(), news_client=FakeNewsClient())
    monkeypatch.setattr(graph_module, "get_graph", lambda: real_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    assert not at.exception

    # STEP 1-2: use a prompt library template, then finish typing a real charity name.
    at.button(key="aura_use_prompt_pre-donation-checklist").click().run(timeout=30)
    populated = at.text_input(key="aura_compose_box").value
    at.text_input(key="aura_compose_box").set_value(
        populated.replace("[charity name]", "American Red Cross")
    ).run(timeout=30)

    # STEP 3: start exactly one real investigation (the composer's Send button).
    at.button(key="aura_send_staged").click().run(timeout=30)
    assert not at.exception
    # intake + evidence critic + final assessment = 3 real LLM calls for
    # exactly one investigation - what matters for this test is that
    # this number never grows again after this point, not its exact value.
    assert provider.call_count == 3
    initial_call_count = provider.call_count

    # STEP 4: bare reruns simulating the user browsing every result tab -
    # AppTest has no way to drive Streamlit's purely client-side tab
    # switching itself (tab state never reaches the Python backend), so
    # a plain rerun is the correct proxy here, same as STEP 6 below.
    for _ in range(3):
        at.run(timeout=30)

    # STEP 5: exercise the prompt library again post-investigation
    # (search + category filter) - a real user might do this while
    # deciding whether to investigate a second charity.
    at.text_input(key="aura_prompt_search").set_value("governance").run(timeout=30)
    at.selectbox(key="aura_prompt_category").select("Financial Analysis").run(timeout=30)
    at.selectbox(key="aura_prompt_category").select("All").run(timeout=30)

    # STEP 6: bare reruns - the strictest available proxy for "the user
    # scrolled" or "did nothing," since Streamlit has no server-side
    # scroll event of its own to test against.
    for _ in range(5):
        at.run(timeout=30)

    assert not at.exception
    assert provider.call_count == initial_call_count, "no new LLM call after the first investigation completed"
    assert (
        at.session_state["chat_history"][-1]["state"]["final_verdict"]["verdict"] == "favorable"
    ), "the original result must remain exactly as produced, never regenerated"


def test_scroll_proxy_reruns_alone_never_invoke_the_graph_even_before_any_investigation(anthropic_key, monkeypatch):
    import app.agents.graph as graph_module

    class ExplodingGraph:
        def stream(self, *args, **kwargs):
            raise AssertionError("the graph must never be invoked by a bare rerun with no investigation started")

    monkeypatch.setattr(graph_module, "get_graph", lambda: ExplodingGraph())

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    for _ in range(5):
        at.run(timeout=30)
    assert not at.exception
