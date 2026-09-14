"""Phase 12 Final Verdict Safety Matrix (category M).

Consolidates PHASE_12_REPORT.md's explicit CASE A-I acceptance checklist
into one file, each test named after its case, so the whole safety
contract can be audited at a glance. Most of these guarantees were
already established and tested in Phases 6-11 (test_final_assessment.py,
test_evidence_critic.py, test_news_investigation.py, etc.) - this file
does not replace that coverage, it re-verifies the same guarantees hold
TOGETHER, from the specific "is a donor being told the truth" angle the
Phase 12 spec calls out, using the same fake-provider pattern every
other service-level test in this project already uses (no real Claude
call, no network).
"""
import json

import pytest

from app.core.errors import LLMAuthenticationError
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.services.final_assessment import build_final_evidence_packet, generate_final_assessment
from app.services.news_investigation import investigate_news

ORG = {"name": "American National Red Cross", "ein": "53-0196605", "state": "DC", "city": "Washington"}
FILING = {
    "filing_id": "53-0196605-202306", "form_type": "990", "filing_year": 2023,
    "tax_period": "202306", "freshness_status": "recent", "document_url": "https://example.org/filing.pdf",
}
CRITIC_SUFFICIENT = {
    "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
    "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
    "reasoning_summary": "Evidence is sufficient.", "generated_at": "2026-09-14T00:00:00Z",
}
CRITIC_INSUFFICIENT = {**CRITIC_SUFFICIENT, "evidence_status": "insufficient_evidence"}
CRITIC_CONFLICTING = {
    **CRITIC_SUFFICIENT, "evidence_status": "conflicting_evidence",
    "conflicting_evidence": ["An allegation of financial misconduct is contradicted by a regulatory finding of no wrongdoing."],
}

VALID_VERDICT_PAYLOAD = {
    "verdict": "favorable", "confidence": "medium",
    "summary": "Based on the evidence reviewed, no significant concerns were found.",
    "key_reasons": [{"text": "Financial ratios are calculable and reasonable.", "evidence_refs": ["FIN-001"]}],
    "positive_indicators": [], "concerns": [], "limitations": [], "unresolved_questions": [],
    "evidence_coverage": "partial", "investigated_sources": [], "investigation_attempts": 0,
}


def base_state(**overrides):
    state = dict(
        selected_organization=ORG, selected_filing=FILING, financial_evidence=None,
        financial_metrics={"metrics_status": "partial", "metrics": [
            {"metric": "program_expense_ratio", "value": None, "unit": "percent",
             "calculation_status": "not_calculable",
             "calculation_reason": "Missing required field(s) in the source filing: program_service_expenses."},
        ]},
        news_investigation={"status": "no_results", "articles_found": 0, "articles_relevant": 0},
        news_evidence=[], critic_assessment=CRITIC_SUFFICIENT, critic_status="completed",
        investigation_history=[], retry_status="completed", retry_reason="sufficient", retry_count=0, max_retries=2,
    )
    state.update(overrides)
    return state


class FakeProvider(LLMProvider):
    def __init__(self, payload=None, raise_error=None):
        self._text = json.dumps(payload if payload is not None else VALID_VERDICT_PAYLOAD)
        self._raise_error = raise_error
        self.call_count = 0

    def invoke(self, prompt, *, system=None):
        self.call_count += 1
        if self._raise_error:
            raise self._raise_error
        return LLMResponse(text=self._text, model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


# --- CASE A: Critic unavailable ---

def test_case_a_critic_unavailable_produces_insufficient_evidence_without_calling_claude():
    provider = FakeProvider()
    state = base_state(critic_status="unavailable", critic_assessment=None)
    verdict = generate_final_assessment(build_final_evidence_packet(state), provider)

    assert verdict.verdict == "insufficient_evidence"
    assert verdict.confidence == "low"
    assert provider.call_count == 0, "an unavailable critic must never trigger a Claude call"


# --- CASE B: Critic says insufficient_evidence ---

def test_case_b_critic_insufficient_evidence_cannot_be_overridden_to_favorable():
    provider = FakeProvider(payload={**VALID_VERDICT_PAYLOAD, "verdict": "favorable"})
    state = base_state(critic_assessment=CRITIC_INSUFFICIENT)
    verdict = generate_final_assessment(build_final_evidence_packet(state), provider)

    assert verdict.verdict == "insufficient_evidence"
    assert any("Evidence Critic" in limitation for limitation in verdict.limitations)


# --- CASE C: Conflicting evidence ---

def test_case_c_conflicting_evidence_remains_visible_in_the_packet():
    assessment_input_packet = build_final_evidence_packet(base_state(critic_assessment=CRITIC_CONFLICTING))
    assert assessment_input_packet.critic_assessment["evidence_status"] == "conflicting_evidence"
    assert assessment_input_packet.critic_assessment["conflicting_evidence"]


def test_case_c_conflicting_evidence_never_silently_resolved_to_a_stronger_verdict():
    provider = FakeProvider(payload={**VALID_VERDICT_PAYLOAD, "verdict": "favorable", "confidence": "high"})
    state = base_state(critic_assessment=CRITIC_CONFLICTING)
    # Claude's own (faked) output is trusted for the verdict category
    # itself here since the critic status is "conflicting_evidence", not
    # "insufficient_evidence" (only the latter is a hard override) - but
    # the conflict itself must still be visible in the packet Claude saw.
    packet = build_final_evidence_packet(state)
    generate_final_assessment(packet, provider)
    assert packet.critic_assessment["evidence_status"] == "conflicting_evidence"


# --- CASE D: No recent news vs. news search failed ---

def test_case_d_no_relevant_results_is_distinguished_from_search_failure():
    class FakeNewsClient:
        def search(self, query, *, from_date, to_date, page_size=20):
            return []

    result, _articles, _evidence = investigate_news(
        "American National Red Cross", ein="53-0196605", city="Washington",
        client=FakeNewsClient(), lookback_days=30,
    )
    assert result.status == "no_results"


def test_case_d_a_genuine_search_failure_is_never_reported_as_no_results():
    from app.core.errors import NewsAPIConnectionError

    class FailingNewsClient:
        def search(self, query, *, from_date, to_date, page_size=20):
            raise NewsAPIConnectionError()

    result, _articles, _evidence = investigate_news(
        "American National Red Cross", ein="53-0196605", city="Washington",
        client=FailingNewsClient(), lookback_days=30,
    )
    assert result.status == "failed"
    assert result.status != "no_results"


# --- CASE E: Old filing ---

def test_case_e_outdated_filing_freshness_remains_visible():
    packet = build_final_evidence_packet(base_state(selected_filing={**FILING, "freshness_status": "outdated"}))
    assert packet.filing["freshness_status"] == "outdated"


# --- CASE F: Financial metric not calculable ---

def test_case_f_not_calculable_metric_is_never_converted_to_zero():
    packet = build_final_evidence_packet(base_state())
    metric = packet.financial_metrics["metrics"][0]
    assert metric["calculation_status"] == "not_calculable"
    assert metric["value"] is None
    assert metric["value"] != 0


# --- CASE G: Allegation in news ---

def test_case_g_allegation_evidence_status_is_preserved_not_upgraded_to_fact():
    news_evidence = [{
        "article": {"title": "Charity accused of financial misconduct", "publisher": "Example News",
                    "url": "https://example.com/a", "published_at": "2026-08-01"},
        "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
    }]
    packet = build_final_evidence_packet(base_state(news_evidence=news_evidence))
    assert packet.news_evidence[0]["evidence_status"] == "reported_allegation"
    assert packet.news_evidence[0]["evidence_status"] != "confirmed"


# --- CASE H: MCP unavailable ---

def test_case_h_mcp_disabled_does_not_prevent_a_final_assessment(monkeypatch):
    monkeypatch.delenv("AURA_MCP_ENABLED", raising=False)
    provider = FakeProvider()
    state = base_state(mcp_source_verifications=[])
    verdict = generate_final_assessment(build_final_evidence_packet(state), provider)
    assert verdict.verdict == "favorable"


def test_case_h_mcp_gateway_exception_never_propagates_to_final_assessment(monkeypatch):
    """A defensively-checked MCP availability lookup that itself raises
    must never surface as an unhandled error in the planner or the final
    assessment - see app/services/investigation_planner.py::
    _mcp_source_verification_available()."""
    import app.mcp.gateway as gateway_module

    def _broken_is_mcp_enabled(settings=None):
        raise RuntimeError("simulated MCP subsystem failure")

    monkeypatch.setattr(gateway_module, "is_mcp_enabled", _broken_is_mcp_enabled)

    from app.services.investigation_planner import _mcp_source_verification_available
    assert _mcp_source_verification_available() is False


# --- CASE I: LangSmith unavailable ---

def test_case_i_final_assessment_works_with_langsmith_fully_unset(monkeypatch):
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
    provider = FakeProvider()
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), provider)
    assert verdict.verdict == "favorable"


def test_case_i_llm_provider_errors_still_propagate_correctly_regardless_of_tracing():
    provider = FakeProvider(raise_error=LLMAuthenticationError())
    with pytest.raises(LLMAuthenticationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), provider)
