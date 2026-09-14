"""Phase 12 Resource Exhaustion Protection (category F).

Covers the specific risks the Phase 12 spec names: pathologically long
charity names/state strings, oversized news article content, and an
unbounded investigation retry loop - all bounded WITHOUT breaking any
legitimate, normal-sized request.
"""
from app.schemas.charity import CharitySearchQuery, IdentifyRequest
from app.services.evidence_critic import _MAX_TEXT_FIELD_LENGTH as CRITIC_MAX_LEN
from app.services.evidence_critic import _truncate as critic_truncate
from app.services.evidence_critic import build_evidence_packet
from app.services.final_assessment import _truncate as final_truncate
from app.services.final_assessment import build_final_evidence_packet

ORG = {"name": "American National Red Cross", "ein": "53-0196605", "state": "DC", "city": "Washington"}
FILING = {"filing_year": 2023, "form_type": "990", "document_url": "https://example.com/filing.pdf"}


# --- Request-level bounds (already-existing Pydantic constraints, re-verified) ---

def test_identify_request_rejects_an_extremely_long_query():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        IdentifyRequest(query="x" * 10_000)


def test_charity_search_query_rejects_an_extremely_long_name():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CharitySearchQuery(charity_name="x" * 10_000)


# --- Oversized news article content ---

def test_truncate_helper_leaves_normal_text_untouched():
    text = "A normal-length article description."
    assert critic_truncate(text) == text
    assert final_truncate(text) == text


def test_truncate_helper_bounds_pathologically_long_text():
    huge_text = "A" * 1_000_000
    result = critic_truncate(huge_text)
    assert len(result) < len(huge_text)
    assert result.endswith("... [truncated]")
    assert len(result) <= CRITIC_MAX_LEN + len("... [truncated]")


def test_truncate_helper_handles_none():
    assert critic_truncate(None) is None
    assert final_truncate(None) is None


def test_critic_packet_bounds_an_oversized_article_title_and_body():
    huge_news_evidence = [{
        "article": {"title": "T" * 500_000, "publisher": "Example News",
                    "url": "https://example.com/a", "published_at": "2026-08-01"},
        "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
        "supporting_text": "S" * 500_000,
    }]
    packet = build_evidence_packet(
        organization=ORG, selected_filing=FILING, financial_evidence=None,
        financial_metrics=None, news_investigation={"status": "completed"},
        news_evidence=huge_news_evidence,
    )
    assert len(packet.news_evidence[0]["title"]) < 500_000
    assert len(packet.news_evidence[0]["supporting_text"]) < 500_000


def test_final_assessment_packet_bounds_an_oversized_article_body():
    huge_news_evidence = [{
        "article": {"title": "T" * 500_000, "publisher": "Example News",
                    "url": "https://example.com/a", "published_at": "2026-08-01"},
        "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
        "supporting_text": "S" * 500_000,
    }]
    state = {
        "selected_organization": ORG, "selected_filing": FILING, "financial_evidence": None,
        "financial_metrics": None, "news_investigation": {"status": "completed"},
        "news_evidence": huge_news_evidence,
        "critic_assessment": {
            "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
            "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
            "reasoning_summary": "ok",
        },
        "critic_status": "completed", "investigation_history": [],
        "retry_status": "completed", "retry_reason": "sufficient", "retry_count": 0, "max_retries": 2,
    }
    packet = build_final_evidence_packet(state)
    assert len(packet.news_evidence[0]["title"]) < 500_000
    assert len(packet.news_evidence[0]["supporting_text"]) < 500_000


# --- Investigation retry loop bound (re-verified from Phase 7) ---

def test_investigation_retries_setting_is_bounded_by_configuration():
    from app.core.config import Settings

    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(ANTHROPIC_API_KEY="sk-ant-test", AURA_MAX_INVESTIGATION_RETRIES=999)


def test_mcp_retries_setting_is_bounded_by_configuration():
    from app.core.config import Settings

    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(ANTHROPIC_API_KEY="sk-ant-test", AURA_MCP_MAX_RETRIES=999)
