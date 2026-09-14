"""Tests for the Phase 6 evidence critic service.

The Anthropic provider is faked throughout - no real Claude calls, no API
credits consumed. These tests cover two things a deterministic suite CAN
verify about an LLM-backed component: (1) that AURA's own wrapper code
(packet construction, schema validation, hallucination defense, error
mapping) behaves correctly regardless of what Claude returns, and (2) that
the evidence packet faithfully preserves every distinction Claude would
need to reason correctly (allegation vs. confirmed, not_calculable vs.
zero, no_results vs. failed, weak vs. strong identity match). Whether a
real Claude call reasons well over that packet is a live-integration
concern, not something a mock can prove.
"""
import json

import pytest

from app.core.errors import (
    CriticParsingError,
    CriticValidationError,
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.services.evidence_critic import (
    _SYSTEM_PROMPT,
    assess_evidence,
    build_evidence_packet,
)

VALID_PAYLOAD = {
    "evidence_status": "needs_more_evidence",
    "confidence": "medium",
    "evidence_completeness": "partial",
    "source_quality": "mixed",
    "freshness_assessment": "moderate",
    "identity_consistency": "strong",
    "conflicting_evidence": [],
    "key_findings": [{"summary": "Identity is strongly verified.", "evidence_ref": "organization"}],
    "evidence_gaps": ["Program expense ratio could not be calculated from available filing data."],
    "reasoning_summary": "The organization's identity is well verified and core financial figures are available, but the source does not report an expense breakdown.",
    "recommended_next_investigation": ["Look for a newer filing if one becomes available."],
}


class FakeProvider(LLMProvider):
    def __init__(self, text: str | None = None, payload: dict | None = None, raise_error: Exception | None = None):
        self._text = text if text is not None else json.dumps(payload if payload is not None else VALID_PAYLOAD)
        self._raise_error = raise_error

    def invoke(self, prompt, *, system=None):
        if self._raise_error:
            raise self._raise_error
        return LLMResponse(text=self._text, model="fake-critic-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-critic-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-critic-model", detail="fake")


ORG = {"name": "American National Red Cross", "ein": "53-0196605", "state": "DC", "city": "Washington"}
FILING = {"filing_year": 2023, "form_type": "990", "document_url": "https://example.com/filing.pdf"}
NOT_CALCULABLE_METRICS = {
    "metrics_status": "partial",
    "metrics": [
        {"metric": "revenue_expense_ratio", "value": 1.08, "unit": "ratio", "calculation_status": "calculated"},
        {
            "metric": "program_expense_ratio", "value": None, "unit": "percent",
            "calculation_status": "not_calculable",
            "calculation_reason": "Missing required field(s) in the source filing: program_service_expenses.",
        },
    ],
}
ALLEGATION_NEWS_EVIDENCE = [
    {
        "article": {
            "title": "Charity accused of financial misconduct", "publisher": "Example News",
            "published_at": "2026-09-01T00:00:00Z", "url": "https://example.com/article-1",
        },
        "claim_type": "financial_misconduct",
        "evidence_status": "reported_allegation",
        "match_status": "strong_match",
        "supporting_text": "Former employees say the organization was accused of financial misconduct.",
    }
]


def build_packet(**overrides):
    defaults = dict(
        organization=ORG, selected_filing=FILING, financial_evidence=None,
        financial_metrics=NOT_CALCULABLE_METRICS, news_investigation={"status": "completed", "articles_found": 1, "articles_relevant": 1},
        news_evidence=ALLEGATION_NEWS_EVIDENCE,
    )
    defaults.update(overrides)
    return build_evidence_packet(**defaults)


# --- Happy path ---

def test_assess_evidence_returns_valid_assessment():
    packet = build_packet()
    assessment = assess_evidence(packet, FakeProvider())

    assert assessment.evidence_status == "needs_more_evidence"
    assert assessment.confidence == "medium"
    assert assessment.model == "fake-critic-model"
    assert assessment.generated_at is not None


def test_assess_evidence_makes_exactly_one_provider_call():
    calls = []

    class CountingProvider(FakeProvider):
        def invoke(self, prompt, *, system=None):
            calls.append(1)
            return super().invoke(prompt, system=system)

    assess_evidence(build_packet(), CountingProvider())
    assert len(calls) == 1


# --- Parsing / schema validation ---

def test_unparseable_response_raises_parsing_error():
    with pytest.raises(CriticParsingError):
        assess_evidence(build_packet(), FakeProvider(text="I cannot help with that."))


def test_invalid_enum_value_raises_validation_error():
    bad_payload = {**VALID_PAYLOAD, "evidence_status": "looks_fine_to_me"}
    with pytest.raises(CriticValidationError):
        assess_evidence(build_packet(), FakeProvider(payload=bad_payload))


def test_missing_required_field_raises_validation_error():
    bad_payload = {k: v for k, v in VALID_PAYLOAD.items() if k != "reasoning_summary"}
    with pytest.raises(CriticValidationError):
        assess_evidence(build_packet(), FakeProvider(payload=bad_payload))


def test_donation_recommendation_field_is_structurally_impossible():
    # There is no field the schema would even accept for this - proven by
    # the fact that adding one is simply ignored/rejected, never surfaced.
    payload_with_extra = {**VALID_PAYLOAD, "donation_recommendation": "donate now"}
    assessment = assess_evidence(build_packet(), FakeProvider(payload=payload_with_extra))
    assert not hasattr(assessment, "donation_recommendation")


# --- Hallucination defense ---

def test_hallucinated_url_is_rejected():
    payload = {**VALID_PAYLOAD, "reasoning_summary": "See https://totally-fabricated-source.example/story for details."}
    with pytest.raises(CriticValidationError):
        assess_evidence(build_packet(), FakeProvider(payload=payload))


def test_hallucinated_ein_is_rejected():
    payload = {**VALID_PAYLOAD, "evidence_gaps": ["Also check EIN 11-1111111 for related entities."]}
    with pytest.raises(CriticValidationError):
        assess_evidence(build_packet(), FakeProvider(payload=payload))


def test_legitimate_supplied_url_is_accepted():
    payload = {**VALID_PAYLOAD, "key_findings": [{"summary": "See coverage.", "evidence_ref": "https://example.com/article-1"}]}
    assessment = assess_evidence(build_packet(), FakeProvider(payload=payload))
    assert assessment.evidence_status == "needs_more_evidence"


def test_legitimate_verified_ein_is_accepted():
    payload = {**VALID_PAYLOAD, "reasoning_summary": "EIN 53-0196605 is strongly verified via ProPublica."}
    assessment = assess_evidence(build_packet(), FakeProvider(payload=payload))
    assert assessment is not None


# --- Provider-level errors propagate untouched (graph node handles them) ---

def test_llm_timeout_propagates():
    with pytest.raises(LLMTimeoutError):
        assess_evidence(build_packet(), FakeProvider(raise_error=LLMTimeoutError()))


def test_llm_authentication_error_propagates():
    with pytest.raises(LLMAuthenticationError):
        assess_evidence(build_packet(), FakeProvider(raise_error=LLMAuthenticationError()))


def test_llm_rate_limit_error_propagates():
    with pytest.raises(LLMRateLimitError):
        assess_evidence(build_packet(), FakeProvider(raise_error=LLMRateLimitError()))


# --- Evidence packet construction: preserves critical distinctions ---

def test_packet_preserves_not_calculable_metric_as_null_not_zero():
    packet = build_packet()
    metric = next(m for m in packet.financial_metrics["metrics"] if m["metric"] == "program_expense_ratio")
    assert metric["value"] is None
    assert metric["calculation_status"] == "not_calculable"


def test_packet_preserves_allegation_evidence_status():
    packet = build_packet()
    assert packet.news_evidence[0]["evidence_status"] == "reported_allegation"
    assert packet.news_evidence[0]["evidence_status"] != "confirmed_misconduct"


def test_packet_preserves_no_results_status():
    packet = build_packet(news_investigation={"status": "no_results", "articles_found": 3, "articles_relevant": 0})
    assert packet.news_investigation["status"] == "no_results"


def test_packet_preserves_failed_status_distinct_from_no_results():
    packet = build_packet(news_investigation={"status": "failed", "articles_found": 0, "articles_relevant": 0, "errors": ["News search is not configured."]})
    assert packet.news_investigation["status"] == "failed"
    assert packet.news_investigation["status"] != "no_results"


def test_packet_handles_missing_filing_and_metrics_gracefully():
    packet = build_packet(selected_filing=None, financial_evidence=None, financial_metrics=None)
    assert packet.filing is None
    assert packet.financial_metrics is None


def test_packet_drops_internal_bookkeeping_fields():
    financial_evidence = {
        "filing_id": "53-0196605-202306", "ein": "53-0196605", "total_revenue": 100,
        "extraction_method": "structured_filing", "notes": ["internal note"],
    }
    packet = build_packet(financial_evidence=financial_evidence)
    assert "filing_id" not in packet.financial_evidence
    assert "extraction_method" not in packet.financial_evidence
    assert packet.financial_evidence["total_revenue"] == 100


def test_packet_excludes_none_organization_when_not_verified():
    packet = build_packet(organization=None)
    assert packet.organization is None


def test_packet_json_is_bounded_and_excludes_raw_article_noise():
    packet = build_packet()
    dumped = packet.model_dump()
    # image_url/retrieved_at/search_query/author are intentionally trimmed.
    assert "image_url" not in dumped["news_evidence"][0]
    assert "retrieved_at" not in dumped["news_evidence"][0]


# --- System prompt safety properties ---

def test_system_prompt_forbids_donation_recommendation():
    lowered = _SYSTEM_PROMPT.lower()
    assert "do not" in lowered or "do not decide" in lowered
    assert "donate" in lowered


def test_system_prompt_contains_prompt_injection_defense():
    lowered = _SYSTEM_PROMPT.lower()
    assert "untrusted" in lowered
    assert "ignore" in lowered


def test_system_prompt_forbids_treating_missing_as_zero():
    lowered = _SYSTEM_PROMPT.lower()
    assert "not_calculable" in lowered or "zero" in lowered


# --- Phase 11: MCP evidence reaches the Critic (category J) ---
#
# These tests prove MCP-backed evidence flows into the Critic's own
# evidence packet - not just the separate evidence catalog - and that the
# Critic (not the MCP tool) remains the sole authority on sufficiency.

MCP_VERIFICATION = {
    "url": "https://projects.propublica.org/file.pdf",
    "domain": "projects.propublica.org",
    "allowed": True,
    "reason": "domain is on the approved evidence-source allowlist",
    "checked_at": "2026-09-13T00:00:00Z",
    "tool_name": "verify_source_url",
    "mcp_server": "aura-local-mcp-server",
}


def test_packet_includes_mcp_source_verifications_when_present():
    packet = build_packet(source_verifications=[MCP_VERIFICATION])
    assert len(packet.source_verifications) == 1
    assert packet.source_verifications[0]["domain"] == "projects.propublica.org"
    assert packet.source_verifications[0]["allowed"] is True


def test_packet_trims_mcp_verification_to_expected_fields():
    packet = build_packet(source_verifications=[MCP_VERIFICATION])
    entry = packet.source_verifications[0]
    assert set(entry.keys()) == {"url", "domain", "allowed", "reason"}
    assert "tool_name" not in entry
    assert "mcp_server" not in entry


def test_packet_defaults_to_empty_source_verifications():
    packet = build_packet()
    assert packet.source_verifications == []


def test_disallowed_mcp_verification_is_preserved_as_caution_signal():
    disallowed = {**MCP_VERIFICATION, "allowed": False, "domain": "evil.example.com", "reason": "domain not on allowlist"}
    packet = build_packet(source_verifications=[disallowed])
    assert packet.source_verifications[0]["allowed"] is False


def test_assess_evidence_with_mcp_verification_still_returns_valid_assessment():
    """MCP evidence flows through the packet but Claude's assessment shape
    is unaffected - the Critic reasons over it like any other evidence, it
    does not gain a new output field or a new authority."""
    packet = build_packet(source_verifications=[MCP_VERIFICATION])
    assessment = assess_evidence(packet, FakeProvider())
    assert assessment.evidence_status == "needs_more_evidence"
    assert not hasattr(assessment, "source_verified")


def test_mcp_verification_alone_cannot_fabricate_sufficiency():
    """Even with an 'allowed: true' MCP verification present, the Critic's
    assessment is entirely determined by what the (fake) LLM returns - MCP
    output cannot itself flip evidence_status to sufficient. This proves
    the integration point is data-only, not a decision shortcut."""
    packet = build_packet(source_verifications=[MCP_VERIFICATION])
    assessment = assess_evidence(packet, FakeProvider(payload={**VALID_PAYLOAD, "evidence_status": "insufficient_evidence"}))
    assert assessment.evidence_status == "insufficient_evidence"


def test_system_prompt_documents_source_verifications_as_supplementary():
    lowered = _SYSTEM_PROMPT.lower()
    assert "source_verifications" in lowered
    assert "supplementary" in lowered or "not proof" in lowered or "never proof" in lowered


# --- IRS tax-exemption/deductibility status reaches the Critic's packet ---

def test_packet_includes_tax_deductibility_status_when_present():
    org_with_exemption = {**ORG, "exemption_status": {"deductibility_status": "Contributions are deductible.", "is_private_foundation": False}}
    packet = build_packet(organization=org_with_exemption)
    assert packet.organization["tax_deductibility_status"] == "Contributions are deductible."
    assert packet.organization["is_private_foundation"] is False


def test_packet_reports_none_deductibility_status_when_absent():
    packet = build_packet(organization=ORG)
    assert packet.organization["tax_deductibility_status"] is None
