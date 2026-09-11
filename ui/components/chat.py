"""Chat/query input foundation.

Phase 1 only captures the query and echoes it back as an intake
acknowledgement - it does not run any real charity investigation.
"""
import streamlit as st


def render_chat_input() -> str | None:
    st.markdown('<div class="aura-card">', unsafe_allow_html=True)
    query = st.chat_input("Ask about a charity, e.g. \"Is the American Red Cross a good place to donate?\"")
    st.markdown(
        '<div class="aura-chat-hint">Phase 1 foundation: intake only - no live investigation yet.</div>',
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)
    return query
