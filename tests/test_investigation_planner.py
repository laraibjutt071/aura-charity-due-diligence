"""Tests for the deterministic Phase 7 investigation-action planner.

`select_investigation_action` never calls Claude or any network service -
it only reads `CriticAssessment`'s structured fields plus plain state
dict values, and returns one of the closed `InvestigationActionType`
values. These tests prove: the priority order, that a "sufficient"
assessment always short-circuits to "stop", that no candidate ever
results in an unrecognized action type, and that an action already in
`action_history` is never selected again (duplicate-action prevention).
"""
from app.schemas.critic import CriticAssessment
from app.services.investigation_planner import select_investigation_action

ALLOWED_ACTIONS = {
    "fetch_additional_filing", "search_recent_news", "broaden_news_search",
    "verify_identity_context", "verify_source_authenticity", "verify_profile_authenticity", "stop",
}


def _assessment(**overrides) -> CriticAssessment:
    base = dict(
        evidence_status="needs_more_evidence", confidence="medium", evidence_completeness="partial",
        source_quality="mixed", freshness_assessment="moderate", identity_consistency="strong",
        reasoning_summary="test",
    )
    base.update(overrides)
    return CriticAssessment(**base)


def test_sufficient_evidence_always_stops():
    action = select_investigation_action(_assessment(evidence_status="sufficient"), {}, [])
    assert action.action_type == "stop"


def test_weak_identity_consistency_triggers_verify_identity_context():
    action = select_investigation_action(_assessment(identity_consistency="weak"), {}, [])
    assert action.action_type == "verify_identity_context"


def test_uncertain_identity_consistency_triggers_verify_identity_context():
    action = select_investigation_action(_assessment(identity_consistency="uncertain"), {}, [])
    assert action.action_type == "verify_identity_context"


def test_missing_financial_evidence_triggers_fetch_additional_filing():
    state = {"financial_evidence_status": "unavailable"}
    action = select_investigation_action(_assessment(), state, [])
    assert action.action_type == "fetch_additional_filing"


def test_outdated_filing_triggers_fetch_additional_filing():
    state = {"financial_evidence_status": "available", "selected_filing": {"freshness_status": "outdated"}}
    action = select_investigation_action(_assessment(), state, [])
    assert action.action_type == "fetch_additional_filing"


def test_failed_news_search_triggers_search_recent_news():
    state = {"financial_evidence_status": "available", "news_status": "failed"}
    action = select_investigation_action(_assessment(), state, [])
    assert action.action_type == "search_recent_news"


def test_conflicting_evidence_triggers_broaden_news_search():
    state = {"financial_evidence_status": "available", "news_status": "completed"}
    action = select_investigation_action(_assessment(evidence_status="conflicting_evidence"), state, [])
    assert action.action_type == "broaden_news_search"


def test_no_news_results_triggers_broaden_news_search():
    state = {"financial_evidence_status": "available", "news_status": "no_results"}
    action = select_investigation_action(_assessment(), state, [])
    assert action.action_type == "broaden_news_search"


def test_identity_check_takes_priority_over_financial_gap():
    state = {"financial_evidence_status": "unavailable"}
    action = select_investigation_action(_assessment(identity_consistency="weak"), state, [])
    assert action.action_type == "verify_identity_context"


def test_no_safe_action_when_nothing_applies():
    state = {
        "financial_evidence_status": "available",
        "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
    }
    action = select_investigation_action(_assessment(), state, [])
    assert action.action_type == "stop"


def test_action_already_attempted_is_never_selected_again():
    state = {
        "financial_evidence_status": "unavailable",
        "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
    }
    history = [{"action_type": "fetch_additional_filing", "attempt": 1, "status": "no_new_evidence"}]
    action = select_investigation_action(_assessment(), state, history)
    # fetch_additional_filing was already tried once - must not repeat, and
    # nothing else applies here, so the planner must safely stop rather
    # than loop.
    assert action.action_type == "stop"


def test_every_returned_action_type_is_on_the_allowlist():
    scenarios = [
        ({}, {}),
        ({"identity_consistency": "weak"}, {}),
        ({}, {"financial_evidence_status": "unavailable"}),
        ({}, {"news_status": "failed"}),
        ({}, {"news_status": "no_results"}),
        ({"evidence_status": "conflicting_evidence"}, {}),
        ({"evidence_status": "insufficient_evidence"}, {"news_investigation": {"articles_relevant": 0}}),
    ]
    for assessment_overrides, state in scenarios:
        action = select_investigation_action(_assessment(**assessment_overrides), state, [])
        assert action.action_type in ALLOWED_ACTIONS


def test_source_reflects_critic_recommendation_when_gaps_present():
    action = select_investigation_action(
        _assessment(evidence_gaps=["Financial data is incomplete."]),
        {"financial_evidence_status": "unavailable"},
        [],
    )
    assert action.source == "critic_recommendation"


def test_source_is_deterministic_fallback_without_critic_signal():
    action = select_investigation_action(
        _assessment(evidence_gaps=[], recommended_next_investigation=[]),
        {"financial_evidence_status": "unavailable"},
        [],
    )
    assert action.source == "deterministic_fallback"


# --- Phase 11: verify_source_authenticity (MCP-backed) ---

def test_weak_source_quality_triggers_mcp_verification_when_enabled(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type == "verify_source_authenticity"


def test_unknown_source_quality_triggers_mcp_verification_when_enabled(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    action = select_investigation_action(_assessment(source_quality="unknown"), state, [])
    assert action.action_type == "verify_source_authenticity"


def test_weak_source_quality_never_suggested_when_mcp_disabled():
    """RULE: a disabled MCP layer must never cause the planner to select
    an action that cannot run - it must not waste a bounded retry."""
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type != "verify_source_authenticity"
    assert action.action_type == "stop"


def test_weak_source_quality_without_document_url_never_suggested(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1}, "selected_filing": {},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type != "verify_source_authenticity"


def test_strong_source_quality_never_triggers_mcp_verification(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    action = select_investigation_action(_assessment(source_quality="strong"), state, [])
    assert action.action_type != "verify_source_authenticity"


def test_mcp_verification_already_attempted_is_never_selected_again(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    history = [{"action_type": "verify_source_authenticity", "status": "executed"}]
    action = select_investigation_action(_assessment(source_quality="weak"), state, history)
    assert action.action_type != "verify_source_authenticity"


def test_weak_source_quality_without_document_url_triggers_profile_verification_when_available(monkeypatch):
    """When no filing document exists to check but the organization has
    a profile URL, the planner falls back to verify_profile_authenticity
    instead of giving up."""
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1}, "selected_filing": {},
        "selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type == "verify_profile_authenticity"


def test_profile_verification_never_suggested_when_document_url_exists():
    """verify_source_authenticity takes priority - profile verification
    is a fallback, not an alternative, when a document_url IS available."""
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
        "selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type != "verify_profile_authenticity"


def test_profile_verification_never_suggested_when_mcp_disabled():
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1}, "selected_filing": {},
        "selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type != "verify_profile_authenticity"
    assert action.action_type == "stop"


def test_profile_verification_never_suggested_without_a_profile_url(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1}, "selected_filing": {},
        "selected_organization": {},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type != "verify_profile_authenticity"


def test_profile_verification_already_attempted_is_never_selected_again(monkeypatch):
    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", lambda settings=None: True)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1}, "selected_filing": {},
        "selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"},
    }
    history = [{"action_type": "verify_profile_authenticity", "status": "executed"}]
    action = select_investigation_action(_assessment(source_quality="weak"), state, history)
    assert action.action_type != "verify_profile_authenticity"


def test_mcp_broken_enabled_check_never_crashes_planning(monkeypatch):
    """A crash inside is_mcp_enabled() must never break planning - only
    ever mean "treat MCP as unavailable" (see the planner's own
    defensive `_mcp_source_verification_available()`)."""
    def raise_error(settings=None):
        raise RuntimeError("simulated broken MCP config")

    monkeypatch.setattr("app.mcp.gateway.is_mcp_enabled", raise_error)
    state = {
        "financial_evidence_status": "available", "news_status": "completed",
        "news_investigation": {"articles_relevant": 1},
        "selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"},
    }
    action = select_investigation_action(_assessment(source_quality="weak"), state, [])
    assert action.action_type == "stop"
