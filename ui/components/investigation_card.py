"""Agentic investigation loop display - Phase 7.

Shows the real, deterministic retry loop the graph actually ran: what
action was selected and why, what happened when it executed, and how the
loop ended. There is deliberately no donation recommendation, risk score,
or "verdict" anywhere in this file - Phase 8 is not implemented yet.
"""
import streamlit as st

from ui.components.icons import icon_svg

ACTION_LABEL = {
    "fetch_additional_filing": "Fetch Additional Filing",
    "search_recent_news": "Retry News Search",
    "broaden_news_search": "Broaden News Search",
    "verify_identity_context": "Re-verify Identity",
    "stop": "Stop",
}

ACTION_STATUS_LABEL = {
    "executed": "New evidence found",
    "no_new_evidence": "No new evidence found",
    "failed": "Action failed",
    "blocked": "Blocked",
    "skipped": "Skipped",
}

_STATUS_COLOR = {
    "executed": "var(--aura-success)",
    "no_new_evidence": "var(--aura-text-muted)",
    "failed": "var(--aura-danger)",
    "blocked": "var(--aura-danger)",
    "skipped": "var(--aura-text-muted)",
}

RETRY_STATUS_LABEL = {
    "completed": "Evidence became sufficient",
    "max_retries_reached": "Reached maximum retries",
    "stopped": "No further safe action available",
    "failed": "Investigation loop failed",
}


def render_investigation_history(history: list[dict]) -> None:
    if not history:
        return

    st.markdown("**Self-Correction Loop**")
    for entry in history:
        action_label = ACTION_LABEL.get(entry["action_type"], entry["action_type"])
        status_label = ACTION_STATUS_LABEL.get(entry["status"], entry["status"])
        color = _STATUS_COLOR.get(entry["status"], "var(--aura-text-secondary)")
        st.markdown(
            f"""
            <div class="aura-card" style="padding:14px;margin-top:8px;">
                <div style="display:flex;justify-content:space-between;align-items:baseline;">
                    <div style="color:var(--aura-text-primary);font-weight:600;">
                        Attempt {entry["attempt"]}: {action_label}
                    </div>
                    <div style="color:{color};font-size:0.82rem;font-weight:600;">{status_label}</div>
                </div>
                <div style="color:var(--aura-text-secondary);font-size:0.88rem;margin-top:6px;">
                    {entry["result_summary"]}
                </div>
                <div class="aura-chat-hint" style="margin-top:6px;">Reason: {entry["reason"]}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_investigation_summary(state: dict) -> None:
    retry_status = state.get("retry_status")
    if retry_status is None:
        return

    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 0)
    reason = state.get("retry_reason", "")
    summary_label = RETRY_STATUS_LABEL.get(retry_status, retry_status)

    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;align-items:center;gap:6px;color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                {icon_svg("arrow-path", size=14, stroke_width=2)} Investigation Loop Outcome
            </div>
            <div style="font-size:1.15rem;font-weight:700;color:var(--aura-text-primary);margin-bottom:6px;">
                {summary_label}
            </div>
            <div style="color:var(--aura-text-secondary);font-size:0.88rem;">
                {retry_count} of {max_retries} possible retries used.
            </div>
            <div class="aura-chat-hint" style="margin-top:8px;">{reason}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
