"""Staged-prompt composer for the chat-style investigation thread.

`st.chat_input` (the free-typing box at the bottom of the page, created
directly in `ui/streamlit_app.py::main()`) has no supported way to be
pre-populated with text - so a Prompt Library selection cannot fill it
in directly. This small composer row is the answer: it appears ONLY
when a prompt was just staged (`ui/components/prompt_library.py`'s
`apply_pending_prompt()` sets `st.session_state["aura_compose_visible"]`),
pre-filled with the resolved template text, and lets the user review/
edit it (most templates contain a `[charity name]` placeholder that
must be replaced with a real charity) before explicitly pressing Send.
Pressing Cancel dismisses it without submitting anything. Returns the
query text ONLY on the exact rerun Send was clicked with non-empty
text - every other rerun returns `None`, so the caller never mistakes
a plain rerun (or the row simply being visible) for a submission.
"""
import streamlit as st

from ui.components.icons import icon_svg


def render_staged_prompt_composer() -> str | None:
    if not st.session_state.get("aura_compose_visible"):
        return None

    st.markdown('<div class="aura-card aura-input-card aura-composer-card">', unsafe_allow_html=True)
    st.markdown(
        f'<div class="aura-input-label">{icon_svg("pencil-square", size=16)} Selected from the Prompt Library</div>'
        '<div class="aura-input-help">Edit the placeholder below (most prompts need a real charity name '
        "in place of “[charity name]”), then press Send.</div>",
        unsafe_allow_html=True,
    )
    compose_col, send_col, cancel_col = st.columns([6, 1, 1])
    with compose_col:
        draft = st.text_input(
            "Compose", key="aura_compose_box", label_visibility="collapsed",
        )
    with send_col:
        send_clicked = st.button("Send", key="aura_send_staged", type="primary", use_container_width=True)
    with cancel_col:
        cancel_clicked = st.button("Cancel", key="aura_cancel_staged", use_container_width=True)
    st.markdown("</div>", unsafe_allow_html=True)

    if cancel_clicked:
        st.session_state["aura_compose_visible"] = False
        st.rerun()

    if send_clicked and draft and draft.strip():
        st.session_state["aura_compose_visible"] = False
        return draft.strip()

    return None
