"""Empty investigation state - shown before any query has been submitted.

Phase 1 must not display fake charity results or fabricated metrics, so
this component only ever renders a neutral placeholder.
"""
import streamlit as st


def render_empty_state() -> None:
    st.markdown(
        """
        <div class="aura-card aura-empty-state">
            <div class="aura-empty-icon">🔎</div>
            <div class="aura-empty-title">No investigation yet</div>
            <div>Ask about a US charity below to start a due-diligence investigation.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
