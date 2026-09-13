"""Tests for the AURA LangGraph workflow:
intake -> charity_lookup -> resolve_identity -> filing_fetch -> filing_select
-> filing_parse -> financial_health -> news_investigation -> evidence_critic.

The Claude provider, ProPublica client, and news client are all injected
fakes - this suite makes no real network or API calls.
"""
import json

from app.agents.graph import build_graph, get_graph
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.schemas.news import NewsArticle

DEFAULT_CRITIC_PAYLOAD = {
    "evidence_status": "needs_more_evidence",
    "confidence": "medium",
    "evidence_completeness": "partial",
    "source_quality": "mixed",
    "freshness_assessment": "moderate",
    "identity_consistency": "strong",
    "conflicting_evidence": [],
    "key_findings": [],
    "evidence_gaps": ["Some financial metrics could not be calculated from available data."],
    "reasoning_summary": "Identity is strongly verified but some evidence is incomplete.",
    "recommended_next_investigation": [],
}

# Deliberately cites no evidence_refs so this fixture is valid regardless
# of which evidence catalog a given test's state actually produces.
DEFAULT_FINAL_VERDICT_PAYLOAD = {
    "verdict": "caution",
    "confidence": "medium",
    "summary": "Evidence collected is incomplete; a stronger conclusion is not yet warranted.",
    "key_reasons": [],
    "positive_indicators": [],
    "concerns": [],
    "limitations": ["Some evidence could not be collected or calculated."],
    "unresolved_questions": [],
    "evidence_coverage": "partial",
    "investigated_sources": [],
    "investigation_attempts": 0,
}


class FakeProvider(LLMProvider):
    """Dispatches on the system prompt: the intake agent, the evidence
    critic, and the Phase 8 final assessment agent all share one
    `llm_provider` slot (as a real AnthropicProvider would), so a fake
    standing in for all three must respond appropriately to each - exactly
    mirroring how one real Claude client legitimately serves all three.
    """

    def __init__(
        self,
        payload: dict,
        critic_payload: dict | None = None,
        final_verdict_payload: dict | None = None,
    ):
        self._payload = payload
        self._critic_payload = critic_payload if critic_payload is not None else DEFAULT_CRITIC_PAYLOAD
        self._final_verdict_payload = (
            final_verdict_payload if final_verdict_payload is not None else DEFAULT_FINAL_VERDICT_PAYLOAD
        )

    def invoke(self, prompt, *, system=None):
        if system and "Final Assessment agent" in system:
            return LLMResponse(text=json.dumps(self._final_verdict_payload), model="fake-model")
        if system and "Evidence Critic" in system:
            return LLMResponse(text=json.dumps(self._critic_payload), model="fake-model")
        return LLMResponse(text=json.dumps(self._payload), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClient:
    def __init__(
        self,
        candidates: list[OrganizationCandidate] | None = None,
        by_ein: OrganizationCandidate | None = None,
        filings: list[FilingRecord] | None = None,
    ):
        self._candidates = candidates or []
        self._by_ein = by_ein
        self._filings = filings if filings is not None else []

    def search_organizations(self, query, *, state=None, page=0):
        return self._candidates

    def get_organization(self, ein):
        return self._by_ein

    def get_organization_filings(self, ein):
        return self._by_ein, self._filings


class FakeNewsClient:
    def __init__(self, articles: list[NewsArticle] | None = None, raise_error: Exception | None = None):
        self._articles = articles if articles is not None else []
        self._raise_error = raise_error

    def search(self, query, *, from_date, to_date, page_size=20):
        if self._raise_error:
            raise self._raise_error
        return self._articles


RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)

USABLE_FILING = FilingRecord(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    tax_period="202306",
    filing_year=2023,
    form_type="990",
    form_type_code=0,
    document_url="https://example.org/filing.pdf",
    available=True,
    freshness_status="recent",
    raw_metadata={
        "totrevenue": 3217077611,
        "totfuncexpns": 2971106889,
        "totassetsend": 4028321133,
        "totliabend": 1008326202,
        "totnetassetend": 3019994931,
        "totcntrbgfts": 919126379,
    },
)

RELEVANT_ARTICLE = NewsArticle(
    title="American National Red Cross accused of financial misconduct",
    description="Former employees say the organization was accused of financial misconduct.",
    publisher="Example News",
    published_at="2026-09-01T00:00:00Z",
    url="https://example.com/article-1",
    retrieved_at="2026-09-13T00:00:00Z",
    search_query='"American National Red Cross"',
)


def test_graph_compiles():
    graph = build_graph()
    assert graph is not None


def test_graph_handles_empty_query():
    graph = build_graph(llm_provider=FakeProvider({}), propublica_client=FakeClient(), news_client=FakeNewsClient())
    result = graph.invoke({"user_query": ""})

    assert result["status"] == "intake_empty_query"
    assert result.get("identity_status") is None


def test_intake_node_produces_structured_query():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider, propublica_client=FakeClient(candidates=[RED_CROSS]), news_client=FakeNewsClient()
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["charity_query"]["charity_name"] == "American National Red Cross"
    assert result["charity_query"]["state"] == "DC"


def test_full_pipeline_verified_route_with_no_filings_and_no_news():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[]),
        news_client=FakeNewsClient(articles=[]),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["identity_status"] == "verified"
    assert result["identity_confidence"] == "HIGH"
    assert result["selected_organization"]["ein"] == "53-0196605"
    # No filings on record -> filing_select correctly reports no_filing,
    # not a fabricated evidence set.
    assert result["filing_status"] == "no_filing"
    assert result["financial_evidence_status"] == "unavailable"
    assert result["financial_evidence"] is None
    # No evidence -> financial_health correctly reports unavailable, not a
    # fabricated metrics set.
    assert result["financial_metrics_status"] == "unavailable"
    assert result["financial_metrics"] is None
    # No relevant articles -> news correctly reports no_results, not "clean".
    assert result["news_status"] == "no_results"
    assert result["news_evidence"] == []
    # Phase 6: the critic still runs and completes even when upstream
    # evidence is sparse - it reports that fact, it doesn't get skipped.
    assert result["critic_status"] == "completed"
    assert result["critic_assessment"]["evidence_status"] == "needs_more_evidence"
    # Phase 7: sparse evidence with no genuinely new evidence available
    # (no filings ever appear, no news ever appears) drives the loop to its
    # hard retry bound rather than looping forever or fabricating evidence.
    assert result["retry_status"] == "max_retries_reached"
    assert result["retry_count"] == result["max_retries"] == 2
    assert result["investigation_complete"] is True
    assert len(result["investigation_history"]) == 2
    assert {h["action_type"] for h in result["investigation_history"]} == {
        "fetch_additional_filing",
        "broaden_news_search",
    }
    assert all(h["status"] == "no_new_evidence" for h in result["investigation_history"])
    # Phase 8: final_assessment runs exactly once, only after the loop ends.
    assert result["status"] == "final_assessment_completed"
    assert result["final_assessment_status"] == "completed"
    assert result["final_verdict"]["verdict"] == "caution"
    assert result["final_verdict"]["investigation_attempts"] == 2


def test_full_pipeline_verified_route_with_usable_filing_and_relevant_news():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[USABLE_FILING]),
        news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["identity_status"] == "verified"
    assert result["filing_status"] == "selected"
    assert result["selected_filing"]["filing_id"] == "53-0196605-202306"
    assert result["financial_evidence_status"] == "available"

    evidence = result["financial_evidence"]
    assert evidence["total_revenue"] == 3217077611
    assert evidence["ein"] == "53-0196605"
    # Fields the source genuinely doesn't report must stay null, not 0.
    assert evidence["program_service_expenses"] is None
    assert "program_service_expenses" in evidence["fields_missing"]

    # Phase 4: some metrics are calculable from the 6 available fields
    # (revenue/expenses/assets/liabilities), others genuinely are not
    # (anything needing program/management/fundraising expenses).
    assert result["financial_metrics_status"] == "partial"
    metrics_by_key = {m["metric"]: m for m in result["financial_metrics"]["metrics"]}
    assert metrics_by_key["revenue_expense_ratio"]["calculation_status"] == "calculated"
    assert metrics_by_key["revenue_expense_ratio"]["value"] > 0
    assert metrics_by_key["program_expense_ratio"]["calculation_status"] == "not_calculable"
    assert metrics_by_key["program_expense_ratio"]["value"] is None
    assert "program_service_expenses" in metrics_by_key["program_expense_ratio"]["calculation_reason"]

    # Phase 5: the relevant article is turned into evidence, allegation
    # language preserved as an allegation - never a confirmed fact.
    assert result["news_status"] == "completed"
    assert len(result["news_evidence"]) == 1
    ev = result["news_evidence"][0]
    assert ev["match_status"] in ("strong_match", "probable_match")
    assert ev["claim_type"] == "financial_misconduct"
    assert ev["evidence_status"] == "reported_allegation"
    assert result["news_investigation"]["provider"] == "NewsAPI.org"

    # Phase 6: the critic runs last and produces a structured assessment.
    assert result["critic_status"] == "completed"
    assessment = result["critic_assessment"]
    assert assessment["evidence_status"] == "needs_more_evidence"
    assert assessment["identity_consistency"] == "strong"
    assert assessment["model"] == "fake-model"
    # Phase 7: identity is strong, financial evidence is available and the
    # filing is recent, and news search already succeeded with a relevant
    # article - no allowlisted action addresses the remaining gap, so the
    # loop stops immediately rather than retrying pointlessly.
    assert result["retry_status"] == "stopped"
    assert result["retry_count"] == 0
    assert result["investigation_complete"] is True
    assert result["investigation_history"] == []
    # Phase 8: final_assessment still runs once even when the loop stopped
    # immediately (zero retries) rather than hitting the retry bound.
    assert result["status"] == "final_assessment_completed"
    assert result["final_assessment_status"] == "completed"
    assert result["final_verdict"]["investigation_attempts"] == 0


def test_news_investigation_failure_is_reported_not_hidden():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    from app.core.errors import NewsAPIConnectionError

    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[]),
        news_client=FakeNewsClient(raise_error=NewsAPIConnectionError()),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["news_status"] == "failed"
    assert result["news_evidence"] == []
    assert result["news_errors"]
    # The critic still runs (evidence is just incomplete, not absent) and
    # reports a normal completed assessment over what evidence does exist.
    assert result["critic_status"] == "completed"
    # Phase 7: a genuinely failed news search (not merely empty) is retried
    # once via search_recent_news; it fails again (same fake client), the
    # loop also tries fetch_additional_filing (still no filings), and then
    # hits the hard retry bound - the failure is reported, never hidden or
    # silently swallowed into a fabricated success.
    assert result["retry_status"] == "max_retries_reached"
    assert result["retry_count"] == result["max_retries"] == 2
    history_by_action = {h["action_type"]: h for h in result["investigation_history"]}
    assert history_by_action["search_recent_news"]["status"] == "failed"
    assert history_by_action["fetch_additional_filing"]["status"] == "no_new_evidence"
    # Phase 8: the final assessment still runs and completes over this
    # incomplete evidence - the earlier failure remains visible in history.
    assert result["status"] == "final_assessment_completed"
    assert result["final_assessment_status"] == "completed"


def test_full_pipeline_ambiguous_route_skips_filing_and_news():
    provider = FakeProvider({"charity_name": "Red Cross", "state": None, "ein": None})
    candidates = [
        OrganizationCandidate(ein="53-0196605", name="American National Red Cross", state="DC"),
        OrganizationCandidate(ein="11-2233445", name="Red Cross of Central Ohio", state="OH"),
        OrganizationCandidate(ein="22-3344556", name="Red Cross Foundation", state="CA"),
    ]
    graph = build_graph(
        llm_provider=provider, propublica_client=FakeClient(candidates=candidates), news_client=FakeNewsClient()
    )

    result = graph.invoke({"user_query": "Check Red Cross"})

    assert result["status"] == "identity_ambiguous"
    assert result["identity_status"] == "ambiguous"
    assert result["selected_organization"] is None
    assert len(result["candidates"]) >= 2
    # Filing, news, and critic must never run for an unverified identity.
    assert result.get("filing_status") is None
    assert result.get("financial_evidence") is None
    assert result.get("news_status") is None
    assert result.get("critic_status") is None


def test_full_pipeline_not_found_route_skips_filing_and_news():
    provider = FakeProvider({"charity_name": "Totally Fictional Charity Name", "state": None, "ein": None})
    graph = build_graph(
        llm_provider=provider, propublica_client=FakeClient(candidates=[]), news_client=FakeNewsClient()
    )

    result = graph.invoke({"user_query": "Check Totally Fictional Charity Name"})

    assert result["status"] == "identity_not_found"
    assert result["identity_status"] == "not_found"
    assert result["selected_organization"] is None
    assert result.get("filing_status") is None
    assert result.get("news_status") is None
    assert result.get("critic_status") is None


def test_ein_query_uses_get_organization_not_search():
    provider = FakeProvider({"charity_name": None, "state": None, "ein": None})
    client = FakeClient(by_ein=RED_CROSS, filings=[USABLE_FILING])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    result = graph.invoke({"user_query": "Check EIN 53-0196605"})

    assert result["identity_status"] == "verified"
    assert result["selected_organization"]["ein"] == "53-0196605"
    assert result["financial_evidence_status"] == "available"


def test_state_preserves_user_query_and_reserved_fields_across_pipeline():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[USABLE_FILING]),
        news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["user_query"] == "Check American Red Cross in DC"
    # Fields still reserved (never used by any phase through Phase 8) must
    # never be fabricated by any node.
    assert result.get("organization") is None
    assert result.get("evidence") is None
    assert result.get("confidence") is None
    # Phase 3 legitimately populates `filings` now (previously reserved/unused).
    assert len(result["filings"]) == 1
    # Phase 4 legitimately populates `financial_metrics` now (previously reserved/unused).
    assert len(result["financial_metrics"]["metrics"]) == 8
    # Phase 5 legitimately populates `news_items` now (previously reserved/unused).
    assert len(result["news_items"]) == 1
    # Phase 6 legitimately populates `critic_assessment` now.
    assert result["critic_assessment"]["evidence_status"] == "needs_more_evidence"
    # Phase 8 legitimately populates `final_verdict` now (previously reserved/unused).
    assert result["final_verdict"]["verdict"] == "caution"


def test_get_graph_is_cached():
    first = get_graph()
    second = get_graph()
    assert first is second
