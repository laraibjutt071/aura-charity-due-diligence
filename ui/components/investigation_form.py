"""Investigation entry form - Phase 9.

Replaces the Phase 1 chat-box entry point with a proper due-diligence
dashboard form: a charity name/EIN text input plus an explicit "Start
Investigation" button. Returns the query text ONLY on the exact rerun
the button was clicked - on every other rerun (a widget interaction
elsewhere, a page refresh within the same session, an expander toggle)
it returns `None`, so the caller never mistakes a plain rerun for a
request to start a new investigation.
"""
import streamlit as st

from ui.components.icons import icon_svg


def render_investigation_form() -> str | None:
    st.markdown('<div class="aura-card aura-input-card">', unsafe_allow_html=True)
    st.markdown(
        f'<div class="aura-input-label">{icon_svg("magnifying-glass", size=17)} What charity would you like to investigate?</div>'
        '<div class="aura-input-help">Search by charity name, EIN, or an investigation prompt from '
        "the library above.</div>",
        unsafe_allow_html=True,
    )
    query = st.text_input(
        "Charity name or EIN",
        key="aura_query_input",
        placeholder='e.g. "American Red Cross" or "53-0196605"',
        label_visibility="collapsed",
    )
    submitted = st.button("Investigate Charity →", type="primary", key="aura_start_investigation")
    st.markdown(
        '<div class="aura-chat-hint">AURA verifies the organization, retrieves real Form 990 '
        "evidence, calculates deterministic financial metrics, checks recent news, and produces "
        "an explainable assessment - never a guarantee.</div>",
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    if submitted and not (query and query.strip()):
        st.markdown(
            '<div class="aura-chat-hint" style="color:var(--aura-warning);">'
            "Please enter a charity name, EIN, or prompt before starting an investigation.</div>",
            unsafe_allow_html=True,
        )

    if submitted and query and query.strip():
        return query.strip()
    return None
