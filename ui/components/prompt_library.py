"""Phase 13 Prompt Library UI.

Renders a searchable, category-filterable grid of reusable investigation
prompts (`app/services/prompt_library.py`). Selecting "Use this prompt"
never invokes the graph, never calls Claude, and never touches ProPublica/
NewsAPI.org/MCP - it only stages text into `st.session_state["aura_pending_prompt"]`,
which `ui/streamlit_app.py::main()` applies to the SAME
`aura_query_input` text field the investigation form already owns,
before that form widget is instantiated for this rerun. The user still
has to review/edit the populated text and explicitly click "Start
Investigation" - a prompt selection is staging text, never submitting
a query.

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
    """Must be called BEFORE `render_investigation_form()` instantiates
    the `aura_query_input` widget for this rerun - Streamlit only allows
    setting a widget's session_state value before that widget is created
    in the same script run. Called unconditionally and cheaply (a single
    dict lookup) from `ui/streamlit_app.py::main()`; a no-op on every
    rerun where no prompt was just selected."""
    pending = st.session_state.pop("aura_pending_prompt", None)
    if pending:
        st.session_state["aura_query_input"] = pending


def render_prompt_library() -> None:
    """Render the full Prompt Library section. Returns nothing - prompt
    selection communicates via `st.session_state["aura_pending_prompt"]`
    only (see `apply_pending_prompt()`)."""
    st.markdown('<div class="aura-card" style="margin-top:0;">', unsafe_allow_html=True)
    st.markdown("**Prompt Library**")
    st.markdown(
        '<div class="aura-chat-hint">Start from a proven investigation prompt, or write your own below. '
        "Selecting a prompt only fills in the investigation box - it never starts an investigation by "
        "itself, and it uses the exact same controlled pipeline as any question you type yourself.</div>",
        unsafe_allow_html=True,
    )

    search_col, category_col = st.columns([2, 1])
    with search_col:
        # Styled by ui/styles/aura.css's `input[placeholder="Search
        # prompts..."]` rule (a Google-omnibox-style pill with a leading
        # search icon) - see that rule's comment for why this is keyed
        # off the placeholder text rather than a wrapper div.
        query = st.text_input(
            "Search prompts",
            key="aura_prompt_search",
            placeholder="Search prompts...",
            label_visibility="collapsed",
        )
    with category_col:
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
        columns_per_row = 3
        for row_start in range(0, len(results), columns_per_row):
            row_prompts = results[row_start : row_start + columns_per_row]
            cols = st.columns(columns_per_row)
            for col, prompt in zip(cols, row_prompts):
                with col:
                    _prompt_card(prompt)

    st.markdown("</div>", unsafe_allow_html=True)
