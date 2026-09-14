"""Form 990 filing evidence card - Phase 3.

Shows factual filing metadata only. Every value comes directly from the
LangGraph state produced by a real ProPublica filing fetch + deterministic
selection - nothing here is fabricated, and freshness is reported as a
fact, never as a health judgment.
"""
from typing import Optional

import streamlit as st

from ui.components.evidence_badge import evidence_badge_html
from ui.components.icons import icon_svg

FRESHNESS_LABEL = {
    "recent": "Recent",
    "aging": "Aging",
    "outdated": "Outdated",
    "unknown": "Unknown",
}


def _row(label: str, value: Optional[str]) -> str:
    display = value if value else "Not reported"
    return (
        f'<div style="margin-bottom:10px;">'
        f'<div style="color:var(--aura-text-muted);font-size:0.78rem;'
        f'text-transform:uppercase;letter-spacing:0.04em;">{label}</div>'
        f'<div style="color:var(--aura-text-primary);font-size:1rem;">{display}</div>'
        f"</div>"
    )


def render_filing_card(
    organization_name: Optional[str], filing: dict, selection_reason: str, evidence_id: Optional[str] = None
) -> None:
    freshness = FRESHNESS_LABEL.get(filing.get("freshness_status"), "Unknown")
    doc_link = (
        f'<div class="aura-chat-hint">'
        f'<a href="{filing["document_url"]}" target="_blank" style="color:var(--aura-accent);">'
        f"View filing document</a></div>"
        if filing.get("document_url")
        else ""
    )
    badge_html = evidence_badge_html(evidence_id)

    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                <div style="display:flex;align-items:center;gap:6px;color:var(--aura-success);font-size:0.78rem;font-weight:700;
                            letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                    {icon_svg("check", size=14, stroke_width=2.4)} Form 990 Evidence
                </div>
                {badge_html}
            </div>
            <div style="font-size:1.3rem;font-weight:700;margin-bottom:14px;">
                {organization_name or "Unknown Organization"}
            </div>
            {_row("EIN", filing.get("ein"))}
            {_row("Tax Year", str(filing.get("filing_year")) if filing.get("filing_year") else None)}
            {_row("Form", f"Form {filing['form_type']}" if filing.get("form_type") else None)}
            {_row("Filing Freshness", freshness)}
            {_row("Status", "Verified filing (structured data available)")}
            {_row("Source", filing.get("source"))}
            {doc_link}
            <div class="aura-chat-hint" style="margin-top:8px;">{selection_reason}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
