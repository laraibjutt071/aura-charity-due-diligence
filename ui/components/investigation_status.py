"""Investigation status panel - Phase 9.

Shows the seven real pipeline stages (Identity, Filing Intelligence,
Financial Analysis, News Investigation, Evidence Critic, Investigation
Loop, Final Assessment) and each one's REAL terminal status, derived
purely from LangGraph state fields Phases 2-8 already produce - never a
fabricated progress percentage or a simulated delay.

`compute_stage_statuses()` is a pure function (no Streamlit, no I/O) so
it can be unit-tested directly against plain state dicts. A stage is
only ever "completed" when the corresponding real status field says so;
a stage the pipeline never reached (e.g. everything after an ambiguous
identity) stays "pending" rather than being marked done or skipped.
"""
from typing import Optional

import streamlit as st

STAGES = [
    "Identity",
    "Filing Intelligence",
    "Financial Analysis",
    "News Investigation",
    "Evidence Critic",
    "Investigation Loop",
    "Final Assessment",
]

STATUS_LABEL = {
    "pending": "Pending",
    "completed": "Completed",
    "needs_investigation": "Needs investigation",
    "unavailable": "Unavailable",
}

_DOT_CLASS = {
    "pending": "pending",
    "completed": "done",
    "needs_investigation": "needs",
    "unavailable": "unavailable",
}

# Phase 13: the same seven stages get a small icon and a distinct
# "pipeline" node style - purely presentational, keyed off the exact
# same `STAGES` list and `compute_stage_statuses()` output as before.
_STAGE_ICON = {
    "Identity": "🪪",
    "Filing Intelligence": "📄",
    "Financial Analysis": "📊",
    "News Investigation": "📰",
    "Evidence Critic": "🧠",
    "Investigation Loop": "🔁",
    "Final Assessment": "🏁",
}

_PIPELINE_DOT_CLASS = {
    "pending": "pending",
    "completed": "complete",
    "needs_investigation": "needs",
    "unavailable": "unavailable",
}


def _not_reached() -> list[tuple[str, str]]:
    return [(stage, "pending") for stage in STAGES]


def compute_stage_statuses(state: Optional[dict]) -> list[tuple[str, str]]:
    """Return `[(stage_name, status), ...]` for all seven stages.

    `status` is one of `pending` / `completed` / `needs_investigation` /
    `unavailable`. `state` may be `None` (no investigation has run yet in
    this session) or a full/partial AuraState-shaped dict.
    """
    if not state:
        return _not_reached()

    identity_status = state.get("identity_status")
    if identity_status == "verified":
        identity = "completed"
    elif identity_status == "ambiguous":
        identity = "needs_investigation"
    elif identity_status == "not_found":
        identity = "unavailable"
    elif state.get("errors"):
        identity = "unavailable"
    else:
        identity = "pending"

    if identity_status != "verified":
        # Filing/financial/news/critic/loop/final never run for an
        # unverified identity - they must stay "pending," never "done."
        return [("Identity", identity), *_not_reached()[1:]]

    filing_status = state.get("filing_status")
    if filing_status == "selected":
        filing = "completed"
    elif filing_status in ("no_filing", "unusable_filing", "unsupported_form", "insufficient_evidence"):
        filing = "needs_investigation"
    elif state.get("filing_errors"):
        filing = "unavailable"
    elif filing_status is None:
        filing = "pending"
    else:
        filing = "unavailable"

    metrics_status = state.get("financial_metrics_status")
    if metrics_status == "calculated":
        financial = "completed"
    elif metrics_status == "partial":
        financial = "needs_investigation"
    elif metrics_status == "unavailable":
        financial = "unavailable" if filing == "completed" else "pending"
    elif metrics_status is None:
        financial = "pending"
    else:
        financial = "unavailable"

    news_status = state.get("news_status")
    if news_status == "completed":
        news = "completed"
    elif news_status == "no_results":
        # The search genuinely ran and found nothing - a completed
        # search, not a gap that needs more investigation.
        news = "completed"
    elif news_status == "partial":
        news = "needs_investigation"
    elif news_status == "failed":
        news = "unavailable"
    elif news_status is None:
        news = "pending"
    else:
        news = "unavailable"

    critic_status = state.get("critic_status")
    if critic_status == "completed":
        critic = "completed"
    elif critic_status == "unavailable":
        critic = "unavailable"
    elif critic_status is None:
        critic = "pending"
    else:
        critic = "unavailable"

    retry_status = state.get("retry_status")
    if retry_status == "completed":
        loop = "completed"
    elif retry_status in ("max_retries_reached", "stopped"):
        loop = "needs_investigation"
    elif retry_status is None:
        loop = "pending"
    else:
        loop = "unavailable"

    final_assessment_status = state.get("final_assessment_status")
    if final_assessment_status == "completed":
        verdict = (state.get("final_verdict") or {}).get("verdict")
        final = "needs_investigation" if verdict == "insufficient_evidence" else "completed"
    elif final_assessment_status == "unavailable":
        final = "unavailable"
    elif final_assessment_status is None:
        final = "pending"
    else:
        final = "unavailable"

    return [
        ("Identity", identity),
        ("Filing Intelligence", filing),
        ("Financial Analysis", financial),
        ("News Investigation", news),
        ("Evidence Critic", critic),
        ("Investigation Loop", loop),
        ("Final Assessment", final),
    ]


def render_investigation_status(state: Optional[dict]) -> None:
    """Render the seven real pipeline stages as a connected pipeline.

    `compute_stage_statuses()` remains the single, unchanged source of
    truth - this function only decides how to draw its output; it never
    infers a stage's status itself. This panel only ever renders a
    PERSISTED, already-terminal result (or `None`, before any
    investigation) - never a mid-flight state - so no stage is ever drawn
    as "in progress" here: a stage the pipeline legitimately never
    reached (e.g. everything after an ambiguous identity) stays a calm
    "pending," not a fake, still-pulsing "active" node implying work
    that has already stopped. The one moment work is genuinely in
    progress is inside `run_investigation()`'s own live `st.status()`
    stream in ui/streamlit_app.py, which has real per-node data this
    static summary does not.
    """
    stages = compute_stage_statuses(state)
    st.markdown('<div class="aura-card">', unsafe_allow_html=True)
    st.markdown("**Investigation Pipeline**")
    st.markdown('<div class="aura-pipeline">', unsafe_allow_html=True)
    for index, (stage_name, status) in enumerate(stages):
        dot_class = _PIPELINE_DOT_CLASS.get(status, "pending")
        label = STATUS_LABEL.get(status, status)
        icon = _STAGE_ICON.get(stage_name, "•")

        if index > 0:
            prev_done = stages[index - 1][1] in ("completed", "needs_investigation", "unavailable")
            connector_class = "done" if prev_done else ""
            st.markdown(f'<div class="aura-pipeline-connector {connector_class}"></div>', unsafe_allow_html=True)

        node_wrapper_class = "complete" if status == "completed" else ""
        st.markdown(
            f"""
            <div class="aura-pipeline-node {node_wrapper_class}">
                <div class="aura-pipeline-dot {dot_class}">{icon}</div>
                <div class="aura-pipeline-label">{stage_name}</div>
                <div class="aura-pipeline-status aura-step-status-{_DOT_CLASS.get(status, "pending")}">{label}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div></div>", unsafe_allow_html=True)
