"""Phase 12 End-to-End Flow (category T).

One complete, deterministic user-journey test: a donor asks "Can I
donate to the American Red Cross?", and AURA runs the full pipeline -
intake -> charity_lookup -> resolve_identity -> filing_fetch ->
filing_select -> filing_parse -> financial_health -> news_investigation
-> evidence_critic -> retry_decision -> final_assessment -> evidence
catalog - using the real, compiled LangGraph graph (`app.agents.graph.build_graph`)
with every external dependency faked at its actual call site (ProPublica,
NewsAPI.org, Anthropic) - no real network call anywhere in this file.

Reuses the exact fixtures/fakes already established in
tests/test_investigation_loop.py rather than re-inventing a second set,
per this project's "don't duplicate what already exists" convention.
"""
import json

from app.agents.graph import build_graph
from tests.test_investigation_loop import (
    FakeClient,
    FakeNewsClient,
    RED_CROSS,
    RELEVANT_ARTICLE,
    SequencedCriticProvider,
    SUFFICIENT,
    USABLE_FILING,
)


def test_full_donor_journey_end_to_end():
    """The golden path: identity verifies cleanly, a usable filing exists
    on the first fetch, relevant news is found, and the Critic finds the
    evidence sufficient immediately - so the loop takes zero retries and
    proceeds straight to a final, evidence-grounded verdict."""
    provider = SequencedCriticProvider([SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING]])
    graph = build_graph(
        llm_provider=provider, propublica_client=client,
        news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
    )

    result = graph.invoke({"user_query": "Can I donate to the American Red Cross?"})

    # 1. Identity resolution
    assert result["identity_status"] == "verified"
    assert result["selected_organization"]["ein"] == "53-0196605"

    # 2. Filing intelligence
    assert result["filing_status"] == "selected"
    assert result["selected_filing"]["filing_id"] == USABLE_FILING.filing_id

    # 3. Deterministic financial engine
    assert result["financial_evidence_status"] == "available"
    assert result["financial_metrics"] is not None

    # 4. News investigation
    assert result["news_status"] == "completed"
    assert result["news_investigation"]["articles_relevant"] == 1

    # 5. Evidence Critic - ran exactly once, no retry needed
    assert result["critic_status"] == "completed"
    assert result["critic_assessment"]["evidence_status"] == "sufficient"
    assert provider.critic_call_count == 1

    # 6. Retry decision - no investigation actions were needed
    assert result["retry_status"] == "completed"
    assert result["retry_count"] == 0
    assert result["investigation_history"] == []

    # 7. Final assessment - ran exactly once, after the loop
    assert result["status"] == "final_assessment_completed"
    assert provider.final_assessment_call_count == 1
    verdict = result["final_verdict"]
    assert verdict["verdict"] in ("favorable", "caution", "significant_concerns", "insufficient_evidence")

    # 8. Evidence catalog - every stage's evidence is represented with
    # real, deterministic IDs (never invented by the LLM).
    catalog = result["evidence_catalog"]
    ids = [e["evidence_id"] for e in catalog]
    assert "ORG-001" in ids
    assert "FILING-001" in ids
    assert "FIN-001" in ids
    assert any(i.startswith("NEWS-") for i in ids)
    assert "CRITIC-001" in ids
    assert len(ids) == len(set(ids)), "no duplicate evidence IDs"

    # 9. UI/API representation: the whole result must be JSON-serializable
    # (what both the FastAPI response model and the Streamlit dashboard
    # actually consume) with no leftover non-serializable objects.
    serialized = json.dumps(result, default=str)
    assert "American National Red Cross" in serialized

    # 10. No invented certainty anywhere in the final output.
    lowered = serialized.lower()
    for forbidden in ("safe to donate", "do not donate", "risk score", "donation recommendation", "charity score"):
        assert forbidden not in lowered


def test_full_donor_journey_with_no_evidence_available_is_still_honest():
    """The other end of the same journey: no filing, no news - the
    system must still terminate cleanly and honestly report insufficient
    evidence, never fabricate a verdict to fill the gap."""
    provider = SequencedCriticProvider([
        {
            "evidence_status": "insufficient_evidence", "confidence": "low", "evidence_completeness": "insufficient",
            "source_quality": "unknown", "freshness_assessment": "unknown", "identity_consistency": "strong",
            "conflicting_evidence": [], "key_findings": [],
            "evidence_gaps": ["No Form 990 filing was available.", "No relevant news coverage was found."],
            "reasoning_summary": "No usable financial or news evidence is available.",
            "recommended_next_investigation": [],
        },
    ])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[]])
    graph = build_graph(
        llm_provider=provider, propublica_client=client, news_client=FakeNewsClient(), max_investigation_retries=0,
    )

    result = graph.invoke({"user_query": "Can I donate to the American Red Cross?"})

    assert result["identity_status"] == "verified"
    assert result["filing_status"] == "no_filing"
    assert result["financial_evidence_status"] == "unavailable"
    assert result["critic_assessment"]["evidence_status"] == "insufficient_evidence"
    assert result["status"] == "final_assessment_completed"
    # The loop terminated (max_retries=0 reached immediately), never spun.
    assert result["retry_status"] == "max_retries_reached"
