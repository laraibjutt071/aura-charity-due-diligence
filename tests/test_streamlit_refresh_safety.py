"""Mandatory Phase 9 refresh-safety proof.

RULE 1 of the Phase 9 spec: the dashboard must NEVER re-run the
investigation (and therefore never re-run the Phase 8 final assessment,
which costs a real Claude call) just because Streamlit reruns the script
- which it does on every widget interaction, tab switch, or expander
toggle within the same session. Only clicking "Start Investigation"
may trigger `graph.stream()`.

This is proven end-to-end with `streamlit.testing.v1.AppTest` driving
the real `ui/streamlit_app.py`, against a call-counting fake graph -
not a unit test of an extracted helper, but the actual script's actual
rerun behavior.
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app.agents.graph as graph_module

_APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"


class _CountingFakeGraph:
    """Stands in for the real compiled graph. Records how many times
    `.stream()` is actually called (i.e. how many times an investigation,
    and therefore a final assessment, would run)."""

    def __init__(self):
        self.stream_call_count = 0

    def stream(self, initial_state, stream_mode="updates"):
        self.stream_call_count += 1
        yield {
            "resolve_identity": {
                "identity_status": "verified",
                "identity_confidence": "HIGH",
                "identity_reasons": ["Matched by EIN."],
                "selected_organization": {
                    "ein": "53-0196605", "name": "American National Red Cross",
                    "state": "DC", "city": "Washington", "classification": "501(c)(3)",
                },
                "candidates": [],
            }
        }
        yield {
            "final_assessment": {
                "filing_status": "no_filing", "financial_evidence_status": "unavailable",
                "financial_metrics_status": "unavailable", "news_status": "no_results",
                "news_evidence": [], "news_investigation": {"articles_found": 0, "articles_relevant": 0},
                "critic_status": "completed",
                "critic_assessment": {
                    "evidence_status": "sufficient", "confidence": "high", "evidence_completeness": "complete",
                    "source_quality": "unknown", "freshness_assessment": "unknown", "identity_consistency": "strong",
                    "reasoning_summary": "test", "model": "fake-model",
                },
                "retry_status": "completed", "retry_reason": "sufficient", "retry_count": 0, "max_retries": 2,
                "investigation_history": [],
                "final_assessment_status": "completed",
                "final_verdict": {
                    "verdict": "favorable", "confidence": "medium", "summary": "Test summary.",
                    "key_reasons": [], "positive_indicators": [], "concerns": [], "limitations": [],
                    "unresolved_questions": [], "evidence_coverage": "partial", "investigated_sources": [],
                    "investigation_attempts": 0, "model": "fake-model",
                },
                "evidence_catalog": [
                    {"evidence_id": "ORG-001", "evidence_type": "organization", "title": "American National Red Cross",
                     "source": "ProPublica Nonprofit Explorer", "source_url": None, "date": None, "summary": "EIN 53-0196605"},
                ],
            }
        }


@pytest.fixture(autouse=True)
def _anthropic_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    from app.core.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_initial_page_load_never_invokes_the_graph(monkeypatch):
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)

    assert not at.exception
    assert fake_graph.stream_call_count == 0
    assert at.session_state["investigation_result"] is None


def test_one_explicit_investigation_calls_graph_exactly_once(monkeypatch):
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("American Red Cross")
    at.button(key="aura_start_investigation").click().run(timeout=30)

    assert not at.exception
    assert fake_graph.stream_call_count == 1
    assert at.session_state["investigation_result"]["final_verdict"]["verdict"] == "favorable"


def test_rerender_after_investigation_calls_graph_zero_additional_times(monkeypatch):
    """The mandatory proof: one investigation, then N bare reruns
    (simulating tab switches / expander toggles / page interaction) -
    the stream call count must stay at exactly 1 throughout."""
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("American Red Cross")
    at.button(key="aura_start_investigation").click().run(timeout=30)
    assert fake_graph.stream_call_count == 1

    for _ in range(5):
        at.run(timeout=30)
        assert not at.exception
        assert fake_graph.stream_call_count == 1, "a bare rerun must never re-invoke the graph"

    # The persisted result must still be the exact one produced by the
    # single real investigation - never regenerated, never mutated.
    assert at.session_state["investigation_result"]["final_verdict"]["verdict"] == "favorable"


def test_submitting_empty_text_does_not_invoke_the_graph(monkeypatch):
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("   ")
    at.button(key="aura_start_investigation").click().run(timeout=30)

    assert fake_graph.stream_call_count == 0
    assert at.session_state["investigation_result"] is None


def test_second_explicit_investigation_calls_graph_again(monkeypatch):
    """A second deliberate "Start Investigation" click IS allowed to run
    a new investigation - only implicit reruns are blocked."""
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("American Red Cross")
    at.button(key="aura_start_investigation").click().run(timeout=30)
    assert fake_graph.stream_call_count == 1

    at.text_input(key="aura_query_input").set_value("Another Charity")
    at.button(key="aura_start_investigation").click().run(timeout=30)
    assert fake_graph.stream_call_count == 2
