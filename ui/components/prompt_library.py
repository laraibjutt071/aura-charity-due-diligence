"""Prompt Library UI (now feeding a chat-style investigation thread).

Renders a searchable, category-filterable grid of reusable investigation
prompts (`app/services/prompt_library.py`). Selecting "Use this prompt"
never invokes the graph, never calls Claude, and never touches ProPublica/
NewsAPI.org/MCP - it only stages text into
`st.session_state["aura_pending_prompt"]`, which
`ui/streamlit_app.py::main()` applies to the composer text field
(`ui/components/investigation_form.py::render_staged_prompt_composer()`)
before that widget is instantiated for this rerun. This composer, not
`st.chat_input`, is what a selected prompt fills in: Streamlit's
`st.chat_input` has no supported way to be pre-populated, so a prompt
selection opens this small editable "ready to send" row above the chat
box instead - the user still has to review/edit the populated text
(most templates contain a `[charity name]` placeholder) and explicitly
press Send. A prompt selection stages text; it never submits a query on
its own.

Pure UI/state code - no I/O, no LLM call, no investigation logic lives
here or is duplicated from elsewhere.
"""
import streamlit as st

from app.schemas.prompt_library import CHARITY_PLACEHOLDER_TOKEN, PromptTemplate
from app.services.prompt_library import list_categories, search_prompts
from ui.components.icons import CATEGORY_ICON, icon_svg

_CHARITY_DISPLAY_PLACEHOLDER = "[charity name]"


def _resolved_template(template: str) -> str:
    """Replace the internal `{charity}` token with a visible, human-
    editable placeholder - never resolved to a real charity name here or
    anywhere else; the user always types/edits the actual name."""
    return template.replace(CHARITY_PLACEHOLDER_TOKEN, _CHARITY_DISPLAY_PLACEHOLDER)


def _prompt_card(prompt: PromptTemplate) -> None:
    icon_name = CATEGORY_ICON.get(prompt.category, "sparkles")
    tags_html = "".join(f'<span class="aura-prompt-tag">{t}</span>' for t in prompt.tags)
    st.markdown(
        f"""
        <div class="aura-card aura-card-hoverable aura-prompt-card" style="margin-top:0;">
            <div class="aura-prompt-card-icon">{icon_svg(icon_name, size=18, stroke_width=1.8)}</div>
            <div class="aura-prompt-card-title">{prompt.title}</div>
            <div class="aura-prompt-card-desc">{prompt.description}</div>
            <div class="aura-prompt-tags">{tags_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("Preview prompt"):
        st.code(_resolved_template(prompt.template), language=None)
    if st.button("Use this prompt →", key=f"aura_use_prompt_{prompt.id}", use_container_width=True):
        # `apply_pending_prompt()` runs at the TOP of `main()`, before
        # this button's own click is even processed on this rerun - so
        # the pending value can only be picked up on the NEXT script
        # run. `st.rerun()` triggers that next run immediately (still
        # pure UI state - no investigation, no LLM/API call happens
        # here), so the text field visibly updates right away instead
        # of requiring an unrelated second interaction first.
        st.session_state["aura_pending_prompt"] = _resolved_template(prompt.template)
        st.session_state["aura_prompt_last_used"] = prompt.id
        st.rerun()


def apply_pending_prompt() -> None:
    """Must be called BEFORE `render_staged_prompt_composer()`
    instantiates its text widget for this rerun - Streamlit only allows
    setting a widget's session_state value before that widget is created
    in the same script run. Called unconditionally and cheaply (a single
    dict lookup) from `ui/streamlit_app.py::main()`; a no-op on every
    rerun where no prompt was just selected."""
    pending = st.session_state.pop("aura_pending_prompt", None)
    if pending:
        st.session_state["aura_compose_box"] = pending
        st.session_state["aura_compose_visible"] = True


def render_prompt_library() -> None:
    """Render the full Prompt Library section. Returns nothing - prompt
    selection communicates via `st.session_state["aura_pending_prompt"]`
    only (see `apply_pending_prompt()`)."""
    st.markdown('<div class="aura-card" style="margin-top:0;">', unsafe_allow_html=True)
    st.markdown("**Prompt Library**")
    st.markdown(
        '<div class="aura-chat-hint">Start from a proven investigation prompt, or just type your own '
        "question in the chat box. Selecting a prompt only stages it for you to review and send - it "
        "never starts an investigation by itself, and it uses the exact same controlled pipeline as any "
        "question you type yourself.</div>",
        unsafe_allow_html=True,
    )

    # Stacked, single-column controls - this now renders inside the
    # sidebar (see ui/streamlit_app.py::main()), which is far too narrow
    # for a side-by-side search+category row or a multi-column card
    # grid (verified live: a 3-column grid here wrapped every card's
    # text one character per line).
    query = st.text_input(
        "Search prompts",
        key="aura_prompt_search",
        placeholder="Search prompts...",
        label_visibility="collapsed",
    )
    categories = ["All"] + list_categories()
    category = st.selectbox(
        "Category", categories, key="aura_prompt_category", label_visibility="collapsed"
    )

    results = search_prompts(query=query or "", category=category)

    if not results:
        st.markdown(
            '<div class="aura-chat-hint" style="margin-top:8px;">No prompts match that search - try a '
            "different keyword or category.</div>",
            unsafe_allow_html=True,
        )
    else:
        for prompt in results:
            _prompt_card(prompt)

    st.markdown("</div>", unsafe_allow_html=True)
