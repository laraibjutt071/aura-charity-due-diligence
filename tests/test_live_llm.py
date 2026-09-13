"""Optional live Anthropic connectivity test.

This test makes a REAL API call and consumes a small number of tokens. It
is skipped unless RUN_LIVE_LLM_TEST=true is set, so the normal test suite
never touches the network or spends API credits.
"""
import os

import pytest

from app.core.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider

RUN_LIVE = os.getenv("RUN_LIVE_LLM_TEST", "false").lower() == "true"


@pytest.mark.live_llm
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_LLM_TEST is not enabled")
def test_live_claude_connectivity():
    settings = get_settings()
    provider = AnthropicProvider(settings)

    status = provider.check_connection()

    assert status.reachable is True


@pytest.mark.live_llm
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_LLM_TEST is not enabled")
def test_live_evidence_critic_produces_a_valid_assessment():
    """Runs one real Critic call over a small, realistic evidence packet.

    Confirms the full real round trip: a real Claude response is
    successfully parsed as JSON, validates against CriticAssessment, and
    passes hallucination validation - not just that the mocked path works.
    """
    from app.services.evidence_critic import assess_evidence, build_evidence_packet

    settings = get_settings()
    provider = AnthropicProvider(settings)

    packet = build_evidence_packet(
        organization={
            "name": "American National Red Cross", "ein": "53-0196605",
            "state": "DC", "city": "Washington", "classification": "501(c)(3)",
        },
        selected_filing={"filing_year": 2023, "form_type": "990", "document_url": "https://example.com/filing.pdf"},
        financial_evidence=None,
        financial_metrics={
            "metrics_status": "partial",
            "metrics": [
                {"metric": "revenue_expense_ratio", "value": 1.08, "unit": "ratio", "calculation_status": "calculated"},
                {
                    "metric": "program_expense_ratio", "value": None, "unit": "percent",
                    "calculation_status": "not_calculable",
                    "calculation_reason": "Missing required field(s) in the source filing: program_service_expenses.",
                },
            ],
        },
        news_investigation={"status": "no_results", "articles_found": 0, "articles_relevant": 0},
        news_evidence=[],
    )

    assessment = assess_evidence(packet, provider)

    assert assessment.evidence_status in (
        "sufficient", "needs_more_evidence", "conflicting_evidence", "insufficient_evidence"
    )
    assert assessment.reasoning_summary
    assert assessment.model is not None
