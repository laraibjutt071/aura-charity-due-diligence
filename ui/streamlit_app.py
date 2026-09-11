"""AURA Streamlit frontend - Phase 1 foundation.

Establishes branding, modern layout, and the chat/activity UI shell.
Intentionally does NOT perform real charity investigations yet - that is
implemented in later phases on top of the LangGraph foundation in
app/agents/graph.py.

Run with:
    streamlit run ui/streamlit_app.py
"""
import sys
from pathlib import Path

import streamlit as st

# Allow importing the `app` package when Streamlit's CWD isn't the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.graph import get_graph  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from ui.components.activity import render_agent_activity  # noqa: E402
from ui.components.chat import render_chat_input  # noqa: E402
from ui.components.empty_state import render_empty_state  # noqa: E402
from ui.components.header import render_header  # noqa: E402

st.set_page_config(
    page_title="AURA - Charity Due Diligence Agent",
    page_icon="🔎",
    layout="centered",
)


def load_css() -> None:
    css_path = Path(__file__).parent / "styles" / "aura.css"
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)


def main() -> None:
    load_css()

    try:
        settings = get_settings()
        env = settings.app_env
    except RuntimeError:
        env = "development"

    render_header(env=env)

    if "aura_last_status" not in st.session_state:
        st.session_state.aura_last_status = None

    query = render_chat_input()

    if query:
        # Phase 1: run only the intake node of the LangGraph foundation.
        # No charity lookup, filings, financials, or news data exist yet.
        graph = get_graph()
        result = graph.invoke({"user_query": query})
        st.session_state.aura_last_status = result.get("status")
        st.session_state.aura_last_query = query

    if st.session_state.aura_last_status is None:
        render_empty_state()
        render_agent_activity(active_index=None)
    else:
        st.markdown('<div class="aura-card">', unsafe_allow_html=True)
        st.markdown(f"**Received:** {st.session_state.aura_last_query}")
        st.markdown(
            f"Intake status: `{st.session_state.aura_last_status}`. "
            "Full investigation pipeline arrives in later phases."
        )
        st.markdown("</div>", unsafe_allow_html=True)
        render_agent_activity(active_index=1)


if __name__ == "__main__":
    main()
