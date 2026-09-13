"""End-to-end tests for the Phase 7 agentic investigation loop as wired
into the LangGraph graph in app/agents/graph.py.

Unlike tests/test_graph.py's `FakeProvider` (which always returns the
same critic payload), the `SequencedCriticProvider` here returns a
different, pre-scripted critic assessment on each successive call - this
is what actually proves the loop iterates
(evidence_critic -> retry_decision -> investigation_action -> evidence_critic)
and terminates, rather than merely hitting the max-retries bound every
time.
"""
import json

from app.agents.graph import build_graph
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.schemas.news import NewsArticle

INTAKE_PAYLOAD = {"charity_name": "American National Red Cross", "state": "DC", "ein": None}

NEEDS_MORE_EVIDENCE = {
    "evidence_status": "needs_more_evidence", "confidence": "medium", "evidence_completeness": "partial",
    "source_quality": "mixed", "freshness_assessment": "moderate", "identity_consistency": "strong",
    "conflicting_evidence": [], "key_findings": [],
    "evidence_gaps": ["Financial evidence is unavailable."],
    "reasoning_summary": "Financial evidence is missing.", "recommended_next_investigation": ["Fetch a filing."],
}

SUFFICIENT = {
    "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
    "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
    "conflicting_evidence": [], "key_findings": [], "evidence_gaps": [],
    "reasoning_summary": "Evidence is now sufficient.", "recommended_next_investigation": [],
}

# Deliberately cites no evidence_refs so this fixture is valid regardless
# of which evidence catalog a given test's state actually produces.
FINAL_VERDICT_PAYLOAD = {
    "verdict": "favorable", "confidence": "medium",
    "summary": "Within the scope investigated, no significant concerns were found.",
    "key_reasons": [], "positive_indicators": [], "concerns": [],
    "limitations": [], "unresolved_questions": [], "evidence_coverage": "partial",
    "investigated_sources": [], "investigation_attempts": 0,
}


class SequencedCriticProvider(LLMProvider):
    """Returns INTAKE_PAYLOAD for intake calls, walks through a scripted
    list of critic payloads (one per successive critic call - the last
    payload repeats if the loop calls the critic more times than scripted,
    defensive; should not happen given max_retries), and answers the
    Phase 8 final assessment prompt with a fixed, evidence_refs-free
    verdict payload (final assessment behavior itself is covered by
    tests/test_final_assessment.py - this fixture only needs to prove the
    graph reaches and completes that node)."""

    def __init__(self, critic_payloads: list[dict]):
        self._critic_payloads = critic_payloads
        self.critic_call_count = 0
        self.final_assessment_call_count = 0

    def invoke(self, prompt, *, system=None):
        if system and "Final Assessment agent" in system:
            self.final_assessment_call_count += 1
            return LLMResponse(text=json.dumps(FINAL_VERDICT_PAYLOAD), model="fake-model")
        if system and "Evidence Critic" in system:
            index = min(self.critic_call_count, len(self._critic_payloads) - 1)
            payload = self._critic_payloads[index]
            self.critic_call_count += 1
            return LLMResponse(text=json.dumps(payload), model="fake-model")
        return LLMResponse(text=json.dumps(INTAKE_PAYLOAD), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClient:
    def __init__(self, candidates=None, filings_by_call=None):
        self._candidates = candidates or []
        # filings_by_call: list of filing-lists returned on successive
        # get_organization_filings calls (1st call = initial fetch, 2nd
        # call = the retry's fetch_additional_filing, ...).
        self._filings_by_call = filings_by_call or [[]]
        self._call_index = 0
        self._org = candidates[0] if candidates else None

    def search_organizations(self, query, *, state=None, page=0):
        return self._candidates

    def get_organization(self, ein):
        return self._org

    def get_organization_filings(self, ein):
        index = min(self._call_index, len(self._filings_by_call) - 1)
        filings = self._filings_by_call[index]
        self._call_index += 1
        return self._org, filings


class FakeNewsClient:
    def __init__(self, articles=None):
        self._articles = articles if articles is not None else []

    def search(self, query, *, from_date, to_date, page_size=20):
        return self._articles


RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)

USABLE_FILING = FilingRecord(
    filing_id="53-0196605-202306", ein="53-0196605", tax_period="202306", filing_year=2023,
    form_type="990", available=True, freshness_status="recent",
    raw_metadata={"totrevenue": 100, "totfuncexpns": 90},
)


def test_loop_iterates_once_and_terminates_on_sufficient_evidence():
    """No filing initially (triggers a retry) -> fetch_additional_filing
    finds a usable filing -> the critic (scripted) then reports
    sufficient -> the loop stops. Proves the loop genuinely iterates and
    terminates on newly-sufficient evidence, not just on the retry bound.
    """
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE, SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[], [USABLE_FILING]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["retry_status"] == "completed"
    assert result["retry_count"] == 1
    assert len(result["investigation_history"]) == 1
    assert result["investigation_history"][0]["action_type"] == "fetch_additional_filing"
    assert result["investigation_history"][0]["status"] == "executed"
    # Exactly one critic call per loop iteration: 1 initial + 1 retry = 2.
    assert provider.critic_call_count == 2
    # Newly-found evidence is reflected in state, not fabricated.
    assert result["financial_evidence_status"] == "available"
    assert result["selected_filing"]["filing_id"] == USABLE_FILING.filing_id
    # Phase 8: final_assessment runs exactly once, after the loop ends.
    assert result["status"] == "final_assessment_completed"
    assert provider.final_assessment_call_count == 1
    assert result["final_verdict"]["investigation_attempts"] == 1


def test_loop_never_repeats_the_same_action_type():
    """No filing ever appears and news is always empty - the loop must
    try fetch_additional_filing once, then broaden_news_search once
    (never fetch_additional_filing again), then stop at the retry bound
    without looping forever.
    """
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    action_types = [h["action_type"] for h in result["investigation_history"]]
    assert len(action_types) == len(set(action_types)), "an action type repeated"
    assert result["retry_status"] == "max_retries_reached"
    assert result["status"] == "final_assessment_completed"


def test_verified_organization_ein_never_changes_across_the_loop():
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["selected_organization"]["ein"] == "53-0196605"


def test_max_retries_is_configurable_via_build_graph_parameter():
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[]])
    graph = build_graph(
        llm_provider=provider, propublica_client=client, news_client=FakeNewsClient(), max_investigation_retries=1
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["max_retries"] == 1
    assert result["retry_count"] == 1
    assert result["retry_status"] == "max_retries_reached"
    assert result["status"] == "final_assessment_completed"


def test_state_from_earlier_phases_is_preserved_through_the_loop():
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE, SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[], [USABLE_FILING]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["user_query"] == "Check American Red Cross in DC"
    assert result["identity_status"] == "verified"
    assert result["identity_confidence"] == "HIGH"
    # Phase 8 legitimately populates `final_verdict` now; `evidence` and
    # `confidence` remain reserved and must still never be fabricated.
    assert result["final_verdict"]["verdict"] == "favorable"
    assert result.get("evidence") is None
    assert result.get("confidence") is None


def test_no_donation_or_risk_language_anywhere_in_investigation_state():
    provider = SequencedCriticProvider([NEEDS_MORE_EVIDENCE, SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[], [USABLE_FILING]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    serialized = json.dumps(result, default=str).lower()
    for forbidden in ("safe to donate", "do not donate", "risk score", "donation recommendation"):
        assert forbidden not in serialized


# --- Phase 11: full MCP end-to-end integration ---
#
# planner selects verify_source_authenticity -> gateway executes the
# real local MCP server via the real in-memory transport -> evidence is
# recorded in state -> the Critic re-assesses including that evidence ->
# the loop terminates -> final assessment proceeds normally. This is the
# one test proving the entire Phase 11 chain end to end, not just each
# link in isolation.

WEAK_SOURCE_QUALITY = {
    "evidence_status": "needs_more_evidence", "confidence": "medium", "evidence_completeness": "partial",
    "source_quality": "weak", "freshness_assessment": "current", "identity_consistency": "strong",
    "conflicting_evidence": [], "key_findings": [],
    "evidence_gaps": ["The filing document's source could not be independently verified."],
    "reasoning_summary": "Source quality is weak.", "recommended_next_investigation": [],
}

USABLE_FILING_PROPUBLICA = FilingRecord(
    filing_id="53-0196605-202306", ein="53-0196605", tax_period="202306", filing_year=2023,
    form_type="990", available=True, freshness_status="recent",
    document_url="https://projects.propublica.org/nonprofits/download-filing?ein=530196605",
    raw_metadata={"totrevenue": 100, "totfuncexpns": 90},
)

# A relevant article (org name in title -> strong_match) so news_status
# is "completed", not "no_results" - otherwise the higher-priority
# broaden_news_search candidate would fire instead of the MCP action
# this test is specifically exercising.
RELEVANT_ARTICLE = NewsArticle(
    title="American National Red Cross announces new disaster relief program",
    description="A routine announcement.",
    publisher="Example News",
    published_at="2026-09-01T00:00:00Z",
    url="https://example.com/red-cross-announcement",
    retrieved_at="2026-09-13T00:00:00Z",
    search_query='"American National Red Cross"',
)


def test_mcp_source_verification_flows_through_the_full_loop(monkeypatch):
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        provider = SequencedCriticProvider([WEAK_SOURCE_QUALITY, SUFFICIENT])
        client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING_PROPUBLICA]])
        graph = build_graph(
            llm_provider=provider, propublica_client=client, news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
            max_investigation_retries=1,
        )

        result = graph.invoke({"user_query": "Check American Red Cross in DC"})

        # 1. The planner selected the MCP-backed action.
        action_types = [h["action_type"] for h in result["investigation_history"]]
        assert action_types == ["verify_source_authenticity"]
        assert result["investigation_history"][0]["status"] == "executed"

        # 2. The gateway actually ran and recorded evidence in state.
        verifications = result["mcp_source_verifications"]
        assert len(verifications) == 1
        assert verifications[0]["allowed"] is True
        assert verifications[0]["domain"] == "projects.propublica.org"

        # 3. That evidence reached the evidence catalog under its own
        # deterministic MCP-00N id, alongside every other evidence type.
        catalog_ids = {e["evidence_id"] for e in result["evidence_catalog"]}
        assert "MCP-001" in catalog_ids

        # 4. The Critic (not MCP) re-assessed and legitimately declared
        # the evidence sufficient - the loop terminated on that basis.
        assert provider.critic_call_count == 2
        assert result["retry_status"] == "completed"
        assert result["critic_assessment"]["evidence_status"] == "sufficient"

        # 5. Final assessment proceeded normally afterward, exactly once.
        assert result["status"] == "final_assessment_completed"
        assert provider.final_assessment_call_count == 1
        assert result["final_verdict"]["verdict"] == "favorable"
    finally:
        get_settings.cache_clear()


def test_mcp_action_never_selected_when_mcp_disabled(monkeypatch):
    """Same weak-source-quality scenario, but with MCP left disabled
    (the default) - the planner must fall through to `stop` rather than
    selecting an action that would just be blocked, since Phase 11 is
    fully optional and must not waste a bounded retry attempt."""
    monkeypatch.delenv("AURA_MCP_ENABLED", raising=False)
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        provider = SequencedCriticProvider([WEAK_SOURCE_QUALITY])
        client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING_PROPUBLICA]])
        graph = build_graph(
            llm_provider=provider, propublica_client=client, news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
            max_investigation_retries=1,
        )

        result = graph.invoke({"user_query": "Check American Red Cross in DC"})

        action_types = [h["action_type"] for h in result["investigation_history"]]
        assert "verify_source_authenticity" not in action_types
        assert result.get("mcp_source_verifications", []) == []
        assert result["status"] == "final_assessment_completed"
    finally:
        get_settings.cache_clear()
