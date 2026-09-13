"""AURA Streamlit frontend.

Phase 1 established branding, layout, and the chat/activity UI shell.
Phase 2 connects the chat input to the real charity-identification
LangGraph workflow (intake -> charity_lookup -> resolve_identity),
streaming genuine per-node progress - no step is ever shown as
successful unless the corresponding node actually reported that status.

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
from ui.components.errors import render_error_state  # noqa: E402
from ui.components.header import render_header  # noqa: E402
from ui.components.result_card import (  # noqa: E402
    render_ambiguous_candidates,
    render_not_found,
    render_verified_card,
)

st.set_page_config(
    page_title="AURA - Charity Due Diligence Agent",
    page_icon="🔎",
    layout="centered",
)


def load_css() -> None:
    css_path = Path(__file__).parent / "styles" / "aura.css"
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)


def _run_investigation(query: str) -> dict:
    """Stream the real LangGraph workflow, updating the UI as each node
    actually completes. Never marks a step done unless the corresponding
    node's status says so.
    """
    state: dict = {"user_query": query}
    graph = get_graph()

    with st.status("Investigating charity...", expanded=True) as status:
        st.write("🔍 Understanding request...")
        try:
            for update in graph.stream({"user_query": query}, stream_mode="updates"):
                node_name, partial = next(iter(update.items()))
                state.update(partial)

                if node_name == "intake":
                    node_status = partial.get("status")
                    if node_status == "intake_complete":
                        st.write("✓ Request understood")
                    elif node_status == "intake_empty_query":
                        st.write("✗ Please enter a charity name or EIN.")
                        status.update(label="Investigation stopped", state="error")
                    else:
                        errors = partial.get("errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Could not understand request.'}")
                        status.update(label="Investigation failed", state="error")

                elif node_name == "charity_lookup":
                    st.write("🔎 Searching nonprofit registry...")
                    node_status = partial.get("status")
                    if node_status == "lookup_complete":
                        count = len(partial.get("candidates", []))
                        st.write(f"✓ Organizations found ({count})" if count else "✓ Search complete")
                    else:
                        errors = partial.get("errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Charity registry error.'}")
                        status.update(label="Investigation failed", state="error")

                elif node_name == "resolve_identity":
                    st.write("🧠 Verifying organization identity...")
                    identity_status = partial.get("identity_status")
                    if identity_status == "verified":
                        st.write("✓ Charity identified")
                    elif identity_status == "ambiguous":
                        st.write("⚠ Multiple possible matches found")
                    else:
                        st.write("✗ No matching organization found")
        except Exception:
            status.update(label="Investigation failed", state="error")
            state["status"] = "graph_error"
            return state

        final_identity = state.get("identity_status")
        if final_identity == "verified":
            status.update(label="Investigation complete", state="complete")
        elif final_identity == "ambiguous":
            status.update(label="Multiple possible matches found", state="complete")
        elif final_identity == "not_found":
            status.update(label="No match found", state="complete")
        else:
            status.update(label="Investigation stopped", state="error")

    return state


def _render_result(state: dict) -> None:
    identity_status = state.get("identity_status")

    if identity_status == "verified":
        render_verified_card(
            state["selected_organization"], state.get("identity_reasons", []), state.get("identity_confidence", "LOW")
        )
        render_agent_activity(active_index=2)
    elif identity_status == "ambiguous":
        render_ambiguous_candidates(state.get("candidates", []))
        render_agent_activity(active_index=2)
    elif identity_status == "not_found":
        render_not_found()
        render_agent_activity(active_index=2)
    else:
        errors = state.get("errors", [])
        message = errors[-1] if errors else "AURA could not process that request."
        render_error_state(message)
        render_agent_activity(active_index=0)


def main() -> None:
    load_css()

    try:
        settings = get_settings()
        env = settings.app_env
    except RuntimeError:
        env = "development"

    render_header(env=env)

    if "aura_last_state" not in st.session_state:
        st.session_state.aura_last_state = None

    query = render_chat_input()

    if query:
        st.session_state.aura_last_state = _run_investigation(query)

    if st.session_state.aura_last_state is None:
        render_empty_state()
        render_agent_activity(active_index=None)
    else:
        _render_result(st.session_state.aura_last_state)


if __name__ == "__main__":
    main()
