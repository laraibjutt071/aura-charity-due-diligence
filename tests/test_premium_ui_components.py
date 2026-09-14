"""Phase 13 component-render tests (categories I/J/K/L/M/N/O).

Targeted, behavior-level checks (never pixel-snapshot tests, per the
Phase 13 spec) on the specific rendering rules the spec calls out:
"not calculable" never becomes 0, allegations never get alarmist red
styling, empty/error states stay honest, and evidence cards carry a
real evidence ID - each exercised through the actual render function's
HTML output via `AppTest.from_string`, not by re-implementing the
component's logic in the test.
"""
from streamlit.testing.v1 import AppTest


def _render_and_get_markdown(snippet: str) -> str:
    at = AppTest.from_string(snippet)
    at.run(timeout=30)
    assert not at.exception, at.exception
    return "\n".join(m.value for m in at.markdown)


# --- N. Financial "not calculable" never becomes 0 ---

def test_not_calculable_metric_renders_as_text_never_zero():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.metrics_dashboard import render_metrics_dashboard
render_metrics_dashboard({
    "metrics_status": "partial", "source": "Form 990 structured filing data",
    "metrics": [
        {"metric": "program_expense_ratio", "label": "Program Expense Ratio", "value": None,
         "unit": "percent", "calculation_status": "not_calculable",
         "calculation_reason": "Missing required field(s): program_service_expenses.",
         "formula": "program_service_expenses / total_expenses"},
    ],
})
        """
    )
    assert "Not calculable" in combined
    assert "0.00%" not in combined
    assert "aura-metric-tile" in combined


def test_calculated_metric_renders_its_real_value():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.metrics_dashboard import render_metrics_dashboard
render_metrics_dashboard({
    "metrics_status": "calculated", "source": "Form 990 structured filing data",
    "metrics": [
        {"metric": "revenue_expense_ratio", "label": "Revenue/Expense Ratio", "value": 1.08,
         "unit": "ratio", "calculation_status": "calculated", "calculation_reason": None,
         "formula": "total_revenue / total_expenses"},
    ],
})
        """
    )
    assert "1.08" in combined


# --- O. News allegation rendering stays neutral, never alarmist ---

def test_allegation_is_labeled_reported_not_confirmed():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.news_card import render_news_card
render_news_card({
    "article": {"title": "Charity accused of financial misconduct", "publisher": "Example News",
                "url": "https://example.com/a", "published_at": "2026-08-01"},
    "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
    "match_status": "strong_match", "supporting_text": "An allegation was reported.",
}, evidence_id="NEWS-001")
        """
    )
    assert "Reported allegation" in combined
    assert "Confirmed" not in combined
    assert "aura-claim-badge" in combined
    assert "NEWS-001" in combined


def test_allegation_does_not_use_the_danger_color_variable():
    """Neutral trust principle: an allegation gets the warning (amber)
    accent, never the danger (red) one used for actual failures."""
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.news_card import render_news_card
render_news_card({
    "article": {"title": "Charity accused of financial misconduct", "publisher": "Example News",
                "url": "https://example.com/a", "published_at": "2026-08-01"},
    "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
    "match_status": "strong_match", "supporting_text": "An allegation was reported.",
})
        """
    )
    assert "var(--aura-danger)" not in combined


# --- J. Empty states ---

def test_empty_state_is_honest_not_a_fake_success():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.empty_state import render_empty_state
render_empty_state()
        """
    )
    assert "No investigation yet" in combined
    for forbidden in ("favorable", "verified", "success", "complete"):
        assert forbidden not in combined.lower()


def test_news_no_results_is_distinguished_from_no_controversy():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.news_timeline import render_news_no_results
render_news_no_results()
        """
    )
    assert "does not mean that no controversy exists" in combined


# --- K. Error states never leak internals ---

def test_error_state_never_leaks_a_traceback_or_internal_path():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.errors import render_error_state
render_error_state("The nonprofit registry returned an error.")
        """
    )
    assert "Traceback" not in combined
    assert "site-packages" not in combined
    assert "The nonprofit registry returned an error." in combined


# --- L. Verdict rendering: no confetti, no numeric score, real glow class ---

def test_verdict_card_uses_the_verdict_specific_glow_class():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.verdict_card import render_verdict_card
render_verdict_card({
    "verdict": "favorable", "confidence": "high", "summary": "No significant concerns found.",
})
        """
    )
    assert "aura-verdict-hero" in combined
    assert "glow-favorable" in combined


def test_verdict_card_never_shows_a_numeric_score_or_celebration():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.verdict_card import render_verdict_card
render_verdict_card({
    "verdict": "favorable", "confidence": "high", "summary": "No significant concerns found.",
})
        """
    )
    lowered = combined.lower()
    for forbidden in ("score:", "confetti", "celebrat", "safe to donate", "do not donate"):
        assert forbidden not in lowered


def test_limitations_render_as_a_calm_design_feature_not_an_error():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.verdict_card import render_limitations
render_limitations({"limitations": ["Some financial metrics were not calculable."]})
        """
    )
    assert "aura-limitation-card" in combined
    assert "var(--aura-danger)" not in combined


# --- M. Evidence cards carry a real, traceable evidence ID ---

def test_evidence_catalog_entry_shows_its_real_evidence_id():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.evidence_catalog_panel import render_evidence_catalog
render_evidence_catalog([
    {"evidence_id": "FILING-001", "evidence_type": "filing", "title": "Form 990 (2023)",
     "source": "ProPublica", "source_url": "https://example.com/filing.pdf", "date": "2023",
     "summary": "Filing evidence."},
])
        """
    )
    assert "FILING-001" in combined
    assert "aura-evidence-card" in combined


def test_verified_card_shows_tax_deductibility_status_when_available():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.result_card import render_verified_card
render_verified_card({
    "name": "American National Red Cross", "ein": "53-0196605", "city": "Washington", "state": "DC",
    "classification": "501(c)(3)",
    "exemption_status": {"deductibility_status": "Contributions are deductible.", "is_private_foundation": False},
}, ["Exact name match"], "HIGH")
        """
    )
    assert "Contributions are deductible." in combined
    assert "Public charity" in combined


def test_verified_card_omits_deductibility_row_when_not_available():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.result_card import render_verified_card
render_verified_card({
    "name": "American National Red Cross", "ein": "53-0196605", "city": "Washington", "state": "DC",
    "classification": "501(c)(3)",
}, ["Exact name match"], "HIGH")
        """
    )
    assert "Tax-Deductible Contributions" in combined
    assert "Not available" in combined


def test_mcp_source_verification_entries_render_with_their_own_group_label():
    combined = _render_and_get_markdown(
        """
import streamlit as st
from ui.components.evidence_catalog_panel import render_evidence_catalog
render_evidence_catalog([
    {"evidence_id": "MCP-001", "evidence_type": "source_verification", "title": "Source verification: projects.propublica.org",
     "source": "aura-local-mcp-server", "source_url": "https://projects.propublica.org/f.pdf", "date": "2026-09-14",
     "summary": "domain is on the approved evidence-source allowlist."},
])
        """
    )
    assert "Tool Integrations (MCP)" in combined
    assert "MCP-001" in combined
