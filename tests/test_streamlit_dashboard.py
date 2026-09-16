"""End-to-end tests for the Phase 9 Streamlit investigation dashboard.

Uses `streamlit.testing.v1.AppTest` to drive the REAL `ui/streamlit_app.py`
script - including its real widget interactions and reruns - against the
REAL, compiled LangGraph (`app.agents.graph.build_graph()`), with only the
LLM/ProPublica/NewsAPI.org clients faked (exactly the same fakes
tests/test_investigation_loop.py already uses). This means every
scenario below exercises genuine node logic (identity resolution, filing
selection, financial metrics, news classification, the Critic, the
Phase 7 retry loop, and the Phase 8 final assessment) - Phase 9 adds no
second graph, no second Claude call, and no UI-layer business logic of
its own to duplicate any of this.

`app.agents.graph.get_graph` is monkeypatched to return this
fake-backed real graph so `ui/streamlit_app.py`'s own `from
app.agents.graph import get_graph` picks it up on each script rerun
(verified directly in this session before writing these tests).
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

_APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"

import app.agents.graph as graph_module
from app.agents.graph import build_graph
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse

INTAKE_PAYLOAD = {"charity_name": "American National Red Cross", "state": "DC", "ein": None}

RED_CROSS = {
    "ein": "53-0196605", "name": "American National Red Cross", "state": "DC",
    "city": "Washington", "classification": "501(c)(3)",
}

USABLE_FILING = {
    "filing_id": "53-0196605-202306", "ein": "53-0196605", "tax_period": "202306",
    "filing_year": 2023, "form_type": "990", "form_type_code": 0,
    "document_url": "https://example.org/filing.pdf", "available": True,
    "freshness_status": "recent",
    "raw_metadata": {
        "totrevenue": 3217077611, "totfuncexpns": 2971106889,
        "totassetsend": 4028321133, "totliabend": 1008326202,
        "totnetassetend": 3019994931, "totcntrbgfts": 919126379,
    },
}

ALLEGATION_ARTICLE = {
    "title": "American National Red Cross accused of financial misconduct",
    "description": "Former employees say the organization was accused of financial misconduct.",
    "publisher": "Example News", "published_at": "2026-08-01T00:00:00Z",
    "url": "https://example.com/allegation-article", "retrieved_at": "2026-09-13T00:00:00Z",
    "search_query": '"American National Red Cross"',
}


def _critic_payload(evidence_status: str) -> dict:
    return {
        "evidence_status": evidence_status, "confidence": "medium", "evidence_completeness": "partial",
        "source_quality": "mixed", "freshness_assessment": "moderate", "identity_consistency": "strong",
        "conflicting_evidence": [], "key_findings": [], "evidence_gaps": [],
        "reasoning_summary": "Test critic reasoning.", "recommended_next_investigation": [],
    }


def _final_verdict_payload(verdict: str, has_filing: bool = True, has_news: bool = False) -> dict:
    key_reasons = [{"text": "Identity was strongly verified.", "evidence_refs": ["ORG-001"]}]
    if has_filing:
        key_reasons.append({"text": "Financial metrics were partially calculable.", "evidence_refs": ["FIN-001"]})
    return {
        "verdict": verdict, "confidence": "medium",
        "summary": "Based on the evidence AURA reviewed, this is the test assessment.",
        "key_reasons": key_reasons,
        "positive_indicators": [{"text": "Identity was strongly verified.", "evidence_refs": ["ORG-001"]}],
        "concerns": [{"text": "A financial misconduct allegation was reported.", "evidence_refs": ["NEWS-001"]}]
        if has_news and verdict in ("caution", "significant_concerns") else [],
        "limitations": ["News coverage is limited to one controlled search window."],
        "unresolved_questions": ["Whether the allegation was ever formally investigated is not established by the supplied evidence."],
        "evidence_coverage": "partial", "investigated_sources": [], "investigation_attempts": 0,
    }


class ScenarioProvider(LLMProvider):
    """Dispatches on system prompt content, exactly like
    tests/test_investigation_loop.py's SequencedCriticProvider, extended
    to also control the final verdict payload and (optionally) the
    intake extraction result."""

    def __init__(
        self, critic_payload: dict, final_verdict_payload: dict, intake_payload: dict | None = None,
        critic_error: Exception | None = None,
    ):
        self._critic_payload = critic_payload
        self._final_verdict_payload = final_verdict_payload
        self._intake_payload = intake_payload if intake_payload is not None else INTAKE_PAYLOAD
        self._critic_error = critic_error

    def invoke(self, prompt, *, system=None):
        if system and "Final Assessment agent" in system:
            return LLMResponse(text=json.dumps(self._final_verdict_payload), model="fake-model")
        if system and "Evidence Critic" in system:
            if self._critic_error:
                raise self._critic_error
            return LLMResponse(text=json.dumps(self._critic_payload), model="fake-model")
        return LLMResponse(text=json.dumps(self._intake_payload), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClient:
    def __init__(self, candidates=None, by_ein=None, filings=None):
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
    def __init__(self, articles=None, raise_error=None):
        self._articles = articles if articles is not None else []
        self._raise_error = raise_error

    def search(self, query, *, from_date, to_date, page_size=20):
        if self._raise_error:
            raise self._raise_error
        return self._articles


def _org_candidate(d):
    from app.schemas.charity import OrganizationCandidate
    return OrganizationCandidate(**d)


def _filing_record(d):
    from app.schemas.filing import FilingRecord
    return FilingRecord(**d)


def _news_article(d):
    from app.schemas.news import NewsArticle
    return NewsArticle(**d)


def _patch_real_graph_with_fakes(
    monkeypatch, *, candidates=None, by_ein=None, filings=None, articles=None,
    news_error=None, critic_evidence_status="sufficient", final_verdict="favorable",
    max_retries=0, intake_payload=None, critic_error=None, confidence="medium",
):
    payload = _final_verdict_payload(final_verdict, has_filing=bool(filings), has_news=bool(articles))
    payload["confidence"] = confidence
    provider = ScenarioProvider(
        _critic_payload(critic_evidence_status), payload,
        intake_payload=intake_payload, critic_error=critic_error,
    )
    pp_client = FakeClient(
        candidates=[_org_candidate(c) for c in (candidates or [])],
        by_ein=_org_candidate(by_ein) if by_ein else None,
        filings=[_filing_record(f) for f in (filings or [])],
    )
    news_client = FakeNewsClient(
        articles=[_news_article(a) for a in (articles or [])], raise_error=news_error
    )
    real_graph = build_graph(
        llm_provider=provider, propublica_client=pp_client, news_client=news_client,
        max_investigation_retries=max_retries,
    )
    monkeypatch.setattr(graph_module, "get_graph", lambda: real_graph)
    return provider


def _start_investigation(query: str = "Check American Red Cross in DC") -> AppTest:
    # Some tests in this file call this helper more than once to compare
    # two scenarios as if each were a brand new session - clear any
    # persisted chat history first (ui/chat_persistence.py) so the
    # second AppTest instance doesn't load the first call's saved turn
    # and shift tab indices out from under the assertions below.
    from ui.chat_persistence import clear_chat_history
    clear_chat_history()

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=60)
    at.chat_input(key="aura_query_input").set_value(query).run(timeout=60)
    return at


def _all_markdown_text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown).lower()


@pytest.fixture(autouse=True)
def _anthropic_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    from app.core.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# --- A. Dashboard rendering ---

def test_dashboard_renders_verified_organization_with_full_evidence(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
        critic_evidence_status="sufficient", final_verdict="favorable",
    )
    at = _start_investigation()

    assert not at.exception
    assert len(at.tabs) == 8
    text = _all_markdown_text(at)
    assert "american national red cross" in text


def test_dashboard_renders_ambiguous_organization(monkeypatch):
    candidates = [
        {"ein": "53-0196605", "name": "American National Red Cross", "state": "DC"},
        {"ein": "11-2233445", "name": "Red Cross of Central Ohio", "state": "OH"},
        {"ein": "22-3344556", "name": "Red Cross Foundation", "state": "CA"},
    ]
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=candidates, intake_payload={"charity_name": "Red Cross", "state": None, "ein": None}
    )
    at = _start_investigation(query="Check Red Cross")

    assert not at.exception
    text = _all_markdown_text(at)
    assert "multiple possible matches" in text
    assert len(at.tabs) == 0


def test_dashboard_renders_not_found(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[])
    at = _start_investigation(query="Totally Fictional Charity")

    assert not at.exception
    text = _all_markdown_text(at)
    assert "no matching organization" in text


def test_dashboard_renders_favorable_verdict(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], final_verdict="favorable")
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert "favorable" in text


def test_dashboard_renders_caution_verdict(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
        final_verdict="caution",
    )
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert "caution" in text


def test_dashboard_renders_significant_concerns_verdict(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
        final_verdict="significant_concerns",
    )
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert "significant concerns" in text


def test_dashboard_renders_insufficient_evidence_verdict(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[], critic_evidence_status="insufficient_evidence",
        final_verdict="insufficient_evidence",
    )
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert "insufficient evidence" in text


# --- C. Evidence catalog ---

def test_evidence_catalog_tab_shows_known_evidence_ids(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
    )
    at = _start_investigation()
    catalog_text = _all_markdown_text(at.tabs[6])
    assert "org-001" in catalog_text
    assert "filing-001" in catalog_text
    assert "news-001" in catalog_text


def test_evidence_catalog_never_shows_an_unknown_id(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[])
    at = _start_investigation()
    catalog_text = _all_markdown_text(at.tabs[6])
    # No filings/news exist in this scenario - their IDs must never appear.
    assert "filing-001" not in catalog_text
    assert "news-001" not in catalog_text


def test_evidence_catalog_handles_missing_evidence_safely(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[])
    at = _start_investigation()
    assert not at.exception


# --- D. Verdict content ---

def test_verdict_tab_shows_confidence_and_reasons(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], final_verdict="caution",
        articles=[ALLEGATION_ARTICLE],
    )
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert "confidence" in text
    assert "key reasons" in text or "financial metrics" in text
    assert "limitations" in text
    assert "unresolved questions" in text


# --- F. No numeric score ---

def test_dashboard_never_shows_numeric_trust_or_risk_score(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
        final_verdict="caution",
    )
    at = _start_investigation()
    text = _all_markdown_text(at)
    for forbidden in ("risk score", "trust score", "safety score", "charity score", "/ 100", "out of 100"):
        assert forbidden not in text


# --- G. Allegation safety ---

def test_allegation_is_not_rendered_as_proven_misconduct(monkeypatch):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[ALLEGATION_ARTICLE],
        final_verdict="caution",
    )
    at = _start_investigation()
    news_text = _all_markdown_text(at.tabs[3])
    assert "reported allegation" in news_text
    assert "confirmed misconduct" not in news_text
    assert "proven misconduct" not in news_text


# --- H. Not calculable ---

def test_not_calculable_metric_renders_as_text_not_zero(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING])
    at = _start_investigation()
    financial_text = _all_markdown_text(at.tabs[2])
    assert "not calculable" in financial_text


# --- I. No results vs. search failure ---

def test_no_results_and_search_failure_render_distinct_messages(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], articles=[])
    at_no_results = _start_investigation()
    no_results_text = _all_markdown_text(at_no_results.tabs[3])
    assert "no relevant recent news" in no_results_text

    from app.core.errors import NewsAPIConnectionError
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], news_error=NewsAPIConnectionError(),
    )
    at_failed = _start_investigation()
    failed_text = _all_markdown_text(at_failed.tabs[3])
    assert "unavailable" in failed_text
    assert "no relevant recent news" not in failed_text


# --- J. Security ---

def test_dashboard_never_leaks_api_key(monkeypatch):
    _patch_real_graph_with_fakes(monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING])
    at = _start_investigation()
    full_text = " ".join(m.value for m in at.markdown)
    assert "sk-ant-test-key" not in full_text


def test_dashboard_source_never_contains_hardcoded_secrets():
    import re
    from pathlib import Path

    ui_dir = Path(__file__).resolve().parent.parent / "ui"
    pattern = re.compile(r"sk-ant-[a-zA-Z0-9]|api[_-]?key\s*=\s*['\"]|Authorization:|Bearer [a-zA-Z0-9]", re.IGNORECASE)
    for py_file in ui_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert not pattern.search(content), f"possible secret pattern in {py_file}"


# --- K. Graph integration (no extra node introduced) ---

def test_graph_still_has_exactly_the_phase_8_node_set(monkeypatch):
    provider = ScenarioProvider(_critic_payload("sufficient"), _final_verdict_payload("favorable"))
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(), news_client=FakeNewsClient())
    nodes = set(graph.get_graph().nodes.keys())
    assert nodes == {
        "__start__", "intake", "charity_lookup", "resolve_identity", "filing_fetch",
        "filing_select", "filing_parse", "financial_health", "news_investigation",
        "evidence_critic", "retry_decision", "investigation_action", "final_assessment", "__end__",
    }


def test_final_verdict_reaches_dashboard_unchanged_from_graph_state(monkeypatch):
    """Phase 7 terminal state -> Phase 8 final_verdict -> Phase 9 rendering,
    with no intermediate transformation of the verdict category itself."""
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], final_verdict="significant_concerns",
        articles=[ALLEGATION_ARTICLE],
    )
    at = _start_investigation()
    assert at.session_state["chat_history"][-1]["state"]["final_verdict"]["verdict"] == "significant_concerns"
    assert "significant concerns" in _all_markdown_text(at.tabs[7])


# --- D (continued). Confidence levels ---

@pytest.mark.parametrize("confidence", ["high", "medium", "low"])
def test_verdict_tab_shows_each_confidence_level(monkeypatch, confidence):
    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], confidence=confidence,
    )
    at = _start_investigation()
    text = _all_markdown_text(at.tabs[7])
    assert confidence in text


# --- B. Unavailable state ---

def test_dashboard_shows_final_assessment_unavailable_when_critic_fails(monkeypatch):
    from app.core.errors import LLMAuthenticationError

    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], critic_error=LLMAuthenticationError(),
    )
    at = _start_investigation()

    assert not at.exception
    verdict_text = _all_markdown_text(at.tabs[7])
    assert "unavailable" in verdict_text
    result = at.session_state["chat_history"][-1]["state"]
    assert result["critic_status"] == "unavailable"
    # The Phase 8 safety rule: Claude is never asked for a final verdict
    # when the critic never completed - it still resolves deterministically.
    assert result["final_assessment_status"] == "completed"
    assert result["final_verdict"]["verdict"] == "insufficient_evidence"


def test_investigation_status_panel_reflects_critic_unavailable(monkeypatch):
    from app.core.errors import LLMAuthenticationError

    _patch_real_graph_with_fakes(
        monkeypatch, candidates=[RED_CROSS], filings=[USABLE_FILING], critic_error=LLMAuthenticationError(),
    )
    at = _start_investigation()
    status_text = _all_markdown_text(at)
    assert "unavailable" in status_text
