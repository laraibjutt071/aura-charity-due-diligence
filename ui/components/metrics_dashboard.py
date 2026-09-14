"""Financial metrics dashboard - Phase 4.

Shows deterministically calculated ratios only. A metric whose required
fields the source filing doesn't report is shown as "Not calculable" with
its exact reason - never as 0%, and never with a color-coded "good/bad"
judgment. This is still an evidence/facts screen, not a verdict screen -
Phase 5+ owns any health scoring or donation recommendation.
"""
from typing import Optional

import streamlit as st

from ui.components.evidence_badge import evidence_badge_html

_METRIC_ORDER = [
    "revenue_expense_ratio",
    "net_surplus_deficit",
    "asset_liability_ratio",
    "program_expense_ratio",
    "management_general_ratio",
    "fundraising_expense_ratio",
    "fundraising_cost_per_dollar_raised",
    "grants_paid_ratio",
]


def _format_value(value: Optional[float], unit: str) -> str:
    if value is None:
        return "Not calculable"
    if unit == "percent":
        return f"{value:.2f}%"
    if unit == "usd":
        return f"${value:,.0f}"
    return f"{value:.2f}"


def _tile(metric: dict, evidence_id: Optional[str], stagger_index: int) -> str:
    is_calculated = metric["calculation_status"] == "calculated"
    display = _format_value(metric.get("value"), metric["unit"])
    muted = "" if is_calculated else "opacity:0.7;"
    reason_html = (
        f'<div style="color:var(--aura-text-muted);font-size:0.72rem;margin-top:4px;" '
        f'title="{metric["calculation_reason"]}">ⓘ {metric["calculation_reason"]}</div>'
        if not is_calculated and metric.get("calculation_reason")
        else ""
    )
    badge_html = evidence_badge_html(evidence_id)
    stagger_class = f"aura-stagger-{min(stagger_index + 1, 6)}"
    return f"""
        <div class="aura-card aura-metric-tile {stagger_class}" style="padding:16px;margin-top:0;{muted}">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:6px;">
                <div style="color:var(--aura-text-muted);font-size:0.75rem;
                            text-transform:uppercase;letter-spacing:0.04em;margin-bottom:4px;">
                    {metric["label"]}
                </div>
                {badge_html}
            </div>
            <div style="color:var(--aura-text-primary);font-size:1.2rem;font-weight:700;">
                {display}
            </div>
            <div style="color:var(--aura-text-muted);font-size:0.7rem;margin-top:6px;">{metric["formula"]}</div>
            {reason_html}
        </div>
    """


def render_metrics_dashboard(metrics_result: dict, evidence_id: Optional[str] = None) -> None:
    st.markdown("**Financial Metrics** *(deterministically calculated from the evidence above - not a rating)*")
    st.markdown(
        '<div class="aura-chat-hint">"Not calculable" means the source filing does not report the '
        "fields this metric needs - it is neither a good nor a bad signal on its own.</div>",
        unsafe_allow_html=True,
    )

    metrics_by_key = {m["metric"]: m for m in metrics_result.get("metrics", [])}
    ordered = [metrics_by_key[k] for k in _METRIC_ORDER if k in metrics_by_key]

    tiles_html = "".join(_tile(m, evidence_id, i) for i, m in enumerate(ordered))
    st.markdown(
        f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;">{tiles_html}</div>',
        unsafe_allow_html=True,
    )

    calculated = sum(1 for m in ordered if m["calculation_status"] == "calculated")
    st.markdown(
        f'<div class="aura-chat-hint" style="margin-top:10px;">'
        f'{calculated} of {len(ordered)} metrics were calculable from this filing - '
        "the rest require fields ProPublica's structured data does not report for this "
        f'form type. Source: {metrics_result.get("source", "Form 990 structured filing data")}.</div>',
        unsafe_allow_html=True,
    )
