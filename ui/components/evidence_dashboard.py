"""Financial evidence dashboard - Phase 3.

This is an EVIDENCE screen, not a verdict screen: it shows raw reported
figures only. No ratios, scores, or "good/bad" judgments are computed or
displayed here - that begins in Phase 4. A missing figure is shown as
"Not reported" or "Unavailable in filing", never as $0, unless the source
filing explicitly reported zero.
"""
from typing import Optional

import streamlit as st

_CORE_FIELDS = [
    ("total_revenue", "Revenue"),
    ("total_expenses", "Expenses"),
    ("program_service_expenses", "Program Services"),
    ("management_general_expenses", "Management & General"),
    ("fundraising_expenses", "Fundraising"),
    ("total_assets", "Assets"),
    ("total_liabilities", "Liabilities"),
    ("net_assets", "Net Assets"),
]

_ADDITIONAL_FIELDS = [
    ("contributions", "Contributions & Grants Received"),
    ("grants_paid", "Grants Paid"),
    ("salaries_compensation", "Officer/Key Employee Compensation"),
]


def _format_amount(value: Optional[int]) -> str:
    if value is None:
        return "Not reported"
    return f"${value:,}"


def _tile(label: str, value: Optional[int]) -> str:
    display = _format_amount(value)
    muted = "opacity:0.55;" if value is None else ""
    return f"""
        <div class="aura-card" style="padding:16px;margin-top:0;{muted}">
            <div style="color:var(--aura-text-muted);font-size:0.75rem;
                        text-transform:uppercase;letter-spacing:0.04em;margin-bottom:4px;">
                {label}
            </div>
            <div style="color:var(--aura-text-primary);font-size:1.2rem;font-weight:700;">
                {display}
            </div>
        </div>
    """


def render_evidence_dashboard(evidence: dict) -> None:
    st.markdown("**Financial Evidence** *(raw figures as reported - not a rating)*")

    tiles_html = "".join(_tile(label, evidence.get(key)) for key, label in _CORE_FIELDS)
    st.markdown(f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;">{tiles_html}</div>', unsafe_allow_html=True)

    extra_available = [(k, l) for k, l in _ADDITIONAL_FIELDS if evidence.get(k) is not None]
    if extra_available:
        st.markdown("<div style='margin-top:16px;'></div>", unsafe_allow_html=True)
        extra_html = "".join(_tile(label, evidence.get(key)) for key, label in extra_available)
        st.markdown(f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;">{extra_html}</div>', unsafe_allow_html=True)

    notes = evidence.get("notes", [])
    if notes:
        with st.expander("Why are some fields unavailable?"):
            for note in notes:
                st.markdown(f"- {note}")

    st.markdown(
        '<div class="aura-chat-hint" style="margin-top:10px;">'
        f'Source: {evidence.get("source", "ProPublica Nonprofit Explorer")} - extraction method: '
        f'{evidence.get("extraction_method", "structured_filing")}</div>',
        unsafe_allow_html=True,
    )
