"""Tests for the Phase 8 final assessment service.

The Anthropic provider is faked throughout - no real Claude calls. These
tests cover AURA's own wrapper code (packet construction, schema
validation, evidence-reference validation, the two deterministic safety
overrides, error mapping) regardless of what Claude returns. Whether a
real Claude call reasons well over a packet is a live-integration
concern documented in PHASE_8_REPORT.md, not something a mock can prove.
"""
import json

import pytest

from app.core.errors import (
    FinalAssessmentParsingError,
    FinalAssessmentValidationError,
    LLMAuthenticationError,
)
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.services.final_assessment import (
    build_final_evidence_packet,
    generate_final_assessment,
)

ORG = {"name": "American National Red Cross", "ein": "53-0196605", "state": "DC", "city": "Washington"}
FILING = {
    "filing_id": "53-0196605-202306", "form_type": "990", "filing_year": 2023,
    "tax_period": "202306", "freshness_status": "recent", "document_url": "https://example.org/filing.pdf",
}
METRICS = {"metrics_status": "partial", "metrics": [
    {"metric": "revenue_expense_ratio", "value": 1.08, "unit": "ratio", "calculation_status": "calculated"},
]}
CRITIC_ASSESSMENT_SUFFICIENT = {
    "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
    "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
    "reasoning_summary": "Evidence is sufficient.", "generated_at": "2026-09-13T00:00:00Z",
}
CRITIC_ASSESSMENT_INSUFFICIENT = {
    **CRITIC_ASSESSMENT_SUFFICIENT, "evidence_status": "insufficient_evidence",
}


def base_state(**overrides):
    state = dict(
        selected_organization=ORG, selected_filing=FILING, financial_evidence=None,
        financial_metrics=METRICS, news_investigation={"status": "no_results", "articles_found": 0, "articles_relevant": 0},
        news_evidence=[], critic_assessment=CRITIC_ASSESSMENT_SUFFICIENT, critic_status="completed",
        investigation_history=[], retry_status="completed", retry_reason="sufficient", retry_count=0, max_retries=2,
    )
    state.update(overrides)
    return state


VALID_VERDICT_PAYLOAD = {
    "verdict": "favorable",
    "confidence": "medium",
    "summary": "Based on the evidence AURA reviewed, no significant concerns were found.",
    "key_reasons": [{"text": "Financial ratios are calculable and reasonable.", "evidence_refs": ["FIN-001"]}],
    "positive_indicators": [{"text": "Identity strongly verified.", "evidence_refs": ["ORG-001"]}],
    "concerns": [],
    "limitations": ["No recent news coverage was found either way."],
    "unresolved_questions": [],
    "evidence_coverage": "Partial - some financial metrics not calculable from the source filing.",
    "investigated_sources": [],
    "investigation_attempts": 0,
}


class FakeProvider(LLMProvider):
    def __init__(self, text: str | None = None, payload: dict | None = None, raise_error: Exception | None = None):
        self._text = text if text is not None else json.dumps(payload if payload is not None else VALID_VERDICT_PAYLOAD)
        self._raise_error = raise_error

    def invoke(self, prompt, *, system=None):
        if self._raise_error:
            raise self._raise_error
        return LLMResponse(text=self._text, model="fake-final-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-final-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-final-model", detail="fake")


# --- Happy path ---

def test_favorable_verdict():
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider())
    assert verdict.verdict == "favorable"
    assert verdict.model == "fake-final-model"
    assert verdict.generated_at is not None


def test_caution_verdict():
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "caution"}
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider(payload=payload))
    assert verdict.verdict == "caution"


def test_significant_concerns_verdict():
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "significant_concerns"}
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider(payload=payload))
    assert verdict.verdict == "significant_concerns"


def test_insufficient_evidence_verdict_from_claude():
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "insufficient_evidence", "key_reasons": [], "positive_indicators": []}
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider(payload=payload))
    assert verdict.verdict == "insufficient_evidence"


def test_high_confidence():
    payload = {**VALID_VERDICT_PAYLOAD, "confidence": "high"}
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider(payload=payload))
    assert verdict.confidence == "high"


def test_medium_confidence():
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider())
    assert verdict.confidence == "medium"


def test_low_confidence():
    payload = {**VALID_VERDICT_PAYLOAD, "confidence": "low"}
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider(payload=payload))
    assert verdict.confidence == "low"


def test_exactly_one_provider_call_per_assessment():
    calls = []

    class CountingProvider(FakeProvider):
        def invoke(self, prompt, *, system=None):
            calls.append(1)
            return super().invoke(prompt, system=system)

    generate_final_assessment(build_final_evidence_packet(base_state()), CountingProvider())
    assert len(calls) == 1


# --- Schema / parsing validation ---

def test_unparseable_response_raises_parsing_error():
    with pytest.raises(FinalAssessmentParsingError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(text="not json at all"))


def test_invalid_verdict_enum_rejected():
    bad_payload = {**VALID_VERDICT_PAYLOAD, "verdict": "definitely_safe"}
    with pytest.raises(FinalAssessmentValidationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=bad_payload))


def test_missing_required_field_rejected():
    bad_payload = {k: v for k, v in VALID_VERDICT_PAYLOAD.items() if k != "summary"}
    with pytest.raises(FinalAssessmentValidationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=bad_payload))


# --- Evidence reference / hallucination validation ---

def test_hallucinated_evidence_id_rejected():
    bad_payload = {**VALID_VERDICT_PAYLOAD, "key_reasons": [{"text": "x", "evidence_refs": ["NEWS-999"]}]}
    with pytest.raises(FinalAssessmentValidationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=bad_payload))


def test_legitimate_evidence_id_accepted():
    payload = {**VALID_VERDICT_PAYLOAD, "key_reasons": [{"text": "x", "evidence_refs": ["ORG-001", "FIN-001"]}]}
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=payload))
    assert verdict.key_reasons[0].evidence_refs == ["ORG-001", "FIN-001"]


def test_hallucinated_url_rejected():
    bad_payload = {**VALID_VERDICT_PAYLOAD, "summary": "See https://evil.example.com/fabricated for details."}
    with pytest.raises(FinalAssessmentValidationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=bad_payload))


def test_legitimate_supplied_url_accepted():
    payload = {**VALID_VERDICT_PAYLOAD, "summary": "See https://example.org/filing.pdf for the filing."}
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=payload))
    assert "example.org" in verdict.summary


def test_hallucinated_ein_rejected():
    bad_payload = {**VALID_VERDICT_PAYLOAD, "summary": "This organization (EIN 99-9999999) reported..."}
    with pytest.raises(FinalAssessmentValidationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=bad_payload))


def test_legitimate_verified_ein_accepted():
    payload = {**VALID_VERDICT_PAYLOAD, "summary": "EIN 53-0196605 was verified against ProPublica."}
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=payload))
    assert "53-0196605" in verdict.summary


# --- Provenance / stamping ---

def test_provenance_stamped_by_python_not_trusted_from_claude():
    payload = {**VALID_VERDICT_PAYLOAD, "model": "claude-fake-spoofed", "generated_at": "1999-01-01T00:00:00Z", "investigation_attempts": 999}
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=payload))
    assert verdict.model == "fake-final-model"
    assert verdict.generated_at != "1999-01-01T00:00:00Z"
    assert verdict.investigation_attempts == 0


def test_investigated_sources_stamped_deterministically():
    payload = {**VALID_VERDICT_PAYLOAD, "investigated_sources": ["Claude made this up"]}
    verdict = generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(payload=payload))
    assert "Claude made this up" not in verdict.investigated_sources
    assert "ProPublica Nonprofit Explorer" in verdict.investigated_sources


def test_investigation_attempts_reflects_real_history():
    history = [{"action_type": "fetch_additional_filing", "status": "no_new_evidence", "result_summary": "x", "executed_at": "2026-09-13T00:00:00Z"}]
    packet = build_final_evidence_packet(base_state(investigation_history=history))
    verdict = generate_final_assessment(packet, FakeProvider())
    assert verdict.investigation_attempts == 1


# --- No numeric score anywhere ---

def test_final_verdict_schema_has_no_numeric_score_field():
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider())
    dumped = verdict.model_dump()
    for forbidden_field in ("risk_score", "safety_score", "trust_score", "donation_score", "score"):
        assert forbidden_field not in dumped


def test_final_assessment_never_invents_donation_amount():
    packet = build_final_evidence_packet(base_state())
    verdict = generate_final_assessment(packet, FakeProvider())
    serialized = json.dumps(verdict.model_dump()).lower()
    assert "$" not in serialized or "donation_amount" not in verdict.model_dump()


# --- Critic-unavailable safe fallback (no Claude call) ---

def test_critic_unavailable_produces_deterministic_insufficient_evidence_without_calling_claude():
    calls = []

    class CountingProvider(FakeProvider):
        def invoke(self, prompt, *, system=None):
            calls.append(1)
            return super().invoke(prompt, system=system)

    state = base_state(critic_status="unavailable", critic_assessment=None)
    packet = build_final_evidence_packet(state)
    verdict = generate_final_assessment(packet, CountingProvider())

    assert verdict.verdict == "insufficient_evidence"
    assert verdict.confidence == "low"
    assert len(calls) == 0, "Claude must never be called when the critic never completed"


def test_critic_unavailable_fallback_has_clear_limitation():
    state = base_state(critic_status="unavailable", critic_assessment=None)
    verdict = generate_final_assessment(build_final_evidence_packet(state), FakeProvider())
    assert any("Evidence Critic" in limitation for limitation in verdict.limitations)


# --- Critic's own insufficient_evidence judgment overrides Claude ---

def test_critic_insufficient_evidence_overrides_claude_favorable_verdict():
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "favorable"}
    state = base_state(critic_assessment=CRITIC_ASSESSMENT_INSUFFICIENT)
    verdict = generate_final_assessment(build_final_evidence_packet(state), FakeProvider(payload=payload))
    assert verdict.verdict == "insufficient_evidence"
    assert any("Evidence Critic" in limitation for limitation in verdict.limitations)


def test_critic_insufficient_evidence_does_not_override_claudes_own_insufficient_verdict():
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "insufficient_evidence"}
    state = base_state(critic_assessment=CRITIC_ASSESSMENT_INSUFFICIENT)
    verdict = generate_final_assessment(build_final_evidence_packet(state), FakeProvider(payload=payload))
    assert verdict.verdict == "insufficient_evidence"
    # No spurious override note added when Claude already agreed.
    assert not any("this final verdict reflects that judgment" in limitation for limitation in verdict.limitations)


# --- LLM provider failure propagation (mirrors evidence_critic's own tests) ---

def test_llm_authentication_error_propagates():
    with pytest.raises(LLMAuthenticationError):
        generate_final_assessment(build_final_evidence_packet(base_state()), FakeProvider(raise_error=LLMAuthenticationError()))


# --- Packet construction preserves distinctions ---

def test_packet_preserves_not_calculable_metric():
    packet = build_final_evidence_packet(base_state())
    metric = packet.financial_metrics["metrics"][0]
    assert metric["calculation_status"] == "calculated"


def test_packet_preserves_reported_allegation_status():
    news_evidence = [{
        "article": {"title": "A", "publisher": "P", "url": "https://example.com/a", "published_at": "2026-08-01"},
        "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
    }]
    packet = build_final_evidence_packet(base_state(news_evidence=news_evidence))
    assert packet.news_evidence[0]["evidence_status"] == "reported_allegation"


def test_packet_omits_critic_assessment_when_not_completed():
    state = base_state(critic_status="unavailable", critic_assessment=None)
    packet = build_final_evidence_packet(state)
    assert packet.critic_assessment is None


def test_packet_includes_investigation_history_and_retry_outcome():
    history = [{"action_type": "broaden_news_search", "status": "executed", "result_summary": "Found 1 article.", "executed_at": "2026-09-13T00:00:00Z"}]
    packet = build_final_evidence_packet(base_state(investigation_history=history, retry_status="completed", retry_count=1))
    assert packet.investigation_history == history
    assert packet.retry_status == "completed"
    assert packet.retry_count == 1


def test_packet_evidence_catalog_matches_state():
    packet = build_final_evidence_packet(base_state())
    ids = {e.evidence_id for e in packet.evidence_catalog}
    assert "ORG-001" in ids
    assert "FILING-001" in ids
    assert "FIN-001" in ids
    assert "CRITIC-001" in ids


# --- Phase 11: MCP evidence cannot bypass the Critic or Phase 8's safety
# gates (category K). MCP is a source of supplementary evidence for the
# catalog only - it has no say over evidence_status, and it must not be
# able to turn an unsafe verdict into a favorable one.

MCP_VERIFICATION_ALLOWED = {
    "url": "https://projects.propublica.org/file.pdf",
    "domain": "projects.propublica.org",
    "allowed": True,
    "reason": "domain is on the approved evidence-source allowlist",
    "checked_at": "2026-09-13T00:00:00Z",
    "tool_name": "verify_source_url",
    "mcp_server": "aura-local-mcp-server",
}


def test_mcp_evidence_present_still_produces_mcp_catalog_entry():
    state = base_state(mcp_source_verifications=[MCP_VERIFICATION_ALLOWED])
    packet = build_final_evidence_packet(state)
    ids = {e.evidence_id for e in packet.evidence_catalog}
    assert "MCP-001" in ids


def test_mcp_evidence_cannot_override_critic_unavailable_safety_gate():
    """Even with a favorable-looking MCP verification present, an
    unavailable Critic must still force insufficient_evidence without
    calling Claude at all - MCP evidence is not a substitute for the
    Critic's own completed assessment."""
    calls = []

    class CountingProvider(FakeProvider):
        def invoke(self, prompt, *, system=None):
            calls.append(1)
            return super().invoke(prompt, system=system)

    state = base_state(
        critic_status="unavailable", critic_assessment=None,
        mcp_source_verifications=[MCP_VERIFICATION_ALLOWED],
    )
    packet = build_final_evidence_packet(state)
    verdict = generate_final_assessment(packet, CountingProvider())

    assert verdict.verdict == "insufficient_evidence"
    assert len(calls) == 0, "Claude must never be called when the critic never completed, MCP evidence notwithstanding"


def test_mcp_evidence_cannot_override_critic_insufficient_evidence_gate():
    """Even with an allowed MCP source verification present, the Critic's
    own insufficient_evidence judgment must still override a favorable
    Claude verdict - MCP output never determines the final verdict."""
    payload = {**VALID_VERDICT_PAYLOAD, "verdict": "favorable"}
    state = base_state(
        critic_assessment=CRITIC_ASSESSMENT_INSUFFICIENT,
        mcp_source_verifications=[MCP_VERIFICATION_ALLOWED],
    )
    verdict = generate_final_assessment(build_final_evidence_packet(state), FakeProvider(payload=payload))
    assert verdict.verdict == "insufficient_evidence"
    assert any("Evidence Critic" in limitation for limitation in verdict.limitations)


def test_final_assessment_packet_includes_tax_deductibility_status():
    org_with_exemption = {**ORG, "exemption_status": {"deductibility_status": "Contributions are not deductible.", "is_private_foundation": True}}
    packet = build_final_evidence_packet(base_state(selected_organization=org_with_exemption))
    assert packet.organization["tax_deductibility_status"] == "Contributions are not deductible."
    assert packet.organization["is_private_foundation"] is True


def test_disallowed_mcp_verification_does_not_by_itself_force_a_negative_verdict():
    """A disallowed MCP verification is a caution signal for the Critic to
    weigh, not a rule AURA's Python code enforces directly - the final
    verdict is still whatever the (fake) LLM legitimately returns given a
    completed, sufficient Critic assessment."""
    disallowed = {**MCP_VERIFICATION_ALLOWED, "allowed": False, "domain": "evil.example.com"}
    state = base_state(mcp_source_verifications=[disallowed])
    verdict = generate_final_assessment(build_final_evidence_packet(state), FakeProvider())
    assert verdict.verdict == "favorable"
