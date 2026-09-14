"""Phase 13 Investigation Pipeline visual tests (categories H/L).

`compute_stage_statuses()` (app/services... actually
ui/components/investigation_status.py) is the pure, already-tested
source of truth from Phase 9 - untouched this phase. These tests prove
the Phase 13 rendering upgrade never draws a fake "in progress" state:
this panel only ever shows a persisted, already-terminal result (or
`None`), so every stage is drawn as pending/complete/needs/unavailable -
never a pulsing "active" node implying ongoing work after the
investigation has already finished.
"""
from streamlit.testing.v1 import AppTest

from ui.components.investigation_status import (
    STAGES,
    compute_stage_statuses,
)


# --- The pure function itself is unchanged (re-verifies Phase 9 tests) ---

def test_no_state_returns_all_pending():
    assert compute_stage_statuses(None) == [(s, "pending") for s in STAGES]


def test_verified_identity_with_nothing_else_run_leaves_rest_pending():
    result = compute_stage_statuses({"identity_status": "verified"})
    assert result[0] == ("Identity", "completed")
    assert all(status == "pending" for _, status in result[1:])


def test_ambiguous_identity_stops_the_whole_pipeline_at_identity():
    result = compute_stage_statuses({"identity_status": "ambiguous"})
    assert result[0] == ("Identity", "needs_investigation")
    assert all(status == "pending" for _, status in result[1:])


# --- Rendering never fabricates an "active" node for a terminal state ---

def test_render_never_emits_an_active_pipeline_dot_for_a_terminal_ambiguous_state():
    """This is the specific bug class Phase 13 must avoid: a stage right
    after a terminal (but early) stopping point must render as calm
    "pending," never as a pulsing "active" node implying the
    investigation is still working on it."""
    at = AppTest.from_string(
        """
import streamlit as st
from ui.components.investigation_status import render_investigation_status
render_investigation_status({"identity_status": "ambiguous"})
        """
    )
    at.run(timeout=30)
    assert not at.exception
    html_blocks = [m.value for m in at.markdown]
    combined = "\n".join(html_blocks)
    assert 'aura-pipeline-dot active"' not in combined
    assert 'aura-pipeline-dot pending"' in combined


def test_render_never_emits_an_active_node_after_a_fully_completed_investigation():
    at = AppTest.from_string(
        """
import streamlit as st
from ui.components.investigation_status import render_investigation_status
render_investigation_status({
    "identity_status": "verified", "filing_status": "no_filing",
    "financial_metrics_status": "unavailable", "news_status": "no_results",
    "critic_status": "completed",
    "critic_assessment": {"evidence_status": "sufficient"},
    "retry_status": "completed",
    "final_assessment_status": "completed",
    "final_verdict": {"verdict": "favorable"},
})
        """
    )
    at.run(timeout=30)
    assert not at.exception
    combined = "\n".join(m.value for m in at.markdown)
    assert 'aura-pipeline-dot active"' not in combined


def test_render_marks_every_reached_stage_complete_in_the_html():
    at = AppTest.from_string(
        """
import streamlit as st
from ui.components.investigation_status import render_investigation_status
render_investigation_status({
    "identity_status": "verified", "filing_status": "selected",
    "financial_metrics_status": "calculated", "news_status": "completed",
    "critic_status": "completed",
    "critic_assessment": {"evidence_status": "sufficient"},
    "retry_status": "completed",
    "final_assessment_status": "completed",
    "final_verdict": {"verdict": "favorable"},
})
        """
    )
    at.run(timeout=30)
    combined = "\n".join(m.value for m in at.markdown)
    assert combined.count('aura-pipeline-dot complete"') == 7


def test_render_includes_a_connector_between_consecutive_stages():
    at = AppTest.from_string(
        """
import streamlit as st
from ui.components.investigation_status import render_investigation_status
render_investigation_status(None)
        """
    )
    at.run(timeout=30)
    combined = "\n".join(m.value for m in at.markdown)
    # 7 stages -> 6 connectors between them.
    assert combined.count("aura-pipeline-connector") == 6


def test_render_includes_an_icon_for_every_stage():
    at = AppTest.from_string(
        """
import streamlit as st
from ui.components.investigation_status import render_investigation_status
render_investigation_status(None)
        """
    )
    at.run(timeout=30)
    assert not at.exception
    combined = "\n".join(m.value for m in at.markdown)
    for stage in STAGES:
        assert stage in combined
