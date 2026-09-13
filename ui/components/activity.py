"""Agent activity placeholder - visualizes the future agentic pipeline.

Phase 1 renders these steps in a neutral "pending" state only. No step is
ever marked complete here, since no real investigation logic exists yet.
"""
import streamlit as st

PIPELINE_STEPS = [
    "Intake",
    "Charity Lookup",
    "Filing Fetch",
    "Financial Calculator",
    "News Search",
    "Critic",
    "Self-Correction Loop",
    "Verification",
    "Final Verdict",
]


def render_agent_activity(active_index: int | None = None) -> None:
    st.markdown('<div class="aura-card">', unsafe_allow_html=True)
    st.markdown("**Agent Activity**")
    st.markdown('<div class="aura-step-list">', unsafe_allow_html=True)
    for i, step in enumerate(PIPELINE_STEPS):
        if active_index is None:
            dot_class, wrapper_class = "pending", ""
        elif i < active_index:
            dot_class, wrapper_class = "done", "done"
        elif i == active_index:
            dot_class, wrapper_class = "active", ""
        else:
            dot_class, wrapper_class = "pending", ""

        st.markdown(
            f"""
            <div class="aura-step {wrapper_class}">
                <div class="aura-step-dot {dot_class}"></div>
                <div class="aura-step-label">{step}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div></div>", unsafe_allow_html=True)
