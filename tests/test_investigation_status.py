"""Tests for the pure Phase 9 stage-status computation.

`compute_stage_statuses` never touches Streamlit or the network - it only
reads plain state dicts, so these tests exercise it directly. This is
the "STATE RENDERING" category (pending/running/completed/unavailable/
insufficient evidence) required by the Phase 9 spec.
"""
from ui.components.investigation_status import STAGES, compute_stage_statuses


def _statuses(state):
    return dict(compute_stage_statuses(state))


def test_no_state_yet_is_all_pending():
    result = _statuses(None)
    assert result == {stage: "pending" for stage in STAGES}


def test_empty_state_is_all_pending():
    result = _statuses({})
    assert result == {stage: "pending" for stage in STAGES}


def test_verified_identity_marks_identity_completed():
    result = _statuses({"identity_status": "verified"})
    assert result["Identity"] == "completed"


def test_ambiguous_identity_needs_investigation():
    result = _statuses({"identity_status": "ambiguous"})
    assert result["Identity"] == "needs_investigation"


def test_not_found_identity_is_unavailable():
    result = _statuses({"identity_status": "not_found"})
    assert result["Identity"] == "unavailable"


def test_ambiguous_identity_leaves_all_later_stages_pending():
    result = _statuses({"identity_status": "ambiguous"})
    for stage in STAGES[1:]:
        assert result[stage] == "pending", f"{stage} should still be pending"


def test_not_found_identity_leaves_all_later_stages_pending():
    result = _statuses({"identity_status": "not_found"})
    for stage in STAGES[1:]:
        assert result[stage] == "pending"


def test_filing_selected_is_completed():
    result = _statuses({"identity_status": "verified", "filing_status": "selected"})
    assert result["Filing Intelligence"] == "completed"


def test_filing_no_filing_needs_investigation():
    result = _statuses({"identity_status": "verified", "filing_status": "no_filing"})
    assert result["Filing Intelligence"] == "needs_investigation"


def test_filing_error_is_unavailable():
    result = _statuses({"identity_status": "verified", "filing_errors": ["boom"]})
    assert result["Filing Intelligence"] == "unavailable"


def test_metrics_calculated_is_completed():
    result = _statuses({"identity_status": "verified", "financial_metrics_status": "calculated"})
    assert result["Financial Analysis"] == "completed"


def test_metrics_partial_needs_investigation():
    result = _statuses({"identity_status": "verified", "financial_metrics_status": "partial"})
    assert result["Financial Analysis"] == "needs_investigation"


def test_metrics_not_calculable_is_not_zero_and_not_marked_completed():
    """A `not_calculable`/`unavailable` metrics status must never render
    as if metrics were successfully calculated (never silently a "0" or
    a false "completed")."""
    result = _statuses({
        "identity_status": "verified", "filing_status": "selected",
        "financial_metrics_status": "unavailable",
    })
    assert result["Financial Analysis"] == "unavailable"
    assert result["Financial Analysis"] != "completed"


def test_news_completed_is_completed():
    result = _statuses({"identity_status": "verified", "news_status": "completed"})
    assert result["News Investigation"] == "completed"


def test_news_no_results_is_completed_not_needs_investigation():
    """A search that ran and found nothing is a completed search - not a
    gap - and must be visually distinct from a genuinely failed search."""
    result = _statuses({"identity_status": "verified", "news_status": "no_results"})
    assert result["News Investigation"] == "completed"


def test_news_failed_is_unavailable():
    result = _statuses({"identity_status": "verified", "news_status": "failed"})
    assert result["News Investigation"] == "unavailable"


def test_no_results_and_failed_are_distinct_statuses():
    no_results = _statuses({"identity_status": "verified", "news_status": "no_results"})["News Investigation"]
    failed = _statuses({"identity_status": "verified", "news_status": "failed"})["News Investigation"]
    assert no_results != failed


def test_critic_completed_is_completed():
    result = _statuses({"identity_status": "verified", "critic_status": "completed"})
    assert result["Evidence Critic"] == "completed"


def test_critic_unavailable_is_unavailable():
    result = _statuses({"identity_status": "verified", "critic_status": "unavailable"})
    assert result["Evidence Critic"] == "unavailable"


def test_retry_completed_is_completed():
    result = _statuses({"identity_status": "verified", "retry_status": "completed"})
    assert result["Investigation Loop"] == "completed"


def test_retry_max_retries_needs_investigation():
    result = _statuses({"identity_status": "verified", "retry_status": "max_retries_reached"})
    assert result["Investigation Loop"] == "needs_investigation"


def test_retry_stopped_needs_investigation():
    result = _statuses({"identity_status": "verified", "retry_status": "stopped"})
    assert result["Investigation Loop"] == "needs_investigation"


def test_final_assessment_favorable_is_completed():
    result = _statuses({
        "identity_status": "verified", "final_assessment_status": "completed",
        "final_verdict": {"verdict": "favorable"},
    })
    assert result["Final Assessment"] == "completed"


def test_final_assessment_insufficient_evidence_needs_investigation():
    result = _statuses({
        "identity_status": "verified", "final_assessment_status": "completed",
        "final_verdict": {"verdict": "insufficient_evidence"},
    })
    assert result["Final Assessment"] == "needs_investigation"


def test_final_assessment_unavailable_is_unavailable():
    result = _statuses({"identity_status": "verified", "final_assessment_status": "unavailable"})
    assert result["Final Assessment"] == "unavailable"


def test_full_verified_pipeline_all_completed():
    state = {
        "identity_status": "verified", "filing_status": "selected",
        "financial_metrics_status": "calculated", "news_status": "completed",
        "critic_status": "completed", "retry_status": "completed",
        "final_assessment_status": "completed", "final_verdict": {"verdict": "favorable"},
    }
    result = _statuses(state)
    assert all(status == "completed" for status in result.values())


def test_all_stage_names_present_and_ordered():
    result = compute_stage_statuses(None)
    assert [stage for stage, _ in result] == STAGES
