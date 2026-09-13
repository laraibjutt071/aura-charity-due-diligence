"""Recent news evidence cards - Phase 5.

Every value shown comes directly from a real NewsAPI.org article plus
AURA's deterministic claim/evidence-status classification. The single
most important rule enforced here: an allegation is always labeled
"Reported allegation," never "Confirmed misconduct" - AURA shows what the
source reported, not a verdict on whether it's true.
"""
from typing import Optional

import streamlit as st

from ui.components.evidence_badge import evidence_badge_html

CLAIM_TYPE_LABEL = {
    "lawsuit": "Lawsuit",
    "regulatory_action": "Regulatory Action",
    "investigation": "Investigation",
    "fraud_allegation": "Fraud Allegation",
    "financial_misconduct": "Financial Misconduct",
    "executive_misconduct": "Executive Misconduct",
    "governance_issue": "Governance Issue",
    "fundraising_issue": "Fundraising Issue",
    "financial_issue": "Financial Issue",
    "operational_issue": "Operational Issue",
    "scandal": "Scandal",
    "positive_development": "Positive Development",
    "award": "Award",
    "program_development": "Program Development",
    "other": "General Coverage",
}

EVIDENCE_STATUS_LABEL = {
    "reported_allegation": "Reported allegation",
    "reported_event": "Reported event",
    "official_action": "Official action",
    "court_ruling": "Court ruling",
    "regulatory_finding": "Regulatory finding",
    "organizational_statement": "Organizational statement",
    "unknown": "Unclassified",
}

# Neutral, non-alarming colors - deliberately not red/green "risk" coding.
_EVIDENCE_STATUS_COLOR = {
    "reported_allegation": "var(--aura-warning)",
    "court_ruling": "var(--aura-warning)",
    "regulatory_finding": "var(--aura-warning)",
    "reported_event": "var(--aura-text-secondary)",
    "official_action": "var(--aura-warning)",
    "organizational_statement": "var(--aura-text-secondary)",
    "unknown": "var(--aura-text-muted)",
}

MATCH_STATUS_LABEL = {
    "strong_match": "Strong match",
    "probable_match": "Probable match",
    "weak_match": "Weak match",
    "unrelated": "Unrelated",
}


def render_news_card(evidence: dict, evidence_id: Optional[str] = None) -> None:
    article = evidence["article"]
    claim_label = CLAIM_TYPE_LABEL.get(evidence["claim_type"], "General Coverage")
    status_label = EVIDENCE_STATUS_LABEL.get(evidence["evidence_status"], "Unclassified")
    status_color = _EVIDENCE_STATUS_COLOR.get(evidence["evidence_status"], "var(--aura-text-secondary)")
    match_label = MATCH_STATUS_LABEL.get(evidence["match_status"], "")
    badge_html = evidence_badge_html(evidence_id)

    published = article.get("published_at")
    published_display = published[:10] if published else "Date not reported"

    read_source = (
        f'<a href="{article["url"]}" target="_blank" style="color:var(--aura-accent);">Read source →</a>'
        if article.get("url")
        else ""
    )

    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:6px;">
                <span class="aura-badge" style="background:rgba(124,157,255,0.15);color:var(--aura-accent);">{claim_label}</span>
                <div style="display:flex;align-items:center;gap:8px;">
                    <span style="color:{status_color};font-size:0.75rem;font-weight:700;text-transform:uppercase;letter-spacing:0.03em;">{status_label}</span>
                    {badge_html}
                </div>
            </div>
            <div style="font-size:1.05rem;font-weight:700;margin:6px 0;">{article["title"]}</div>
            <div style="color:var(--aura-text-secondary);font-size:0.85rem;margin-bottom:10px;">
                {article.get("publisher") or "Unknown publisher"} &middot; {published_display}
            </div>
            <div style="color:var(--aura-text-secondary);font-size:0.9rem;margin-bottom:10px;">
                {evidence.get("supporting_text") or ""}
            </div>
            <div class="aura-chat-hint">Relevance: {match_label}</div>
            <div style="margin-top:10px;">{read_source}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
