"""Phase 13 Prompt Library UI tests (categories A/C/D/E/F/H/T/U), driving
the REAL `ui/streamlit_app.py` via `streamlit.testing.v1.AppTest` - not
just unit tests of extracted helpers. The graph is faked so no real
Claude/ProPublica/NewsAPI.org call can happen in this file.
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app.agents.graph as graph_module
from app.services.prompt_library import PROMPT_LIBRARY

_APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"


class _CountingFakeGraph:
    def __init__(self):
        self.stream_call_count = 0

    def stream(self, initial_state, stream_mode="updates"):
        self.stream_call_count += 1
        yield {
            "resolve_identity": {
                "identity_status": "verified", "identity_confidence": "HIGH",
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


@pytest.fixture
def app_with_fake_graph(monkeypatch):
    fake_graph = _CountingFakeGraph()
    monkeypatch.setattr(graph_module, "get_graph", lambda: fake_graph)
    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=30)
    return at, fake_graph


# --- A. Prompt library loading ---

def test_prompt_library_renders_without_exception(app_with_fake_graph):
    at, _ = app_with_fake_graph
    assert not at.exception


def test_prompt_library_shows_a_use_button_for_every_prompt(app_with_fake_graph):
    at, _ = app_with_fake_graph
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == len(PROMPT_LIBRARY)


def test_prompt_library_category_selectbox_has_an_all_option(app_with_fake_graph):
    at, _ = app_with_fake_graph
    category_box = at.selectbox(key="aura_prompt_category")
    assert category_box.options[0] == "All"


# --- C. Search ---

def test_search_narrows_visible_prompt_buttons(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.text_input(key="aura_prompt_search").set_value("governance").run(timeout=30)
    assert not at.exception
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == 1
    assert use_buttons[0].key == "aura_use_prompt_governance-review"


def test_search_with_no_matches_shows_zero_prompt_cards(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.text_input(key="aura_prompt_search").set_value("zzz_no_such_prompt_zzz").run(timeout=30)
    assert not at.exception
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == 0


def test_clearing_search_restores_all_prompts(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.text_input(key="aura_prompt_search").set_value("governance").run(timeout=30)
    at.text_input(key="aura_prompt_search").set_value("").run(timeout=30)
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == len(PROMPT_LIBRARY)


# --- D. Category filtering ---

def test_category_filter_narrows_visible_prompt_buttons(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.selectbox(key="aura_prompt_category").select("Governance").run(timeout=30)
    assert not at.exception
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == 1


def test_category_filter_all_shows_every_prompt(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.selectbox(key="aura_prompt_category").select("Financial Analysis").run(timeout=30)
    at.selectbox(key="aura_prompt_category").select("All").run(timeout=30)
    use_buttons = [b for b in at.button if b.key and b.key.startswith("aura_use_prompt_")]
    assert len(use_buttons) == len(PROMPT_LIBRARY)


# --- E. Prompt selection populates the investigation input ---

def test_using_a_prompt_populates_the_query_input(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.button(key="aura_use_prompt_financial-transparency").click().run(timeout=30)
    assert not at.exception
    value = at.text_input(key="aura_query_input").value
    assert "financial transparency" in value.lower()
    assert "[charity name]" in value


def test_using_a_prompt_leaves_the_placeholder_editable_not_pre_filled_with_a_real_charity(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.button(key="aura_use_prompt_pre-donation-checklist").click().run(timeout=30)
    value = at.text_input(key="aura_query_input").value
    # A real charity name must never be silently invented by prompt
    # selection - the user always supplies it.
    assert "American National Red Cross" not in value
    assert "[charity name]" in value


def test_using_a_different_prompt_overwrites_the_previous_selection(app_with_fake_graph):
    at, _ = app_with_fake_graph
    at.button(key="aura_use_prompt_financial-transparency").click().run(timeout=30)
    at.button(key="aura_use_prompt_governance-review").click().run(timeout=30)
    value = at.text_input(key="aura_query_input").value
    assert "governance" in value.lower()


# --- F. Custom prompt (manually typed text) still works normally ---

def test_manually_typed_query_is_unaffected_by_the_prompt_library(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.text_input(key="aura_query_input").set_value("My own custom investigation question").run(timeout=30)
    at.button(key="aura_start_investigation").click().run(timeout=30)
    assert not at.exception
    assert fake_graph.stream_call_count == 1


def test_prompt_populated_text_can_be_edited_before_submitting(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.button(key="aura_use_prompt_financial-transparency").click().run(timeout=30)
    at.text_input(key="aura_query_input").set_value(
        at.text_input(key="aura_query_input").value.replace("[charity name]", "American Red Cross")
    ).run(timeout=30)
    at.button(key="aura_start_investigation").click().run(timeout=30)
    assert not at.exception
    assert fake_graph.stream_call_count == 1


# --- T/U. Prompt library interactions never trigger the graph ---

def test_using_a_prompt_never_invokes_the_graph(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.button(key="aura_use_prompt_financial-transparency").click().run(timeout=30)
    assert fake_graph.stream_call_count == 0


def test_searching_prompts_never_invokes_the_graph(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.text_input(key="aura_prompt_search").set_value("financial").run(timeout=30)
    assert fake_graph.stream_call_count == 0


def test_filtering_by_category_never_invokes_the_graph(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.selectbox(key="aura_prompt_category").select("Governance").run(timeout=30)
    assert fake_graph.stream_call_count == 0


def test_repeated_prompt_library_interactions_never_invoke_the_graph(app_with_fake_graph):
    at, fake_graph = app_with_fake_graph
    at.text_input(key="aura_prompt_search").set_value("financial").run(timeout=30)
    at.selectbox(key="aura_prompt_category").select("Financial Analysis").run(timeout=30)
    at.button(key="aura_use_prompt_financial-transparency").click().run(timeout=30)
    at.selectbox(key="aura_prompt_category").select("All").run(timeout=30)
    for _ in range(3):
        at.run(timeout=30)
    assert fake_graph.stream_call_count == 0
    assert not at.exception
